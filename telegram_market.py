"""Scheduled session notices with durable delivery claims, research/demo only."""
from datetime import datetime, timezone, timedelta
import logging
import time
from collections import Counter
from iq_digital_sessions import due_events, market_status, forex_session_status
from market_guard import NEW_YORK
from telegram_alerts import enabled,group_configured,send_text
from telegram_results import _client,_rows,_send_once,TZ,_iso,daily_message
from forex_paper import daily_forex_message,forex_day_rows

logger=logging.getLogger(__name__)
_LAST_POLL=None
_HANDLED=set()

from daily_preparation import preparation_body

def preparation_message(start):
    local=start.astimezone(TZ)
    phrase=preparation_body(local.date())
    if phrase is None:
        return None
    return (f"🌅 TRADER AI PRO | PREPARAÇÃO\n"
            f"Reabertura prevista: {local:%d/%m %H:%M} BRT.\n"
            f"{phrase}\nPesquisa/demo • aguarde confirmação; sem pressa.")

def closing_message(start,end,rows):
    distinct={}
    for r in rows:
        entry=datetime.fromisoformat(_iso(r["entry_at"]))
        if not start<=entry<end:
            continue
        key=(r["provider"],r["ativo"],r["direction"],_iso(r["entry_at"]),r["expiration_minutes"])
        distinct.setdefault(key,set()).add(r["status"])
    counts=Counter(next(iter(v)) if len(v)==1 else "DIVERGENTE" for v in distinct.values())
    good,bad=counts["ACERTO"],counts["ERRO"]
    n=good+bad
    assessment=("Mais GREENs que REDs" if good>bad else "Mais REDs que GREENs" if bad>good else "GREENs e REDs equilibrados") if n else "Sem decisões concluídas"
    rate=f"{100*good/n:.1f}%" if n else "N/D"
    lines=["🔒 TRADER AI PRO | FIM DA SESSÃO",
           f"EURUSD Digital • {start.astimezone(TZ):%d/%m %H:%M} → {end.astimezone(TZ):%d/%m %H:%M} BRT",
           "Novos sinais DIGITAL pausados • horário cadastrado.",
           f"🟢 {good} GREEN | 🔴 {bad} RED | ⚪ {counts['EMPATE']} empate",
           f"Assertividade simulada: {rate} • {assessment}",
           f"Pendentes: {counts['PENDENTE']} | Sem dados: {counts['SEM_DADOS']} | Divergentes: {counts['DIVERGENTE']}"]
    for expiry in (1,5):
        c=Counter(next(iter(v)) if len(v)==1 else "DIVERGENTE" for k,v in distinct.items() if k[-1]==expiry)
        lines.append(f"M{expiry}: {c['ACERTO']}G / {c['ERRO']}R / {c['EMPATE']} empate / {c['PENDENTE']} pend.")
    lines.extend(["Twelve Data/demo • sem duplicar perfis. IQ Option não verificada.",
                  "Balanço parcial; resultados pendentes continuam a ser avaliados.",
                  "Disciplina também é saber encerrar."])
    return "\n".join(lines)

def midnight_reports(current,client=None,sender=None):
    local=current.astimezone(TZ)
    ny=current.astimezone(NEW_YORK)
    weekly=ny.weekday()==4 and 17<=ny.hour<18
    if local.hour!=0 and not weekly:
        return
    if weekly:
        end=ny.replace(hour=17,minute=0,second=0,microsecond=0).astimezone(TZ)
        begin=end.replace(hour=0,minute=0,second=0,microsecond=0)
    else:
        end=local.replace(hour=0,minute=0,second=0,microsecond=0)
        begin=end-timedelta(days=1)
    day=begin.date()
    keys=("market:midnight:"+day.isoformat(),"daily:"+day.isoformat(),"market:forex-daily:"+day.isoformat())
    if all(key in _HANDLED for key in keys):
        return
    db=client or _client()
    deliver=sender or send_text
    for i,key in enumerate(keys):
        if key in _HANDLED:
            continue
        if db.table("telegram_delivery_v1").select("delivery_key").eq("delivery_key",key).limit(1).execute().data:
            _HANDLED.add(key)
            continue
        if i==0:
            message=f"🌙 TRADER AI PRO | ENCERRAMENTO DIÁRIO\n{end:%H:%M} Brasília • fim da janela de pesquisa do dia.\nA avaliação de observações anteriores continua. Próxima sessão conforme agenda Digital."
        elif i==1:
            rows=[r for r in _rows(db,begin-timedelta(minutes=1),end)
                  if _iso(begin)<=_iso(r["entry_at"])<_iso(end)]
            message=daily_message(day,rows)+"\nBalanço de encerramento; pendências podem ser concluídas depois."
        else:
            message=daily_forex_message(day,forex_day_rows(db,begin,end))
        _send_once(db,key,"daily" if i==1 else "market",message,deliver)
        _HANDLED.add(key)
        logger.info("Telegram encerramento diário: %s",i)

