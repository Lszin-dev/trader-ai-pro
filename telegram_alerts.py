"""Optional Telegram notifications for newly persisted paper-research events."""
import os
import json
import logging
import time
import re
import hmac
from html import escape
from uuid import uuid4
from hashlib import sha256
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
import requests

logger = logging.getLogger(__name__)

def enabled():
    return os.getenv("TELEGRAM_ALERTS_ENABLED","false").lower()=="true"

def format_telegram_html(message):
    """Only trusted markup is generated here; escape every dynamic value."""
    lines = message.splitlines()
    if not lines or "TRADER AI PRO |" not in lines[0]:
        return escape(message, quote=False)
    output = []
    labels = (
        "Ativo", "Direção observada", "Possível direção", "Estratégia", "Perfis",
        "Sinal", "Referência", "Pré-alerta confirmado", "Entrada estimada (demo)",
        "Entrada", "Vencimento", "Vencimento M1", "Vencimento M5", "Prazo",
        "Preço de referência", "Assertividade sem duplicar perfis",
        "Assertividade simulada (acertos / decisões)", "Oportunidades distintas",
        "Avaliações sem duplicar perfis", "Pendentes", "GREEN", "Expiração",
    )
    for i,line in enumerate(lines):
        safe = escape(line, quote=False)
        if i == 0 or line in ("🕒 HORÁRIOS • BRASÍLIA", "📋 RESULTADO POR PERFIL",
                              "📊 DESEMPENHO SEM DUPLICAÇÕES", "📈 AVALIAÇÕES POR PERFIL",
                              "📋 DETALHAMENTO POR PRAZO"):
            output.append("<b>" + safe + "</b>")
        elif line.startswith("⚠️") or line.startswith("🚫") or line.startswith("Este encerramento"):
            output.append("<i>" + safe + "</i>")
        elif any(line.startswith(prefix) for prefix in ("📊 Pesquisa", "🔎 Pesquisa/demo", "📊 Resultado simulado")):
            output.append("<i>" + safe + "</i>")
        else:
            # Bold only a known field label, not arbitrary markup.
            label,sep,value = line.partition(": ")
            if sep and any(label == name or label.endswith(" " + name) for name in labels):
                output.append("<b>" + escape(label,quote=False) + ":</b> " + escape(value,quote=False))
            else:
                output.append(safe)
    return "\n".join(output)


def send_text(message, session=None, *, capture=None, reply_to=None, keyboard=None, diagnostic=None):
    token=os.getenv("TELEGRAM_BOT_TOKEN","").strip()
    chat=os.getenv("TELEGRAM_CHAT_ID","").strip()
    if not token or not re.fullmatch(r"-?[1-9][0-9]*",chat):
        return "not_configured"
    http=session if session is not None else requests
    if capture is not None:
        capture.clear()
    try:
        payload={"chat_id":chat,"text":format_telegram_html(message),"parse_mode":"HTML","protect_content":True,"disable_notification":False,"link_preview_options":{"is_disabled":True}}
        if keyboard is not None:
            payload["reply_markup"]=keyboard
        if reply_to is not None:
            if str(reply_to.get("chat_id")) != chat:
                return "wrong_group"
            message_id=reply_to.get("message_id")
            if type(message_id) is not int or message_id <= 0:
                return "invalid_reply"
            payload["reply_parameters"]={"message_id":message_id,"allow_sending_without_reply":True}
        started=time.monotonic()
        response=http.post("https://api.telegram.org/bot"+token+"/sendMessage",
            json=payload,timeout=(3,5),allow_redirects=False)
        if diagnostic is not None:
            diagnostic.update(http=response.status_code,elapsed_ms=round((time.monotonic()-started)*1000))
        data=response.json() if response.status_code in (200,429) else {}
        if response.status_code==429 and data.get("ok") is False and diagnostic is not None:
            wait=(data.get("parameters") or {}).get("retry_after")
            if type(wait) is int and wait>0:
                diagnostic["retry_after"]=wait
            diagnostic["cause"]="rate_limit"
        if response.status_code!=200:
            data={}
        if data.get("ok") is True:
            result=data.get("result") or {}
            if capture is not None and isinstance(result,dict):
                ident=result.get("message_id")
                actual_chat=result.get("chat") or {}
                if type(ident) is int and ident>0 and isinstance(actual_chat,dict) and str(actual_chat.get("id"))==chat:
                    capture.update({"message_id":ident,"chat_id":chat})
            return "sent"
        if diagnostic is not None:
            diagnostic.setdefault("cause","http_rejected" if 400<=response.status_code<500 else "ambiguous")
        logger.warning("Telegram não confirmou a entrega (HTTP %s).",response.status_code)
    except Exception as exc:
        if diagnostic is not None:
            diagnostic["cause"]=type(exc).__name__ if type(exc).__name__ in (
                "ConnectTimeout","ReadTimeout","ConnectionError","Timeout","JSONDecodeError"
            ) else "ambiguous"
        # Never log a request exception: its URL can contain the bot token.
        logger.warning("Telegram: entrega não confirmada; monitoramento continua.")
    return "unconfirmed"

