"""Local token patterns used after a printed record or clause is located."""

import re

from .measurement_evidence import (
    _CURRENCY_TEXT,
    _ENGLISH_SCALE,
    _MAGNITUDE,
    read_measurement_literal,
    read_unit_token,
)
from .period_evidence import calendar_date
from .quantity import exact_number

_CURRENCY = rf"(?:{_CURRENCY_TEXT}|HK\$|US\$|[$£€¥￥])"
_SCALED_AMOUNT = re.compile(
    rf"\s*(?:(?P<currency>{_CURRENCY})\s*)?(?P<value>[+−-]?(?:{_MAGNITUDE}))\s+"
    rf"(?P<unit>{_ENGLISH_SCALE})\s*", re.I,
)
_DECREASE = r"down|decreased?|下降|降低|[减減]少"
_DIRECTION = rf"up|increased?|增[长長]|增加|上升|{_DECREASE}"
_PERIOD = r"year[\s-]+(?:on|over)[\s-]+year|yoy|同比"
_CHANGE = re.compile(
    rf"(?:(?P<before>{_PERIOD})\s*[:：]?\s*)?"
    rf"(?P<direction>{_DIRECTION})\s*(?:by\s+)?"
    rf"(?P<measure>[+−-]?(?:{_MAGNITUDE})\s*(?:[%％‰]|per\s+cent|percent|(?:percentage\s+)?points?|[个個]?百分[点點]))"
    rf"(?:\s*(?P<after>{_PERIOD}))?[。.]?", re.I,
)
_PERIOD_LABEL = re.compile(_PERIOD, re.I)
_DUAL_PERIOD = re.compile(
    r"\s*((?:19|20)\d{2})\s*/\s*([A-Za-z]+\.?)\s*(\d{1,2})\s*,?\s*((?:19|20)\d{2})\s*"
)
_REPORTING_PERIOD = re.compile(
    r"\s*(?P<band>q[1-4]|total)\s*(?P<year>(?:19|20)\d{2})(?=$|\s|[(（]|(?:HK|US)?[$€£])", re.I,
)
_RANK = re.compile(r"(?<![A-Za-z0-9.])(?:No\.[ \t]*(?P<number>\d+)|(?P<ordinal>\d+)(?:st|nd|rd|th))(?![A-Za-z0-9]|\.\d)", re.I)
_RANK_HISTORY = r"\s*(?:連續|连续)\s*(?P<years>\d+)\s*年\s*(?:上榜|入[圍围])?[。.\s]*"


_COUNT_FLOOR = re.compile(r"(?P<number>(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)\s*(?P<scale>[km]?)\s*\+", re.I)
_TEX_COUNT = re.compile(r"\$\s*(?P<digits>[0-9](?:\s*[0-9])*)\s*_\s*\{\s*\\(?:mathrm|text)\s*"
                        r"\{\s*(?P<scale>[kKmM])\s*\}\s*(?P<plus>\+?)\s*\}\s*\$")


def count_spelling(text):
    literal = text.strip().rstrip(".。")
    if match := _TEX_COUNT.fullmatch(literal):
        return "".join(match["digits"].split()) + match["scale"] + match["plus"]
    return literal


def card_count_label(text):
    # A numeric slot may contain an unrecognised scale. Keep the printed
    # glyph for the subsequent comparison.
    return re.fullmatch(r"[~≈]?\s*\d+(?:[.,]\d+)*\s*[kKmMκΚ]?\+?", count_spelling(text))


def printed_count_floor(text):
    """Read an explicit count lower bound, keeping bare counts distinct."""
    if match := _COUNT_FLOOR.fullmatch(count_spelling(text)):
        return exact_number(match["number"]) * {"": 1, "k": 1000, "m": 1000000}[match["scale"].lower()]
    return None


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
        date = calendar_date(f"{match[2]} {match[3]}, {match[4]}")
        if date is not None:
            return match[1], date
    return None


def reporting_period(text):
    """Read a printed quarter or total, including a compact currency header."""
    if match := _REPORTING_PERIOD.match(text):
        rest = text[match.end():].strip()
        if not rest or read_unit_token(rest)["matched"]:
            return match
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
    down = re.fullmatch(_DECREASE, match["direction"], re.I)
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