def poll_market_notices(now=None,client=None,sender=None):
    global _LAST_POLL
    if not enabled() or (sender is None and not group_configured()):
        return
    tick=time.monotonic()
    if _LAST_POLL is not None and tick-_LAST_POLL<15:
        return
    _LAST_POLL=tick
    current=now or datetime.now(timezone.utc)
    try:
        midnight_reports(current,client,sender)
        events=due_events(current)
        # Missing/expired schedule: one clear pause notice per local date.
        if market_status(current)["state"]=="unknown" and not events:
            events=[("unknown",current.astimezone(TZ).replace(hour=0,minute=0,second=0,microsecond=0),None)]
        for kind,a,b in events:
            key=(f"market:preparation:{a.astimezone(TZ).date().isoformat()}" if kind=="preopen"
                 else f"market:{kind}:{_iso(a if kind!='close' else b)}")
            payload=None
            if key in _HANDLED:
                continue
            db=client if client is not None else _client()
            if db.table("telegram_delivery_v1").select("delivery_key").eq("delivery_key",key).limit(1).execute().data:
                _HANDLED.add(key)
                continue
            if kind=="unknown":
                message="⏸️ TRADER AI PRO | SINAIS PAUSADOS\nEURUSD Digital: agenda vigente não confirmada.\nAguardando horários da IQ Option. Resultados anteriores continuam em avaliação."
            elif kind=="preopen":
                message=preparation_message(a)
                if message is None:
                    _HANDLED.add(key)
                    continue
                body=preparation_body(a.astimezone(TZ).date())
                payload={"preparation_body":body,"preparation_date":a.astimezone(TZ).date().isoformat(),
                         "message":message}
                # Honor any earlier V18 attempt for this local day, even if uncertain.
                day_start=a.astimezone(TZ).replace(hour=0,minute=0,second=0,microsecond=0)
                day_end=day_start+timedelta(days=1)
                legacy=(db.table("telegram_delivery_v1").select("delivery_key").like("delivery_key","market:preopen:%")
                        .gte("delivery_key","market:preopen:"+_iso(day_start)).lt("delivery_key","market:preopen:"+_iso(day_end)).limit(1).execute().data)
                if legacy:
                    _HANDLED.add(key)
                    continue
            elif kind=="open":
                message=f"🔔 TRADER AI PRO | SESSÃO PREVISTA INICIADA\nEURUSD Digital • até {b.astimezone(TZ):%d/%m %H:%M} BRT.\nDigital e Forex: monitoramento de pesquisa; aguarde critérios técnicos. Forex sujeito à janela spot prevista.\nAgenda cadastrada, abertura ao vivo não verificada. Demo."
            else:
                rows=_rows(db,a-timedelta(minutes=1),current+timedelta(seconds=1))
                message=closing_message(a,b,rows)+"\nForex: "+("pesquisa continua na janela spot prevista." if forex_session_status(current)["open"] else "pausado.")
            result=_send_once(db,key,"market",message,sender or send_text,payload=payload)
            _HANDLED.add(key)
            if len(_HANDLED)>100:
                _HANDLED.clear()
            logger.info("Telegram sessão %s: %s",kind,result)
    except Exception:
        logger.warning("Telegram: aviso de sessão indisponível; proteção de horários preservada.")
