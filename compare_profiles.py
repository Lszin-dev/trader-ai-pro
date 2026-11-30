"""Offline comparison; requires real historical UTC OHLC CSV. No live orders."""
import argparse
import json
import pandas as pd
from backtest import replay, summarize
from experimental_profiles import PROFILES, analyze_profile

def compare(frame, scan_minutes=2):
    report = {}
    for profile in PROFILES:
        trials = replay(frame, scan_minutes=scan_minutes,
                        analyzer=lambda a,b,p=profile: analyze_profile(a,b,p))
        report[profile] = summarize(trials)
    return report

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv")
    parser.add_argument("--scan-minutes",type=int,choices=(1,2),default=2)
    args=parser.parse_args()
    frame=pd.read_csv(args.csv)
    frame.index=pd.to_datetime(frame.pop("time"),utc=True,errors="raise")
    print(json.dumps(compare(frame,args.scan_minutes),indent=2))

if __name__=="__main__":
    main()
