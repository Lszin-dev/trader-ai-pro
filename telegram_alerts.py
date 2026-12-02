"""Optional Telegram notifications for newly persisted paper-research events."""
import os
import logging
import re
import hmac
from uuid import uuid4
from hashlib import sha256
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
import requests

logger = logging.getLogger(__name__)

def enabled():
    return os.getenv("TELEGRAM_ALERTS_ENABLED","false").lower()=="true"

def send_text(message, session=None, *, capture=None, reply_to=None):
    token=os.getenv("TELEGRAM_BOT_TOKEN","").strip()
    chat=os.getenv("TELEGRAM_CHAT_ID","").strip()
    if not token or not re.fullmatch(r"-?[1-9][0-9]*",chat):
        return "not_configured"
    http=session if session is not None else requests
    if capture is not None:
        capture.clear()
    try:
        payload={"chat_id":chat,"text":message,"protect_content":True,"disable_notification":False,"link_preview_options":{"is_disabled":True}}
        if reply_to is not None:
            if str(reply_to.get("chat_id")) != chat:
                return "wrong_group"
            message_id=reply_to.get("message_id")
            if type(message_id) is not int or message_id <= 0:
                return "invalid_reply"
            payload["reply_parameters"]={"message_id":message_id,"allow_sending_without_reply":True}
        response=http.post("https://api.telegram.org/bot"+token+"/sendMessage",
            json=payload,timeout=(3,5),allow_redirects=False)
        data=response.json() if response.status_code==200 else {}
        if data.get("ok") is True:
            result=data.get("result") or {}
            if capture is not None and isinstance(result,dict):
                ident=result.get("message_id")
                actual_chat=result.get("chat") or {}
                if type(ident) is int and ident>0 and isinstance(actual_chat,dict) and str(actual_chat.get("id"))==chat:
                    capture.update({"message_id":ident,"chat_id":chat})
            return "sent"
        logger.warning("Telegram não confirmou a entrega (HTTP %s).",response.status_code)
    except Exception:
        # Never log a request exception: its URL can contain the bot token.
        logger.warning("Telegram: entrega não confirmada; monitoramento continua.")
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

