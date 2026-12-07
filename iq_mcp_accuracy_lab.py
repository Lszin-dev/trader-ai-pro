"""V28 fixed-window synthetic research report; never a live accuracy claim.

All rows are supplied by an offline fixture. No network, persistence, learning,
orders, alerts, or automatic strategy promotion. Freeze the evaluation window
and profile rules before collecting test results. Prices are simulated proxies,
not broker entry or liquidation prices.
"""
from collections import Counter, defaultdict
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import math
from zoneinfo import ZoneInfo

import pandas as pd

from iq_mcp_feed import IQMarketDataError, market_for, _utc

VERSION = "iq-mcp-lab-v1"
PROFILES = ("baseline-v1", "strict-v1")
MIN_TEST_DECISIVE = 200
MIN_TEST_DAYS = 10
TARGET = 0.80
BRT = ZoneInfo("America/Sao_Paulo")
MAX_ROWS = 20000
DECISIONS = ("ACCEPTED", "CANCELLED", "NO_CANDIDATE")


@dataclass(frozen=True)
class Trial:
    product: str
    asset: str
    profile: str
    expiry_minutes: int
    direction: str | None
    decision: str
    reason: str
    decision_at: str
    entry_at: str
    target_at: str
    entry_price: str | None = None
    final_price: str | None = None
    evaluated_at: str | None = None
    source: str = "iq_mcp_fixture"


def _decimal(value):
    if not isinstance(value, str) or len(value) > 40:
        raise IQMarketDataError("Preço simulado inválido.")
    try:
        p = Decimal(value)
    except InvalidOperation:
        raise IQMarketDataError("Preço simulado inválido.") from None
    if not p.is_finite() or p <= 0 or p.adjusted() < -12 or p.adjusted() > 12:
        raise IQMarketDataError("Preço simulado inválido.")
    return p


def _normalize(row):
    if type(row) is not Trial or row.source != "iq_mcp_fixture":
        raise IQMarketDataError("Somente registros simulados.")
    market_for(row.product, row.asset)
    if row.profile not in PROFILES or type(row.expiry_minutes) is not int or row.expiry_minutes not in (1, 5):
        raise IQMarketDataError("Perfil ou horizonte inválido.")
    if row.decision not in DECISIONS or not isinstance(row.reason, str) or not 1 <= len(row.reason) <= 80:
        raise IQMarketDataError("Decisão inválida.")
    if row.decision == "NO_CANDIDATE":
        if row.direction is not None:
            raise IQMarketDataError("Direção inesperada.")
    elif row.direction not in ("CALL", "PUT"):
        raise IQMarketDataError("Direção inválida.")
    decision, entry, target = map(_utc, (row.decision_at, row.entry_at, row.target_at))
    if not decision < entry or target != entry + pd.Timedelta(minutes=row.expiry_minutes):
        raise IQMarketDataError("Sequência temporal inválida.")
    if entry != entry.floor("min"):
        raise IQMarketDataError("Entrada experimental deve estar alinhada ao minuto.")
    values = (row.entry_price, row.final_price, row.evaluated_at)
    evaluated = None
    if row.decision != "ACCEPTED":
        if any(v is not None for v in values):
            raise IQMarketDataError("Oportunidade não aceita não é uma operação avaliada.")
        outcome = row.decision
    elif all(v is None for v in values):
        outcome = "PENDING"
    elif any(v is None for v in values):
        raise IQMarketDataError("Resultado simulado incompleto.")
    else:
        evaluated = _utc(row.evaluated_at)
        if evaluated < target:
            raise IQMarketDataError("Resultado anterior ao vencimento.")
        a, b = _decimal(row.entry_price), _decimal(row.final_price)
        outcome = "TIE" if a == b else (
            "GREEN" if (b > a) == (row.direction == "CALL") else "RED"
        )
    key = (row.product, row.asset, row.profile, row.expiry_minutes, entry)
    return key, decision, entry, target, evaluated, outcome


def _wilson(green, n):
    if not n:
        return None
    p, z = green / n, 1.959963984540054
    d = 1 + z*z/n
    center = (p + z*z/(2*n))/d
    radius = z*math.sqrt(p*(1-p)/n + z*z/(4*n*n))/d
    return [max(0.0, center-radius), min(1.0, center+radius)]


