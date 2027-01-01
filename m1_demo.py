"""Temporary EUR/USD M1 demo channel. No orders or broker/account access."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import os
import time
import logging
import m1_feedback
from zoneinfo import ZoneInfo

from iq_digital_sessions import can_schedule
from telegram_alerts import enabled, group_configured, send_text, MIN_ALERT_LEAD_SECONDS
from telegram_results import TABLE, VERSIONS, STATUS, _send_once, _client, _iso, _pages

BRT = ZoneInfo("America/Sao_Paulo")
START = datetime(2026,12,20,23,tzinfo=BRT)
STOP = datetime(2026,12,31,tzinfo=BRT)
ASSET = "FOREX:EURUSD"
LAB = "lab-independent-m1-v1"
TAG = "sinal experimental a ser testado"


def utc():
    return datetime.now(timezone.utc)


def active(now):
    return (START <= now < STOP and armed())


# Manual demo resumed by operator request on Dec 21. STOP and session checks still apply.
QUALITY_HOLD = False


def armed():
    return not QUALITY_HOLD and configured()


def configured():
    return (enabled() and group_configured()
            and os.getenv("M1_DEMO_ENABLED","true").strip().lower()=="true"
            and os.getenv("RESEARCH_ENABLED","false").lower()=="true"
            and os.getenv("LAB_HORIZONS_ENABLED","true").lower()=="true")


def time_of(value):
    return datetime.fromisoformat(_iso(value))


TIMING = "lab-m1-timing-v1"
NAMES = {
    VERSIONS["conservador"]: "Sinal M1 Original",
    TIMING: "Sinal M1 Timing",
    LAB: "Sinal M1 Horizonte Independente",
    VERSIONS["equilibrado"]: "Sinal M1 Equilibrado",
    VERSIONS["exploratorio"]: "Sinal M1 Exploratório",
}
logger = logging.getLogger(__name__)


def build(events, independent, now):
    """One delivery per model and minute. Only intra-model ambiguity vetoes."""
    entry = now.replace(second=0,microsecond=0)+timedelta(minutes=1)
    candidates = {version:set() for version in NAMES}
    for event in events:
        try:
            if event["asset"]==ASSET and time_of(event["entry_at"])==entry:
                version = VERSIONS[event["profile"]]
                candidates[version].add((event["direction"],_iso(event["event_at"])))
        except (KeyError,TypeError,ValueError,AttributeError):
            continue
    for row in independent:
        try:
            version=row["strategy_version"]
            if (version not in (LAB,TIMING) or row["expiration_minutes"]!=1
                or row["ativo"]!=ASSET or row["provider"]!="twelvedata"
                or row["eligible"] is not True or row["status"]!="PENDENTE"
                or time_of(row["entry_at"])!=entry
                or time_of(row["target_at"])!=entry+timedelta(minutes=1)):
                continue
            features=row["features"]
            if version==LAB:
                if (features.get("independent") is not True or features["confirmations"]<2
                    or not 0 <= (now-time_of(features["quote_timestamp"])).total_seconds() <= 15):
                    continue
            else:
                from expiry_lab import horizon_filter
                if not horizon_filter(1,{"checks":features["filter_checks"]})[0]:
                    continue
                # Timing v1 starts with any one fresh, confirmed baseline.
                if not any((row["direction"]==side and 0 <= (now-time_of(ts)).total_seconds() <= 15)
                           for profile in features["baseline_profiles"] if profile in VERSIONS
                           for side,ts in candidates[VERSIONS[profile]]):
                    continue
            candidates[version].add((row["direction"],_iso(row["observed_at"])))
        except (KeyError,TypeError,ValueError,AttributeError):
            continue
    items=[]
    for version,values in candidates.items():
        if len(values)!=1:
            continue
        direction,observed=next(iter(values))
        if direction not in ("CALL","PUT") or not 0 <= (now-time_of(observed)).total_seconds() <= 15:
            continue
        key="|".join(("demo-m1",ASSET,_iso(entry),version))
        items.append(dict(reference=sha256(key.encode()).hexdigest()[:12],
                          entry=_iso(entry),direction=direction,model=version,
                          sources=[(version,observed)],expiry=1,broker_verified=False))
    if len({item["direction"] for item in items})>1:
        for item in items:
            item["disagreement"]=True
    return items


def timely(item, now):
    entry=time_of(item["entry"])
    return (active(now) and entry<STOP and can_schedule(now,entry,expiry=1)
            and MIN_ALERT_LEAD_SECONDS <= (entry-now).total_seconds() <= 60
            and all(0 <= (now-time_of(t)).total_seconds() <= 15 for _,t in item["sources"]))


def origin(item):
    sources={v for v,_ in item["sources"]}
    return " + ".join(label for v,label in NAMES.items() if v in sources)


# Frozen pilot benchmark. Eligible EUR/USD M1 rows, Twelve Data, BRT 14-20 Dec.
# Per-model decisions only. Never consulted for signal generation or approval.
BENCHMARK = {
    "experimental-exploratory-v1": (68, 49),
    "lab-m1-timing-v1": (50, 33),
    "experimental-balanced-v1": (38, 29),
    "technical-v2.1": (29, 30),
    "lab-independent-m1-v1": (22, 9),
}
BADGE_START = datetime(2026,12,21,tzinfo=BRT)
BADGE_END = datetime(2026,12,27,tzinfo=BRT)


def historical_badge(item,entry):
    model=item.get("model")
    if not BADGE_START <= entry < BADGE_END or model not in BENCHMARK:
        return ""
    if [v for v,_ in item.get("sources",[])] != [model]:
        return ""
    wins,losses=BENCHMARK[model]
    rank=1+sum(g*losses>wins*r for g,r in BENCHMARK.values())
    if rank>2:
        return ""
    pct=f"{100*wins/(wins+losses):.2f}".replace(".",",")
    return ("⭐ Mais probabilidade de acerto (estimativa histórica)\n"
            f"{rank}º de {len(BENCHMARK)} • Testes de 14 a 20/12 • {wins}/{wins+losses} ({pct}%)\n"
            "Base de velas. A taxa histórica não prevê esta entrada.\n")


def message(item):
    entry=time_of(item["entry"]).astimezone(BRT)
    end=entry+timedelta(minutes=1)
    label=origin(item)
    if any(v in (LAB,TIMING) or v.startswith("experimental-") for v,_ in item["sources"]):
        label+="\n🧪 "+TAG
    if item.get("disagreement"):
        label+="\n⚠️ Modelos em direções opostas. Compare apenas na demo."
    return (f"TRADER AI PRO | M1 • CONTA DEMO\n{label}\n"
            f"EUR/USD Digital • {item['direction']} • 1 min\n"
            f"Entrada {entry:%d/%m %H:%M:%S} BRT • vencimento {end:%H:%M:%S}\n"
            f"{historical_badge(item,entry)}"
            f"#{item['reference']} • Twelve Data • IQ não verificada\n"
            "Se o horário passou, descarte. Use apenas a conta demo.\n"
            "Responda aqui com o resultado na IQ em demo: GREEN, RED, EMPATE ou NÃO ENTREI.")


def bar_state(opened, entry, now):
    """Latest completed M1 at analysis time, never the bar closing at entry."""
    if not isinstance(opened, datetime) or opened != opened or opened.utcoffset() is None:
        return "unknown"
    opened = opened.astimezone(timezone.utc)
    if opened.second or opened.microsecond or getattr(opened, "nanosecond", 0):
        return "unknown"
    closed = opened + timedelta(minutes=1)
    if closed > now or entry != now.replace(second=0, microsecond=0)+timedelta(minutes=1):
        return "unknown"
    return "latest" if closed == entry-timedelta(minutes=1) else "lagged"


def publish(events, independent, clock=utc, db=None, sender=None, *, bar_open=None):
    now=clock()
    if not active(now) or not (events or independent):
        return "inactive_or_empty"
    items=[item for item in build(events,independent,now) if timely(item,now)]
    if not items:
        return "blocked"
    # All items in this batch are built from the same worker frame and slot.
    state = bar_state(bar_open, time_of(items[0]["entry"]), now)
    enforce = os.getenv("M1_DEMO_REQUIRE_LATEST_BAR", "false").lower() == "true"
    logger.info("M1 demo bar=%s enforce=%s items=%d", state, enforce, len(items))
    if enforce and state != "latest":
        return "bar_" + state
    db=db if db is not None else _client()
    locked=m1_feedback.guard(db,time_of(items[0]["entry"]))
    if locked is None:
        return "guard_unavailable"
    results=[]
    for item in items:
        if item["model"] in locked:
            results.append("paused_three_losses")
            continue
        try:
            outcome=_publish_one(item,db,clock,sender)
            results.append(outcome)
            if sender is None and outcome=="sent":
                try:
                    from m1_private import after_group
                    after_group(item,outcome,clock,timely)
                except Exception:
                    logger.warning("Cópia privada indisponível. Grupo preservado.")
        except Exception:
            logger.warning("Falha isolada no alerta M1 de %s. Sem reenvio.",item["model"])
            results.append("error")
    return results[0] if len(results)==1 else dict(zip((i["model"] for i in items),results))


_last_send=None


def _pace():
    global _last_send
    if _last_send is not None:
        time.sleep(max(0,1.05-(time.monotonic()-_last_send)))
    _last_send=time.monotonic()


def _send_checked(text,diagnostic,still_valid,**options):
    """Retry only an explicit, short 429 rejection, never an ambiguous send."""
    result=send_text(text,diagnostic=diagnostic,**options)
    wait=diagnostic.get("retry_after")
    if (result!="unconfirmed" or diagnostic.get("cause")!="rate_limit"
            or type(wait)!=int or not 1<=wait<=3):
        return result
    time.sleep(wait)
    _pace()
    if not still_valid():
        diagnostic["retry_skipped"]="stale"
        return result
    diagnostic.clear()
    diagnostic["first_429_wait"]=wait
    return send_text(text,diagnostic=diagnostic,**options)


def _publish_one(item,db,clock,sender):
    key="m1demo:"+item["reference"]
    capture={}
    diagnostic={}
    def deliver(text):
        if sender is None:
            _pace()
        if not timely(item,clock()):
            diagnostic["cause"]="late_or_session_closed"
            return "expired"
        if sender is not None:
            return sender(text,capture=capture)
        if m1_feedback.STATE["listener"]=="ready":
            text=text.split("Responda aqui")[0]+(
                ("Resultado simulado automático. " if automatic_results() else "")
                +"Após vencer, feedback da demo opcional. Corrija em até 24 h da entrada.")
            return _send_checked(text,diagnostic,lambda:timely(item,clock()),capture=capture,keyboard=m1_feedback.keyboard(item["reference"]))
        return _send_checked(text,diagnostic,lambda:timely(item,clock()),capture=capture)
    return _send_once(db,key,"market",message(item),deliver,payload=item,diagnostic=diagnostic,capture=capture)


def _reported_demo(item):
    """Only votes bound to this receipt. No identity, propagation or majority rule."""
    replies=item.get("demo_replies") or {}
    if not isinstance(replies,dict):
        return "INVALID"
    choices=set()
    for vote in replies.values():
        if not isinstance(vote,dict):
            return "INVALID"
        choice=vote.get("choice")
        if choice=="NAO_ENTREI":
            continue
        if choice not in ("GREEN","RED","EMPATE"):
            return "INVALID"
        choices.add(choice)
    if len(choices)>1:
        return "MIXED"
    return next(iter(choices),None)


def result_text(item,rows):
    statuses=set()
    transport=""
    other=None
    source="WebSocket Twelve Data"
    for version,observed in item["sources"]:
        matched=[r for r in rows if r["strategy_version"]==version
                 and _iso(r["observed_at"])==observed and r["direction"]==item["direction"]
                 and r["expiration_minutes"]==1 and _iso(r["entry_at"])==item["entry"]
                 and time_of(r["target_at"])==time_of(item["entry"])+timedelta(minutes=1)]
        if len(matched)!=1 or matched[0]["status"] not in STATUS:
            return None
        statuses.add(matched[0]["status"])
    entry=time_of(item["entry"]).astimezone(BRT)
    outcome=STATUS[next(iter(statuses))] if len(statuses)==1 else "DIVERGÊNCIA • conferir"
    headline="SIMULAÇÃO • SOMENTE VELAS"
    if len(statuses)>1:
        headline="⚠️ DIVERGÊNCIA ENTRE MODELOS"
    elif len(item["sources"])==1:
        other,lab_only=_stream_result(matched[0],rows)
        if other:
            headline=("SIMULAÇÃO • Concordância interna da Twelve Data" if other==matched[0]["status"]
                      else "⚠️ DIVERGÊNCIA • RESULTADO INCONCLUSIVO")
            source="WebSocket Twelve Data" + (" (laboratório Timing)" if lab_only else "")
            transport=f"{source} • {STATUS[other]}\n"
        else:
            transport="Sem comparação válida com o WebSocket.\n"
    report=_reported_demo(item)
    labels={"ACERTO":"GREEN","ERRO":"RED","EMPATE":"EMPATE"}
    candles=labels.get(next(iter(statuses))) if len(statuses)==1 else None
    demo_line=""
    if report:
        if report in ("INVALID","MIXED"):
            headline="⚠️ DEMO INCONCLUSIVA • conferir na plataforma"
            demo_line="Feedbacks incompatíveis ou inválidos."
        else:
            mismatch=any(value!=report for value in (candles,labels.get(other)) if value)
            headline=("⚠️ DIVERGÊNCIA • DEMO INFORMADA: " if mismatch else "DEMO INFORMADA: ")+report
            demo_line="Feedback manual do grupo • sem validação automática da posição."
        outcome=candles or "inconclusivo"
        transport=(f"{source} • {labels[other]}\n" if other else "WebSocket sem comparação válida.\n")
    first=(headline+"\n"+demo_line if demo_line else headline)
    return (f"{first}\nTRADER AI PRO | M1 • {origin(item)}\n"
            f"EUR/USD • {item['direction']} • #{item['reference']}\n"
            f"{entry:%d/%m %H:%M} → {entry+timedelta(minutes=1):%H:%M} BRT\n"
            f"Simulação Twelve Data • velas • {outcome}\n{transport}IQ Option não verificada. Confira na demo.")


def _stream_result(primary,rows):
    """Read-only diagnostic. Never change settlement, locks or manual votes."""
    try:
        row=primary
        lab_only=primary["strategy_version"] not in (LAB,TIMING)
        if lab_only:
            matches=[r for r in rows if r.get("strategy_version")==TIMING
                     and r.get("direction")==primary["direction"]
                     and r.get("expiration_minutes")==1
                     and time_of(r["entry_at"])==time_of(primary["entry_at"])
                     and time_of(r["target_at"])==time_of(primary["target_at"])]
            if len(matches)!=1:
                return None,False
            row=matches[0]
            if row["status"]!=primary["status"] or any(
                    not 0<float(primary[k])==float(row[k])<float("inf")
                    for k in ("entry_price","final_price")):
                return None,False
        ws=row["features"]["ws_settlement_v1"]
        other=ws["ws_status"]
        labels=("ACERTO","ERRO","EMPATE")
        if (ws["state"]=="observed" and ws["rest_status"]==primary["status"]
                and primary["status"] in labels and other in labels):
            return other,lab_only
    except (KeyError,TypeError,ValueError,AttributeError,OverflowError):
        pass
    return None,False


def automatic_results():
    return configured() and os.getenv("TELEGRAM_RESULTS_ENABLED","true").lower()=="true"


def poll(now=None, db=None):
    now=now or utc()
    if not (START <= now < STOP and automatic_results()):
        return
    db=db if db is not None else _client()
    start=_iso(now-timedelta(hours=12))
    history=list(_pages(lambda:db.table(TABLE).select("delivery_key,state,payload")
        .like("delivery_key","m1demo:%").gte("created_at",start).order("delivery_key")))
    seen={r["delivery_key"] for r in history}
    cache={}
    for receipt in history:
        key=receipt["delivery_key"]
        if receipt["state"]!="sent" or key.endswith(":result") or key+":result" in seen:
            continue
        try:
            _settle(db,receipt,now,cache)
        except Exception:
            logger.warning("Falha isolada na conferência de resultado M1.")


def _settle(db,receipt,now,cache):
    key=receipt["delivery_key"]
    item=receipt["payload"]
    if time_of(item["entry"])+timedelta(minutes=2)>now:
        return
    rows=[]
    tables={"laboratorio_horizontes_v1" if version in (LAB,TIMING) else "pesquisa_sinais"
            for version,_ in item["sources"]}
    if tables=={"pesquisa_sinais"} and len(item["sources"])==1:
        tables.add("laboratorio_horizontes_v1")
    for table in sorted(tables,reverse=True):
        lookup=(table,item["entry"])
        if lookup not in cache:
            try:
                cache[lookup]=(db.table(table).select("strategy_version,observed_at,entry_at,target_at,direction,expiration_minutes,status,features,entry_price,final_price")
                               .eq("entry_at",item["entry"]).eq("expiration_minutes",1)
                               .eq("provider","twelvedata").eq("ativo",ASSET).limit(12).execute().data or [])
            except Exception:
                if table=="laboratorio_horizontes_v1" and len(item["sources"])==1 and item["sources"][0][0] not in (LAB,TIMING):
                    continue
                raise
        rows.extend(cache[lookup])
    text=result_text(item,rows)
    if text:
        diagnostic={"format":"demo_comparison_v3","report_at_reply":_reported_demo(item) or "NONE"}
        def reply(msg):
            _pace()
            return _send_checked(msg,diagnostic,lambda:True,reply_to=item.get("telegram_message"))
        _send_once(db,key+":result","market",text,reply,diagnostic=diagnostic)
