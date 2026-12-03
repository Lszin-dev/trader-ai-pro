"""Offline comparison of authorized tick exports and reviewed broker evidence.
No API calls, trading, credentials, database writes, or timestamp fitting.
"""
import argparse
import csv
import json
from bisect import bisect_right
from datetime import datetime, timedelta
from decimal import Decimal
from collections import Counter
from statistics import median

def timestamp(value):
    value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if value.tzinfo is None:
        raise ValueError("Timestamp must include timezone")
    return value

def price(value):
    value = Decimal(value)
    if not value.is_finite() or value <= 0:
        raise ValueError("Invalid price")
    return value

def outcome(strike, final, direction):
    if direction not in ("CALL", "PUT"):
        raise ValueError("Invalid direction")
    change = (final - strike) * (1 if direction == "CALL" else -1)
    return "ACERTO" if change > 0 else "ERRO" if change < 0 else "EMPATE"

def compare(evidence, ticks, source, instrument):
    # Exact explicitly declared source instrument. Never substitute OTC or aliases.
    by_time = {}
    for row in ticks:
        if row["instrument"] != instrument:
            raise ValueError("Mixed or unexpected source instrument")
        stamp, quote = timestamp(row["timestamp"]), price(row["price"])
        if stamp in by_time and by_time[stamp] != quote:
            raise ValueError("Conflicting ticks with identical timestamp")
        by_time[stamp] = quote
    times = sorted(by_time)
    def previous(at):
        i = bisect_right(times, at) - 1
        if i < 0 or at - times[i] > timedelta(seconds=1):
            return None
        return by_time[times[i]]
    seen, details, counts, errors = set(), [], Counter(), []
    for row in evidence:
        key = (row["signal_reference"], int(row["expiration_minutes"]))
        if key in seen or key[1] not in (1, 5):
            raise ValueError("Duplicate or invalid evidence")
        seen.add(key)
        if row["broker_instrument"] != "EURUSD-op Digital":
            raise ValueError("Unexpected broker instrument")
        start, end = timestamp(row["opened_at"]), timestamp(row["closed_at"])
        if end <= start:
            raise ValueError("Invalid execution interval")
        strike, final = price(row["strike"]), price(row["broker_close"])
        actual = row["broker_result"]
        if actual != outcome(strike, final, row["direction"]):
            raise ValueError("Evidence outcome inconsistent; review manually")
        before, after = previous(start), previous(end)
        item = {"reference":key[0],"expiry":key[1],"broker_result":actual}
        if after is None:
            counts["missing_settlement_quote"] += 1
            item["status"] = "SEM_DADOS"
        else:
            predicted = outcome(strike, after, row["direction"])
            error = abs(after-final)*10000
            errors.append(error)
            counts["matched" if predicted == actual else "different"] += 1
            item.update(status="COMPARADO",source_at_expiry=str(after),
                        settlement_error_pips=str(error),strike_based_outcome=predicted)
        if before is not None:
            item["quote_vs_strike_pips"] = str(abs(before-strike)*10000)
        else:
            counts["missing_entry_quote"] += 1
        details.append(item)
    n = counts["matched"] + counts["different"]
    return {"source":source,"instrument":instrument,"evidence_count":len(seen),
            "compared":n,"counts":dict(counts),
            "agreement_pct":100*counts["matched"]/n if n else None,
            "median_settlement_error_pips":str(median(errors)) if errors else None,
            "max_settlement_error_pips":str(max(errors)) if errors else None,
            "broker_feed_authenticated":False,"details":details}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("evidence_csv")
    parser.add_argument("ticks_csv")
    parser.add_argument("--source",required=True)
    parser.add_argument("--instrument",required=True)
    args = parser.parse_args()
    with open(args.evidence_csv,encoding="utf-8-sig",newline="") as e, open(args.ticks_csv,encoding="utf-8-sig",newline="") as t:
        result = compare(csv.DictReader(e),csv.DictReader(t),args.source,args.instrument)
    print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__ == "__main__":
    main()
