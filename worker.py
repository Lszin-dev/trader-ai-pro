"""TRADER AI PRO background monitor.

Worker de observação contínua. Ele analisa candles, aplica filtros técnicos,
acompanha confirmações consecutivas e, no modo Twelve Data, pode revalidar o
preço no próprio provedor. Isso NÃO substitui a cotação executável da corretora.
"""
from __future__ import annotations

from datetime import datetime, timezone
import logging
import os
import signal
import time
from typing import Dict, List, Optional

import pandas as pd

from data_feed import ATIVOS, get_market_data
from entry_validation import validate_entry_quote
from indicators import calculate_indicators
from market_guard import forex_market_status
from iq_digital_sessions import market_status as digital_status, can_schedule, forex_session_status, can_schedule_forex
import m1_demo
import m1_feedback
from telegram_market import poll_market_notices
from calendar_admin_notices import poll_calendar_admin
from forex_paper import STATE as FOREX_STATE, settle_and_notify as settle_forex, observe_forex
from monitor_state import salvar_estado_monitoramento
from strategy import analyze_market
from reliability import advance_confirmation, closed_five_minute, validate_ohlc, should_revalidate
from quota_budget import DailyBudget, adaptive_scan_interval
from quote_timing import wait_for_fresh_quote
from research import create_trials, record_trials, settle_pending
from exhaustion_lab import record_with_context
from shadow_research import observe_profiles, register_profiles
from telegram_results import record_signal_receipt, poll_results_and_daily
from digital_publication_guard import digital_publication_enabled, digital_publication_state
from telegram_alerts import note_prealert_status, expire_prealerts, notify_prealert, notify_group_events, discover_group, group_configured, enabled as telegram_enabled, send_text


LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()
DATA_PROVIDER = os.getenv("DATA_PROVIDER", "auto").strip().lower()
HAS_OTCHARTS = bool(os.getenv("OTCHARTS_API_KEY"))
HAS_TWELVE_DATA = bool(os.getenv("TWELVE_DATA_API_KEY"))
if DATA_PROVIDER == "auto":
    ACTIVE_PROVIDER = "otcharts" if HAS_OTCHARTS else ("twelvedata" if HAS_TWELVE_DATA else "yahoo")
else:
    ACTIVE_PROVIDER = DATA_PROVIDER

if ACTIVE_PROVIDER not in {"otcharts", "twelvedata", "yahoo"}:
    raise ValueError("DATA_PROVIDER deve ser auto, otcharts, twelvedata ou yahoo.")
if ACTIVE_PROVIDER == "otcharts" and not HAS_OTCHARTS:
    raise RuntimeError("DATA_PROVIDER=otcharts exige OTCHARTS_API_KEY.")
if ACTIVE_PROVIDER == "twelvedata" and not HAS_TWELVE_DATA:
    raise RuntimeError("DATA_PROVIDER=twelvedata exige TWELVE_DATA_API_KEY.")

DEFAULT_INTERVAL = "120" if ACTIVE_PROVIDER == "twelvedata" else ("65" if ACTIVE_PROVIDER == "otcharts" else "60")
SCAN_INTERVAL_SECONDS = max(120 if ACTIVE_PROVIDER == "twelvedata" else 60, int(os.getenv("SCAN_INTERVAL_SECONDS", DEFAULT_INTERVAL)))
LAST_SCHEDULED_INTERVAL_SECONDS = SCAN_INTERVAL_SECONDS
WORKER_REVISION = "2026-12-22-m1-delivery-v27.1"
_TELEGRAM_DISCOVERED = False
STREAM_ENABLED = os.getenv("TWELVE_DATA_STREAM_ENABLED", "true").lower() == "true"
_STREAM = None
ADAPTIVE_SCAN_ENABLED = os.getenv("ADAPTIVE_SCAN_ENABLED", "true").lower() == "true"
MIN_CANDIDATE_CONFIRMATIONS = max(2, int(os.getenv("MIN_CANDIDATE_CONFIRMATIONS", "2")))
REVALIDATION_COOLDOWN_SECONDS = max(300, int(os.getenv("REVALIDATION_COOLDOWN_SECONDS", "600")))
USAGE_CHECK_INTERVAL_SECONDS = max(900, int(os.getenv("USAGE_CHECK_INTERVAL_SECONDS", "900")))
_DAILY_BUDGET = DailyBudget(min(750, int(os.getenv("DAILY_CREDIT_BUDGET", "750"))))
OTCHARTS_VENUE = os.getenv("OTCHARTS_VENUE", "iq").strip().lower()
OTCHARTS_MAX_SYMBOLS = max(1, int(os.getenv("OTCHARTS_MAX_SYMBOLS", "5")))
OTCHARTS_SYMBOLS = [item.strip() for item in os.getenv("OTCHARTS_SYMBOLS", "").split(",") if item.strip()]
TWELVE_DATA_SYMBOLS = [
    item.strip()
    for item in os.getenv("TWELVE_DATA_SYMBOLS", "EUR/USD").split(",")
    if item.strip()
][:1]
CATALOG_REFRESH_SECONDS = 900

RESEARCH_ENABLED = os.getenv("RESEARCH_ENABLED", "false").lower() == "true"

