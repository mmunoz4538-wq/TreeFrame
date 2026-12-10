"""Session time helpers. CME's trading day runs 18:00 to 17:00 New York time."""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

ET = ZoneInfo("America/New_York")


def session_date(ts: datetime) -> date:
    """18:00 ET belongs to the NEXT day's session. Using wall-clock time handles DST."""
    return (ts.astimezone(ET).replace(tzinfo=None) + timedelta(hours=6)).date()


def et_time(ts: datetime) -> time:
    return ts.astimezone(ET).time()
