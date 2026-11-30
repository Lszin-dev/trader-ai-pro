"""Experimental paper research only. Scores are not win probabilities."""
from strategy import analyze_market

PROFILES = {
    "conservador": (76, ("trend_5m_consistent","ema_5m","macd_5m","ema_1m","macd_1m","price_1m","rsi_1m","momentum_1m")),
    "equilibrado": (76, ("ema_5m","price_5m","ema_1m","macd_1m","price_1m","rsi_1m","momentum_1m")),
    "exploratorio": (68, ("ema_5m","ema_1m","macd_1m","price_1m","momentum_1m","candle_1m")),
}

def select_profile(analysis, profile):
    if profile not in PROFILES:
        raise ValueError("Perfil desconhecido.")
    if profile == "conservador":
        return analysis
    minimum, required = PROFILES[profile]
    diagnostics = analysis.get("direction_diagnostics") or {}
    eligible = []
    for direction in ("CALL", "PUT"):
        item = diagnostics.get(direction) or {}
        checks = item.get("checks") or {}
        if item.get("score", 0) >= minimum and all(checks.get(key) is True for key in required):
            eligible.append((direction, item))
    if len(eligible) != 1:
        return {"signal": "AGUARDAR", "score": 0.0}
    direction, item = eligible[0]
    return {"signal": direction, "score": item["score"], "checks": item["checks"],
            "metrics": item["metrics"], "profile": profile}

def analyze_profile(data_1m, data_5m, profile):
    return select_profile(analyze_market(data_1m, data_5m), profile)
