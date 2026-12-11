"""One server instant per command, captured only after its write lock is held."""
from datetime import datetime, timedelta, timezone

BEIJING = timezone(timedelta(hours=8))


def server_now():
    return datetime.now(timezone.utc)


def as_utc(instant):
    if not isinstance(instant, datetime) or instant.tzinfo is None or instant.utcoffset() is None:
        raise ValueError('必须使用带时区的服务器时刻。')
    return instant.astimezone(timezone.utc)


def beijing_time(instant):
    return as_utc(instant).astimezone(BEIJING)
