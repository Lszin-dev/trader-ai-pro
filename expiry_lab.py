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


def run_lab_cycle(asset, frame, events, diagnostics, client=None, now=None, quote=None, samples=()):
    """Run after official notifications. Evaluate both accepted and rejected."""
    from historico import obter_cliente
    db = client if client is not None else obter_cliente()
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
        result = db.table(TABLE).upsert(rows,on_conflict=",".join(KEYS),ignore_duplicates=True).execute()
        recorded = len(result.data or [])
    due = current-pd.Timedelta(minutes=1)
    pending = (db.table(TABLE).select("*").eq("provider","twelvedata").eq("ativo",asset)
               .eq("status","PENDENTE").lte("target_at",due.isoformat())
               .order("target_at").limit(40).execute()).data or []
    settled = 0
    for row in pending:
        update = evaluate_trial(row,frame,current)
        if update is None:
            continue
        if "extension_guard_v1" in (row.get("features") or {}):
            try:
                from quality_audit import ws_comparison
                features = dict(row["features"])
                features["ws_settlement_v1"] = ws_comparison(row,update,samples,current)
                update["features"] = features
            except Exception:
                pass  # Never prevent the original lab settlement.
        query=db.table(TABLE).update(update).eq("status","PENDENTE")
        for key in KEYS:
            query=query.eq(key,row[key])
        settled += len(query.execute().data or [])
    return {"recorded":recorded,"settled":settled,"eligible":sum(r["eligible"] for r in rows),
            "baseline_skipped":bool(events and not rows)}