RUNNING = True
_SYMBOL_CACHE: List[str] = []
_SYMBOL_CACHE_AT = 0.0
_CANDIDATE_STATE: Dict[str, Dict[str, object]] = {}
_SHADOW_STATES = {}
_REVALIDATION_CACHE: Dict[str, Dict[str, object]] = {}
_USAGE_SNAPSHOT: Dict[str, object] = {}
_USAGE_CHECKED_AT = 0.0
_USAGE_DAY = None

logging.basicConfig(
    level=LOG_LEVEL,
    format="%(asctime)s %(levelname)s %(name)s - %(message)s",
    datefmt="%Y-%m-%dT%H:%M:%SZ",
)
logger = logging.getLogger("trader_ai_pro.worker")


def _stop_worker(signum, _frame):
    global RUNNING
    logger.info("Sinal de encerramento recebido (%s). Finalizando ciclo.", signum)
    RUNNING = False


def _resample_5m(data_1m: pd.DataFrame) -> pd.DataFrame:
    return closed_five_minute(data_1m)


def _get_otcharts_symbols(feed) -> List[str]:
    global _SYMBOL_CACHE, _SYMBOL_CACHE_AT
    if OTCHARTS_SYMBOLS:
        return OTCHARTS_SYMBOLS[:OTCHARTS_MAX_SYMBOLS]
    now = time.monotonic()
    if not _SYMBOL_CACHE or now - _SYMBOL_CACHE_AT >= CATALOG_REFRESH_SECONDS:
        catalogue = feed.list_symbols(OTCHARTS_VENUE)
        _SYMBOL_CACHE = [item["symbol"] for item in catalogue if item.get("open") is not False][:OTCHARTS_MAX_SYMBOLS]
        _SYMBOL_CACHE_AT = now
        logger.info("Catálogo %s atualizado: %s instrumento(s).", OTCHARTS_VENUE, len(_SYMBOL_CACHE))
    return list(_SYMBOL_CACHE)


def _recent_prices(data_1m: pd.DataFrame, limit: int = 60) -> List[Dict[str, object]]:
    points = []
    for stamp, value in data_1m["close"].tail(limit).items():
        points.append({"time": pd.Timestamp(stamp).isoformat(), "close": float(value)})
    return points


def _persist_state(provider: str, result: Dict[str, object], data_1m=None) -> None:
    try:
        latest_data = None
        details = {"modo": "OBSERVACAO", "worker_revision": WORKER_REVISION}
        details.update(result.get("details") or {})
        if str(result.get("asset"))=="_WORKER" and provider=="twelvedata":
            from learning_lab import REPORT
            details["learning_lab"]=REPORT
            from calendar_health import calendar_health
            details["calendar_health"]=calendar_health()
            details["m5_study"]="m5_continuation_v1"
            try:
                from m1_private import status as private_status
                details["private_m1"]=private_status(m1_demo.utc())
            except Exception:
                details["private_m1"]={"configured":False}
        if provider=="twelvedata":
            details["digital_session"]=digital_status()
            details["forex_session"]=forex_session_status()
            details["forex_signals_allowed"]=bool(can_schedule_forex() and result.get("status")=="observed" and not details.get("quota_guard") and data_1m is not None and not data_1m.empty)
            details["digital_publication"]=digital_publication_state()
            details["m1_demo"]={"feedback":m1_feedback.snapshot(m1_demo.utc()),
                                "result_format":"demo_comparison_v3",
                                "auto_results":m1_demo.automatic_results(),"armed":m1_demo.armed(), "open":m1_demo.active(m1_demo.utc()) and can_schedule(),
                                "until":m1_demo.STOP.isoformat(), "mode":"M1_ONLY", "separate_models":True, "quality_hold":m1_demo.QUALITY_HOLD, "broker_verified":False}
            details["new_signals_allowed"]=bool(digital_publication_enabled() and can_schedule() and result.get("status")=="observed" and not details.get("quota_guard") and details.get("market_open") is not False)
        if data_1m is not None and not data_1m.empty:
            latest_data = data_1m.index[-1] + pd.Timedelta(minutes=1)
            now = pd.Timestamp.now(tz="UTC")
            details.update({
                "last_close": float(data_1m["close"].iloc[-1]),
                "feed_lag_seconds": round(max(0.0, (now - latest_data).total_seconds()), 1),
                "recent_prices": _recent_prices(data_1m),
            })
        salvar_estado_monitoramento(
            provider=provider,
            ativo=str(result.get("asset", "UNKNOWN")),
            status=str(result.get("status", "error")),
            sinal_candidato=str(result.get("signal", "AGUARDAR")),
            motivo=str(result.get("reason", "")),
            ultimo_dado=latest_data,
            detalhes=details,
        )
    except Exception as exc:
        logger.error("Não foi possível atualizar o estado compartilhado do monitor: %s", exc)


def _analyze_frames(asset_key: str, data_1m: pd.DataFrame) -> Dict[str, object]:
    data_5m = _resample_5m(data_1m)
    if len(data_5m) < 30:
        raise ValueError("Histórico 5M insuficiente após agregar candles 1M fechados.")

    analysis = analyze_market(calculate_indicators(data_1m), calculate_indicators(data_5m))
    signal_value = str(analysis.get("signal", "AGUARDAR"))
    reason = str(analysis.get("reason", ""))
    details = {
        "technical_score": float(analysis.get("score", 0.0)),
        "quality": analysis.get("quality", "AGUARDAR"),
        "metrics": analysis.get("metrics", {}),
        "checks": analysis.get("checks", {}),
        "direction_diagnostics": analysis.get("direction_diagnostics", {}),
    }
    if signal_value in ("CALL", "PUT"):
        logger.warning("%s candidato=%s; ainda não é entrada executável. %s", asset_key, signal_value, reason)
    else:
        logger.info("%s: sem confirmação. %s", asset_key, reason)
    return {"asset": asset_key, "status": "observed", "signal": signal_value, "reason": reason, "details": details}