def send_result_card(message, status, session=None, *, reply_to=None):
    """One photo with caption, not a sticker plus a second text message.
    Fall back before transmission only; never repeat an ambiguous send.
    """
    if os.getenv("TELEGRAM_RESULT_CARDS_ENABLED","true").lower()!="true" or status not in ("GREEN","RED") or len(message)>900:
        return send_text(message,session,reply_to=reply_to)
    token=os.getenv("TELEGRAM_BOT_TOKEN","").strip()
    chat=os.getenv("TELEGRAM_CHAT_ID","").strip()
    if not token or not re.fullmatch(r"-[1-9][0-9]*",chat):
        return "not_configured"
    payload={"chat_id":chat,"caption":format_telegram_html(message),"parse_mode":"HTML",
             "protect_content":"true","disable_notification":"false"}
    if reply_to is not None:
        if str(reply_to.get("chat_id"))!=chat:
            return "wrong_group"
        ident=reply_to.get("message_id")
        if type(ident) is not int or ident<=0:
            return "invalid_reply"
        payload["reply_parameters"]=json.dumps({"message_id":ident,"allow_sending_without_reply":True})
    try:
        from telegram_card_art import result_card
        image=result_card(status)
    except Exception:
        return send_text(message,session,reply_to=reply_to)
    http=session if session is not None else requests
    try:
        response=http.post("https://api.telegram.org/bot"+token+"/sendPhoto",data=payload,
                           files={"photo":("result.png",image,"image/png")},timeout=(3,8),allow_redirects=False)
        if response.status_code==200 and response.json().get("ok") is True:
            return "sent"
        logger.warning("Telegram: cartão não confirmado (HTTP %s).",response.status_code)
    except Exception:
        logger.warning("Telegram: envio do cartão não confirmado.")
    return "unconfirmed"


def group_configured():
    return bool(os.getenv("TELEGRAM_BOT_TOKEN","").strip() and re.fullmatch(r"-[1-9][0-9]*",os.getenv("TELEGRAM_CHAT_ID","").strip()))

def discover_group(session=None):
    """Explicit pairing command only. Never send or bind automatically."""
    token=os.getenv("TELEGRAM_BOT_TOKEN","").strip()
    code=os.getenv("TELEGRAM_SETUP_CODE","").strip()
    if not token or len(code)<12 or os.getenv("TELEGRAM_CHAT_ID","").strip():
        return None
    http=session if session is not None else requests
    try:
        response=http.post("https://api.telegram.org/bot"+token+"/getUpdates",
            json={"timeout":0,"limit":100,"allowed_updates":["message"]},timeout=(3,5),allow_redirects=False)
        if response.status_code!=200:
            return None
        payload=response.json()
        if payload.get("ok") is not True:
            return None
        matches=set()
        for update in payload.get("result",[]):
            msg=update.get("message") or {}
            chat=msg.get("chat") or {}
            parts=(msg.get("text") or "").split()
            if chat.get("type") not in ("group","supergroup") or len(parts)!=2:
                continue
            if parts[0].split("@",1)[0]!="/vincular":
                continue
            if not hmac.compare_digest(parts[1].encode(),code.encode()):
                continue
            chat_id=str(chat.get("id",""))
            if re.fullmatch(r"-[1-9][0-9]*",chat_id):
                matches.add(chat_id)
        return next(iter(matches)) if len(matches)==1 else None
    except Exception:
        logger.warning("Telegram: descoberta de grupo indisponível.")
        return None

