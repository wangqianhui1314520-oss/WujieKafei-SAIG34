"""北京时间与演示时钟。所有计时都以服务器时间为准，不信任浏览器时间。

Windows 默认没有 tzdata，因此固定用 UTC+8，不用 zoneinfo。
演示时钟只是在真实时间上加一个偏移量（可在页面上“快进”），偏移量会写进数据库并在页面上明示。
"""
from datetime import date, datetime, timedelta, timezone

BJ = timezone(timedelta(hours=8), "UTC+8")
DAY_KEYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
DAY_NAMES = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")

_offset_seconds = 0


def set_offset(seconds):
    global _offset_seconds
    _offset_seconds = int(seconds)


def offset():
    return _offset_seconds


def real_now():
    return datetime.now(BJ).replace(microsecond=0)


def now():
    return real_now() + timedelta(seconds=_offset_seconds)


def week_start(d):
    if isinstance(d, datetime):
        d = d.astimezone(BJ).date()
    return d - timedelta(days=d.weekday())


def parse_hm(text):
    """'09:30' -> 570（分钟）。"""
    h, m = str(text).split(":")
    h, m = int(h), int(m)
    if not (0 <= h <= 24 and 0 <= m < 60) or (h == 24 and m):
        raise ValueError(text)
    return h * 60 + m


def hm(minutes):
    minutes = int(minutes)
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def iso(dt):
    return dt.astimezone(BJ).replace(microsecond=0).isoformat()


def parse_iso(text):
    dt = datetime.fromisoformat(text)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=BJ)
    return dt.astimezone(BJ)


def parse_date(text):
    return date.fromisoformat(str(text)[:10])


def md(d):
    """12月18日"""
    return f"{d.month}月{d.day}日"


def day_label(d):
    """12月18日 周五"""
    return f"{md(d)} {DAY_NAMES[d.weekday()]}"


def clock_text(dt):
    return dt.astimezone(BJ).strftime("%H:%M")


def duration_text(minutes):
    """135 -> '2 小时 15 分'"""
    minutes = int(round(minutes))
    h, m = divmod(abs(minutes), 60)
    if h and m:
        return f"{h} 小时 {m} 分"
    if h:
        return f"{h} 小时"
    return f"{m} 分"


def at(d, minutes):
    """某天某分钟对应的北京时间。"""
    return datetime(d.year, d.month, d.day, tzinfo=BJ) + timedelta(minutes=minutes)
