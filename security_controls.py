"""V28 security primitives. No credentials, network access or deployment actions.

Fail closed on non-HTTPS credential destinations. Operational errors exposed to
logs and public state contain only a fixed diagnostic code, never a raw exception.
"""
import re
from urllib.parse import urlsplit

_HOST = re.compile(r"[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?")

def https_origin(value, *, allowed_hosts=None):
    if type(value) is not str or not value or value != value.strip() or any(ord(c) < 33 or ord(c) > 126 for c in value):
        raise ValueError("SECURITY_INVALID_ORIGIN")
    try:
        parts=urlsplit(value)
        host=parts.hostname
        valid=(parts.scheme=="https" and host is not None and _HOST.fullmatch(host)
            and parts.username is None and parts.password is None
            and parts.netloc.lower() in (host,host+":443")
            and parts.path in ("","/") and not parts.query and not parts.fragment
            and "." in host and all(x and not x.startswith("-") and not x.endswith("-") and len(x)<=63 for x in host.split(".")))
    except (ValueError,TypeError):
        valid=False
    if not valid or (allowed_hosts is not None and host not in allowed_hosts):
        raise ValueError("SECURITY_INVALID_ORIGIN")
    return "https://"+host

def supabase_origin(value):
    origin=https_origin(value)
    # Current hosted-project endpoint. Custom domains/local development require
    # a separately reviewed configuration, never a silent fallback.
    host=urlsplit(origin).hostname
    if not re.fullmatch(r"[a-z0-9]{20}\.supabase\.co",host):
        raise ValueError("SECURITY_UNAPPROVED_DATABASE_ORIGIN")
    return origin

def operational_error(code):
    allowed={"DATABASE_STATE_UNAVAILABLE","MARKET_DATA_UNAVAILABLE",
        "QUOTA_UNAVAILABLE","RESEARCH_EVALUATION_UNAVAILABLE",
        "RESEARCH_WRITE_UNAVAILABLE","RESEARCH_EXPERIMENT_UNAVAILABLE",
        "MONITOR_CYCLE_UNAVAILABLE"}
    return code if type(code) is str and code in allowed else "OPERATION_UNAVAILABLE"
