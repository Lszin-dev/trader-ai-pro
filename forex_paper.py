"""Prospective Forex CFD paper model. No order execution or executable broker quotes."""
from datetime import datetime, timezone, timedelta
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from collections import Counter
import math
import pandas as pd
from reliability import advance_confirmation, should_revalidate, validate_ohlc
from reversal_lab import reversal_features
from iq_digital_sessions import can_schedule_forex as can_schedule, forex_session_status as market_status
from telegram_results import _client,_send_once,_iso,_local,_pages,TZ
from telegram_alerts import enabled,group_configured,send_text
import logging

logger=logging.getLogger(__name__)
TABLE="forex_paper_v1"
VERSION="forex-cost-aware-v1"
# Fixed research scenario, not current broker spread or execution settings.
SPREAD=Decimal("0.7")
TARGET=Decimal("1.5")
STOP=Decimal("1.0")
STATE={}
REQUIRED=("trend_5m_consistent","ema_5m","macd_5m","price_5m","ema_1m","macd_1m",
          "price_1m","rsi_1m","momentum_1m","candle_1m")

def price(value):
    p=Decimal(str(value))
    if not p.is_finite() or p<=0:
        raise ValueError("Invalid price")
    return p

def net_pips(side,entry,exit,spread):
    if side not in ("COMPRA","VENDA"):
        raise ValueError("Invalid side")
    cost=Decimal(str(spread))
    if not cost.is_finite() or cost<0:
        raise ValueError("Invalid spread")
    return (price(exit)-price(entry))*10000*(1 if side=="COMPRA" else -1)-cost

def evaluate_position(row,frame,now):
    """First eligible completed minute open; no intrabar barrier/fill assumption.
    If an earlier required observation is absent, do not look past it.
    """
    if row["status"]!="PENDENTE":
        return None
    current=pd.Timestamp(now)
    entry=pd.Timestamp(row["entry_at"])
    deadline=pd.Timestamp(row["max_exit_at"])
    if current.tzinfo is None or entry.tzinfo is None or deadline.tzinfo is None:
        raise ValueError("Timezone required")
    if current<entry+pd.Timedelta(minutes=2):
        return None
    data=validate_ohlc(frame)
    data=data.loc[data.index+pd.Timedelta(minutes=1)<=current]
    required=pd.date_range(entry,deadline,freq="min")
    if entry in data.index:
        first=price(data.at[entry,"open"])
        for at in required[1:]:
            if at+pd.Timedelta(minutes=1)>current or at not in data.index:
                break
            last=price(data.at[at,"open"])
            move=net_pips(row["side"],first,last,row["spread_pips"])
            reason=("OBJETIVO" if move>=Decimal(str(row["target_pips"])) else
                    "LIMITE" if move<=-Decimal(str(row["stop_pips"])) else
                    "TEMPO" if at==deadline else None)
            if reason:
                return {"status":"ACERTO" if move>0 else "ERRO" if move<0 else "EMPATE",
                        "entry_mid":str(first),"exit_mid":str(last),"exit_at":at.isoformat(),
                        "net_pips":str(move),"exit_reason":reason,"evaluated_at":current.isoformat()}
    if current>=deadline+pd.Timedelta(minutes=16):
        return {"status":"SEM_DADOS","exit_reason":"COTAÇÕES AUSENTES","evaluated_at":current.isoformat()}
    return None

def candidate(frame,diagnostics,now,quote=None,audit=None):
    # Preserve original thresholds and direction selection. Record first
    # blocking condition per direction, including missing data.
    eligible=[]
    for direction in ("CALL","PUT"):
        report={}
        if audit is not None:
            audit[direction]=report
        d=diagnostics.get(direction) or {}
        checks=d.get("checks") or {}
        metrics=d.get("metrics") or {}
        try:
            atr=float(metrics["atr_pct_1m"])/100*float(frame.close.iloc[-1])*10000
            gap=float(metrics["ema_gap_5m_atr"])
            score=float(d["score"])
            if not all(math.isfinite(v) for v in (atr,gap,score)):
                report["state"]="invalid_metrics"
                continue
            report.update(atr_pips=round(atr,5),gap_atr=gap,score=score)
            if atr<2*float(SPREAD):
                report["state"]="insufficient_atr"
                continue
            if not 0<=gap<=1:
                report["state"]="extension"
                continue
            if score<76:
                report["state"]="score"
                continue
            missing=[k for k in REQUIRED if checks.get(k) is not True]
            if missing:
                report.update(state="technical_checks",failed_checks=missing)
                continue
            guard=reversal_features(frame,direction,now,quote)
            report["reversal"]=guard
            if guard["state"]=="observed" and guard["eligible"]:
                report["state"]="eligible"
                eligible.append((direction,{"score":score,"atr_pips":atr,"gap_atr":gap,"reversal":guard}))
            else:
                report["state"]="reversal_filter" if guard["state"]=="observed" else "reversal_unavailable"
        except (KeyError,ValueError,TypeError,IndexError,OverflowError):
            report["state"]="missing_metrics"
            continue
    return eligible[0] if len(eligible)==1 else ("AGUARDAR",{})