def _update_candidate_streak(asset: str, signal_value: str, candle_time=None):
    state, advanced = advance_confirmation(
        _CANDIDATE_STATE.get(asset), signal_value, candle_time,
        max_gap_seconds=LAST_SCHEDULED_INTERVAL_SECONDS + 60,
    )
    if state is None:
        _CANDIDATE_STATE.pop(asset, None)
        return 0, False
    _CANDIDATE_STATE[asset] = state
    return state["count"], advanced


def _revalidate_twelvedata(feed, symbol: str, asset_key: str) -> Dict[str, object]:
    now_mono = time.monotonic()
    if _STREAM is not None and _STREAM.symbol == symbol.upper():
        stream_quote = _STREAM.current()
        if stream_quote is not None:
            return stream_quote
    cached = _REVALIDATION_CACHE.get(asset_key)
    cooldown = REVALIDATION_COOLDOWN_SECONDS if cached and cached["payload"].get("valid") else min(120, REVALIDATION_COOLDOWN_SECONDS)
    if cached and now_mono - float(cached["checked_mono"]) < cooldown:
        return {
            "valid": False,
            "provider": "twelvedata",
            "state": "cooldown",
            "reason": "Revalidação recente já utilizada; aguardando novo ciclo permitido para não reutilizar cotação antiga.",
            "checked_at": cached["payload"].get("checked_at"),
            "cached": True,
            "broker_confirmed": False,
        }

    checked_at = datetime.now(timezone.utc).isoformat()
    if not _DAILY_BUDGET.reserve():
        return {"valid": False, "state": "quota_guard", "reason": "Orçamento diário de leituras atingido.", "broker_confirmed": False}
    try:
        quote = feed.get_exchange_rate(symbol=symbol, max_age_seconds=15)
        validation = validate_entry_quote(
            quote["price"], quote["timestamp"], max_age_seconds=15
        )
        payload = {
            "valid": bool(validation["valid"]),
            "provider": "twelvedata",
            "transport": "rest",
            "state": "current",
            "price": validation.get("price"),
            "quote_timestamp": validation.get("entry_timestamp"),
            "quote_age_seconds": quote.get("age_seconds"),
            "reason": validation.get("reason"),
            "checked_at": checked_at,
            "cached": False,
            "broker_confirmed": False,
        }
    except Exception as exc:
        payload = {
            "valid": False,
            "provider": "twelvedata",
            "state": "failed",
            "reason": f"Revalidação no provedor falhou: {exc}",
            "checked_at": checked_at,
            "cached": False,
            "broker_confirmed": False,
        }

    _REVALIDATION_CACHE[asset_key] = {"checked_mono": now_mono, "payload": payload}
    return payload


def _refresh_usage(feed) -> Dict[str, object]:
    global _USAGE_SNAPSHOT, _USAGE_CHECKED_AT, _USAGE_DAY
    now_mono = time.monotonic()
    day = datetime.now(timezone.utc).date()
    if day != _USAGE_DAY:
        _USAGE_SNAPSHOT = {}
        _USAGE_CHECKED_AT = 0.0
        _USAGE_DAY = day
    if _USAGE_CHECKED_AT and now_mono - _USAGE_CHECKED_AT < USAGE_CHECK_INTERVAL_SECONDS:
        return dict(_USAGE_SNAPSHOT)
    _USAGE_CHECKED_AT = now_mono
    if not _DAILY_BUDGET.reserve():
        return dict(_USAGE_SNAPSHOT)
    try:
        _USAGE_SNAPSHOT = feed.get_usage()
        _DAILY_BUDGET.sync(_USAGE_SNAPSHOT)
    except Exception as exc:
        logger.warning("Não foi possível consultar cota Twelve Data: %s", exc)
    return dict(_USAGE_SNAPSHOT)


def _quota_near_limit(usage: Dict[str, object]) -> bool:
    try:
        daily = usage.get("daily_usage")
        limit = usage.get("plan_daily_limit")
        if daily is None or limit in (None, 0):
            return False
        return float(daily) / float(limit) >= 0.97
    except (TypeError, ValueError, ZeroDivisionError):
        return False


def scan_otcharts_symbol(feed, symbol: str) -> Dict[str, object]:
    asset_key = f"{OTCHARTS_VENUE.upper()}:{symbol}"
    try:
        data_1m = feed.get_candles(OTCHARTS_VENUE, symbol, timeframe_seconds=60, limit=1000, max_age_seconds=90)
        outcome = _analyze_frames(asset_key, data_1m)
        outcome["evaluated"] = 0  # observation-only: preserve legacy history
        outcome["details"]["candidate_confirmations"] = _update_candidate_streak(asset_key, outcome["signal"], data_1m.index[-1])[0]
        outcome["details"]["required_confirmations"] = MIN_CANDIDATE_CONFIRMATIONS
        _persist_state("otcharts", outcome, data_1m)
        return outcome
    except Exception as exc:
        logger.warning("%s: monitoramento indisponível: %s", asset_key, exc)
        outcome = {"asset": asset_key, "status": "error", "signal": "AGUARDAR", "evaluated": 0, "reason": str(exc), "details": {}}
        _update_candidate_streak(asset_key, "AGUARDAR")
        _persist_state("otcharts", outcome)
        return outcome


