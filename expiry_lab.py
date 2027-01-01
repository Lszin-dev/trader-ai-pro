"""Isolated prospective paper lab. No market reads, alerts or production decisions."""
from collections import defaultdict
from datetime import datetime, timezone
import math
import pandas as pd
from research import create_trials, evaluate_trial, KEYS

TABLE = "laboratorio_horizontes_v1"
VERSIONS = {1:"lab-m1-timing-v1",5:"lab-m5-trend-v1"}


def horizon_filter(expiry, diagnostics):
    """Fixed hypotheses, not calibrated win probabilities."""
    checks = diagnostics.get("checks") or {}
    metrics = diagnostics.get("metrics") or {}
    if expiry == 1:
        required = ("ema_1m","macd_1m","price_1m","rsi_1m","momentum_1m","candle_1m")
        conditions = {key:checks.get(key) is True for key in required}
    elif expiry == 5:
        required = ("trend_5m_consistent","ema_5m","macd_5m","price_5m","momentum_1m")
        conditions = {key:checks.get(key) is True for key in required}
        try:
            ratio=float(metrics["trend_consistency_5m"])
            gap=float(metrics["ema_gap_5m_atr"])
            conditions["three_aligned_5m_bars"] = math.isfinite(ratio) and ratio >= 100
            conditions["ema_gap_at_least_0_30_atr"] = math.isfinite(gap) and gap >= 0.30
        except (KeyError,ValueError,TypeError,OverflowError):
            conditions["valid_trend_metrics"] = False
    else:
        raise ValueError("Expiração inválida")
    return all(conditions.values()),conditions


def make_lab_rows(asset, events, diagnostics, candle, now=None):
    """One paired baseline per expiry; filter decision frozen before entry."""
    current = pd.Timestamp(datetime.now(timezone.utc) if now is None else now)
    candle = pd.Timestamp(candle)
    if current.tzinfo is None or candle.tzinfo is None:
        raise ValueError("Horário exige fuso")
    if not 0 <= (current-(candle+pd.Timedelta(minutes=1))).total_seconds() <= 150:
        return []
    groups = defaultdict(set)
    for event in events:
        if event.get("asset") != asset or event.get("direction") not in ("CALL","PUT"):
            continue
        observed = pd.Timestamp(event["event_at"])
        entry = pd.Timestamp(event["entry_at"])
        if observed.tzinfo is None or entry.tzinfo is None:
            continue
        if not 0 <= (current-observed).total_seconds() <= 30:
            continue
        if entry != current.floor("min")+pd.Timedelta(minutes=1) or (entry-current).total_seconds() < 10:
            continue
        groups[(entry,event["direction"])].add(event["profile"])
    # Do not force a direction when the confirmed profiles disagree.
    # The lab is intentionally paired to one unambiguous baseline per cycle.
    if len(groups) != 1:
        return []
    (entry,direction),profiles = next(iter(groups.items()))
    detail = diagnostics.get(direction) or {}
    try:
        score = float(detail["score"])
        if not math.isfinite(score) or not 0 <= score <= 100:
            return []
    except (KeyError,TypeError,ValueError):
        return []
    rows = []
    for expiry,version in VERSIONS.items():
        eligible,conditions = horizon_filter(expiry,detail)
        features = {"lab_only":True,"baseline_profiles":sorted(profiles),
                    "eligible":eligible,"filter_checks":conditions,
                    "technical_checks":detail.get("checks",{}),
                    "metrics":detail.get("metrics",{})}
        pair = create_trials("twelvedata",asset,candle,current,direction,score,features,
                             strategy_version=version)
        row = next(r for r in pair if r["expiration_minutes"]==expiry)
        row["eligible"] = eligible
        rows.append(row)
    return rows



INDEPENDENT_VERSIONS = {1:"lab-independent-m1-v1",5:"lab-independent-m5-v1"}
INDEPENDENT_STATE = {}