def make_position(asset,direction,features,candle,now):
    entry=pd.Timestamp(now).floor("min")+pd.Timedelta(minutes=1)
    if not can_schedule(now,entry.to_pydatetime()) or asset!="FOREX:EURUSD":
        return None
    ref=sha256(f"{VERSION}|{asset}|{entry.isoformat()}".encode()).hexdigest()[:20]
    return {"reference":ref,"asset":asset,"strategy_version":VERSION,
            "side":"COMPRA" if direction=="CALL" else "VENDA",
            "observed_at":_iso(now),"candle_time":pd.Timestamp(candle).isoformat(),"entry_at":entry.isoformat(),
            "max_exit_at":(entry+pd.Timedelta(minutes=5)).isoformat(),"spread_pips":str(SPREAD),
            "target_pips":str(TARGET),"stop_pips":str(STOP),"features":features,"status":"PENDENTE"}

def entry_message(row):
    return "\n".join(["🔵 TRADER AI PRO | FOREX • ESTUDO",
        f"EUR/USD • {row['side']} SIMULADA",
        f"Entrada de referência: {_local(row['entry_at'])} BRT",
        f"Saída em estudo: +{row['target_pips']} / −{row['stop_pips']} pip líquidos estimados",
        f"Tempo máximo: {_local(row['max_exit_at'])} BRT",
        f"Spread hipotético: {row['spread_pips']} pip • #{row['reference'][:12]}",
        "Pesquisa/demo • Twelve Data. Não é ordem nem preço executável."])

def exit_message(row):
    name={"ACERTO":"🟢 GREEN","ERRO":"🔴 RED","EMPATE":"⚪ EMPATE","SEM_DADOS":"⚠️ SEM DADOS"}[row["status"]]
    lines=[f"🔵 TRADER AI PRO | FOREX • {name} SIMULADO",
           f"EUR/USD • {row['side']} • #{row['reference'][:12]}",
           f"Entrada: {_local(row['entry_at'])} BRT"]
    if row["status"]!="SEM_DADOS":
        lines.extend([f"Saída observada: {_local(row['exit_at'])} BRT • {row['exit_reason']}",
                      f"Preço médio: {row['entry_mid']} → {row['exit_mid']}",
                      f"Pips após spread hipotético: {float(row['net_pips']):+.2f}"])
    else:
        lines.append("Sem cotação suficiente para avaliar.")
    lines.append("Avaliação retrospectiva • Twelve Data/demo • IQ Option não verificada.")
    return "\n".join(lines)

def settle_and_notify(asset,frame,now=None,client=None):
    if asset!="FOREX:EURUSD":
        return 0
    now=now or datetime.now(timezone.utc)
    db=client or _client()
    pending=db.table(TABLE).select("*").eq("asset",asset).eq("status","PENDENTE").limit(5).execute().data or []
    settled=0
    for row in pending:
        update=evaluate_position(row,frame,now)
        if update:
            settled+=len(db.table(TABLE).update(update).eq("reference",row["reference"]).eq("status","PENDENTE").execute().data or [])
    if enabled() and group_configured():
        ready=db.table(TABLE).select("*").eq("asset",asset).eq("alert_accepted",True).eq("result_attempted",False).neq("status","PENDENTE").order("entry_at").limit(20).execute().data or []
        for row in ready:
            original=row.get("telegram_message")
            message=exit_message(row)
            _send_once(db,"market:forex-result:"+row["reference"],"market",message,
                       lambda text:send_text(text,reply_to=original))
            db.table(TABLE).update({"result_attempted":True}).eq("reference",row["reference"]).execute()
    return settled