def scan_twelvedata_symbol(feed, symbol: str) -> Dict[str, object]:
    asset_key = f"FOREX:{symbol.replace('/', '')}"
    try:
        if not _DAILY_BUDGET.reserve():
            _update_candidate_streak(asset_key, "AGUARDAR")
            outcome = {"asset": asset_key, "status": "observed", "signal": "AGUARDAR", "reason": "Orçamento diário de leituras atingido.", "details": {"quota_guard": True}}
            _persist_state("twelvedata", outcome)
            return outcome
        # Align the next confirmation cycle to an actual fresh WebSocket quote.
        # Wait before fetching candles so technical analysis is not reused after waiting.
        alignment = {"state":"not_needed","wait_seconds":0}
        relevant_states = [_CANDIDATE_STATE.get(asset_key)] + [
            state for (asset, _), state in _SHADOW_STATES.items() if asset == asset_key]
        relevant_states.append(FOREX_STATE.get(asset_key))
        pending = any(state and not state.get("revalidated") and int(state.get("count",0)) > 0
                      for state in relevant_states)
        if pending and _STREAM is not None and _STREAM.symbol == symbol.upper():
            # Isolated timing trial. Same scheduled read and original quote age limits.
            trial = (RESEARCH_ENABLED and symbol.upper() == "EUR/USD" and
                     os.getenv("EURUSD_PHASE_TRIAL", "false").lower() == "true")
            options = {"earliest_second": 6} if trial else {}
            alignment = wait_for_fresh_quote(_STREAM,stop_requested=lambda:not RUNNING, **options)
            if trial:
                alignment = dict(alignment, trial_min_second=6)
            logger.info("Sincronização da confirmação: %s", alignment)
        if not RUNNING:
            return {"asset":asset_key,"status":"observed","signal":"AGUARDAR","reason":"Encerramento solicitado.","details":{}}
        from candle_age_audit import record as record_bar_age
        fetch_started = datetime.now(timezone.utc)
        data_1m = feed.get_candles(symbol=symbol, interval="1min", outputsize=250, max_age_seconds=150)
        fetch_returned = datetime.now(timezone.utc)
        research_details = {"enabled": RESEARCH_ENABLED,"quote_alignment":alignment}
        telegram_events = []
        if RESEARCH_ENABLED:
            try:
                research_details["settled"] = settle_pending("twelvedata", asset_key, data_1m)
            except Exception:
                logger.exception("Falha ao avaliar pesquisa; monitoramento continua.")
                research_details["error"] = "Falha na avaliação da pesquisa."
        if RESEARCH_ENABLED:
            try:
                research_details["forex_settled"]=settle_forex(asset_key,data_1m)
            except Exception:
                logger.warning("Forex: avaliação experimental indisponível.")
        # Settlement remains independent of the broker schedule. New research and
        # notifications require a valid window, including both future expirations.
        if not can_schedule():
            _CANDIDATE_STATE.clear()
            _SHADOW_STATES.clear()
            if not can_schedule_forex():
                FOREX_STATE.clear()
            _REVALIDATION_CACHE.clear()
            session = digital_status()
            reason = session["reason"] if not session["open"] else "Próximo vencimento M5 não cabe na sessão cadastrada."
            outcome = {"asset":asset_key,"status":"observed","signal":"AGUARDAR",
                       "reason":reason,"details":{"market_open":False,"digital_session":session,"research":research_details}}
            if RESEARCH_ENABLED and can_schedule_forex():
                try:
                    analysis=_analyze_frames(asset_key,data_1m)
                    forex_quote=_STREAM.current() if _STREAM is not None and _STREAM.symbol==symbol.upper() else None
                    research_details["forex_audit"]={}
                    research_details["forex_state"]=observe_forex(asset_key,data_1m,
                        analysis["details"].get("direction_diagnostics") or {},forex_quote,LAST_SCHEDULED_INTERVAL_SECONDS+60,
                        audit=research_details["forex_audit"])
                except Exception:
                    research_details["forex_state"]="error"
                    logger.warning("Forex: pesquisa experimental indisponível.")
            research_details["bar_age_v1"] = record_bar_age(
                data_1m, fetch_started, fetch_returned, datetime.now(timezone.utc), "digital_paused")
            _persist_state("twelvedata",outcome,data_1m)
            if RESEARCH_ENABLED and os.getenv("LAB_HORIZONS_ENABLED","true").lower()=="true":
                try:
                    from expiry_lab import run_lab_cycle
                    run_lab_cycle(asset_key,data_1m,[],{},samples=_STREAM.audit_samples() if _STREAM is not None and _STREAM.symbol==symbol.upper() else ())
                except Exception:
                    logger.warning("Laboratório: avaliação pendente indisponível.")
            return outcome
        outcome = _analyze_frames(asset_key, data_1m)
        research_details["bar_age_v1"] = record_bar_age(
            data_1m, fetch_started, fetch_returned, datetime.now(timezone.utc), "analysis_complete")
        streak, advanced = _update_candidate_streak(asset_key, outcome["signal"], data_1m.index[-1])
        outcome["details"]["candidate_confirmations"] = streak
        outcome["details"]["required_confirmations"] = MIN_CANDIDATE_CONFIRMATIONS

        if outcome["signal"] in ("CALL", "PUT"):
            if should_revalidate(_CANDIDATE_STATE.get(asset_key), advanced, MIN_CANDIDATE_CONFIRMATIONS):
                revalidation = _revalidate_twelvedata(feed, symbol, asset_key)
                outcome["details"]["provider_revalidation"] = revalidation
                if revalidation.get("valid") and not RESEARCH_ENABLED:
                    _CANDIDATE_STATE[asset_key]["revalidated"] = True
                if revalidation.get("valid") and RESEARCH_ENABLED:
                    try:
                        observed = datetime.now(timezone.utc)
                        if (validate_entry_quote(revalidation["price"], revalidation["quote_timestamp"], now=observed, max_age_seconds=15)["valid"]
                            and 0 <= (pd.Timestamp(observed) - (data_1m.index[-1] + pd.Timedelta(minutes=1))).total_seconds() <= 150):
                            rows = create_trials("twelvedata", asset_key, data_1m.index[-1], observed, outcome["signal"],
                                outcome["details"]["technical_score"], {"metrics": outcome["details"]["metrics"], "checks": outcome["details"]["checks"], "confirmations": streak})
                            inserted = record_with_context(rows, data_1m, record_trials).data or [] if can_schedule(observed,rows[0]["entry_at"]) and can_schedule(entry=rows[0]["entry_at"]) else []
                            research_details["recorded"] = bool(inserted)
                            if len(inserted) == 2:
                                _CANDIDATE_STATE[asset_key]["revalidated"] = True
                                research_details["event_at"] = observed.isoformat()
                                telegram_events.append({"asset":asset_key,"profile":"conservador",
                                    "direction":outcome["signal"],"event_at":observed.isoformat(),
                                    "entry_at":rows[0]["entry_at"]})
                    except Exception:
                        logger.exception("Falha ao registrar pesquisa; monitoramento continua.")
                        research_details["error"] = "Falha no registro da pesquisa."
                if revalidation.get("valid"):
                    outcome["reason"] += " Revalidado neste ciclo no provedor; a cotação da corretora ainda precisa coincidir no instante da entrada."
                else:
                    outcome["reason"] += " Candidato bloqueado porque não houve uma revalidação atual válida."
            elif streak >= MIN_CANDIDATE_CONFIRMATIONS:
                outcome["details"]["provider_revalidation"] = {
                    "valid": False,
                    "provider": "twelvedata",
                    "state": "persistent_candidate",
                    "broker_confirmed": False,
                    "reason": "O mesmo candidato continuou ativo; nenhuma cotação antiga é reutilizada como nova entrada.",
                }
                outcome["reason"] += " Candidato persistente; aguardando o setup resetar antes de considerar um novo gatilho."
            else:
                outcome["reason"] += f" Aguardando confirmação consecutiva {streak}/{MIN_CANDIDATE_CONFIRMATIONS}."

        if RESEARCH_ENABLED:
            try:
                diagnostics = outcome["details"].get("direction_diagnostics") or {}
                profiles = observe_profiles(_SHADOW_STATES, asset_key, diagnostics, data_1m.index[-1],
                                            LAST_SCHEDULED_INTERVAL_SECONDS + 60, MIN_CANDIDATE_CONFIRMATIONS)
                research_details["experimental_profiles"] = profiles
                if any(item["ready"] for item in profiles.values()):
                    quote = outcome["details"].get("provider_revalidation") or {}
                    # A persistent primary candidate is not a quote attempt for this cycle.
                    if quote.get("state") == "persistent_candidate":
                        quote = {}
                    # Refresh from WebSocket if available; never reuse an expired quote.
                    if _STREAM is not None and _STREAM.symbol == symbol.upper():
                        fresh_quote = _STREAM.current()
                        if fresh_quote is not None:
                            quote = fresh_quote
                    # Separate experimental cooldown; main strategy keeps priority.
                    # Reserve headroom and avoid another request on a main quote attempt.
                    if not quote and ((_STREAM is not None and _STREAM.current() is not None) or
                                      _DAILY_BUDGET.snapshot()["estimated_credits"] + 12 < _DAILY_BUDGET.snapshot()["budget_limit"]):
                        quote = _revalidate_twelvedata(feed, symbol, asset_key + ":shadow")
                    shadow_now = datetime.now(timezone.utc)
                    events = register_profiles(_SHADOW_STATES, asset_key, profiles, diagnostics,
                                               data_1m.index[-1], quote, now=shadow_now,
                                               recorder=lambda batch: record_with_context(
                                                   batch, data_1m, record_trials)
                                               ) if can_schedule(shadow_now) else []
                    if events:
                        research_details["experimental_events"] = events
                        telegram_events.extend(dict(item, asset=asset_key) for item in events)
                    research_details["experimental_quote_state"] = quote.get("state", "not_requested")
                    research_details["experimental_quote_reason"] = quote.get("reason")
            except Exception:
                logger.exception("Falha na pesquisa experimental; estratégia principal preservada.")
                research_details["experimental_error"] = "Falha na pesquisa paralela."
        if _STREAM is not None:
            research_details["stream"] = _STREAM.snapshot()
            # Measurement only; no additional market requests or decision feedback.
            if _STREAM.symbol == symbol.upper() and symbol.upper()=="EUR/USD":
                try:
                    from source_integrity import compare_minute_samples
                    research_details["source_integrity"] = compare_minute_samples(_STREAM.audit_samples(),data_1m)
                except Exception:
                    research_details["source_integrity"] = {"state":"unavailable","broker_verified":False}
        outcome["details"]["research"] = research_details
        telegram_events = [event for event in telegram_events if can_schedule(entry=event["entry_at"])]
        publication = digital_publication_state()
        research_details["digital_publication"] = publication
        demo_window=m1_demo.START <= m1_demo.utc() < m1_demo.STOP
        if demo_window or not publication["publication_enabled"]:
            outcome["signal"] = "AGUARDAR"
            outcome["reason"] += (" Piloto M1 demo separado." if demo_window and m1_demo.armed() else " Pesquisa Digital ativa; novos alertas suspensos durante validação.")
        if not demo_window and telegram_events and publication["publication_enabled"]:
            delivery = notify_group_events(telegram_events, receipt=record_signal_receipt)
            logger.info("Telegram: %s; observações novas=%s.", delivery, len(telegram_events))
        # Preview is independent, after confirmed notifications and persistence.
        # No additional market requests or changes to research criteria.
        if not demo_window and RESEARCH_ENABLED and publication["publication_enabled"]:
            candidates = dict(research_details.get("experimental_profiles") or {})
            candidates["conservador"] = {"candidate": outcome["signal"], "confirmations": streak}
            note_prealert_status(asset_key, candidates, MIN_CANDIDATE_CONFIRMATIONS,
                                 outcome["details"].get("provider_revalidation") or {},
                                 research_details.get("experimental_quote_state"))
            preview = notify_prealert(asset_key, candidates, telegram_events,
                                     MIN_CANDIDATE_CONFIRMATIONS,
                                     (data_1m.index[-1] + pd.Timedelta(minutes=1)).to_pydatetime()) if can_schedule() else "no_preview"
            if preview not in ("no_preview","disabled"):
                logger.info("Telegram pré-alerta: %s", preview)
        if RESEARCH_ENABLED and can_schedule_forex():
            try:
                forex_quote=_STREAM.current() if _STREAM is not None and _STREAM.symbol==symbol.upper() else None
                research_details["forex_audit"]={}
                research_details["forex_state"]=observe_forex(asset_key,data_1m,
                    outcome["details"].get("direction_diagnostics") or {},forex_quote,LAST_SCHEDULED_INTERVAL_SECONDS+60,
                    audit=research_details["forex_audit"])
                logger.info("Forex pesquisa: %s",research_details["forex_state"])
            except Exception:
                research_details["forex_state"]="error"
                logger.warning("Forex: pesquisa experimental indisponível; Digital preservado.")
        else:
            research_details["forex_state"]="paused"
        # Persist after Forex research so the audit is visible in the same cycle.
        _persist_state("twelvedata", outcome, data_1m)
        # Isolated experiment, after all official messages; never feeds back into strategy.
        if RESEARCH_ENABLED and os.getenv("LAB_HORIZONS_ENABLED","true").lower()=="true":
            independent_inserts=[]
            try:
                from expiry_lab import run_lab_cycle
                lab_quote = _STREAM.current() if _STREAM is not None and _STREAM.symbol == symbol.upper() else None
                lab = run_lab_cycle(asset_key,data_1m,telegram_events,
                                    outcome["details"].get("direction_diagnostics") or {},quote=lab_quote, independent_inserts=independent_inserts,
                                    samples=_STREAM.audit_samples() if _STREAM is not None and _STREAM.symbol == symbol.upper() else ())
                logger.info("Laboratório M1/M5: %s",lab)
                if lab.get("independent_failed"):
                    logger.warning("Horizonte indisponível. Outros modelos preservados.")
            except Exception:
                logger.warning("Laboratório indisponível. Só serão usados registros confirmados.")
            if demo_window and RUNNING:
                try:
                    delivery=m1_demo.publish(telegram_events, independent_inserts,
                                             bar_open=data_1m.index[-1])
                    logger.info("M1 demo por modelo: %s",delivery)
                except Exception:
                    logger.warning("M1 demo indisponível; sem reenvio.")
        return outcome
    except Exception as exc:
        logger.warning("%s: monitoramento indisponível: %s", asset_key, exc)
        outcome = {"asset": asset_key, "status": "error", "signal": "AGUARDAR", "reason": str(exc), "details": {}}
        _update_candidate_streak(asset_key, "AGUARDAR")
        _persist_state("twelvedata", outcome)
        return outcome