PROFILE_NAMES={"conservador":"Conservadora","equilibrado":"Equilibrada","exploratorio":"Exploratória"}
MIN_ALERT_LEAD_SECONDS = 10

def _deliver_notification(message, sender=None, capture=None, parent=None):
    """Preserve the text reference even if Telegram no longer has the parent."""
    if sender is not None:
        return sender(message)
    kwargs = {}
    if capture is not None:
        kwargs["capture"] = capture
    if parent:
        kwargs["reply_to"] = parent
    return send_text(message, **kwargs)


def _delivery_summary(results, empty):
    if not results:
        return empty
    if all(result == "sent" for result in results):
        return "sent"
    if len(set(results)) == 1:
        return results[0]
    return "partial_or_unconfirmed"


def notify_group_events(events, now=None, sender=None, pending=None, receipt=None):
    """One message per opportunity so each can reply to its own preview."""
    if not enabled():
        return "disabled"
    if sender is None and not group_configured():
        return "not_configured"
    current = now if now is not None else datetime.now(timezone.utc)
    previews = _PREALERT_PENDING if pending is None else pending
    members = {}
    try:
        for item in events:
            observed = datetime.fromisoformat(item["event_at"].replace("Z","+00:00"))
            entry = datetime.fromisoformat(item["entry_at"].replace("Z","+00:00"))
            if (not 0 <= (current-observed).total_seconds() <= 30
                    or (entry-current).total_seconds() < MIN_ALERT_LEAD_SECONDS):
                continue
            if item["profile"] not in PROFILE_NAMES or item["direction"] not in ("CALL","PUT"):
                continue
            key = (item["asset"],item["direction"],entry)
            members.setdefault(key,set()).add((item["profile"], observed.astimezone(timezone.utc).isoformat()))
        results = []
        for (asset,direction,entry), group in sorted(members.items()):
            current = now if now is not None else datetime.now(timezone.utc)
            # Re-check the existing delivery window before each message.
            group = {(profile,observed) for profile,observed in group
                     if 0 <= (current-datetime.fromisoformat(observed)).total_seconds() <= 30}
            if not group or (entry-current).total_seconds() < MIN_ALERT_LEAD_SECONDS:
                continue
            identity = repr((asset,direction,entry.astimezone(timezone.utc).isoformat(),sorted(group)))
            reference = sha256(identity.encode()).hexdigest()[:20]
            preview_key = (asset,direction)
            preview = previews.get(preview_key)
            matching = bool(preview and any(
                p in preview["profiles"] and preview["created"] <= datetime.fromisoformat(o)
                for p,o in group))
            linked = matching and current < preview["deadline"] and any(
                p in preview["profiles"] and preview["created"] <= datetime.fromisoformat(o) < preview["deadline"]
                for p,o in group)
            parent = preview.get("telegram_message") if linked else None
            profiles = sorted({PROFILE_NAMES[p] for p,_ in group})
            tz = ZoneInfo("America/Sao_Paulo")
            local = entry.astimezone(tz).strftime("%d/%m · %H:%M:%S")
            end_1m = (entry + timedelta(minutes=1)).astimezone(tz).strftime("%d/%m · %H:%M:%S")
            end_5m = (entry + timedelta(minutes=5)).astimezone(tz).strftime("%d/%m · %H:%M:%S")
            short=lambda stamp: stamp.astimezone(tz).strftime("%H:%M:%S") if stamp.astimezone(tz).date()==entry.astimezone(tz).date() else stamp.astimezone(tz).strftime("%d/%m %H:%M:%S")
            arrow = "📈" if direction=="CALL" else "📉"
            lines = ["✅ TRADER AI PRO | DIGITAL CONFIRMADO",
                     f"{arrow} {asset.replace('FOREX:','')} • {direction} • M1 + M5",
                     f"Entrada: {local} (BRT)",
                     f"M1: {short(entry+timedelta(minutes=1))} | M5: {short(entry+timedelta(minutes=5))}",
                     f"Perfis: {', '.join(profiles)}",
                     f"Sinal: #{reference[:12]}"]
            if linked:
                lines.append(f"Pré-alerta confirmado: #{preview['id']}")
            elif matching:
                lines.append(f"Pré-alerta #{preview['id']} já venceu.")
            lines.append("⚠️ Demo/Twelve Data • IQ Option não validada. Descarte após a entrada.")
            telegram_message = {}
            result = _deliver_notification("\n".join(lines),sender,telegram_message,parent)
            results.append(result)
            # A later signal is independent of an expired preview, never cancelled by it.
            if matching and result in ("sent","unconfirmed"):
                if linked:
                    if result == "sent":
                        previews.pop(preview_key,None)
                    else:
                        preview["delivery_uncertain"] = True
                elif result == "sent":
                    preview["later_signal_reference"] = reference
            if result == "sent" and receipt is not None:
                try:
                    if telegram_message:
                        receipt(reference,asset,direction,entry,sorted(group),telegram_message=telegram_message)
                    else:
                        receipt(reference,asset,direction,entry,sorted(group))
                except Exception:
                    logger.warning("Telegram: comprovante de sinal não registrado; resultado não será anunciado.")
        return _delivery_summary(results,"expired_or_empty")
    except Exception:
        logger.warning("Telegram: alerta agrupado não processado.")
        return "unconfirmed"