def independent_rows(asset, frame, diagnostics, quote, now, states):
    """Separate prospective hypotheses, no alerts, provider requests or official gate."""
    from iq_digital_sessions import can_schedule, market_status
    from reliability import advance_confirmation, should_revalidate, quote_is_current
    current = pd.Timestamp(now)
    if asset!="FOREX:EURUSD" or current.tzinfo is None or len(frame)<30:
        states.clear()
        return []
    session=market_status(current.to_pydatetime())
    candle=pd.Timestamp(frame.index[-1])
    if (not session["open"] or candle.tzinfo is None
        or candle<pd.Timestamp(session["start"])
        or not 0<=(current-candle-pd.Timedelta(minutes=1)).total_seconds()<=150
        or not frame.index.is_monotonic_increasing or not frame.index.is_unique
        or any((b-a)!=pd.Timedelta(minutes=1) for a,b in zip(frame.index[-4:-1],frame.index[-3:]))):
        states.clear()
        return []
    entry=current.floor("min")+pd.Timedelta(minutes=1)
    rows=[]
    for expiry,version in INDEPENDENT_VERSIONS.items():
        if not can_schedule(current.to_pydatetime(),entry.to_pydatetime(),expiry=expiry):
            states.pop(expiry,None)
            continue
        eligible=[]
        for direction in ("CALL","PUT"):
            detail=diagnostics.get(direction) or {}
            try:
                score=float(detail["score"])
                passed,checks=horizon_filter(expiry,detail)
                if passed and math.isfinite(score) and 0<=score<=100:
                    eligible.append((direction,score,detail,checks))
            except (KeyError,ValueError,TypeError,OverflowError):
                continue
        direction=eligible[0][0] if len(eligible)==1 else "AGUARDAR"
        state,advanced=advance_confirmation(states.get(expiry),direction,candle,max_gap_seconds=180)
        if state is None:
            states.pop(expiry,None)
            continue
        states[expiry]=state
        if not should_revalidate(state,advanced,2) or (entry-current).total_seconds()<10:
            continue
        if not quote or quote.get("provider")!="twelvedata" or quote.get("transport")!="websocket" or not quote_is_current(quote,current,max_age_seconds=15):
            continue
        direction,score,detail,checks=eligible[0]
        try:
            qtime=pd.Timestamp(quote["quote_timestamp"])
            qprice=float(quote["price"])
            close=float(frame.close.iloc[-1])
            atr=float(detail["metrics"]["atr_pct_1m"])*close/100
            if not all(math.isfinite(v) and v>0 for v in (qprice,close,atr)) or not candle+pd.Timedelta(minutes=1)<=qtime<=current:
                continue
            movement=(qprice-close)*(1 if direction=="CALL" else -1)/atr
            if not 0<=movement<=1:
                continue
        except (KeyError,TypeError,ValueError,OverflowError):
            continue
        features={"lab_only":True,"independent":True,"eligible":True,
                  "filter_checks":checks,"technical_checks":detail["checks"],"metrics":detail["metrics"],
                  "confirmations":state["count"],"quote_timestamp":qtime.isoformat(),
                  "quote_move_atr":round(movement,6),"quote_age_seconds":(current-qtime).total_seconds(),
                  "broker_verified":False}
        pair=create_trials("twelvedata",asset,candle,current,direction,score,features,strategy_version=version)
        row=next(r for r in pair if r["expiration_minutes"]==expiry)
        row["eligible"]=True
        rows.append(row)
    return rows

def _continuation(rows,frame,update=None,current=None):
    if update is None:
        try:
            from exhaustion_lab import KEY, observe
            for row in rows:
                row["features"] = dict(row["features"], **{KEY: observe(row, frame)})
        except Exception:
            import logging
            logging.getLogger(__name__).warning("Diagnóstico de esgotamento indisponível.")
    try:
        from m5_continuation import annotate
        for row in rows:
            annotate(row,frame,update,current)
    except Exception:
        import logging
        logging.getLogger(__name__).warning("Diagnóstico de continuidade M5 indisponível.")


def record_independent(db,asset,frame,diagnostics,quote,now=None,independent_inserts=None):
    current=pd.Timestamp(datetime.now(timezone.utc) if now is None else now)
    rows=independent_rows(asset,frame,diagnostics,quote,current,INDEPENDENT_STATE)
    if not rows:
        return 0
    from iq_digital_sessions import can_schedule
    actual=pd.Timestamp(datetime.now(timezone.utc) if now is None else now)
    rows=[r for r in rows if (pd.Timestamp(r["entry_at"])-actual).total_seconds()>=10
          and can_schedule(actual.to_pydatetime(),r["entry_at"],expiry=r["expiration_minutes"])]
    if not rows:
        return 0
    _continuation(rows,frame)
    inserted=db.table(TABLE).upsert(rows,on_conflict=",".join(KEYS),ignore_duplicates=True).execute().data or []
    for row in inserted:
        expiry=row["expiration_minutes"]
        if expiry in INDEPENDENT_STATE:
            INDEPENDENT_STATE[expiry]["revalidated"]=True
    if independent_inserts is not None:
        independent_inserts.extend(r for r in inserted if r["expiration_minutes"]==1)
    return len(inserted)