def scan_yahoo_asset(asset: str) -> Dict[str, object]:
    try:
        data_1m = get_market_data(asset, 1)
        data_5m = get_market_data(asset, 5)
        validate_ohlc(data_1m)
        validate_ohlc(data_5m)
        evaluated = 0  # observation-only: preserve legacy history
        analysis = analyze_market(calculate_indicators(data_1m), calculate_indicators(data_5m))
        signal_value = str(analysis.get("signal", "AGUARDAR"))
        details = {
            "technical_score": float(analysis.get("score", 0.0)),
            "quality": analysis.get("quality", "AGUARDAR"),
            "metrics": analysis.get("metrics", {}),
            "checks": analysis.get("checks", {}),
            "candidate_confirmations": _update_candidate_streak(asset, signal_value, data_1m.index[-1])[0],
            "required_confirmations": MIN_CANDIDATE_CONFIRMATIONS,
        }
        outcome = {"asset": asset, "status": "observed", "signal": signal_value, "evaluated": evaluated, "reason": analysis.get("reason", ""), "details": details}
        _persist_state("yahoo", outcome, data_1m)
        return outcome
    except Exception as exc:
        logger.warning("%s: monitoramento indisponível: %s", asset, exc)
        outcome = {"asset": asset, "status": "error", "signal": "AGUARDAR", "evaluated": 0, "reason": str(exc), "details": {}}
        _update_candidate_streak(asset, "AGUARDAR")
        _persist_state("yahoo", outcome)
        return outcome