def _metrics(items):
    counts = Counter(item[3] for item in items)
    decisive = counts["GREEN"] + counts["RED"]
    accepted = decisive + counts["TIE"] + counts["PENDING"]
    days = len({entry.tz_convert(BRT).date() for _, entry, _, outcome in items
                if outcome in ("GREEN", "RED")})
    # Select nonoverlapping accepted windows before inspecting their outcomes.
    # This reduces one dependency but does not establish statistical independence.
    nonoverlap = []
    last_end = None
    for row, entry, target, outcome in sorted(items, key=lambda x: x[1]):
        if row.decision != "ACCEPTED":
            continue
        if last_end is None or entry >= last_end:
            nonoverlap.append((entry, outcome))
            last_end = target
    decisive_windows = [(entry, outcome) for entry, outcome in nonoverlap
                        if outcome in ("GREEN", "RED")]
    green = sum(outcome == "GREEN" for _, outcome in decisive_windows)
    n = len(decisive_windows)
    interval = _wilson(green, n)
    rate = counts["GREEN"]/decisive if decisive else None
    nonoverlap_days = len({entry.tz_convert(BRT).date() for entry, _ in decisive_windows})
    # Sample eligibility is descriptive only, not a promotion or significance test.
    sufficient = n >= MIN_TEST_DECISIVE and nonoverlap_days >= MIN_TEST_DAYS
    return {
        "opportunities": len(items), "accepted": accepted,
        "cancelled": counts["CANCELLED"], "no_candidate": counts["NO_CANDIDATE"],
        "pending": counts["PENDING"], "green": counts["GREEN"], "red": counts["RED"],
        "ties": counts["TIE"], "decisive": decisive,
        "coverage": accepted/len(items) if items else None,
        "green_rate": rate, "decisive_days": days,
        "cancel_reasons": dict(Counter(row.reason for row, _, _, outcome in items
                                       if outcome == "CANCELLED")),
        "nonoverlap_decisive": n, "nonoverlap_green": green,
        "nonoverlap_decisive_days": nonoverlap_days,
        "nonoverlap_green_rate": green/n if n else None,
        "wilson_95_descriptive": interval,
        "independence_established": False,
        "sample_sufficient_for_review": sufficient,
        "target_point_reached": bool(sufficient and rate is not None and rate >= TARGET
                                     and green/n >= TARGET),
        "broker_verified": False,
    }


def build_report(rows, *, test_start, test_end, as_of):
    """Use only the predeclared holdout; never fit or tune on these outcomes.

    Duplicate exact rows are counted once. Conflicting rows fail the report
    instead of selecting favorable outcomes. Results not yet known at as_of
    are pending. All times require explicit timezone.
    """
    start, end, cutoff = map(_utc, (test_start, test_end, as_of))
    if not start < end <= cutoff:
        raise IQMarketDataError("Janela de avaliação inválida.")
    if not isinstance(rows, (list, tuple)) or len(rows) > MAX_ROWS:
        raise IQMarketDataError("Amostra inválida ou acima do limite.")
    unique = {}
    duplicates = 0
    for row in rows:
        key, decision, entry, target, evaluated, outcome = _normalize(row)
        if not start <= decision < entry < end:
            continue
        if key in unique:
            if unique[key][0] != row:
                raise IQMarketDataError("Registros conflitantes na mesma oportunidade.")
            duplicates += 1
            continue
        if evaluated is not None and evaluated > cutoff:
            outcome = "PENDING"
        unique[key] = (row, entry, target, outcome)
    groups = defaultdict(list)
    for key, item in unique.items():
        groups[key[:4]].append(item)
    reports = []
    for (product, asset, profile, expiry), items in sorted(groups.items()):
        directions = {direction: _metrics([x for x in items if x[0].direction == direction])
                      for direction in ("CALL", "PUT")}
        hours = defaultdict(list)
        for item in items:
            hours[item[1].tz_convert(BRT).hour].append(item)
        reports.append({"product": product, "asset": asset, "profile": profile,
                        "expiry_minutes": expiry, "metrics": _metrics(items),
                        "directions": directions,
                        "hours_brt": {str(hour): _metrics(group) for hour, group in sorted(hours.items())}})
    return {"version": VERSION, "mode": "SIMULATION_ONLY", "broker_verified": False,
            "target": TARGET, "test_start": start.isoformat(), "test_end": end.isoformat(),
            "as_of": cutoff.isoformat(), "duplicates_removed": duplicates,
            "unique_opportunities": len(unique), "groups": reports,
            "minimum_nonoverlap_decisive": MIN_TEST_DECISIVE, "minimum_days": MIN_TEST_DAYS,
            "promotion_allowed": False}
