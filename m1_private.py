"""Temporary private mirrors of confirmed group alerts. Never generates signals."""
import logging
import os
import threading
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import requests
from calendar_admin_notices import admin_destination
from telegram_results import _client, _send_once

# Fixed BRT 21-28 Dec 2026 group ranking, candle simulations only.
MODELS = {"lab-independent-m1-v1":"Horizonte Independente",
          "experimental-balanced-v1":"Balanceado (Equilibrado)"}
BRT = ZoneInfo("America/Sao_Paulo")
END = datetime(2026,12,31,tzinfo=BRT)
_lock = threading.Lock()
_last = None
logger = logging.getLogger(__name__)


def destination():
    if os.getenv("M1_PRIVATE_TOP2_ENABLED","true").strip().lower()!="true":
        return None
    return admin_destination()


def status(now):
    return {"models":list(MODELS),"configured":bool(destination()),
            "until":END.isoformat(),"expired":now>=END,"group_first":True}


def selected(item):
    sources=item.get("sources") or []
    return (item.get("model") in MODELS and len(sources)==1
            and sources[0][0]==item["model"] and item.get("expiry")==1
            and item.get("direction") in ("CALL","PUT"))


def text(item):
    entry=datetime.fromisoformat(item["entry"]).astimezone(BRT)
    end=entry+timedelta(minutes=1)
    warning="⚠️ Modelos em direções opostas.\n" if item.get("disagreement") else ""
    return (f"M1 {MODELS[item['model']]} • {item['direction']} • DEMO\n"
            f"EUR/USD Digital • {entry:%d/%m %H:%M:%S} → {end:%H:%M:%S} BRT\n"
            f"{warning}🧪 Sinal experimental a ser testado • #{item['reference']}\n"
            "Twelve Data • IQ não verificada. Descarte se o horário passou.\n"
            "Cópia do grupo. Resultado e feedback no grupo.")


def _post(message,dest):
    chat,token=dest
    try:
        response=requests.post("https://api.telegram.org/bot"+token+"/sendMessage",
            json={"chat_id":chat,"text":message,"protect_content":True,
                  "disable_notification":False},timeout=(2,3),allow_redirects=False)
        if response.status_code==200:
            body=response.json()
            actual=body["result"]["chat"]
            if body.get("ok") is True and actual.get("type")=="private" and str(actual.get("id"))==chat:
                return "sent"
    except Exception:
        pass
    return "unconfirmed"


def _mirror(item,clock,timely):
    global _last
    try:
        dest=destination()
        def valid():
            now=clock()
            return (dest and dest==destination() and selected(item) and now<END
                    and datetime.fromisoformat(item["entry"])<END and timely(item,now))
        if not valid():
            return "skipped"
        def deliver(message):
            global _last
            with _lock:
                if _last is not None:
                    time.sleep(max(0,1.05-(time.monotonic()-_last)))
                if not valid():
                    return "expired"
                _last=time.monotonic()
            return _post(message,dest)
        return _send_once(_client(),"private-m1:"+item["reference"],"market",text(item),deliver,
                          payload={"scope":"private_m1_copy","strategy":item["model"]},diagnostic={})
    except Exception:
        logger.warning("Cópia privada M1 indisponível. Sem reenvio.")
        return "error"


def after_group(item,outcome,clock,timely):
    if outcome=="sent" and selected(item) and destination() and clock()<END:
        threading.Thread(target=_mirror,args=(item,clock,timely),
                         name="private-m1-copy",daemon=True).start()
