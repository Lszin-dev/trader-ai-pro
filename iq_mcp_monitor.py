"""V28 offline, bounded multi-market scan. No worker, network, or orders."""
from dataclasses import dataclass
from threading import RLock

from iq_mcp_client import OfflineMCPClient, ScriptedTransport
from iq_mcp_feed import IQMarketDataError, MARKETS, Market, SharedReadBudget, _utc
from iq_mcp_health import ProductHealthGuard


@dataclass(frozen=True)
class ScanResult:
    market: Market
    status: str
    m1: object = None
    m5: object = None


@dataclass(frozen=True)
class ScanReport:
    results: tuple
    discovery_unavailable: tuple
    mode: str = "SIMULATION_ONLY"


class OfflineMarketMonitor:
    """One bounded pass per explicit call. No looping or scheduling.

    Both simulated clients share one rolling read budget. Availability is
    discovered every pass and checked again before each history fetch.
    Round-robin selection prevents a permanently first-listed asset from
    monopolizing the scan. No result is a trade recommendation.
    """

    def __init__(self, transports, *, budget=None, max_assets=2, cache_enabled=True, health=None):
        if not isinstance(transports, dict) or not transports or not set(transports) <= {"digital", "forex"}:
            raise IQMarketDataError("Produtos simulados inválidos.")
        if any(type(t) is not ScriptedTransport for t in transports.values()):
            raise IQMarketDataError("Somente transporte simulado.")
        if type(max_assets) is not int or not 1 <= max_assets <= 3:
            raise IQMarketDataError("Limite de ativos inválido.")
        if budget is None:
            budget = SharedReadBudget()
        if type(budget) is not SharedReadBudget:
            raise IQMarketDataError("Orçamento inválido.")
        if health is None:
            health = ProductHealthGuard()
        if type(health) is not ProductHealthGuard:
            raise IQMarketDataError("Proteção de saúde inválida.")
        self._health = health
        self._clients = {
            product: OfflineMCPClient(product, transport, budget, cache_enabled=cache_enabled)
            for product, transport in transports.items()
        }
        self._universe = tuple(m for m in MARKETS.values() if m.product in self._clients)
        self._max_assets = max_assets
        self._cursor = 0
        self._lock = RLock()

    def connect(self):
        """Return products successfully initialized, independently."""
        with self._lock:
            ready = []
            for product, client in self._clients.items():
                try:
                    client.connect()
                except IQMarketDataError:
                    continue
                ready.append(product)
            return tuple(ready)

    def scan(self, *, now, count=100, min_count=30):
        """Return only complete M1/M5 pairs; incomplete pairs are discarded."""
        reference = _utc(now)
        if type(count) is not int or not 1 <= count <= 1000:
            raise IQMarketDataError("Quantidade de candles inválida.")
        if type(min_count) is not int or not 1 <= min_count <= count:
            raise IQMarketDataError("Histórico mínimo inválido.")
        with self._lock:
            available, unavailable, blocked = set(), [], []
            outcomes = {}
            for product, client in self._clients.items():
                if not self._health.allow(product):
                    blocked.append(product)
                    continue
                outcomes[product] = "NEUTRAL"
                try:
                    available.update(client.list_available_markets())
                except IQMarketDataError:
                    unavailable.append(product)
                    outcomes[product] = "FAILURE"

            ordered = self._universe[self._cursor:] + self._universe[:self._cursor]
            results = []
            attempted = 0
            for market in ordered:
                if market.product in blocked:
                    results.append(ScanResult(market, "HEALTH_COOLDOWN"))
                    continue
                if market.product in unavailable:
                    results.append(ScanResult(market, "DISCOVERY_UNAVAILABLE"))
                    continue
                if market not in available:
                    results.append(ScanResult(market, "NOT_CONFIRMED_OPEN"))
                    continue
                if attempted >= self._max_assets:
                    results.append(ScanResult(market, "DEFERRED"))
                    continue
                attempted += 1
                self._cursor = (self._universe.index(market) + 1) % len(self._universe)
                client = self._clients[market.product]
                try:
                    m1 = client.get_market_candles(market.name, size=60, now=reference,
                                                   count=count, min_count=min_count)
                    m5 = client.get_market_candles(market.name, size=300, now=reference,
                                                   count=count, min_count=min_count)
                except IQMarketDataError:
                    outcomes[market.product] = "FAILURE"
                    results.append(ScanResult(market, "DATA_UNAVAILABLE"))
                    continue
                if outcomes[market.product] != "FAILURE":
                    outcomes[market.product] = "SUCCESS"
                results.append(ScanResult(market, "PAIR_VALIDATED", m1, m5))
            for product, outcome in outcomes.items():
                self._health.record(product, outcome)
            # A fault anywhere in a product cycle invalidates the other
            # pairs from that same cycle; never reuse them as fallback.
            results = [ScanResult(r.market, "PRODUCT_CYCLE_INVALID")
                       if r.status == "PAIR_VALIDATED" and outcomes.get(r.market.product) == "FAILURE"
                       else r for r in results]
            return ScanReport(tuple(results), tuple(unavailable))