# Process-local cooldown: previews never affect research or trade confirmation.
_PREALERT_LAST = {}
_PREALERT_PENDING = {}
PREALERT_COOLDOWN_SECONDS = 300

def notify_prealert(asset, candidates, confirmed, minimum, candle_closed_at,
                    now=None, sender=None, state=None, pending=None):
    """Notify a first technical candidate, never a scheduled entry."""
    if not enabled() or os.getenv("TELEGRAM_PREALERT_ENABLED","true").lower() != "true":
        return "disabled"
    if sender is None and not group_configured():
        return "not_configured"
    current = now if now is not None else datetime.now(timezone.utc)
    cache = _PREALERT_LAST if state is None else state
    previews = _PREALERT_PENDING if pending is None else pending
    try:
        if not 0 <= (current-candle_closed_at).total_seconds() <= 150:
            return "stale"
        groups = {}
        confirmed_directions = {item["direction"] for item in confirmed}
        for profile, item in candidates.items():
            direction = item.get("candidate")
            if (profile not in PROFILE_NAMES or direction not in ("CALL","PUT")
                    or direction in confirmed_directions
                    or not 0 < int(item.get("confirmations",0)) < minimum):
                continue
            key = (asset,direction)
            if key in previews:
                continue
            last = cache.get(key)
            if last is not None and (current-last).total_seconds() < PREALERT_COOLDOWN_SECONDS:
                continue
            groups.setdefault(direction,set()).add(profile)
        if not groups:
            return "no_preview"
        deadline = current + timedelta(seconds=PREALERT_COOLDOWN_SECONDS)
        valid_until = deadline.astimezone(ZoneInfo("America/Sao_Paulo")).strftime("%d/%m %H:%M:%S")
        results = []
        for direction, profiles in sorted(groups.items()):
            preview_id = uuid4().hex[:12].upper()
            key = (asset,direction)
            preview = {"id":preview_id,"created":current,"deadline":deadline,"profiles":set(profiles)}
            arrow = "📈" if direction == "CALL" else "📉"
            lines = ["🟡 TRADER AI PRO | DIGITAL PRÉ-ALERTA",
                     f"{arrow} {asset.replace('FOREX:','')} • {direction}",
                     f"Perfis: {', '.join(sorted(PROFILE_NAMES[p] for p in profiles))}",
                     f"Prazo: {valid_until} (BRT) • #{preview_id}",
                     "⚠️ Demo • sem horário de entrada definido. Aguarde confirmação."]
            cache[key] = current
            telegram_message = {}
            result = _deliver_notification("\n".join(lines),sender,telegram_message)
            results.append(result)
            if result in ("sent","unconfirmed"):
                preview["preview_uncertain"] = result == "unconfirmed"
                if telegram_message:
                    preview["telegram_message"] = telegram_message
                previews[key] = preview
        return _delivery_summary(results,"no_preview")
    except Exception:
        logger.warning("Telegram: pré-alerta não processado.")
        return "unconfirmed"

def note_prealert_status(asset, candidates, minimum, primary_quote, experimental_state, pending=None):
    """Record why a displayed preview is still awaiting a final announcement."""
    previews = _PREALERT_PENDING if pending is None else pending
    for (preview_asset,direction), preview in list(previews.items()):
        if preview_asset != asset:
            continue
        for profile in preview["profiles"]:
            item = candidates.get(profile) or {}
            if item.get("candidate") != direction or int(item.get("confirmations",0)) < minimum:
                continue
            state = primary_quote.get("state") if profile == "conservador" else experimental_state
            if state in ("failed","cooldown","quota_guard","not_requested"):
                preview["blocked_quote"] = True