def notify_group_events(events, now=None, sender=None, pending=None, receipt=None):
    """One audible notification per scan, only for newly saved paper events."""
    if not enabled():
        return "disabled"
    if sender is None and not group_configured():
        return "not_configured"
    current=now if now is not None else datetime.now(timezone.utc)
    grouped={}
    previews = _PREALERT_PENDING if pending is None else pending
    linked = {}
    members = {}
    references = {}
    try:
        for item in events:
            observed=datetime.fromisoformat(item["event_at"].replace("Z","+00:00"))
            entry=datetime.fromisoformat(item["entry_at"].replace("Z","+00:00"))
            if (not 0 <= (current-observed).total_seconds() <= 30
                    or (entry-current).total_seconds() < MIN_ALERT_LEAD_SECONDS):
                continue
            if item["profile"] not in PROFILE_NAMES or item["direction"] not in ("CALL","PUT"):
                continue
            key=(item["asset"],item["direction"],entry)
            grouped.setdefault(key,set()).add(PROFILE_NAMES[item["profile"]])
            members.setdefault(key,set()).add((item["profile"], observed.astimezone(timezone.utc).isoformat()))
            preview_key = (item["asset"], item["direction"])
            preview = previews.get(preview_key)
            if (preview and preview["created"] <= observed < preview["deadline"]
                    and current < preview["deadline"] and item["profile"] in preview["profiles"]):
                linked[key] = (preview_key, preview["id"])
        if not grouped:
            return "expired_or_empty"
        lines=["🔔 TRADER AI PRO | CENTRAL DE SINAIS","📊 Nova observação técnica — Pesquisa simulada",""]
        for (asset,direction,entry),profiles in grouped.items():
            tz = ZoneInfo("America/Sao_Paulo")
            local = entry.astimezone(tz).strftime("%d/%m · %H:%M:%S")
            end_1m = (entry + timedelta(minutes=1)).astimezone(tz).strftime("%d/%m · %H:%M:%S")
            end_5m = (entry + timedelta(minutes=5)).astimezone(tz).strftime("%d/%m · %H:%M:%S")
            key = (asset,direction,entry)
            identity = repr((asset,direction,entry.astimezone(timezone.utc).isoformat(),sorted(members[key])))
            reference = sha256(identity.encode()).hexdigest()[:20]
            references[key] = reference
            lines.append(f"🔎 Sinal: #{reference}")
            if (asset,direction,entry) in linked:
                lines.append(f"🟢 Pré-alerta confirmado: #{linked[(asset,direction,entry)][1]}")
            lines.extend([f"💱 Ativo: {asset.replace('FOREX:','')}",
                f"📈 Direção observada: {direction}",
                f"🧠 Estratégia: {', '.join(sorted(profiles))}",
                f"🕒 Entrada estimada (demo): {local}",
                f"⌛ Vencimento M1: {end_1m}",
                f"⌛ Vencimento M5: {end_5m}",
                "🚫 Entrada válida somente na abertura indicada; após esse horário, descarte.",
                "🇧🇷 Horários de Brasília",""])
        lines.extend(["✅ Confirmado no provedor; não na corretora.",
            "⚠️ Somente pesquisa/demo. Horário estimado pelo provedor; sincronização com a IQ Option não verificada.",
            "🌐 https://trader-ai-pro-v2.streamlit.app/"])
        telegram_message = {}
        result = sender("\n".join(lines)) if sender is not None else send_text("\n".join(lines), capture=telegram_message)
        if result == "sent" and receipt is not None:
            for key, reference in references.items():
                try:
                    asset,direction,entry = key
                    if telegram_message:
                        receipt(reference, asset, direction, entry, sorted(members[key]), telegram_message=telegram_message)
                    else:
                        receipt(reference, asset, direction, entry, sorted(members[key]))
                except Exception:
                    logger.warning("Telegram: comprovante de sinal não registrado; resultado não será anunciado.")
        if result in ("sent", "unconfirmed"):
            for preview_key, preview_id in linked.values():
                preview = previews.get(preview_key)
                if preview and preview["id"] == preview_id:
                    if result == "sent":
                        previews.pop(preview_key, None)
                    else:
                        preview["delivery_uncertain"] = True
        return result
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
        created = {}
        lines = ["🟡 TRADER AI PRO | PRÉ-ALERTA","Pesquisa/demo — candidato NÃO confirmado",
                 f"💱 Ativo: {asset.replace('FOREX:','')}"]
        for direction, profiles in sorted(groups.items()):
            preview_id = uuid4().hex[:12].upper()
            key = (asset,direction)
            created[key] = {"id":preview_id,"created":current,"deadline":deadline,"profiles":set(profiles)}
            lines.extend([f"🔎 Referência: #{preview_id}",f"📈 Possível direção: {direction}",f"🧠 Perfis: {', '.join(sorted(PROFILE_NAMES[p] for p in profiles))}"])
            cache[key] = current
        lines.extend(["⏳ Aguardando confirmação técnica; sem horário de entrada definido.",
                      f"🚫 Descarte este pré-alerta após {valid_until} (Brasília).",
                      "⚠️ Apenas preparação para comparação em demo. Sem confirmação, nenhuma entrada.",
                      "A confirmação pode não ocorrer. Não antecipe a operação."])
        result = (sender if sender is not None else send_text)("\n".join(lines))
        if result in ("sent","unconfirmed"):
            for key, preview in created.items():
                preview["preview_uncertain"] = result == "unconfirmed"
                previews[key] = preview
        return result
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

def expire_prealerts(now=None, sender=None, pending=None):
    """Close expired previews even while market scans are waiting or paused."""
    if not enabled() or (sender is None and not group_configured()):
        return "disabled_or_unconfigured"
    current = now if now is not None else datetime.now(timezone.utc)
    previews = _PREALERT_PENDING if pending is None else pending
    try:
        expired = [(key,preview) for key,preview in previews.items() if current >= preview["deadline"]]
        if not expired:
            return "no_expired"
        lines = ["🔴 TRADER AI PRO | PRÉ-ALERTA ENCERRADO","Pesquisa/demo"]
        for (asset,direction), preview in expired:
            lines.extend([f"🔎 Referência: #{preview['id']}",f"💱 Ativo: {asset.replace('FOREX:','')} | {direction}",
                ("⚠️ Confirmação do envio final incerta; oportunidade encerrada." if preview.get("delivery_uncertain") else
                 "❌ Cancelado: chegou à confirmação técnica, mas faltou cotação recente e válida." if preview.get("blocked_quote") else
                 "❌ Cancelado: prazo de confirmação comunicada expirou."),
                "🚫 Descarte o pré-alerta. Não realize entrada com base nele."])
        # At-most-once attempt: avoid repeated messages after ambiguous API delivery.
        for key,_ in expired:
            previews.pop(key,None)
        return (sender if sender is not None else send_text)("\n".join(lines))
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