def _closed_market_cycle(totals: Dict[str, int], market: Dict[str, object]) -> None:
    _CANDIDATE_STATE.clear()
    _SHADOW_STATES.clear()
    FOREX_STATE.clear()
    _REVALIDATION_CACHE.clear()
    for symbol in TWELVE_DATA_SYMBOLS:
        asset_key = f"FOREX:{symbol.replace('/', '')}"
        outcome = {
            "asset": asset_key,
            "status": "observed",
            "signal": "AGUARDAR",
            "reason": market["reason"],
            "details": {"market_open": False, "market": market},
        }
        _update_candidate_streak(asset_key, "AGUARDAR")
        _persist_state("twelvedata", outcome)
        totals["assets"] += 1
        totals["observed"] += 1


def run_cycle() -> Dict[str, int]:
    started = time.monotonic()
    totals = {"assets": 0, "observed": 0, "errors": 0, "evaluated": 0}
    worker_details: Dict[str, object] = {}
    _persist_state(ACTIVE_PROVIDER, {"asset": "_WORKER", "status": "running", "signal": "AGUARDAR", "reason": "Ciclo de monitoramento iniciado.", "details": {}})

    try:
        if ACTIVE_PROVIDER == "otcharts":
            from otcharts_feed import OTChartsFeed
            feed = OTChartsFeed()
            for symbol in _get_otcharts_symbols(feed):
                if not RUNNING:
                    break
                result = scan_otcharts_symbol(feed, symbol)
                totals["assets"] += 1
                totals["evaluated"] += int(result.get("evaluated", 0))
                totals["observed" if result["status"] == "observed" else "errors"] += 1

        elif ACTIVE_PROVIDER == "twelvedata":
            market = forex_market_status()
            worker_details["market"] = market
            if not market["open"]:
                _closed_market_cycle(totals, market)
            else:
                from twelvedata_feed import TwelveDataFeed
                feed = TwelveDataFeed()
                usage = _refresh_usage(feed)
                if usage:
                    worker_details["api_usage"] = usage
                if _quota_near_limit(usage):
                    reason = "Cota diária da Twelve Data próxima do limite; leituras pausadas para preservar o plano."
                    for symbol in TWELVE_DATA_SYMBOLS:
                        asset_key = f"FOREX:{symbol.replace('/', '')}"
                        _update_candidate_streak(asset_key, "AGUARDAR")
                        outcome = {"asset": asset_key, "status": "observed", "signal": "AGUARDAR", "reason": reason, "details": {"api_usage": usage, "quota_guard": True}}
                        _persist_state("twelvedata", outcome)
                        totals["assets"] += 1
                        totals["observed"] += 1
                else:
                    for symbol in TWELVE_DATA_SYMBOLS:
                        if not RUNNING:
                            break
                        result = scan_twelvedata_symbol(feed, symbol)
                        totals["assets"] += 1
                        totals["observed" if result["status"] == "observed" else "errors"] += 1

        else:
            for asset in ATIVOS:
                if not RUNNING:
                    break
                result = scan_yahoo_asset(asset)
                totals["assets"] += 1
                totals["evaluated"] += int(result.get("evaluated", 0))
                totals["observed" if result["status"] == "observed" else "errors"] += 1

    except Exception as exc:
        duration = round(time.monotonic() - started, 2)
        worker_details.update({"cycle_duration_seconds": duration, "totals": totals, "credit_budget": _DAILY_BUDGET.snapshot() if ACTIVE_PROVIDER == "twelvedata" else {}})
        _persist_state(ACTIVE_PROVIDER, {"asset": "_WORKER", "status": "error", "signal": "AGUARDAR", "reason": f"Falha no ciclo: {exc}", "details": worker_details})
        raise

    duration = round(time.monotonic() - started, 2)
    worker_details.update({"cycle_duration_seconds": duration, "totals": totals, "credit_budget": _DAILY_BUDGET.snapshot() if ACTIVE_PROVIDER == "twelvedata" else {}})
    if _STREAM is not None:
        worker_details["stream"] = _STREAM.snapshot()
    logger.info("Ciclo concluído: %s (%.2fs)", totals, duration)
    _persist_state(ACTIVE_PROVIDER, {"asset": "_WORKER", "status": "observed", "signal": "AGUARDAR", "reason": f"Ciclo concluído: {totals}", "details": worker_details})
    return totals


