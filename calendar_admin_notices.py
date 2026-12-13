"""Opt-in private administrative notices; never sends trading signals."""
from datetime import datetime, timezone, timedelta
import logging
import os
import re
import time
import requests
from calendar_health import calendar_health
from iq_digital_sessions import BRT, stamp
from telegram_results import _client, _send_once

logger=logging.getLogger(__name__)
_LAST_POLL=None
_HANDLED=set()

def admin_destination(env=None):
    values=os.environ if env is None else env
    if values.get("TELEGRAM_CALENDAR_ADMIN_ENABLED","false").strip().lower()!="true":
        return None
    chat=values.get("TELEGRAM_ADMIN_CHAT_ID","").strip()
    token=values.get("TELEGRAM_BOT_TOKEN","").strip()
    # Only private user chat; never fall back to the trading group.
    if not re.fullmatch(r"[1-9][0-9]{0,19}",chat) or not token:
        return None
    if chat==values.get("TELEGRAM_CHAT_ID","").strip():
        return None
    return chat,token

def due_admin_notices(health, now):
    current=stamp(now)
    notices=[]
    for market,label in (("digital","Digital"),("forex","Forex")):
        item=health[market]
        state=item["state"]
        if state=="valid":
            continue
        valid_until=item.get("valid_until")
        last=item.get("last_window_end")
        if state=="renewal_due" and last:
            remaining=stamp(last)-current
            if not timedelta(0)<remaining<=timedelta(hours=48):
                continue
            stage="24h" if remaining<=timedelta(hours=24) else "48h"
            detail=f"Última janela cadastrada: {stamp(last).astimezone(BRT):%d/%m %H:%M} BRT. Faltam até {stage[:-1]} horas."
        elif state in ("expired","no_remaining_windows"):
            stage="ended"
            detail="A agenda não possui mais janelas úteis. Envie os horários atualizados da IQ Option."
        elif state in ("invalid","not_yet_valid"):
            stage=state
            detail="Agenda inválida ou ainda não vigente. Confira a configuração."
        else:
            continue
        identity=valid_until or current.astimezone(BRT).date().isoformat()
        key=f"admin:calendar:{market}:{identity}:{last or 'none'}:{stage}"
        message=(f"TRADER AI PRO | ADMINISTRAÇÃO\nAgenda EUR/USD {label}\n{detail}\n"
                 "Renove a agenda com horários confirmados. Nenhum sinal é liberado por este aviso.")
        notices.append((key,message))
    return notices

def send_private_admin(message,destination,session=None):
    chat,token=destination
    http=requests if session is None else session
    try:
        response=http.post("https://api.telegram.org/bot"+token+"/sendMessage",
                           json={"chat_id":chat,"text":message,"protect_content":True},
                           timeout=(3,5),allow_redirects=False)
        if response.status_code==200:
            body=response.json()
            actual=(body.get("result") or {}).get("chat") or {}
            if body.get("ok") is True and str(actual.get("id"))==chat and actual.get("type")=="private":
                return "sent"
    except Exception:
        pass
    # No exception details: URLs contain secrets. Never retry ambiguous sends.
    return "unconfirmed"

def poll_calendar_admin(now=None,client=None,sender=None):
    global _LAST_POLL
    destination=admin_destination()
    if destination is None:
        return
    tick=time.monotonic()
    if _LAST_POLL is not None and tick-_LAST_POLL<60:
        return
    _LAST_POLL=tick
    current=now if now is not None else datetime.now(timezone.utc)
    try:
        for key,message in due_admin_notices(calendar_health(current),current):
            if key in _HANDLED:
                continue
            db=client if client is not None else _client()
            if db.table("telegram_delivery_v1").select("delivery_key").eq("delivery_key",key).limit(1).execute().data:
                _HANDLED.add(key)
                continue
            deliver=sender if sender is not None else lambda text: send_private_admin(text,destination)
            result=_send_once(db,key,"market",message,deliver,payload={"category":"calendar_admin"})
            _HANDLED.add(key)
            if len(_HANDLED)>100:
                _HANDLED.clear()
            logger.info("Aviso administrativo de agenda: %s",result)
    except Exception:
        logger.warning("Aviso administrativo indisponível; agenda e proteções preservadas.")
