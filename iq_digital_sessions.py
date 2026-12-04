"""Date-bounded, fail-closed IQ Digital session calendar. Not a live broker feed."""
import os
import json
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo

BRT=ZoneInfo('America/Sao_Paulo')
from sessions_config import SCHEDULE
from market_guard import forex_market_status, NEW_YORK

def stamp(value):
    t=datetime.fromisoformat(value.replace("Z","+00:00")) if isinstance(value,str) else value
    if not isinstance(t,datetime) or t.tzinfo is None:
        raise ValueError("Timestamp requires timezone")
    return t.astimezone(timezone.utc)

def load_schedule(config=None):
    try:
        if config is None:
            raw=os.getenv("IQ_DIGITAL_SESSIONS_JSON","").strip()
            config=json.loads(raw) if raw else SCHEDULE
        if not isinstance(config,dict) or config.get("instrument")!="EURUSD-op Digital":
            return None
        begin,end=stamp(config["valid_from"]),stamp(config["valid_until"])
        if not timedelta(0)<end-begin<=timedelta(days=8):
            return None
        windows=sorted((stamp(a),stamp(b)) for a,b in config["windows"])
        if any(not begin<=a<b<=end for a,b in windows):
            return None
        if any(windows[i][0]<=windows[i-1][1] for i in range(1,len(windows))):
            return None # overlapping or touching intervals must be merged explicitly
        return begin,end,windows
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
        return None

def next_midnight(start):
    local=stamp(start).astimezone(BRT)
    return (local.replace(hour=0,minute=0,second=0,microsecond=0)+timedelta(days=1)).astimezone(timezone.utc)

def market_status(now=None, calendar=None):
    current=stamp(now or datetime.now(timezone.utc))
    cal=load_schedule() if calendar is None else calendar
    if not cal or not cal[0]<=current<cal[1]:
        return {"state":"unknown","open":False,"broker_live_verified":False,
                "reason":"Agenda atual EURUSD-op Digital não confirmada; novos sinais pausados."}
    for a,b in cal[2]:
        b=min(b,next_midnight(a))
        if a<=current<b:
            return {"state":"scheduled_open","open":True,"start":a.isoformat(),"end":b.isoformat(),
                    "broker_live_verified":False,"reason":"Dentro da janela cadastrada; disponibilidade ao vivo não verificada."}
    return {"state":"scheduled_closed","open":False,"broker_live_verified":False,
            "reason":"Fora da janela cadastrada do EURUSD-op Digital."}

def can_schedule(now=None, entry=None, expiry=5, calendar=None):
    current=stamp(now or datetime.now(timezone.utc))
    st=market_status(current,calendar)
    if not st["open"] or expiry not in (1,5):
        return False
    future=stamp(entry) if entry is not None else current.replace(second=0,microsecond=0)+timedelta(minutes=1)
    # Both paired horizons must fit entirely in the same interval; do not allow
    # a settlement on the exact closing boundary.
    return current<future and future+timedelta(minutes=expiry)<stamp(st["end"])

def due_events(now=None, calendar=None):
    current=stamp(now or datetime.now(timezone.utc))
    cal=load_schedule() if calendar is None else calendar
    if not cal or not cal[0]<=current<cal[1]+timedelta(minutes=30):
        return []
    events=[]
    for i,(a,b) in enumerate(cal[2]):
        b=min(b,next_midnight(a))
        if current<cal[1] and a-timedelta(minutes=10)<=current<a:
            events.append(("preopen",a,b))
        if a<=current<b: # recover missed opening notice after deployment
            events.append(("open",a,b))
        next_open=cal[2][i+1][0] if i+1<len(cal[2]) else b+timedelta(minutes=30)
        if b!=next_midnight(a) and b<=current<min(next_open,b+timedelta(minutes=30)):
            events.append(("close",a,b))
    return events

def forex_session_status(now=None, calendar=None):
    """Research window starts at first scheduled Digital opening of local day.
    Spot weekly session is a proxy, not verified IQ Forex instrument hours.
    """
    current=stamp(now or datetime.now(timezone.utc))
    cal=load_schedule() if calendar is None else calendar
    unknown={"state":"unknown","open":False,"broker_live_verified":False,
             "reason":"Agenda Digital não confirmada; Forex pausado."}
    if not cal or not cal[0]<=current<cal[1]:
        return unknown
    local_day=current.astimezone(BRT).date()
    starts=[a for a,b in cal[2] if a.astimezone(BRT).date()==local_day and a<=current]
    closed={"state":"scheduled_closed","open":False,"broker_live_verified":False,
            "reason":"Aguardando abertura Digital do dia ou fechamento Forex."}
    if not starts or not forex_market_status(current)["open"]:
        return closed
    begin=min(starts)
    end=min(next_midnight(begin),cal[1])
    ny=current.astimezone(NEW_YORK)
    if ny.weekday()==4:
        end=min(end,ny.replace(hour=17,minute=0,second=0,microsecond=0).astimezone(timezone.utc))
    if current>=end:
        return closed
    return {"state":"scheduled_open","open":True,"start":begin.isoformat(),"end":end.isoformat(),
            "broker_live_verified":False,"reason":"Pesquisa Forex na janela spot prevista; horário IQ Forex não confirmado."}

def can_schedule_forex(now=None,entry=None,expiry=5,calendar=None):
    current=stamp(now or datetime.now(timezone.utc))
    st=forex_session_status(current,calendar)
    if not st["open"] or expiry not in (1,5):
        return False
    future=stamp(entry) if entry is not None else current.replace(second=0,microsecond=0)+timedelta(minutes=1)
    return current<future and future+timedelta(minutes=expiry)<stamp(st["end"])
