"""Persistent, at-most-once Telegram outcome announcements; paper research only."""
import logging
import os
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone, timedelta, date, time as clock
from zoneinfo import ZoneInfo
from telegram_alerts import enabled, group_configured, send_text, PROFILE_NAMES, send_result_card
from quality_audit import signed_pips

logger = logging.getLogger(__name__)
TABLE = "telegram_delivery_v1"
TZ = ZoneInfo("America/Sao_Paulo")
VERSIONS = {"conservador":"technical-v2.1","equilibrado":"experimental-balanced-v1",
            "exploratorio":"experimental-exploratory-v1"}
STATUS = {"ACERTO":"🟢 GREEN SIMULADO", "ERRO":"🔴 RED SIMULADO", "EMPATE":"⚪ EMPATE SIMULADO", "SEM_DADOS":"⚠️ SEM DADOS"}
FIRST_REPORT_DAY = date(2026,12,2)
_LAST_POLL = None
_DAILY_HANDLED = set()

def _client():
    from historico import obter_cliente
    return obter_cliente()

def _iso(value):
    stamp = datetime.fromisoformat(value.replace("Z","+00:00")) if isinstance(value,str) else value
    if stamp.tzinfo is None:
        raise ValueError("Timestamp sem fuso")
    return stamp.astimezone(timezone.utc).isoformat()

def _local(value):
    return datetime.fromisoformat(_iso(value)).astimezone(TZ).strftime("%d/%m %H:%M:%S")

def _pages(make_query):
    offset = 0
    while True:
        rows = make_query().range(offset,offset+499).execute().data or []
        yield from rows
        if len(rows) < 500:
            return
        offset += len(rows)

def _rows(db, start, end):
    def query():
        q = (db.table("pesquisa_sinais").select("provider,ativo,strategy_version,candle_time,observed_at,direction,expiration_minutes,entry_at,target_at,status,entry_price,final_price")
             .eq("provider","twelvedata").gte("observed_at",_iso(start)).lt("observed_at",_iso(end)))
        for key in ("provider","ativo","strategy_version","candle_time","expiration_minutes"):
            q = q.order(key)
        return q
    return list(_pages(query))

def record_signal_receipt(reference, asset, direction, entry, members, client=None, telegram_message=None):
    """Only called after Telegram accepted the original notification."""
    db = client if client is not None else _client()
    payload = {"reference":reference,"asset":asset,"direction":direction,"entry":_iso(entry),
               "members":[[p,_iso(observed)] for p,observed in members]}
    if telegram_message:
        payload["telegram_message"] = dict(telegram_message)
    db.table(TABLE).upsert({"delivery_key":"signal:"+reference,"kind":"signal","state":"sent","payload":payload},
                          on_conflict="delivery_key",ignore_duplicates=True).execute()

def send_result_reply(message, receipt):
    """Reply to the original accepted alert; legacy receipts retain text reference."""
    original=receipt.get("telegram_message")
    if not original:
        return send_text(message+"\n📎 Referência textual: mensagem original sem vínculo disponível.")
    # No colored outcome card without an independently verified settlement.
    return send_text(message, reply_to=original)

def _send_once(db,key,kind,message,sender,*,payload=None,diagnostic=None,capture=None):
    # Atomic unique-key claim before external side effect. No replay after ambiguous delivery.
    record={"delivery_key":key,"kind":kind,"state":"attempted"}
    if payload is not None:
        record["payload"]=payload
    claimed = db.table(TABLE).upsert(record,
                                    on_conflict="delivery_key",ignore_duplicates=True).execute().data or []
    if not claimed:
        return "duplicate"
    outcome = sender(message)
    change={"state":"sent" if outcome=="sent" else "unconfirmed"}
    if diagnostic is not None:
        detail=dict(diagnostic)
        detail["outcome"]=outcome
        change["payload"]=dict(payload or {},delivery=detail)
        if outcome=="sent" and capture:
            change["payload"]["telegram_message"]=dict(capture)
    db.table(TABLE).update(change).eq("delivery_key",key).execute()
    return outcome

