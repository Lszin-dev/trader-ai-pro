"""Bounded demo callbacks. No trade API, text-message collection or webhook takeover."""
import hmac
import os
import re
import threading
import time
from datetime import datetime,timezone,timedelta
import requests
from zoneinfo import ZoneInfo

CHOICES={"G":"GREEN","R":"RED","E":"EMPATE","N":"NAO_ENTREI"}
STATE={"listener":"off","guard":"unverified","paused":[]}


def keyboard(ref):
    def button(label,code):
        return {"text":label,"callback_data":f"m1d:{ref}:{code}"}
    return {"inline_keyboard":[[button("🟢 GREEN","G"),button("🔴 RED","R")],
                               [button("⚪ EMPATE","E"),button("NÃO ENTREI","N")]]}


BRT=ZoneInfo("America/Sao_Paulo")


def shift_start(entry):
    if entry.tzinfo is None:
        raise ValueError("Fuso obrigatório")
    local=entry.astimezone(BRT)
    return local.replace(hour=(local.hour//6)*6,minute=0,second=0,microsecond=0)


def snapshot(now):
    state=dict(STATE)
    start=shift_start(now)
    if state.get("shift_start")!=start.isoformat():
        state.update(paused=[],guard="check_on_entry",shift_start=start.isoformat(),
                     reset_at=(start+timedelta(hours=6)).isoformat())
    return state


def guard(db,entry):
    try:
        start=shift_start(entry)
        data=db.rpc("m1_demo_shift_locks_v2",{"p_entry":entry.isoformat()}).execute().data
        if not isinstance(data,list) or not all(isinstance(v,str) for v in data):
            raise ValueError()
        STATE.update(guard="ready",paused=data,shift_start=start.isoformat(),
                     reset_at=(start+timedelta(hours=6)).isoformat())
        return set(data)
    except Exception:
        STATE.update(guard="unavailable")
        return None


def handle(update,db,token,chat):
    cb=update["callback_query"]
    msg=cb.get("message") or {}
    who=cb.get("from") or {}
    uid=who.get("id")
    mid=msg.get("message_id")
    match=re.fullmatch(r"m1d:([0-9a-f]{12}):([GREN])",cb.get("data") or "")
    if (not match or str((msg.get("chat") or {}).get("id"))!=chat
        or type(mid)!=int or mid<=0 or type(uid)!=int or uid<=0
        or who.get("is_bot") is not False or type(update.get("update_id"))!=int):
        return "Resposta inválida."
    ref,code=match.groups()
    # Scoped to a single reference. No Telegram user ID or name is persisted.
    voter=hmac.digest(token.encode(),f"m1-demo|{ref}|{uid}".encode(),"sha256").hex()
    choice=CHOICES[code]
    result=db.rpc("m1_demo_vote_v1",dict(p_ref=ref,p_chat=chat,p_message=mid,p_voter=voter,
                    p_choice=choice,p_update=update["update_id"])).execute().data
    return {"early":"Aguarde o vencimento e toque novamente.",
            "expired":"Prazo de 24 horas encerrado.",
            "duplicate":"Resposta já processada.",
            "saved":"Demo registrada • "+choice.replace("NAO_ENTREI","NÃO ENTREI")
            }.get(result,"Sinal não confirmado. Tente novamente.")


def api(token,method,body):
    response=requests.post("https://api.telegram.org/bot"+token+"/"+method,
                           json=body,timeout=(3,body.get("timeout",0)+6),allow_redirects=False)
    if response.status_code!=200:
        raise RuntimeError("Telegram unavailable")
    data=response.json()
    if data.get("ok") is not True:
        raise RuntimeError("Telegram unavailable")
    return data["result"]


def process_batch(updates,handled,db,token,chat):
    """Process our callbacks behind older unrelated events, never ack past them."""
    handled.intersection_update(u["update_id"] for u in updates)
    offset=None
    shared=False
    for update in updates:
        seq=update["update_id"]
        cb=update.get("callback_query") or {}
        if not (cb.get("data") or "").startswith("m1d:"):
            shared=True
            continue
        if seq not in handled:
            answer=handle(update,db,token,chat)
            handled.add(seq)
            try:
                api(token,"answerCallbackQuery",{"callback_query_id":cb["id"],"text":answer})
            except Exception:
                pass  # Never retry a saved vote just because the toast expired.
        if not shared:
            offset=seq+1
    return offset,shared


def listen(stop,running):
    token=os.environ["TELEGRAM_BOT_TOKEN"].strip()
    chat=os.environ["TELEGRAM_CHAT_ID"].strip()
    handled=set()
    offset=None
    db=None
    while running() and datetime.now(timezone.utc)<stop+timedelta(days=1):
        try:
            if db is None:
                if api(token,"getWebhookInfo",{}).get("url"):
                    STATE["listener"]="webhook_present"
                    return
                from historico import obter_cliente
                db=obter_cliente()
                guard(db,datetime.now(timezone.utc))
            payload={"timeout":18 if STATE["listener"]=="ready" else 0,
                     "limit":100,"allowed_updates":["callback_query"]}
            if offset is not None:
                payload["offset"]=offset
            updates=api(token,"getUpdates",payload)
            offset,shared=process_batch(updates,handled,db,token,chat)
            STATE["queue_shared"]=shared
            STATE["listener"]="queue_full" if shared and len(updates)==100 else "ready"
            if shared:
                # Telegram returns pending events immediately. Avoid tight polling
                # while unrelated updates age out without being acknowledged.
                time.sleep(3 if len(updates)<100 else 30)
        except Exception:
            STATE["listener"]="retrying"
            db=None
            time.sleep(12)
    STATE["listener"]="off"


def start(stop,running):
    if (os.getenv("M1_DEMO_FEEDBACK_ENABLED","true").lower()=="true"
        and datetime.now(timezone.utc)<stop+timedelta(days=1)):
        threading.Thread(target=listen,args=(stop,running),daemon=True,name="demo-feedback").start()
