"""Offline MCP protocol client for V28.

Only scripted responses are accepted. No HTTP, credentials, live transport,
trading, account queries or network fallback. This is not a live client.
"""
from collections import deque
from copy import deepcopy
import json
import threading

from iq_mcp_feed import IQMarketDataError, SharedReadBudget, MARKETS, market_for, require_open, closed_candles

from iq_mcp_cache import ClosedCandleCache

VERSIONS = frozenset(("2025-03-26", "2025-06-18", "2025-11-25"))
MARKET_TOOLS = frozenset(("list_assets", "get_candles", "get_limits"))
MAX_BYTES = 2 * 1024 * 1024


class MCPFixtureError(IQMarketDataError):
    """Protocol or fixture failure; never include raw server output."""


class ScriptedTransport:
    """Deterministic, in-memory responses; cannot communicate externally."""
    def __init__(self, responses):
        self._responses = deque(deepcopy(list(responses)))
        self.requests = []

    def exchange(self, request):
        self.requests.append(deepcopy(request))
        if not self._responses:
            raise MCPFixtureError("Resposta simulada ausente.")
        value = self._responses.popleft()
        if isinstance(value, Exception):
            raise MCPFixtureError("Falha de transporte simulada.")
        return deepcopy(value)


def _bounded_json(value):
    try:
        if len(json.dumps(value, allow_nan=False, ensure_ascii=True).encode("utf-8")) > MAX_BYTES:
            raise MCPFixtureError("Resposta acima do limite.")
    except (TypeError, ValueError, OverflowError, RecursionError):
        raise MCPFixtureError("Resposta JSON inválida.") from None
    return value


def _payload(result):
    if result.get("isError") is True:
        raise MCPFixtureError("Ferramenta informou falha.")
    if "isError" in result and type(result["isError"]) is not bool:
        raise MCPFixtureError("Estado da ferramenta inválido.")
    if "structuredContent" in result:
        data = result["structuredContent"]
        if not isinstance(data, dict):
            raise MCPFixtureError("Dados estruturados inválidos.")
        return data
    blocks = result.get("content")
    if not isinstance(blocks, list) or len(blocks) != 1:
        raise MCPFixtureError("Conteúdo simulado ambíguo.")
    block = blocks[0]
    if not isinstance(block, dict) or block.get("type") != "text" or not isinstance(block.get("text"), str):
        raise MCPFixtureError("Conteúdo não suportado.")
    try:
        data = json.loads(block["text"])
    except (ValueError, RecursionError):
        raise MCPFixtureError("Conteúdo JSON inválido.") from None
    if not isinstance(data, dict):
        raise MCPFixtureError("Formato de dados inválido.")
    return _bounded_json(data)


