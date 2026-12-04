"""Scheduled session notices with durable delivery claims, research/demo only."""
from datetime import datetime, timezone, timedelta
import logging
import time
from collections import Counter
from iq_digital_sessions import due_events, market_status
from telegram_alerts import enabled,group_configured,send_text
from telegram_results import _client,_rows,_send_once,TZ,_iso

logger=logging.getLogger(__name__)
_LAST_POLL=None
_HANDLED=set()

DAILY_PREPARATION = [
    "Uma nova sessão, uma nova oportunidade de aprender. Qualidade antes da quantidade.",
    "Consistência nasce da disciplina. Não é preciso aproveitar todos os movimentos.",
    "Observe primeiro, avalie com calma e registre os resultados com transparência.",
    "Um bom processo vale mais que um resultado isolado. Respeite os critérios.",
    "Paciência é parte da estratégia. Hoje, o foco é aprender com os dados.",
    "Cada observação conta, inclusive os erros. A evolução começa pela honestidade.",
    "Não existe obrigação de entrar. Saber aguardar também é uma decisão inteligente.",
    "Mercado novo, mente tranquila. Mantenha o foco no processo, não na expectativa.",
    "Dados antes de opiniões. Uma análise cuidadosa faz toda a diferença.",
    "Recomece com método: observe, confirme, avalie e aprenda.",
    "Um dia de pesquisa não precisa ter muitos sinais para ser produtivo.",
    "Mais clareza, menos impulso. Respeite as condições e os limites do sistema.",
    "Resultados variam; a disciplina deve permanecer. Priorize a qualidade dos testes.",
    "O objetivo de hoje é entender melhor o mercado, sem antecipar conclusões.",
    "Pequenas melhorias no processo constroem conhecimento ao longo do tempo."
]

def preparation_message(start):
    local=start.astimezone(TZ)
    phrase=DAILY_PREPARATION[local.date().toordinal()%len(DAILY_PREPARATION)]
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
           "Novos sinais pausados • horário cadastrado.",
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
        events=due_events(current)
        # Missing/expired schedule: one clear pause notice per local date.
        if market_status(current)["state"]=="unknown" and not events:
            events=[("unknown",current.astimezone(TZ).replace(hour=0,minute=0,second=0,microsecond=0),None)]
        for kind,a,b in events:
            key=f"market:{kind}:{_iso(a if kind!='close' else b)}"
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
            elif kind=="open":
                message=f"🔔 TRADER AI PRO | SESSÃO PREVISTA INICIADA\nEURUSD Digital • até {b.astimezone(TZ):%d/%m %H:%M} BRT.\nMonitor pronto para analisar; aguarde critérios técnicos.\nAgenda cadastrada, abertura ao vivo não verificada. Demo."
            else:
                rows=_rows(db,a-timedelta(minutes=1),current+timedelta(seconds=1))
                message=closing_message(a,b,rows)
            result=_send_once(db,key,"market",message,sender or send_text)
            _HANDLED.add(key)
            if len(_HANDLED)>100:
                _HANDLED.clear()
            logger.info("Telegram sessão %s: %s",kind,result)
    except Exception:
        logger.warning("Telegram: aviso de sessão indisponível; proteção de horários preservada.")