def expire_prealerts(now=None, sender=None, pending=None, force=False):
    """Close expired previews even while market scans are waiting or paused."""
    if not enabled() or (sender is None and not group_configured()):
        return "disabled_or_unconfigured"
    current = now if now is not None else datetime.now(timezone.utc)
    previews = _PREALERT_PENDING if pending is None else pending
    try:
        expired = [(key,preview) for key,preview in previews.items() if force or current >= preview["deadline"]]
        if not expired:
            return "no_expired"
        results = []
        for (asset,direction), preview in expired:
            reason = ("⚠️ Entrega da confirmação incerta; prazo do pré-alerta encerrado."
                      if preview.get("delivery_uncertain") else
                      "❌ Cancelado: chegou à confirmação técnica, mas faltou cotação recente e válida."
                      if preview.get("blocked_quote") else
                      "❌ Cancelado: prazo de confirmação comunicada expirou.")
            if force and current < preview["deadline"]:
                reason = "❌ Cancelado: janela de mercado indisponível ou insuficiente para vencimento."
            if preview.get("later_signal_reference"):
                reason = ("⏰ Prazo do pré-alerta expirou antes do novo sinal."
                          f"\n🆕 Sinal posterior independente: #{preview['later_signal_reference']}")
            deadline = preview["deadline"].astimezone(ZoneInfo("America/Sao_Paulo")).strftime("%d/%m %H:%M:%S")
            lines = ["⚪ TRADER AI PRO | DIGITAL PRÉ-ALERTA ENCERRADO",
                     f"{asset.replace('FOREX:','')} • {direction} • #{preview['id']}",
                     f"Prazo: {deadline} (BRT)",reason,
                     "Este encerramento NÃO cancela outros sinais confirmados."]
            # At most one attempt per preview; do not retry ambiguous network outcomes.
            previews.pop((asset,direction),None)
            results.append(_deliver_notification("\n".join(lines),sender,parent=preview.get("telegram_message")))
        return _delivery_summary(results,"no_expired")
    except Exception:
        logger.warning("Telegram: encerramento de pré-alerta não processado.")
        return "unconfirmed"

def notify_research(rows, inserted, now=None, sender=None):
    if not enabled():
        return "disabled"
    # Unique research keys are persisted before notification. If either row
    # was already present, skip. No replay after a crash or ambiguous send.
    if not isinstance(inserted,list) or len(inserted)!=2 or len(rows)!=2:
        return "duplicate_or_unconfirmed"
    keys=("provider","ativo","strategy_version","candle_time","expiration_minutes")
    def key(row):
        return tuple(datetime.fromisoformat(row[k].replace("Z","+00:00")).astimezone(timezone.utc) if k=="candle_time" else row[k] for k in keys)
    try:
        if {key(r) for r in rows}!={key(r) for r in inserted}:
            return "duplicate_or_unconfirmed"
        r=rows[0]
        observed=datetime.fromisoformat(r["observed_at"].replace("Z","+00:00"))
        current=now if now is not None else datetime.now(timezone.utc)
        if not 0 <= (current-observed).total_seconds() <= 30:
            return "expired"
        local=observed.astimezone(ZoneInfo("America/Sao_Paulo")).strftime("%d/%m %H:%M:%S")
        message=("TRADER AI PRO | Pesquisa simulada\n"
            f"Nova observação técnica registrada: {r['ativo']}\n"
            f"Horário da análise (Brasília): {local}\n"
            f"Score técnico: {float(r['score']):.0f}/100 (não é probabilidade)\n"
            "Fonte: Twelve Data | Avaliações hipotéticas 1M e 5M.\n"
            "Não é ordem nem indicação de entrada real.\n"
            "Painel: https://trader-ai-pro-v2.streamlit.app/")
        return (sender if sender is not None else send_text)(message)
    except Exception:
        logger.warning("Telegram: alerta não processado.")
        return "unconfirmed"

if __name__=="__main__":
    print("Teste Telegram:",send_text("TRADER AI PRO | Teste de conexão. Nenhuma operação foi realizada."))
