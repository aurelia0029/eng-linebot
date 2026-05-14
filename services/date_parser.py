import re
from datetime import date


class DateParseError(Exception):
    pass

class CrossYearError(DateParseError):
    pass

class InvalidDateError(DateParseError):
    pass

class FormatError(DateParseError):
    pass


def _parse_single(m_str: str, d_str: str, y_str: str | None, ref_year: int) -> date:
    try:
        m = int(m_str)
        d = int(d_str)
        y = int(y_str) if y_str else ref_year
        return date(y, m, d)
    except ValueError:
        raise InvalidDateError(f"無效日期：{y_str+'/'+m_str+'/'+d_str if y_str else m_str+'/'+d_str}")


# Patterns:
# "5/12" or "2026/5/12"
_SINGLE_RE = re.compile(r'^(?:(\d{4})/)?(\d{1,2})/(\d{1,2})$')
# "5/10-5/14" or "2026/5/10-2027/1/3"
_RANGE_RE = re.compile(
    r'^(?:(\d{4})/)?(\d{1,2})/(\d{1,2})-(?:(\d{4})/)?(\d{1,2})/(\d{1,2})$'
)


def parse_date_input(text: str, reference_date: date) -> tuple[date, date]:
    """
    Parses user date input into (start_date, end_date).
    Raises CrossYearError, InvalidDateError, or FormatError.
    """
    text = text.strip()
    ref_year = reference_date.year

    m = _RANGE_RE.match(text)
    if m:
        y1, mo1, d1, y2, mo2, d2 = m.groups()
        start = _parse_single(mo1, d1, y1, ref_year)
        end = _parse_single(mo2, d2, y2, ref_year)
        # Cross-year detection: end month < start month and no explicit years given
        if y1 is None and y2 is None and end < start:
            raise CrossYearError(
                "偵測到跨年區段，請輸入完整年份，例如：2026/11/17-2027/1/5"
            )
        return start, end

    m = _SINGLE_RE.match(text)
    if m:
        y, mo, d = m.groups()
        dt = _parse_single(mo, d, y, ref_year)
        return dt, dt

    raise FormatError("格式不正確，請輸入例如：5/10-5/14 或 5/12")
