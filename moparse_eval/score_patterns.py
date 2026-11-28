"""Local token patterns used after a printed record or clause is located."""

import re

from .measurement_evidence import (
    _CURRENCY_TEXT,
    _ENGLISH_SCALE,
    _MAGNITUDE,
    read_measurement_literal,
)
from .period_evidence import calendar_date

_CURRENCY = rf"(?:{_CURRENCY_TEXT}|HK\$|US\$|[$£€¥￥])"
_SCALED_AMOUNT = re.compile(
    rf"\s*(?:(?P<currency>{_CURRENCY})\s*)?(?P<value>[+−-]?(?:{_MAGNITUDE}))\s+"
    rf"(?P<unit>{_ENGLISH_SCALE})\s*", re.I,
)
_DIRECTION = r"up|down|increased?|decreased?|增[长長]|增加|上升|下降|[减減]少"
_PERIOD = r"year[\s-]+(?:on|over)[\s-]+year|yoy|同比"
_CHANGE = re.compile(
    rf"(?:(?P<before>{_PERIOD})\s*[:：]?\s*)?"
    rf"(?P<direction>{_DIRECTION})\s*(?:by\s+)?"
    rf"(?P<measure>[+−-]?(?:{_MAGNITUDE})\s*(?:[%％‰]|per\s+cent|percent|(?:percentage\s+)?points?|[个個]?百分[点點]))"
    rf"(?:\s*(?P<after>{_PERIOD}))?[。.]?", re.I,
)
_PERIOD_LABEL = re.compile(_PERIOD, re.I)
_DUAL_PERIOD = re.compile(r"\s*((?:19|20)\d{2})\s*/\s*([A-Za-z]+\.?\s+\d{1,2},?\s*(?:19|20)\d{2})\s*")
_RANK = re.compile(r"(?<![A-Za-z0-9.])(?:No\.[ \t]*(?P<number>\d+)|(?P<ordinal>\d+)(?:st|nd|rd|th))(?![A-Za-z0-9]|\.\d)", re.I)
_RANK_HISTORY = r"\s*(?:連續|连续)\s*(?P<years>\d+)\s*年\s*(?:上榜|入[圍围])?[。.\s]*"


def printed_quantity(text):
    """Read the amount, scale and currency independently of the other side."""
    literal = text.strip().rstrip("。")
    parsed = read_measurement_literal(literal)
    if parsed["matched"]:
        return {
            "value": parsed["value"], "unit": parsed["unit"] or "",
            "currency": parsed["currency"] or parsed["currency_symbol"],
        }
    if match := _SCALED_AMOUNT.fullmatch(literal):
        printed = match["currency"]
        currency = {"US$": "USD", "HK$": "HKD"}.get((printed or "").upper(), printed)
        return {"value": match["value"], "unit": match["unit"], "currency": currency}
    return None


def annual_comparison_role(label):
    return "year on year" if _PERIOD_LABEL.fullmatch(label.strip()) else label


def paired_period(text):
    """Retain both the reporting year and the explicitly paired as-of date."""
    if match := _DUAL_PERIOD.fullmatch(text):
        date = calendar_date(re.sub(r",\s*", ", ", match[2]))
        if date is not None:
            return match[1], date
    return None


def printed_change(text):
    """Match an entire directional quantity with its optional printed comparison axis."""
    match = _CHANGE.fullmatch(text.strip())
    if match is None:
        return None
    measure = re.sub(r"per\s+cent|percent|％", "%", match["measure"], flags=re.I)
    parsed = printed_quantity(measure)
    if parsed is None:
        return None
    down = re.fullmatch(r"down|decreased?|下降|[减減]少", match["direction"], re.I)
    return parsed | {"direction": "decrease" if down else "increase",
                     "axis": "year on year" if match["before"] or match["after"] else None}


def rank_literal(text):
    return _RANK.fullmatch(text.strip())


def rank_history(text):
    """A separately printed consecutive-years claim can have its own evidence."""
    if match := re.search(rf"[;；]{_RANK_HISTORY}$", text):
        return text[:match.start()], int(match["years"])
    return text, None


def rank_history_literal(text):
    match = re.fullmatch(_RANK_HISTORY, text)
    return int(match["years"]) if match else None


def labelled_rank(text):
    """Read a labeled rank and the remaining description and conditions."""
    matches = list(_RANK.finditer(text))
    if len(matches) != 1:
        return None
    rank = matches[0]
    prefix = text[:rank.start()].rstrip()
    if not prefix.endswith((":", "：")):
        return None
    left = prefix[:-1].strip()
    right = text[rank.end():].lstrip(" .。")
    return left + right, int(rank["number"] or rank["ordinal"])
