"""Optional Telegram notifications for newly persisted paper-research events."""
import os
import logging
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
import requests

logger = logging.getLogger(__name__)

def enabled():
    return os.getenv("TELEGRAM_ALERTS_ENABLED","false").lower()=="true"

def send_text(message, session=None):
    token=os.getenv("TELEGRAM_BOT_TOKEN","").strip()
    chat=os.getenv("TELEGRAM_CHAT_ID","").strip()
    if not token or not chat.isdigit():
        return "not_configured"
    http=session if session is not None else requests
    try:
        response=http.post("https://api.telegram.org/bot"+token+"/sendMessage",
            json={"chat_id":chat,"text":message,"protect_content":True},timeout=(3,5),allow_redirects=False)
        if response.status_code==200 and response.json().get("ok") is True:
            return "sent"
        logger.warning("Telegram não confirmou a entrega (HTTP %s).",response.status_code)
    except Exception:
        # Never log a request exception: its URL can contain the bot token.
        logger.warning("Telegram: entrega não confirmada; monitoramento continua.")
    return "unconfirmed"

def notify_research(rows, inserted, now=None, sender=None):
    if not enabled():
        return "disabled"
    # Unique research keys are persisted before notification. If either row
    # was already present, skip. No replay after a crash or ambiguous send.
    if not isinstance(inserted,list) or len(inserted)!=2 or len(rows)!=2:
        return "duplicate_or_unconfirmed"
    keys=("provider","ativo","strategy_version","candle_time","expiration_minutes")
    def key(row):
        return tuple(datetime.fromisoformat(row[k].replace("Z","+00:00")).astimezone(timezone.utc) if k=="candle_time" else row[k] for k in keys)
    try:
        if {key(r) for r in rows}!={key(r) for r in inserted}:
            return "duplicate_or_unconfirmed"
        r=rows[0]
        observed=datetime.fromisoformat(r["observed_at"].replace("Z","+00:00"))
        current=now if now is not None else datetime.now(timezone.utc)
        if not 0 <= (current-observed).total_seconds() <= 30:
            return "expired"
        local=observed.astimezone(ZoneInfo("America/Sao_Paulo")).strftime("%d/%m %H:%M:%S")
        message=("TRADER AI PRO | Pesquisa simulada\n"
            f"Nova observação técnica registrada: {r['ativo']}\n"
            f"Horário da análise (Brasília): {local}\n"
            f"Score técnico: {float(r['score']):.0f}/100 (não é probabilidade)\n"
            "Fonte: Twelve Data | Avaliações hipotéticas 1M e 5M.\n"
            "Não é ordem nem indicação de entrada real.\n"
            "Painel: https://trader-ai-pro-v2.streamlit.app/")
        return (sender if sender is not None else send_text)(message)
    except Exception:
        logger.warning("Telegram: alerta não processado.")
        return "unconfirmed"

if __name__=="__main__":
    print("Teste Telegram:",send_text("TRADER AI PRO | Teste de conexão. Nenhuma operação foi realizada."))