class OfflineMCPClient:
    """Single simulated session. Invalid replies invalidate the session.

    All clients in one simulated monitor must receive the same budget.
    Actual server transport/session headers and account-wide quotas are
    not implemented here; authorization and production wiring remain gated.
    """
    def __init__(self, product, transport, budget, *, cache_enabled=False):
        if product not in ("digital", "forex"):
            raise MCPFixtureError("Produto não suportado.")
        if type(transport) is not ScriptedTransport or type(budget) is not SharedReadBudget:
            raise MCPFixtureError("Somente transporte simulado e orçamento local.")
        if type(cache_enabled) is not bool:
            raise MCPFixtureError("Configuração de cache inválida.")
        self._cache = ClosedCandleCache() if cache_enabled else None
        self.product = product
        self._transport = transport
        self._budget = budget
        self._next_id = 0
        self._ready = False
        self._version = None
        self._tools = set()
        self._lock = threading.RLock()

    def _reset(self):
        self._ready = False
        self._version = None
        self._tools.clear()
        if self._cache is not None:
            self._cache.clear()

    def _rpc(self, method, params=None, *, notification=False):
        if method not in ("initialize", "notifications/initialized", "tools/list", "tools/call"):
            raise MCPFixtureError("Método bloqueado.")
        request = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            request["params"] = params
        if not notification:
            self._next_id += 1
            request["id"] = self._next_id
        try:
            reply = self._transport.exchange(request)
            if notification:
                if reply is not None:
                    raise MCPFixtureError("Notificação recebeu resposta inesperada.")
                return None
            _bounded_json(reply)
            if (not isinstance(reply, dict) or reply.get("jsonrpc") != "2.0"
                    or type(reply.get("id")) is not int or reply["id"] != request["id"]):
                raise MCPFixtureError("Resposta JSON-RPC não corresponde à requisição.")
            if "error" in reply:
                raise MCPFixtureError("Servidor simulado informou erro.")
            if not isinstance(reply.get("result"), dict):
                raise MCPFixtureError("Resultado JSON-RPC inválido.")
            return reply["result"]
        except Exception:
            self._reset()
            raise MCPFixtureError("Sessão simulada invalidada por falha de protocolo ou transporte.") from None

    def connect(self):
        with self._lock:
            self._reset()
            try:
                init = self._rpc("initialize", {
                    "protocolVersion": "2025-11-25",
                    "capabilities": {},
                    "clientInfo": {"name": "trader-ai-pro-offline", "version": "0.1.0"},
                })
                version = init.get("protocolVersion")
                if not isinstance(version, str) or version not in VERSIONS:
                    raise MCPFixtureError("Versão MCP não suportada.")
                self._version = version
                self._rpc("notifications/initialized", notification=True)
                cursor, seen, advertised = None, set(), set()
                for _ in range(5):
                    result = self._rpc("tools/list", {"cursor": cursor} if cursor else {})
                    tools = result.get("tools")
                    if not isinstance(tools, list):
                        raise MCPFixtureError("Lista de ferramentas inválida.")
                    for item in tools:
                        if isinstance(item, dict) and isinstance(item.get("name"), str):
                            if item["name"] in MARKET_TOOLS:
                                advertised.add(item["name"])
                    cursor = result.get("nextCursor")
                    if cursor is None:
                        break
                    if not isinstance(cursor, str) or not cursor or len(cursor) > 4096 or cursor in seen:
                        raise MCPFixtureError("Paginação inválida.")
                    seen.add(cursor)
                else:
                    raise MCPFixtureError("Limite de páginas atingido.")
                if not {"list_assets", "get_candles"} <= advertised:
                    raise MCPFixtureError("Ferramentas de mercado indispensáveis ausentes.")
                self._tools = advertised
                self._ready = True
                return frozenset(advertised)
            except Exception:
                self._reset()
                raise MCPFixtureError("Inicialização simulada não concluída.") from None

    def _call(self, name, arguments):
        if not self._ready or name not in MARKET_TOOLS or name not in self._tools:
            raise MCPFixtureError("Sessão indisponível ou ferramenta bloqueada.")
        # Strict arguments, independent of any instructions in tool descriptions.
        if name == "get_candles":
            if (set(arguments) != {"asset_id", "size", "count"}
                    or type(arguments["asset_id"]) is not int
                    or arguments["asset_id"] <= 0
                    or type(arguments["size"]) is not int
                    or arguments["size"] not in (1, 60, 300)
                    or type(arguments["count"]) is not int
                    or not 1 <= arguments["count"] <= 1000):
                raise MCPFixtureError("Parâmetros de candles inválidos.")
        elif name == "list_assets":
            if arguments != {"only_enabled": False} or arguments.get("only_enabled") is not False:
                raise MCPFixtureError("Parâmetros de ativos inválidos.")
        elif arguments != {}:
            raise MCPFixtureError("Parâmetros de limites inválidos.")
        self._budget.reserve()
        try:
            return _payload(self._rpc("tools/call", {"name": name, "arguments": arguments}))
        except Exception:
            self._reset()
            raise MCPFixtureError("Consulta simulada não concluída; sessão invalidada.") from None

    def get_market_candles(self, name, *, size, now, count=100, min_count=30):
        """Strictly simulated asset discovery and closed candle validation."""
        with self._lock:
            market = market_for(self.product, name)
            if (type(size) is not int or size not in (1, 60, 300)
                    or type(count) is not int or not 1 <= count <= 1000
                    or type(min_count) is not int or not 1 <= min_count <= count):
                raise MCPFixtureError("Parâmetros de histórico inválidos.")
            try:
                # Always recheck market status, even if the history is cached.
                assets = self._call("list_assets", {"only_enabled": False}).get("assets")
                require_open(market, assets)
                frame = None
                if self._cache is not None:
                    frame = self._cache.get(market, size=size, count=count, min_count=min_count, now=now)
                hit = frame is not None
                if not hit:
                    data = self._call("get_candles", {"asset_id": market.asset_id, "size": size, "count": count})
                    frame = closed_candles(data, size=size, now=now, min_count=min_count)
                frame.attrs.update(product=market.product, asset_id=market.asset_id, asset=market.name,
                                   cache_hit=hit)
                if self._cache is not None and not hit:
                    self._cache.put(market, frame, size=size, count=count, min_count=min_count, now=now)
                return frame
            except Exception:
                if self._cache is not None:
                    self._cache.clear()
                raise

    def list_available_markets(self):
        """Discover validated, explicitly open markets from a fresh fixture."""
        with self._lock:
            try:
                assets = self._call("list_assets", {"only_enabled": False}).get("assets")
                if not isinstance(assets, list):
                    raise MCPFixtureError("Lista de ativos inválida.")
                available = []
                for market in MARKETS.values():
                    if market.product != self.product:
                        continue
                    try:
                        require_open(market, assets)
                    except IQMarketDataError:
                        continue
                    available.append(market)
                return tuple(available)
            except Exception:
                if self._cache is not None:
                    self._cache.clear()
                raise

    def get_declared_limits(self):
        with self._lock:
            return self._call("get_limits", {})

    @property
    def ready(self):
        with self._lock:
            return self._ready