def result_messages(receipt, rows):
    """Return a message only when all exact advertised profile observations resolve."""
    index = defaultdict(list)
    for row in rows:
        if row["provider"] != "twelvedata":
            continue
        index[(row["ativo"],row["direction"],_iso(row["entry_at"]),row["strategy_version"],
               _iso(row["observed_at"]),row["expiration_minutes"])].append(row)
    for expiry in (1,5):
        matched = []
        for profile, observed in receipt["members"]:
            key = (receipt["asset"],receipt["direction"],_iso(receipt["entry"]),VERSIONS[profile],_iso(observed),expiry)
            found = index.get(key,[])
            if len(found)!=1 or found[0]["status"] not in STATUS:
                break
            matched.append((profile,found[0]))
        else:
            if not matched:
                continue
            statuses = {r["status"] for _,r in matched}
            # A small movement in the underlying provider is sensitive to feed
            # differences. Preserve the computed outcome; never assert a broker fill.
            margins = [signed_pips(receipt["asset"],receipt["direction"],
                       r.get("entry_price"),r.get("final_price")) for _,r in matched
                       if r["status"] in ("ACERTO","ERRO","EMPATE")]
            sensitive = any(m is not None and abs(m)<=0.5 for m in margins)
            # The provider is not the broker's Digital settlement source.
            # The December 9 audit found discrepancies even beyond 0.5 pip.
            # Every outcome remains provisional regardless of margin.
            title = ("⚠️ RESULTADO A CONFERIR • SIMULAÇÃO" if len(statuses)==1 else
                     "⚠️ RESULTADOS POR PERFIL • A CONFERIR")
            start_local=_local(receipt["entry"])
            end_local=_local(matched[0][1]["target_at"])
            end_display=end_local[6:] if start_local[:5]==end_local[:5] else end_local
            lines = [f"TRADER AI PRO | {title}",
                     f"💱 DIGITAL • {receipt['asset'].replace('FOREX:','')} • {receipt['direction']} • M{expiry}",
                     f"🕒 {start_local} → {end_display} (BRT)"]
            # Share a price line only when status and both prices are identical.
            # Keep all profile names, even when their observations agree.
            groups = defaultdict(list)
            for profile,row in matched:
                key = (row["status"],row.get("entry_price"),row.get("final_price"))
                groups[key].append(PROFILE_NAMES[profile])
            for (status,entry_price,final_price),profiles in groups.items():
                label = ", ".join(profiles)
                lines.append(f"Estimativa Twelve Data: {STATUS[status]} — {label}")
                if status!="SEM_DADOS":
                    lines.append(f"Preço: {entry_price} → {final_price}")
                    move = signed_pips(receipt["asset"],receipt["direction"],entry_price,final_price)
                    if move is not None:
                        lines.append(f"Margem: {move:+.2f} pip" + (" ⚠️ pequena" if abs(move)<=0.5 else ""))
            lines.extend([f"#{receipt['reference'][:12]} • Twelve Data/demo",
                          "⚠️ IQ Option: não verificado; aguarda conferência."])
            if sensitive:
                lines.append("Margem ≤ 0,5 pip: resultado da corretora pode divergir; aguarda conferência.")
            yield expiry,"\n".join(lines)

def daily_message(day,rows):
    counts = Counter(r["status"] for r in rows)
    decisive = counts["ACERTO"]+counts["ERRO"]
    rate = f"{100*counts['ACERTO']/decisive:.1f}%" if decisive else "N/D"
    unique = len({(r["provider"],r["ativo"],r["direction"],_iso(r["entry_at"])) for r in rows})
    # Same provider, asset, direction, entry and expiry = one observation.
    # Conflicting profile outcomes are explicitly excluded from the decisive count.
    distinct = defaultdict(set)
    margins = defaultdict(set)
    for r in rows:
        key = (r["provider"],r["ativo"],r["direction"],_iso(r["entry_at"]),r["expiration_minutes"])
        distinct[key].add(r["status"])
        margins[key].add(signed_pips(r["ativo"],r["direction"],r.get("entry_price"),r.get("final_price")))
    dedup = Counter(next(iter(statuses)) if len(statuses)==1 else "DIVERGENTE" for statuses in distinct.values())
    n = dedup["ACERTO"]+dedup["ERRO"]
    dedup_rate = f"{100*dedup['ACERTO']/n:.1f}%" if n else "N/D"
    lines = ["📊 TRADER AI PRO | RELATÓRIO SIMULADO • DIGITAL","━━━━━━━━━━━━━━","⚠️ Fonte Twelve Data • IQ Option não verificada",
             f"📅 {day:%d/%m/%Y} — Brasília","",
             "📊 DESEMPENHO SEM DUPLICAÇÕES",
             f"🎯 Oportunidades distintas: {unique}",
             f"🔎 Avaliações sem duplicar perfis: {len(distinct)}",
             f"🟢 GREEN: {dedup['ACERTO']}  |  🔴 RED: {dedup['ERRO']}",
             f"⚪ Empates: {dedup['EMPATE']}  |  ⏳ Pendentes: {dedup['PENDENTE']}",
             f"⚠️ Sem dados: {dedup['SEM_DADOS']}  |  Divergentes: {dedup['DIVERGENTE']}",
             f"🎯 Assertividade sem duplicar perfis: {dedup_rate}","",
             "📈 AVALIAÇÕES POR PERFIL",
             f"Oportunidades distintas: {unique} | Avaliações M1/M5: {len(rows)}",
             f"GREEN: {counts['ACERTO']} | RED: {counts['ERRO']} | EMPATE: {counts['EMPATE']}",
             f"Pendentes: {counts['PENDENTE']} | Sem dados: {counts['SEM_DADOS']}",
             f"Assertividade simulada (acertos / decisões): {rate}","",
             "📋 DETALHAMENTO POR PRAZO"]
    lines.extend(["","📊 CALL / PUT POR EXPIRAÇÃO • sem duplicações"])
    directional = defaultdict(Counter)
    for key,statuses in distinct.items():
        directional[(key[2],key[4])][next(iter(statuses)) if len(statuses)==1 else "DIVERGENTE"] += 1
    for (direction,expiry),c in sorted(directional.items()):
        decisive_count=c["ACERTO"]+c["ERRO"]
        pct=f"{100*c['ACERTO']/decisive_count:.1f}%" if decisive_count else "N/D"
        lines.append(f"{direction} M{expiry}: {c['ACERTO']}G / {c['ERRO']}R / {c['EMPATE']} empate / {c['PENDENTE']} pend. / {c['SEM_DADOS']} s/d / {c['DIVERGENTE']} div. • {pct}")
    comparable=[key for key,ss in distinct.items() if len(ss)==1 and next(iter(ss)) in ("ACERTO","ERRO") and len(margins[key])==1 and None not in margins[key]]
    small=sum(abs(next(iter(margins[key])))<=0.5 for key in comparable)
    lines.append(f"⚠️ Margem até 0,5 pip: {small}/{len(comparable)} decisões com margem comparável (diagnóstico, não altera GREEN/RED).")
    reverse = {v:PROFILE_NAMES[k] for k,v in VERSIONS.items()}
    buckets = defaultdict(Counter)
    for r in rows:
        buckets[(r["ativo"],reverse.get(r["strategy_version"],"Outro perfil"),r["expiration_minutes"])][r["status"]]+=1
    for (asset,profile,expiry),c in sorted(buckets.items()):
        lines.append(f"{asset.replace('FOREX:','')} · {profile} · M{expiry}: {c['ACERTO']}A / {c['ERRO']}E / {c['EMPATE']} empate / {c['PENDENTE']} pend. / {c['SEM_DADOS']} s/d")
    lines.extend(["","⚠️ Resultados simulados pela Twelve Data. Inclui avaliações sem alerta entregue.",
                  "Taxa direcional simulada = GREEN / (GREEN + RED); resultado e assertividade na IQ Option: não verificados.",
                  "🌐 https://trader-ai-pro-v2.streamlit.app/"])
    return "\n".join(lines)


