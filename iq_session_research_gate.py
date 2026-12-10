"""V28 session reconciliation policy, pure/offline.

A live catalog observation is evidence of availability at one instant only.
It never supplies an expiry boundary, opens trading, or overrides publication.
Only research may proceed when a fresh exact Digital identity is open.
The production worker is deliberately not connected to this policy yet.
"""
from datetime import datetime,timedelta,timezone
from zoneinfo import ZoneInfo
from iq_digital_sessions import market_status,stamp

MAX_AGE=timedelta(seconds=45)
MAX_READ_DURATION=timedelta(seconds=15)
BRT=ZoneInfo("America/Sao_Paulo")
ASSET_ID=1861
ASSET_NAME="EUR/USD"

def reconcile_session(*,now,observed_at,started_at,assets,calendar=None):
    current=stamp(now)
    scheduled=market_status(current,calendar)
    base={"state":"UNKNOWN","catalog_open":None,"scheduled_state":scheduled["state"],
          "schedule_conflict":False,"research_allowed":False,
          "signals_enabled":False,"publication_enabled":False,
          "broker_settlement_verified":False,"expiry_window_verified":False}
    try:
        observed,started=stamp(observed_at),stamp(started_at)
        if not timedelta(0)<=current-observed<=MAX_AGE or not timedelta(0)<=observed-started<=MAX_READ_DURATION:
            return dict(base,reason="STALE_OR_INVALID_OBSERVATION")
        if type(assets) is not list or not 1<=len(assets)<=2000:
            return dict(base,reason="INVALID_CATALOG")
        matches=[a for a in assets if type(a) is dict and
                 (a.get("asset_id",a.get("id"))==ASSET_ID or a.get("name")==ASSET_NAME)]
        if len(matches)!=1:
            return dict(base,reason="IDENTITY_MISSING_OR_AMBIGUOUS")
        row=matches[0]
        ident=row.get("asset_id",row.get("id"))
        if type(ident) is not int or ident!=ASSET_ID or row.get("name")!=ASSET_NAME or type(row.get("is_open")) is not bool:
            return dict(base,reason="IDENTITY_OR_STATE_INVALID")
        if "asset_id" in row and "id" in row and (type(row["id"]) is not int or row["id"]!=ASSET_ID):
            return dict(base,reason="IDENTITY_OR_STATE_INVALID")
        opened=row["is_open"]
        conflict=scheduled["state"] in ("scheduled_open","scheduled_closed") and scheduled["open"]!=opened
        # A snapshot cannot prove future tradability. The last six minutes
        # of the BRT day are excluded to keep a possible M5 research window
        # away from the mandatory midnight stop.
        local=current.astimezone(BRT)
        midnight=local.replace(hour=0,minute=0,second=0,microsecond=0)+timedelta(days=1)
        near_midnight=midnight-local<=timedelta(minutes=6)
        return dict(base,state="CATALOG_OPEN" if opened else "CATALOG_CLOSED",
                    catalog_open=opened,schedule_conflict=conflict,
                    observed_at=observed.isoformat(),
                    research_allowed=opened and not near_midnight,
                    reason="MIDNIGHT_GUARD" if opened and near_midnight else
                           "CATALOG_OPEN_RESEARCH_ONLY" if opened else "CATALOG_CLOSED")
    except (TypeError,ValueError,OverflowError,AttributeError):
        return dict(base,reason="INVALID_OBSERVATION")
