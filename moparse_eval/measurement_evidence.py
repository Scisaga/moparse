"""Read bounded printed quantities and unit declarations without conversion.

The finite grammar preserves spelling, signs, magnitude words and currency
evidence from this input alone. Unknown syntax has no partial numeric answer.
"""

from __future__ import annotations

import copy
import re
from typing import Any

from .quantity import PHYSICAL_UNITS

_CURRENCY_TEXT = (r"人民币|人民幣|美元|港元|港币|港幣|欧元|歐元|日元|英镑|英鎊|澳元|加元|新加坡元"
                  r"|USD|RMB|CNY|HKD|EUR|JPY|GBP|AUD|CAD|SGD")
_CURRENCY = re.compile(_CURRENCY_TEXT, re.I)
_SYMBOL_TEXT = r"[$¥￥€£]"
_SCALE = r"(?:十|百|千|万|萬|百万|百萬|千万|千萬|亿|億|十亿|十億|百亿|百億|万亿|萬億)"
_ENGLISH_SCALE = r"(?:thousands?|millions?|billions?)"
_MONEY_SHORT_SCALE = r"(?:mn|bn|k|m|['’]000)"
_MONEY_SCALE = rf"(?:{_ENGLISH_SCALE}|{_MONEY_SHORT_SCALE})"
_COUNT = r"(?:股|人|件|座|吨|噸|户|戶|台|项|項|个|個|天|次|小时|小時|公里|立方米|立方英尺|桶|pts?|points?)"
_MONEY = rf"(?:(?:{_CURRENCY_TEXT})\s*(?:{_SCALE}?元|{_MONEY_SCALE})?|{_SCALE}(?:{_CURRENCY_TEXT})|{_SCALE}?元(?:\s*(?:{_CURRENCY_TEXT}))?|{_MONEY_SHORT_SCALE}\s*(?:{_CURRENCY_TEXT})|{_SYMBOL_TEXT}(?:(?:\s+in\s+{_ENGLISH_SCALE})|\s*{_MONEY_SCALE})?)"
_RATIO_DELTA = r"(?:[个個]?百分点|[个個]?百分點|pp|percentage\s+points?|bps?|basis\s+points?|基点|基點)"
_UNIT = re.compile(rf"(?:{_MONEY}(?:\s*/\s*{_SCALE}?{_COUNT})?|{_SCALE}?{_COUNT}|[%‰]|{_RATIO_DELTA})", re.I)
_MAGNITUDE = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+"
_NUMBER = re.compile(rf"(?:\([+\-−]?(?:{_MAGNITUDE})\)|（[+\-−]?(?:{_MAGNITUDE})）|[+\-−]?(?:{_MAGNITUDE}))")


def _empty(text: str, source: dict[str, Any] | None, reason: str) -> dict[str, Any]:
    return {"matched": False, "raw": text, "source": copy.deepcopy(source or {}), "reason": reason,
            "value": None, "value_span": None, "label": text, "label_span": None,
            "unit": None, "unit_span": None, "currency": None, "currency_span": None,
            "currency_symbol": None, "currency_symbol_span": None, "sources": {}, "controls": []}


def _bounds(text: str) -> tuple[int, int]:
    return len(text) - len(text.lstrip()), len(text.rstrip())


def _source(source: dict[str, Any] | None, start: int, end: int) -> dict[str, Any]:
    result = copy.deepcopy(source or {})
    span = result.get("text_span")
    offset = span[0] if isinstance(span, (list, tuple)) and len(span) == 2 and type(span[0]) is int else 0
    result["text_span"] = [offset + start, offset + end]
    return result


def _shift(unit: dict[str, Any], offset: int, source: dict[str, Any] | None) -> dict[str, Any]:
    result = copy.deepcopy(unit)
    for role in ("unit", "currency", "currency_symbol"):
        if result.get(role + "_span") is not None:
            a, b = result[role + "_span"]
            result[role + "_span"] = [offset + a, offset + b]
            result["sources"][role] = _source(source, offset + a, offset + b)
    return result