def poll_results_and_daily(now=None,client=None,sender=None):
    global _LAST_POLL
    if not enabled() or os.getenv("TELEGRAM_RESULTS_ENABLED","true").lower()!="true" or (sender is None and not group_configured()):
        return
    monotonic = time.monotonic()
    if _LAST_POLL is not None and monotonic-_LAST_POLL<60:
        return
    _LAST_POLL=monotonic
    try:
        current=now if now is not None else datetime.now(timezone.utc)
        db=client if client is not None else _client()
        result_sender=sender
        sender=sender if sender is not None else send_text
        start=current-timedelta(days=2)
        receipts=list(_pages(lambda: db.table(TABLE).select("delivery_key,payload").eq("kind","signal").eq("state","sent").gte("created_at",_iso(start)).order("delivery_key")))
        if receipts:
            attempted={r["delivery_key"] for r in _pages(lambda: db.table(TABLE).select("delivery_key").eq("kind","result").gte("created_at",_iso(start)).order("delivery_key"))}
            remaining=[r["payload"] for r in receipts if any(f"result:{r['payload']['reference']}:{e}" not in attempted for e in (1,5))]
            if remaining:
                earliest=min(datetime.fromisoformat(_iso(o)) for r in remaining for _,o in r["members"])
                rows=_rows(db,earliest,current+timedelta(seconds=1))
                for receipt in remaining:
                    for expiry,message in result_messages(receipt,rows):
                        key=f"result:{receipt['reference']}:{expiry}"
                        if key not in attempted:
                            deliver=result_sender if result_sender is not None else (lambda text, original=receipt: send_result_reply(text,original))
                            logger.info("Telegram resultado: %s",_send_once(db,key,"result",message,deliver))
        local=current.astimezone(TZ)
        day=local.date()-timedelta(days=1)
        if (os.getenv("TELEGRAM_DAILY_ENABLED","true").lower()=="true" and day>=FIRST_REPORT_DAY
                and (local.hour>0 or local.minute>=20) and day not in _DAILY_HANDLED):
            key="daily:"+day.isoformat()
            existing=db.table(TABLE).select("delivery_key").eq("delivery_key",key).limit(1).execute().data or []
            if not existing:
                begin=datetime.combine(day,clock.min,TZ)
                rows=_rows(db,begin,begin+timedelta(days=1))
                if rows:
                    logger.info("Telegram relatório diário: %s",_send_once(db,key,"daily",daily_message(day,rows),sender))
            _DAILY_HANDLED.clear()
            _DAILY_HANDLED.add(day)
    except Exception:
        # Avoid leaking database credentials or chat token; never interrupt market monitoring.
        logger.warning("Telegram: processamento de resultados/relatório indisponível.")