def _reset_session_confirmations():
    if ACTIVE_PROVIDER=="twelvedata" and not can_schedule():
        _CANDIDATE_STATE.clear()
        _SHADOW_STATES.clear()
        _REVALIDATION_CACHE.clear()
    if ACTIVE_PROVIDER=="twelvedata" and not can_schedule_forex():
        FOREX_STATE.clear()


def main():
    global LAST_SCHEDULED_INTERVAL_SECONDS, _STREAM, _TELEGRAM_DISCOVERED
    signal.signal(signal.SIGTERM, _stop_worker)
    signal.signal(signal.SIGINT, _stop_worker)
    logger.info("TRADER AI PRO monitor iniciado; fonte=%s intervalo=%ss modo=OBSERVAÇÃO", ACTIVE_PROVIDER, SCAN_INTERVAL_SECONDS)
    if ACTIVE_PROVIDER == "twelvedata":
        logger.info(
            "Twelve Data: símbolos=%s; confirmação=%sx; revalidação do provedor com cooldown=%ss.",
            TWELVE_DATA_SYMBOLS, MIN_CANDIDATE_CONFIRMATIONS, REVALIDATION_COOLDOWN_SECONDS,
        )
    if ACTIVE_PROVIDER == "twelvedata" and STREAM_ENABLED and TWELVE_DATA_SYMBOLS:
        from quote_stream import QuoteStream
        _STREAM = QuoteStream(os.environ["TWELVE_DATA_API_KEY"], TWELVE_DATA_SYMBOLS[0])
        _STREAM.start()
    if telegram_enabled() and group_configured() and os.getenv("TELEGRAM_TEST_ON_START","false").lower()=="true":
        logger.info("Telegram teste: %s",send_text("🔔 TRADER AI PRO | Teste de notificação. Nenhuma operação realizada."))
    if ACTIVE_PROVIDER=="twelvedata" and m1_demo.configured():
        m1_feedback.start(m1_demo.STOP,lambda: RUNNING)
    while RUNNING:
        _reset_session_confirmations()
        if ACTIVE_PROVIDER == "twelvedata":
            poll_market_notices()
            poll_calendar_admin()
        expiry = expire_prealerts(force=ACTIVE_PROVIDER=="twelvedata" and not can_schedule())
        if expiry not in ("no_expired","disabled_or_unconfigured"):
            logger.info("Telegram encerramento: %s", expiry)
        started = time.monotonic()
        if not _TELEGRAM_DISCOVERED and not group_configured():
            found = discover_group()
            if found:
                logger.info("Telegram: grupo identificado; configure TELEGRAM_CHAT_ID=%s",found)
                _TELEGRAM_DISCOVERED = True
        next_interval = SCAN_INTERVAL_SECONDS
        try:
            totals = run_cycle()
            if RESEARCH_ENABLED and ACTIVE_PROVIDER == "twelvedata":
                poll_results_and_daily()
                try:
                    m1_demo.poll()
                except Exception:
                    logger.warning("Resultados M1 demo temporariamente indisponíveis.")
                try:
                    from historico import obter_cliente
                    obter_cliente().rpc("refresh_dual_dashboard_v1",{}).execute()
                except Exception:
                    logger.warning("Resumo Dual Mode indisponível; monitoramento preservado.")
                # Bounded retrospective research after the Digital session.
                # Run after observation; no provider requests or strategy feedback.
                # Explicit opt-in until resource use is verified on the host.
                study_after_digital=os.getenv("LEARNING_AFTER_DIGITAL_CLOSE","false").lower()=="true"
                if not totals["errors"] and (study_after_digital or (
                        not digital_status()["open"] and not forex_session_status()["open"])):
                    from learning_lab import refresh_if_due
                    refresh_if_due(after_digital_close=study_after_digital)
            if (ACTIVE_PROVIDER == "twelvedata" and ADAPTIVE_SCAN_ENABLED
                    and not totals["errors"] and forex_market_status()["open"]):
                pending = any(0 < int(state["count"]) < MIN_CANDIDATE_CONFIRMATIONS
                              for state in list(_CANDIDATE_STATE.values()) + list(_SHADOW_STATES.values()) + list(FOREX_STATE.values()))
                now = datetime.now(timezone.utc)
                next_interval = adaptive_scan_interval(
                    _DAILY_BUDGET.snapshot(now), pending, now,
                    base_interval=SCAN_INTERVAL_SECONDS,
                    usage_interval=USAGE_CHECK_INTERVAL_SECONDS,
                )
                logger.info("Próximo ciclo em aproximadamente %ss; confirmação pendente=%s.", next_interval, pending)
        except Exception:
            logger.exception("Falha não tratada no ciclo do monitor.")
        LAST_SCHEDULED_INTERVAL_SECONDS = next_interval
        elapsed = time.monotonic() - started
        wait_seconds = max(1, next_interval - int(elapsed))
        for _ in range(wait_seconds):
            if not RUNNING:
                break
            _reset_session_confirmations()
            if ACTIVE_PROVIDER == "twelvedata":
                poll_market_notices()
                poll_calendar_admin()
            expiry = expire_prealerts(force=ACTIVE_PROVIDER=="twelvedata" and not can_schedule())
            if expiry not in ("no_expired","disabled_or_unconfigured"):
                logger.info("Telegram encerramento: %s", expiry)
            time.sleep(1)
    if _STREAM is not None:
        _STREAM.stop()
    logger.info("TRADER AI PRO monitor encerrado.")


if __name__ == "__main__":
    main()
