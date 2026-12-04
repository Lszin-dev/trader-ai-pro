"""Single trial WebSocket for provider-side quote freshness; never a broker feed."""
import json
from collections import deque
import logging
import math
import threading
import time
from datetime import datetime, timezone

from entry_validation import validate_entry_quote

logger = logging.getLogger(__name__)

class QuoteStream:
    def __init__(self, api_key, symbol):
        self._key = api_key
        self.symbol = symbol.upper()
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread = None
        self._quote = None
        self._samples = deque(maxlen=120)
        self._state = "starting"
        self._count = 0
        self._fresh = 0

    def _status(self, state, clear=False):
        with self._lock:
            self._state = state
            if clear:
                self._quote = None

    def ingest(self, message, received_at=None):
        """Accept only finite, ordered prices for the subscribed symbol."""
        if message.get("event") != "price" or message.get("symbol", "").upper() != self.symbol:
            return False
        try:
            price = float(message["price"])
            stamp = datetime.fromtimestamp(float(message["timestamp"]), timezone.utc)
            now = received_at or datetime.now(timezone.utc)
            lag = (now - stamp).total_seconds()
            if not math.isfinite(price) or price <= 0 or lag < -2:
                return False
        except (TypeError, ValueError, KeyError, OverflowError, OSError):
            return False
        with self._lock:
            if self._quote and stamp <= self._quote["timestamp"]:
                return False
            self._quote = {"price": price, "timestamp": stamp, "receive_lag_seconds": round(lag, 3)}
            self._samples.append({"price":price,"timestamp":stamp,"receive_lag_seconds":lag})
            self._count += 1
            self._fresh += int(lag <= 15)
            self._state = "receiving"
        return True

    def audit_samples(self):
        with self._lock:
            return [dict(sample) for sample in self._samples]

    def snapshot(self, now=None):
        now = now or datetime.now(timezone.utc)
        with self._lock:
            q = dict(self._quote) if self._quote else None
            info = {"state": self._state, "symbol": self.symbol, "ticks": self._count,
                    "fresh_ticks": self._fresh}
        if q:
            info.update({"quote_timestamp": q["timestamp"].isoformat(),
                         "quote_age_seconds": round((now - q["timestamp"]).total_seconds(), 3),
                         "receive_lag_seconds": q["receive_lag_seconds"]})
        return info

    def current(self, now=None):
        now = now or datetime.now(timezone.utc)
        with self._lock:
            q = dict(self._quote) if self._quote and self._state == "receiving" else None
        if not q:
            return None
        result = validate_entry_quote(q["price"], q["timestamp"], now=now, max_age_seconds=15)
        if not result["valid"]:
            return None
        return {"valid": True, "provider": "twelvedata", "transport": "websocket",
                "state": "current", "price": result["price"],
                "quote_timestamp": result["entry_timestamp"],
                "quote_age_seconds": round((now-q["timestamp"]).total_seconds(),3),
                "reason": result["reason"], "checked_at": now.isoformat(),
                "cached": False, "broker_confirmed": False}

    def start(self):
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="twelve-quotes", daemon=True)
            self._thread.start()

    def stop(self):
        self._stop.set()

    def _run(self):
        try:
            import websocket
        except ImportError:
            self._status("dependency_missing", True)
            return
        while not self._stop.is_set():
            ws = None
            try:
                self._status("connecting", True)
                ws = websocket.create_connection("wss://ws.twelvedata.com/v1/quotes/price",
                       header={"X-TD-APIKEY": self._key}, timeout=8)
                ws.settimeout(1)
                ws.send(json.dumps({"action":"subscribe","params":{"symbols":self.symbol}}))
                self._status("subscribing")
                heartbeat = time.monotonic()
                last_message = heartbeat
                while not self._stop.is_set():
                    now = time.monotonic()
                    if now-heartbeat >= 10:
                        ws.send('{"action":"heartbeat"}')
                        heartbeat = now
                    if now-last_message > 90:
                        raise TimeoutError("WebSocket inactive")
                    try:
                        raw = ws.recv()
                    except websocket.WebSocketTimeoutException:
                        continue
                    if not raw:
                        raise ConnectionError("WebSocket closed")
                    last_message = time.monotonic()
                    message = json.loads(raw)
                    if not isinstance(message, dict):
                        continue
                    if message.get("event") == "subscribe-status":
                        if not any(isinstance(item,dict) and item.get("symbol","").upper()==self.symbol
                                   for item in (message.get("success") or [])):
                            self._status("subscription_denied", True)
                            break
                        self._status("subscribed")
                    else:
                        self.ingest(message)
            except Exception as exc:
                self._status("disconnected", True)
                logger.warning("WebSocket indisponível (%s); REST preservada.", type(exc).__name__)
            finally:
                if ws is not None:
                    try:
                        ws.close()
                    except Exception:
                        pass
            self._status("subscription_denied" if self.snapshot()["state"]=="subscription_denied" else "disconnected", True)
            self._stop.wait(60)