def read_unit_token(text: str, source: dict[str, Any] | None = None) -> dict[str, Any]:
    """Read a whole unit token. A quantity such as ``17%`` is not a unit."""
    result = _empty(text, source, "not_a_complete_printed_unit")
    start, end = _bounds(text)
    token = text[start:end]
    if not token or (_UNIT.fullmatch(token) is None and token not in PHYSICAL_UNITS):
        return result
    result.update(matched=True, reason=None, unit=token, unit_span=[start, end])
    result["sources"]["unit"] = _source(source, start, end)
    currency = _CURRENCY.search(token)
    if currency:
        result["currency"] = currency[0]
        result["currency_span"] = [start + currency.start(), start + currency.end()]
        result["sources"]["currency"] = _source(source, *result["currency_span"])
    symbol = re.search(_SYMBOL_TEXT, token)
    if symbol:
        result["currency_symbol"] = symbol[0]
        result["currency_symbol_span"] = [start + symbol.start(), start + symbol.end()]
        result["sources"]["currency_symbol"] = _source(source, *result["currency_symbol_span"])
    return result


def adjacent_currency_key(text: str) -> int | None:
    """Two complete declaration fields separated by printed horizontal space."""
    fields = re.fullmatch(r'\s*(?:金[额額]|[货貨][币幣])?(?:[单單]位|Units?)\s*[:：]\s*(?P<unit>[^:：;；。]+?)'
                          r'[^\S\n]+(?P<key>Currency|[币幣][种種])\s*[:：]\s*(?P<currency>'
                          + _CURRENCY_TEXT + r')\s*[。.]?\s*', text, re.I)
    if fields and read_unit_token(fields['unit'])['matched']:
        return fields.start('key')
    return None


def read_measurement_literal(text: str, source: dict[str, Any] | None = None) -> dict[str, Any]:
    """Read one complete numeric literal and its own optional unit token.

    No arithmetic, default currency, expected context or amount equivalence is
    applied. A currency prefix and monetary scale suffix retain separate roles.
    """
    result = _empty(text, source, "not_a_complete_printed_measurement")
    start, end = _bounds(text)
    payload = text[start:end]
    number = _NUMBER.match(payload)
    unit = None
    if number:
        suffix = payload[number.end():]
        if suffix.strip():
            parsed = read_unit_token(suffix)
            if not parsed["matched"]:
                return result
            unit = _shift(parsed, start + number.end(), source)
        value_start, value_end = start + number.start(), start + number.end()
    else:
        number = _NUMBER.search(payload)
        if number is None:
            return result
        suffix = payload[number.end():]
        prefix = read_unit_token(payload[:number.start()])
        if not prefix["matched"] or not (prefix["currency"] or prefix["currency_symbol"]):
            return result
        if suffix.strip():
            # 人民币 137 百万元 prints a currency and a monetary magnitude
            # around one number. Neither source is a fabricated contiguous
            # "人民币百万元" token, and two conflicting currencies stay invalid.
            if not _CURRENCY.fullmatch(payload[:number.start()].strip()) or not re.fullmatch(rf"\s*{_SCALE}?元\s*", suffix):
                return result
            parsed = read_unit_token(suffix)
            unit = _shift(parsed, start + number.end(), source)
            currency = _shift(prefix, start, source)
            unit["currency"], unit["currency_span"] = currency["currency"], currency["currency_span"]
            unit["sources"]["currency"] = currency["sources"]["currency"]
        else:
            unit = _shift(prefix, start, source)
        value_start, value_end = start + number.start(), start + number.end()
    result.update(matched=True, reason=None, value=text[value_start:value_end], value_span=[value_start, value_end])
    result["sources"]["value"] = _source(source, value_start, value_end)
    if unit:
        for role in ("unit", "currency", "currency_symbol"):
            result[role], result[role + "_span"] = unit[role], unit[role + "_span"]
        result["sources"].update(copy.deepcopy(unit["sources"]))
    owned = [result["value_span"], *([result["unit_span"]] if result["unit_span"] else []),
             *([result["currency_span"]] if result["currency_span"] and not (result["unit_span"]
                 and result["unit_span"][0] <= result["currency_span"][0] <= result["currency_span"][1] <= result["unit_span"][1]) else [])]
    cursor = 0
    for a, b in sorted(owned):
        if cursor < a:
            result["controls"].append({"text": text[cursor:a], "span": [cursor, a],
                                       "source": _source(source, cursor, a), "reason": "measurement_whitespace"})
        cursor = b
    if cursor < len(text):
        result["controls"].append({"text": text[cursor:], "span": [cursor, len(text)],
                                   "source": _source(source, cursor, len(text)), "reason": "measurement_whitespace"})
    return result


