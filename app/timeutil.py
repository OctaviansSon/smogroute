from datetime import datetime, timezone


def utc_now() -> datetime:
    """Current time as naive UTC, the form the database stores."""
    return datetime.now(timezone.utc).replace(tzinfo=None)
