"""Calendar transcribed from the IQ Option conditions screenshots, 13 Dec 2026.
Digital: 13:43 BRT; Forex: 13:44 BRT. Dated schedule, not live verification.
23:59 is interpreted conservatively as the exclusive endpoint.
Expiry: 20 Dec 2026 00:00 BRT. No extrapolation beyond the recorded week.
"""
SCHEDULE = {
    "instrument": "EURUSD-op Digital",
    "valid_from": "2026-12-13T00:00:00-03:00",
    "valid_until": "2026-12-20T00:00:00-03:00",
    "windows": [
        ["2026-12-13T23:00:00-03:00","2026-12-13T23:59:00-03:00"],
        ["2026-12-14T00:00:00-03:00","2026-12-14T16:30:00-03:00"],
        ["2026-12-14T23:00:00-03:00","2026-12-14T23:59:00-03:00"],
        ["2026-12-15T00:00:00-03:00","2026-12-15T16:30:00-03:00"],
        ["2026-12-15T23:00:00-03:00","2026-12-15T23:59:00-03:00"],
        ["2026-12-16T00:00:00-03:00","2026-12-16T16:30:00-03:00"],
        ["2026-12-16T23:00:00-03:00","2026-12-16T23:59:00-03:00"],
        ["2026-12-17T00:00:00-03:00","2026-12-17T16:30:00-03:00"],
        ["2026-12-17T23:00:00-03:00","2026-12-17T23:59:00-03:00"],
        ["2026-12-18T00:00:00-03:00","2026-12-18T16:30:00-03:00"],
    ],
}

# Forex weekly table explicitly says Sunday closed, despite a countdown
# suggesting opening around 19:01 on 13 Dec. Keep Sunday excluded until
# independently confirmed. Do not extrapolate beyond this week.
FOREX_SCHEDULE = {
    "instrument": "EURUSD Forex",
    "valid_from": "2026-12-13T00:00:00-03:00",
    "valid_until": "2026-12-20T00:00:00-03:00",
    "windows": [
        ["2026-12-14T00:00:00-03:00","2026-12-14T23:59:00-03:00"],
        ["2026-12-15T00:00:00-03:00","2026-12-15T23:59:00-03:00"],
        ["2026-12-16T00:00:00-03:00","2026-12-16T23:59:00-03:00"],
        ["2026-12-17T00:00:00-03:00","2026-12-17T23:59:00-03:00"],
        ["2026-12-18T00:00:00-03:00","2026-12-18T19:00:00-03:00"],
    ],
}
