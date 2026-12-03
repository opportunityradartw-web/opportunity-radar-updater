"""Pure field adapters for the three official PCC early notice feeds."""
from datetime import date
import re

ROC_RANGE_RE = re.compile(r"^(\d{7})\s*[-‐‑‒–—―─－~～]\s*(\d{7})$")

def _required_text(record, field, limit=2000):
    if type(record) is not dict:
        raise ValueError("source row must be an object")
    value = record.get(field)
    if not isinstance(value, str):
        raise ValueError("required source text is missing")
    value = value.strip()
    if not value or len(value.encode("utf-16-le")) // 2 > limit:
        raise ValueError("required source text is invalid")
    if any(ord(char) < 32 or 127 <= ord(char) < 160 for char in value):
        raise ValueError("required source text contains control characters")
    return value


def _roc_calendar_date(year_text, month_text, day_text=None):
    year = int(year_text)
    month = int(month_text)
    if not 1 <= year <= 999 or not 1 <= month <= 12:
        raise ValueError("invalid ROC year or month")
    if day_text is None:
        return date(year + 1911, month, 1).strftime("%Y-%m")
    day = int(day_text)
    return date(year + 1911, month, day).isoformat()


def roc_year_month(value):
    """Convert compact or slash ROC year/month to Gregorian YYYY-MM."""
    if not isinstance(value, str):
        raise ValueError("invalid ROC year/month")
    text = value.strip()
    match = re.fullmatch(r"(\d{3})(\d{2})", text)
    if match:
        return _roc_calendar_date(*match.groups())
    match = re.fullmatch(r"(\d{2,3})/(\d{1,2})", text)
    if match:
        return _roc_calendar_date(*match.groups())
    raise ValueError("unsupported ROC year/month format")


def roc_date(value):
    """Convert compact or slash ROC date to Gregorian ISO YYYY-MM-DD."""
    if not isinstance(value, str):
        raise ValueError("invalid ROC date")
    text = value.strip()
    match = re.fullmatch(r"(\d{3})(\d{2})(\d{2})", text)
    if match:
        return _roc_calendar_date(*match.groups())
    match = re.fullmatch(r"(\d{2,3})/(\d{1,2})/(\d{1,2})", text)
    if match:
        return _roc_calendar_date(*match.groups())
    match = re.fullmatch(r"民國\s*(\d{2,3})年(\d{1,2})月(\d{1,2})日", text)
    if match:
        return _roc_calendar_date(*match.groups())
    raise ValueError("unsupported ROC date format")


def roc_date_range(value):
    """Split a source ROC date range into ordered Gregorian ISO endpoints."""
    if not isinstance(value, str):
        raise ValueError("invalid ROC date range")
    match = ROC_RANGE_RE.fullmatch(value.strip())
    if not match:
        raise ValueError("unsupported ROC date range format")
    start, end = (roc_date(item) for item in match.groups())
    if start > end:
        raise ValueError("reversed ROC date range")
    return start, end


def map_feed_fields(dataset_id, record):
    """Map the source fields used by an early-stage feed projection."""
    base = {
        "agency": _required_text(record, "機關名稱"),
        "case_id": _required_text(record, "標案案號"),
        "title": _required_text(record, "標案名稱"),
        "stage": "early",
        "category": "未知",
    }
    if dataset_id == "6574":
        return dict(base, period_start=None, period_end=None,
                    planned_month=roc_year_month(_required_text(record, "預定招標年月")),
                    planned_tender_method=_required_text(record, "預定招標方式", 100),
                    early_notice_round=None)
    if dataset_id in ("7260", "7261"):
        date_field = "公開閱覽日期" if dataset_id == "7260" else "公開徵求日期"
        start, end = roc_date_range(_required_text(record, date_field))
        round_value = _required_text(record, "公告次數", 2)
        if not re.fullmatch(r"\d{2}", round_value):
            raise ValueError("announcement round must retain two digits")
        return dict(base, period_start=start, period_end=end,
                    planned_month=None, planned_tender_method=None,
                    early_notice_round=round_value)
    raise ValueError("unsupported early-stage dataset")
