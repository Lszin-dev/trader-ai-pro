"""Temporary EUR/USD M1 demo channel. No orders or broker/account access."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import os
from zoneinfo import ZoneInfo

from iq_digital_sessions import can_schedule
from telegram_alerts import enabled, group_configured, send_text, MIN_ALERT_LEAD_SECONDS
from telegram_results import TABLE, VERSIONS, STATUS, _send_once, _client, _iso, _pages

BRT = ZoneInfo("America/Sao_Paulo")
START = datetime(2026,12,20,23,tzinfo=BRT)
STOP = datetime(2026,12,27,tzinfo=BRT)
ASSET = "FOREX:EURUSD"
LAB = "lab-independent-m1-v1"
TAG = "sinal experimental a ser testado"


def utc():
    return datetime.now(timezone.utc)


def active(now):
    return (START <= now < STOP and armed())


# Explicit review required before any further pilot alerts. A restart,
# a new session or an existing environment flag cannot lift this hold.
QUALITY_HOLD = True


def armed():
    return not QUALITY_HOLD and configured()


def configured():
    return (enabled() and group_configured()
            and os.getenv("M1_DEMO_ENABLED","true").strip().lower()=="true"
            and os.getenv("RESEARCH_ENABLED","false").lower()=="true"
            and os.getenv("LAB_HORIZONS_ENABLED","true").lower()=="true")


def time_of(value):
    return datetime.fromisoformat(_iso(value))


def build(events, independent, now):
    """Only confirmed baseline inserts and newly persisted independent M1."""
    entry = now.replace(second=0,microsecond=0)+timedelta(minutes=1)
    sources = set()
    sides = set()
    for event in events:
        if event.get("asset")!=ASSET or event.get("profile") not in VERSIONS:
            continue
        if time_of(event["entry_at"]) != entry:
            continue
        sides.add(event["direction"])
        sources.add((VERSIONS[event["profile"]],_iso(event["event_at"])))
    for row in independent:
        if (row.get("strategy_version")!=LAB or row.get("expiration_minutes")!=1
            or row.get("ativo")!=ASSET or row.get("provider")!="twelvedata"
            or row.get("eligible") is not True or row.get("status")!="PENDENTE"
            or time_of(row["entry_at"])!=entry
            or time_of(row["target_at"])!=entry+timedelta(minutes=1)):
            continue
        features=row["features"]
        if (features.get("independent") is not True or features.get("confirmations",0)<2
            or not 0 <= (now-time_of(features["quote_timestamp"])).total_seconds() <= 15):
            return None
        sides.add(row["direction"])
        sources.add((LAB,_iso(row["observed_at"])))
    if len(sides)!=1 or not sides <= {"CALL","PUT"}:
        return None
    ref=sha256(("demo-m1|"+ASSET+"|"+_iso(entry)).encode()).hexdigest()[:12]
    return dict(reference=ref,entry=_iso(entry),direction=sides.pop(),
                sources=sorted(sources),expiry=1,broker_verified=False)


def timely(item, now):
    entry=time_of(item["entry"])
    return (active(now) and entry<STOP and can_schedule(now,entry,expiry=1)
            and MIN_ALERT_LEAD_SECONDS <= (entry-now).total_seconds() <= 60
            and all(0 <= (now-time_of(t)).total_seconds() <= 15 for _,t in item["sources"]))


def origin(item):
    sources={v for v,_ in item["sources"]}
    labels=[]
    if VERSIONS["conservador"] in sources:
        labels.append("M1 padrão")
    if VERSIONS["equilibrado"] in sources:
        labels.append("M1 equilibrado")
    if VERSIONS["exploratorio"] in sources:
        labels.append("M1 exploratório")
    if LAB in sources:
        labels.append("Horizonte Independente M1")
    return " + ".join(labels)


def message(item):
    entry=time_of(item["entry"]).astimezone(BRT)
    end=entry+timedelta(minutes=1)
    label=origin(item)
    if any(v==LAB or v.startswith("experimental-") for v,_ in item["sources"]):
        label+="\n🧪 "+TAG
    return (f"TRADER AI PRO | M1 • CONTA DEMO\n{label}\n"
            f"EUR/USD Digital • {item['direction']} • 1 min\n"
            f"Entrada {entry:%d/%m %H:%M:%S} BRT • vencimento {end:%H:%M:%S}\n"
            f"#{item['reference']} • Twelve Data • IQ não verificada\n"
            "Se o horário passou, descarte. Use apenas a conta demo.\n"
            "Responda aqui com o resultado na IQ em demo: GREEN, RED, EMPATE ou NÃO ENTREI.")


def publish(events, independent, clock=utc, db=None, sender=None):
    now=clock()
    if not active(now) or not (events or independent):
        return "inactive_or_empty"
    item=build(events,independent,now)
    if not item or not timely(item,now):
        return "blocked"
    db=db if db is not None else _client()
    key="m1demo:"+item["reference"]
    capture={}
    def deliver(text):
        if not timely(item,clock()):
            return "expired"
        return (sender or send_text)(text,capture=capture)
    result=_send_once(db,key,"market",message(item),deliver,payload=item)
    if result=="sent" and capture:
        db.table(TABLE).update({"payload":dict(item,telegram_message=capture)}).eq("delivery_key",key).execute()
    return result


def result_text(item,rows):
    statuses=set()
    for version,observed in item["sources"]:
        matched=[r for r in rows if r["strategy_version"]==version
                 and _iso(r["observed_at"])==observed and r["direction"]==item["direction"]
                 and r["expiration_minutes"]==1 and _iso(r["entry_at"])==item["entry"]
                 and time_of(r["target_at"])==time_of(item["entry"])+timedelta(minutes=1)]
        if len(matched)!=1 or matched[0]["status"] not in STATUS:
            return None
        statuses.add(matched[0]["status"])
    outcome=STATUS[next(iter(statuses))] if len(statuses)==1 else "DIVERGÊNCIA • conferir"
    return (f"TRADER AI PRO | M1 • SIMULAÇÃO\n{origin(item)}\n"
            f"EUR/USD • {item['direction']} • #{item['reference']}\n"
            f"Twelve Data • {outcome}\nIQ Option não verificada. Confira na demo.")


def poll(now=None, db=None):
    now=now or utc()
    if not (START <= now < STOP and configured()) or os.getenv("TELEGRAM_RESULTS_ENABLED","true").lower()!="true":
        return
    db=db if db is not None else _client()
    start=_iso(now-timedelta(hours=12))
    history=list(_pages(lambda:db.table(TABLE).select("delivery_key,state,payload")
        .like("delivery_key","m1demo:%").gte("created_at",start).order("delivery_key")))
    seen={r["delivery_key"] for r in history}
    for receipt in history:
        key=receipt["delivery_key"]
        if receipt["state"]!="sent" or key.endswith(":result") or key+":result" in seen:
            continue
        item=receipt["payload"]
        if time_of(item["entry"])+timedelta(minutes=2)>now:
            continue
        rows=[]
        tables={"laboratorio_horizontes_v1" if version==LAB else "pesquisa_sinais"
                for version,_ in item["sources"]}
        for table in tables:
            rows.extend(db.table(table).select("strategy_version,observed_at,entry_at,target_at,direction,expiration_minutes,status")
                        .eq("entry_at",item["entry"]).eq("expiration_minutes",1)
                        .eq("provider","twelvedata").eq("ativo",ASSET).limit(12).execute().data or [])
        text=result_text(item,rows)
        if text:
            _send_once(db,key+":result","market",text,
                       lambda msg:send_text(msg,reply_to=item.get("telegram_message")))