def observe_forex(asset,frame,diagnostics,quote,max_gap,now=None,client=None,audit=None):
    now=now or datetime.now(timezone.utc)
    if asset!="FOREX:EURUSD" or not can_schedule(now):
        STATE.clear()
        return "paused"
    session=market_status(now)
    candle=frame.index[-1]
    if pd.Timestamp(candle)<pd.Timestamp(session["start"]):
        STATE.clear()
        return "waiting_session_candle"
    direction,features=candidate(frame,diagnostics,now,quote,audit)
    state,advanced=advance_confirmation(STATE.get(asset),direction,candle,max_gap)
    if state is None:
        STATE.pop(asset,None)
        return "waiting"
    STATE[asset]=state
    if audit is not None:
        audit["confirmation"]={"count":state["count"],"advanced":advanced,"revalidated":bool(state.get("revalidated"))}
    if not should_revalidate(state,advanced,2):
        return "confirming"
    timing=features["reversal"]
    if timing.get("quote_state")!="observed" or timing.get("quote_aligned") is not True or timing.get("quote_move_atr",99)>1:
        return "waiting_fresh_quote"
    # At least 10 s lead; never schedule a missed entry.
    row=make_position(asset,direction,features,candle,now)
    if row is None or (pd.Timestamp(row["entry_at"])-pd.Timestamp(now)).total_seconds()<10:
        return "window"
    db=client or _client()
    if db.table(TABLE).select("reference").eq("asset",asset).eq("status","PENDENTE").limit(1).execute().data:
        return "position_pending"
    if not can_schedule(entry=row["entry_at"]) or (pd.Timestamp(row["entry_at"])-pd.Timestamp.now(tz="UTC")).total_seconds()<10:
        return "window"
    inserted=db.table(TABLE).upsert(row,on_conflict="reference",ignore_duplicates=True).execute().data or []
    if not inserted:
        return "duplicate"
    state["revalidated"]=True
    if enabled() and group_configured() and can_schedule(entry=row["entry_at"]):
        capture={}
        def deliver(text):
            if not can_schedule(entry=row["entry_at"]) or (pd.Timestamp(row["entry_at"])-pd.Timestamp.now(tz="UTC")).total_seconds()<10:
                return "expired_or_closed"
            return send_text(text,capture=capture)
        result=_send_once(db,"market:forex-entry:"+row["reference"],"market",entry_message(row),deliver)
        if result=="sent":
            db.table(TABLE).update({"alert_accepted":True,"telegram_message":capture or None}).eq("reference",row["reference"]).execute()
    return "recorded"

def daily_forex_message(day,rows):
    counts=Counter(r["status"] for r in rows)
    decisive=counts["ACERTO"]+counts["ERRO"]
    rate=f"{100*counts['ACERTO']/decisive:.1f}%" if decisive else "N/D"
    net=sum((Decimal(str(r["net_pips"])) for r in rows if r.get("net_pips") is not None),Decimal(0))
    lines=["🔵 TRADER AI PRO | RELATÓRIO FOREX",
           f"{day:%d/%m/%Y} • encerramento diário BRT",
           f"🟢 {counts['ACERTO']} GREEN | 🔴 {counts['ERRO']} RED | ⚪ {counts['EMPATE']} empate",
           f"Assertividade simulada: {rate} • Pips após spread hipotético: {net:+.2f}",
           f"Pendentes: {counts['PENDENTE']} | Sem dados: {counts['SEM_DADOS']}"]
    for side in ("COMPRA","VENDA"):
        c=Counter(r["status"] for r in rows if r["side"]==side)
        lines.append(f"{side}: {c['ACERTO']}G / {c['ERRO']}R / {c['EMPATE']} empate")
    lines.append("Pesquisa/demo • preços médios Twelve Data • spread estimado, sem demais custos • IQ Option não verificada.")
    return "\n".join(lines)

def forex_day_rows(db,start,end):
    return list(_pages(lambda:db.table(TABLE).select("side,status,net_pips,entry_at")
        .gte("entry_at",_iso(start)).lt("entry_at",_iso(end)).order("reference")))
