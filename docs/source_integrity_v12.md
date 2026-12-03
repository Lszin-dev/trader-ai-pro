# Source validation V12 — research only

The Twelve Data Forex v2 documentation describes aggregated mid-price updates every minute:
https://support.twelvedata.com/en/articles/12520817-forex-api-v2
https://support.twelvedata.com/en/articles/11850499-understanding-price-deviations-in-commodities-and-forex-data
A quote at minute T is not necessarily the candle open at T or the previous close, nor a digital option settlement price.
V12 stores a bounded in-memory window of 120 accepted WS samples and records exact-minute comparison diagnostics in existing monitor audit data. Reports last 30 available pairs and absolute discrepancies vs both REST open and previous close. No new market requests; no automatic shifts, no replacement prices, no production strategy changes. Restart loses the in-memory window. Repeated rolling windows must not be treated as independent samples. Audit is EUR/USD only, does not prove broker matching.

OTCharts catalogue probe: python probe_otcharts_iq.py (requires existing OTCHARTS_API_KEY in environment). One explicit read-only request, no retry, no broker credentials. No production integration. Catalogue candidate must match exact Digital instrument, non-OTC; even exact name is not proof of settlement. Free tier is limited; do not subscribe without approval.
https://otcharts.com/iq-option-api
https://otcharts.com/api
Broker reference: official options history tick-by-tick and actual strike/settlement/expiry evidence:
https://blog.iqoption.com/pt/como-verificar-negociacoes-na-iq-option-e-por-que/
Dukascopy historical ticks are useful as independent comparison, not broker truth. No data download or paid plan assumed.
Acceptance: freeze comparison rules before prospective collection; separate provider directional scores from broker outcomes. Measure timestamp coverage, absolute price error, concordance M1/M5, missing data, and uncertainty on independent opportunities; include disagreements; do not infer accuracy from two selected screenshots. Do not switch feed until exact instrument, timestamps, quote type, licensing, latency, quota, and settlement validation are established. No unsupported broker API or live trading.