def read_measurement_label(text: str, source: dict[str, Any] | None = None, *, scalar_field=False) -> dict[str, Any]:
    """Split a printed unit suffix from a label, retaining its exact bounds."""
    result = _empty(text, source, "no_terminal_unit_only_declaration")
    match = re.fullmatch(r"(?P<label>.+?)(?P<open>[（(])(?P<unit>[^()（）]+)(?P<close>[）)])\s*", text)
    reason = 'explicit_parenthesized_unit_syntax'
    if match and {"(": ")", "（": "）"}[match["open"]] != match["close"]:
        return result
    if match is None and scalar_field:
        match = re.fullmatch(r'(?P<label>.+)\s+/\s+(?P<unit>[^/]+?)\s*', text)
        reason = 'explicit_separated_unit_syntax'
    if match is None:
        return result
    raw = match["unit"]
    prefix = re.match(r'\s*in\s+', raw, re.I)
    unit_start = match.start("unit") + (prefix.end() if prefix else 0)
    token = raw[prefix.end():] if prefix else raw
    unit = read_unit_token(token)
    count_scale = (re.fullmatch(_SCALE, token.strip()) and len(token.strip()) > 1
                   and re.search(r'(?:人口|人[数數]|人[员員]|客[户戶][数數]|[数數]量|件[数數]|股[数數])$', match['label'].rstrip()))
    if (not unit['matched'] and (count_scale or prefix and re.fullmatch(_ENGLISH_SCALE, token, re.I)
            or re.fullmatch(r'contracts?|customers?|shares?', token, re.I)
            and re.search(r'\b(?:number|count) of\b', match['label'], re.I))):
        unit_start += len(token) - len(token.lstrip())
        token = token.strip()
        unit.update(matched=True, unit=token, unit_span=[0, len(token)])
    if not unit["matched"]:
        return result
    label_start = len(match["label"]) - len(match["label"].lstrip())
    label_end = len(match["label"].rstrip())
    if label_start == label_end:
        return result
    unit = _shift(unit, unit_start, source)
    result.update(matched=True, reason=None, label=text[label_start:label_end], label_span=[label_start, label_end])
    result["sources"]["label"] = _source(source, label_start, label_end)
    for role in ("unit", "currency", "currency_symbol"):
        result[role], result[role + "_span"] = unit[role], unit[role + "_span"]
    result["sources"].update(copy.deepcopy(unit["sources"]))
    for a, b in [(0, label_start), (label_end, result["unit_span"][0]), (result["unit_span"][1], len(text))]:
        if a < b:
            result["controls"].append({"text": text[a:b], "span": [a, b], "source": _source(source, a, b),
                                       "reason": reason})
    return result


def read_scalar_field(label, label_source, value, value_source, *, shared_unit=None, terminal=True, record_field=False):
    """Return the header and scalar proved by this one printed field."""
    header = read_measurement_label(label, label_source, scalar_field=True)
    measurement = read_measurement_literal(value, value_source)
    if (terminal and not measurement['matched'] and value.endswith(('.', '。'))
            and (header['matched'] or shared_unit or record_field)):
        measurement = read_measurement_literal(value[:-1], value_source)
    if not measurement['matched']:
        missing = re.fullmatch(r'\s*(原表留空|[-–—])([。.]?)\s*', value) if header['matched'] else None
        if missing and (terminal or not missing[2]):
            start, stop = missing.span(1)
            measurement.update(matched=True, reason='printed_missing_marker', value=missing[1], value_span=[start, stop])
            measurement['sources']['value'] = _source(value_source, start, stop)
        else:
            header = read_measurement_label(label, label_source)
    return header, measurement