def preentry_coverage(row, samples):
    """Retrospective buffer evidence only. No change to signals or outcomes."""
    result = dict(state="unavailable", broker_verified=False, training_allowed=False)
    if (row.get("ativo") != "FOREX:EURUSD" or row.get("provider") != "twelvedata"
            or row.get("expiration_minutes") != 1 or row.get("eligible") is not True):
        return result
    try:
        entry, observed, registered = (pd.Timestamp(row[k]).tz_convert("UTC")
                                      for k in ("entry_at","observed_at","registered_at"))
        if not (entry == entry.floor("min") and observed < entry and registered < entry):
            return result
    except (TypeError, ValueError, KeyError, AttributeError, OverflowError):
        return result
    usable = set()
    late = False
    for sample in samples:
        try:
            stamp = pd.Timestamp(sample["timestamp"]).tz_convert("UTC")
            lag = float(sample["receive_lag_seconds"])
            price = float(sample["price"])
            if (not math.isfinite(price) or price <= 0 or not math.isfinite(lag)
                    or lag < 0 or not max(observed, registered) < stamp < entry
                    or stamp < entry-pd.Timedelta(seconds=15)):
                continue
            lead = (entry-stamp).total_seconds()-lag
            if lead <= 0:
                late = True
            else:
                usable.add((stamp, lead))
        except (TypeError, ValueError, KeyError, AttributeError, OverflowError):
            continue
    if not usable:
        return dict(result, state="arrived_too_late" if late else "no_buffer_evidence")
    return dict(result, state="observed", timestamps=len({t for t,_ in usable}),
                first_lead_ms=int(max(lead for _,lead in usable)*1000))


def run_lab_cycle(asset, frame, events, diagnostics, client=None, now=None, quote=None, samples=(), independent_inserts=None):
    """Run after official notifications. Evaluate both accepted and rejected."""
    db = client
    if db is None:
        from historico import obter_cliente
        db=obter_cliente()
    current = pd.Timestamp(datetime.now(timezone.utc) if now is None else now)
    rows = make_lab_rows(asset,events,diagnostics,frame.index[-1],current)
    recorded = 0
    if rows:
        from reversal_lab import reversal_features
        from quality_audit import extension_hypothesis
        timing = reversal_features(frame, rows[0]["direction"], current, quote)
        for row in rows:
            row["features"]["reversal_guard_v1"] = timing
            row["features"]["extension_guard_v1"] = extension_hypothesis(row["features"].get("metrics") or {})
            from signal_quality_lab import study_quality
            row["features"]["quality_hypotheses_v1"] = study_quality(
                frame,row["direction"],current,quote,timing,
                row["features"]["extension_guard_v1"],row["expiration_minutes"])
        _continuation(rows,frame)
        result = db.table(TABLE).upsert(rows,on_conflict=",".join(KEYS),ignore_duplicates=True).execute()
        recorded = len(result.data or [])
        # Only a fresh INSERT can produce a Timing notification. Never replay a
        # candidate, rejected row, pending settlement or a duplicate on restart.
        if independent_inserts is not None:
            independent_inserts.extend(
                r for r in (result.data or [])
                if r.get("strategy_version")==VERSIONS[1] and r.get("eligible") is True
                and r.get("expiration_minutes")==1 and r.get("status")=="PENDENTE"
            )
    due = current-pd.Timedelta(minutes=1)
    pending = (db.table(TABLE).select("*").eq("provider","twelvedata").eq("ativo",asset)
               .eq("status","PENDENTE").lte("target_at",due.isoformat())
               .order("target_at").limit(40).execute()).data or []
    settled = 0
    for row in pending:
        update = evaluate_trial(row,frame,current)
        if update is None:
            continue
        if ("extension_guard_v1" in (row.get("features") or {})
                or row.get("strategy_version") in INDEPENDENT_VERSIONS.values()):
            try:
                from quality_audit import ws_comparison
                features = dict(row["features"])
                features["ws_settlement_v1"] = ws_comparison(row,update,samples,current)
                update["features"] = features
            except Exception:
                pass  # Never prevent the original lab settlement.
        # Measurement only; preserve the original settlement and existing features.
        try:
            from quality_audit import price_sensitivity
            features = dict(update.get("features",row.get("features") or {}))
            features["price_sensitivity_v1"] = price_sensitivity(
                row,update,features.get("ws_settlement_v1"))
            update["features"] = features
        except Exception:
            pass  # Diagnostics must never block baseline settlement.
        if row.get("expiration_minutes")==1 and row.get("eligible") is True:
            try:
                data = dict(update.get("features", row.get("features") or {}))
                data["preentry_coverage_v1"] = preentry_coverage(row, samples)
                update["features"] = data
            except Exception:
                pass  # A diagnostic failure cannot suppress settlement.
        _continuation([row],frame,update,current)
        query=db.table(TABLE).update(update).eq("status","PENDENTE")
        for key in KEYS:
            query=query.eq(key,row[key])
        settled += len(query.execute().data or [])
    independent=0
    failed=False
    try:
        independent=record_independent(db,asset,frame,diagnostics,quote,now,independent_inserts)
    except Exception:
        failed=True
        import logging
        logging.getLogger(__name__).warning("Laboratório independente indisponível.")
    return {"recorded":recorded,"independent_failed":failed,"independent_recorded":independent,"settled":settled,"eligible":sum(r["eligible"] for r in rows),
            "baseline_skipped":bool(events and not rows)}
