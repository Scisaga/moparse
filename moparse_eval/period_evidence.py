"""Complete printed calendar dates and period-end selectors, without inference."""

from __future__ import annotations

import copy
import re
from datetime import date
from typing import Any

from .measurement_evidence import read_unit_token

_MONTHS = "January February March April May June July August September October November December".split()
_MONTH = {name.lower(): index for index, name in enumerate(_MONTHS, 1)}
_MONTH.update({name[:3].lower(): index for index, name in enumerate(_MONTHS, 1)})
_MONTH_PATTERN = (r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|"
                  r"Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?")
_ZH_DIGITS = "零〇一二三四五六七八九"
_ZH_NUMBER = rf"[\d{_ZH_DIGITS}十]+"
DATE_PATTERN = (rf"(?:{_MONTH_PATTERN}\s+\d{{1,2}},?\s+(?:19|20)\d{{2}}"
                rf"|\d{{1,2}}\s*{_MONTH_PATTERN}\s*(?:19|20)\d{{2}}"
                rf"|(?:19|20)\d{{2}}-\d{{1,2}}-\d{{1,2}}|\d{{1,2}}/\d{{1,2}}/(?:19|20)\d{{2}}|{_ZH_NUMBER}年[ \t\u3000]*{_ZH_NUMBER}月[ \t\u3000]*{_ZH_NUMBER}日)")
_DATE = re.compile(DATE_PATTERN, re.I)
_CELL_DATE = re.compile(rf'{_ZH_NUMBER}\s*年\s*{_ZH_NUMBER}\s*月\s*{_ZH_NUMBER}\s*日')
_CELL_YEAR = re.compile(r'\s*(?P<period>(?:19|20)\d{2}\s+年(?:度|末)?)\s*')
_MONTH_RANGE = re.compile(r'(?:19|20)\d{2}年(?P<first>\d{1,2})月?\s*(?:至|到|[-–—~])\s*(?P<last>\d{1,2})月份?')
_LOCAL_QUARTER = re.compile(r"第?([一二三四1-4])季度|Q\s*([1-4])|(first|second|third|fourth) quarter", re.I)


def local_quarter_number(text):
    """A quarter printed without a year. The enclosing table supplies its scope separately."""
    match = _LOCAL_QUARTER.fullmatch(text.strip()) if isinstance(text, str) else None
    if not match:
        return None
    if match[3]:
        return ("first", "second", "third", "fourth").index(match[3].lower()) + 1
    return int((match[1] or match[2]).translate(str.maketrans("一二三四", "1234")))


def month_range(text, start=0):
    match = _MONTH_RANGE.match(text, start)
    if match and 1 <= int(match['first']) <= int(match['last']) <= 12:
        return match
REPORTING_PERIOD_PATTERN = r'(?:19|20)\d{2}(?:年(?:度|末|初|(?:前|第)[一二三四1-4]季度|[上下]半年)?|\s+Q[1-4])?'
PERIOD_COLUMN = re.compile(rf'(?:(?:19|20)\d{{2}}\s*/\s*(?P<joint_date>{DATE_PATTERN})|(?P<date>{DATE_PATTERN})|{REPORTING_PERIOD_PATTERN}|(?:第?[一二三四1-4]季度|Q[1-4])(?=$|[:：]))(?!\d)', re.I)
_BASIS = re.compile(r"(?:(?:for\s+)?(?:the\s+)?)?(?:(?:fiscal\s+)?"
                    r"(?:(?:one|two|three|four|six|nine|twelve|\d+)\s+)?"
                    r"(?:years?|periods?|quarters?|months?|weeks?)\s+ended)\b|As\s+(?:of|at)\b|At\b|截至|截止|於|于", re.I)
_ZH_BASIS = re.compile(rf"止(?:[個个]?年度|(?:財政|财政)年度|{_ZH_NUMBER}[個个]?月|半年)")


def _source(source, a, b):
    offset = source.get("text_span", [0])[0]
    return {**copy.deepcopy(source), "text_span": [offset + a, offset + b]}


def calendar_date(literal: str) -> str | None:
    text = literal.strip()
    if _CELL_DATE.fullmatch(text):
        text = re.sub(r'\s+', '', text)
    english = re.fullmatch(r"([A-Za-z]+)\.?\s+(\d{1,2}),?\s+((?:19|20)\d{2})", text)
    numeric = re.fullmatch(r"((?:19|20)\d{2})(?:-|年)(\d{1,2})(?:-|月)(\d{1,2})日?", text)
    day_first = re.fullmatch(r"(\d{1,2})\s*([A-Za-z]+)\.?\s*((?:19|20)\d{2})", text)
    slashed = re.fullmatch(r"(\d{1,2})/(\d{1,2})/((?:19|20)\d{2})", text)
    chinese = re.fullmatch(rf"({_ZH_NUMBER})年({_ZH_NUMBER})月({_ZH_NUMBER})日", text)

    def number(raw, *, year=False):
        if raw.isascii() and raw.isdigit():
            return int(raw) if not year or len(raw) == 4 else None
        digits = {char: index for index, char in enumerate("零一二三四五六七八九")}
        digits["〇"] = 0
        if year and len(raw) == 4 and all(char in digits for char in raw):
            return int("".join(str(digits[char]) for char in raw))
        if not year and len(raw) == 1 and raw in digits:
            return digits[raw]
        if not year and re.fullmatch(r"[一二三]?十[一二三四五六七八九]?", raw):
            a, b = raw.split("十")
            return 10 * (digits[a] if a else 1) + (digits[b] if b else 0)
        return None

    try:
        if english and english[1].lower() in _MONTH:
            return date(int(english[3]), _MONTH[english[1].lower()], int(english[2])).isoformat()
        if numeric:
            return date(int(numeric[1]), int(numeric[2]), int(numeric[3])).isoformat()
        if slashed:
            first, second, year = map(int, slashed.groups())
            if first == second or second > 12:
                return date(year, first, second).isoformat()
            if first > 12:
                return date(year, second, first).isoformat()
        if day_first and day_first[2].lower() in _MONTH:
            return date(int(day_first[3]), _MONTH[day_first[2].lower()], int(day_first[1])).isoformat()
        if chinese:
            return date(number(chinese[1], year=True), number(chinese[2]), number(chinese[3])).isoformat()
    except (ValueError, TypeError):
        return None
    return None


def date_interval(text):
    """Two complete calendar dates in printed start/end order, including their source spans."""
    interval = re.fullmatch(rf'\s*(?P<start>{DATE_PATTERN})\s*(?:[-–—至到]|to\b|through\b)\s*(?P<end>{DATE_PATTERN})[。.]?\s*', text, re.I)
    if interval and all(calendar_date(interval[name]) for name in ('start', 'end')):
        return interval
    return None


def period_column(text):
    """One complete printed column selector, retaining both parts of a joint heading."""
    match = PERIOD_COLUMN.match(text)
    if match:
        date_literal = match['joint_date'] or match['date']
        if date_literal:
            date_value = calendar_date(date_literal)
            if not date_value or match['joint_date'] and date_value[:4] != text[:4]:
                return None
    return match


def full_period_column(text):
    match = period_column(text)
    return bool(match and match.end() == len(text))


def _qualified_column(text, source):
    """A date and its printed accounting qualifier have distinct origins."""
    year = re.fullmatch(r'\s*(?P<year>(?:19|20)\d{2}年?)(?:\s*/\s*(?P<twin>[零〇一二三四五六七八九]{4}年))?'
                        r'(?:\s*[（(](?P<restated>Restated(?:\s*/\s*[經经]重述)?|[經经]重述)[)）])?'
                        r'(?P<role>金[額额])?\s*', text, re.I)
    quarter = re.fullmatch(r'\s*(?P<quarter>第?(?P<n>[一二三四1-4])季度)\s*[（(]\s*'
                           r'(?P<months>(?P<start>\d{1,2})\s*[-–至]\s*(?P<end>\d{1,2})月份?)\s*[）)]\s*', text)
    local_quarter = re.fullmatch(r'\s*(?P<period>第?[一二三四1-4]季度|Q[1-4])(?:\s*[（(]\s*(?P<unit>[^()（）]+?)\s*[）)])?\s*', text, re.I)
    if local_quarter and not quarter:
        q = {'period': local_quarter['period']}
        origins = {'period': _source(source, *local_quarter.span('period'))}
        if local_quarter['unit']:
            unit = read_unit_token(local_quarter['unit'], _source(source, *local_quarter.span('unit')))
            if not unit['matched']:
                return None
            for key in ('unit', 'currency'):
                if unit[key]:
                    q[key], origins[key] = unit[key], unit['sources'][key]
        return {'matched': True, 'qualifiers': q, 'qualifier_sources': origins, 'controls': [], 'label': ''}
    controls = []
    if year and any(year[key] for key in ('twin', 'restated', 'role')):
        if year['twin']:
            spelling = year['twin'][:-1].translate(str.maketrans('零〇一二三四五六七八九', '00123456789'))
            if spelling != year['year'].rstrip('年'):
                return None
            controls.append({'text': year['twin'], 'source': _source(source, *year.span('twin')),
                             'reason': 'same_printed_calendar_year_in_second_spelling'})
        roles = {'period': 'year', 'restatement': 'restated', 'column_role': 'role'}
        match = year
    elif quarter:
        number = int(quarter['n'].translate(str.maketrans('一二三四', '1234')))
        if int(quarter['start']) != number * 3 - 2 or int(quarter['end']) != number * 3:
            return None
        roles = {'period': 'quarter', 'period_basis': 'months'}
        match = quarter
    else:
        return None
    q = {role: match[group] for role, group in roles.items() if match[group]}
    origins = {role: _source(source, *match.span(roles[role])) for role in q}
    # The slash separates the two spellings; it has no period semantics.
    if year and year['twin']:
        a, b = year.end('year'), year.start('twin')
        controls.append({'text': text[a:b], 'source': _source(source, a, b), 'reason': 'printed_bilingual_separator'})
    return {'matched': True, 'qualifiers': q, 'qualifier_sources': origins, 'controls': controls, 'label': ''}


def read_period_label(text: str, source: dict[str, Any] | None = None, *, in_cell: bool = False) -> dict[str, Any]:
    source = source or {}
    if column := _qualified_column(text, source):
        return column
    if in_cell and (year := _CELL_YEAR.fullmatch(text)):
        return {'matched': True, 'qualifiers': {'period': year['period']},
                'qualifier_sources': {'period': _source(source, *year.span('period'))}, 'controls': [], 'label': ''}
    start = len(text) - len(text.lstrip())
    basis = _BASIS.match(text, start)
    cursor = basis.end() if basis else start
    while cursor < len(text) and text[cursor] in " \t\r\n:：":
        cursor += 1
    # Physical date headers can wrap after 年 or 月. Keep offsets in the
    # original cell, including both characters of a CRLF.
    matched_date = (_CELL_DATE.match(text, cursor) if in_cell else None) or _DATE.match(text, cursor)
    months = month_range(text, cursor)
    q, origins, controls = {}, {}, []
    if basis:
        q["period_basis"] = basis[0]
        origins["period_basis"] = _source(source, basis.start(), basis.end())
    period = months or (matched_date if matched_date and calendar_date(matched_date[0]) else None)
    if period:
        q["period"] = text[period.start():period.end()]
        origins["period"] = _source(source, period.start(), period.end())
        cursor = period.end()
    elif not basis or text[cursor:].strip():
        return {"matched": False, "qualifiers": {}, "qualifier_sources": {}, "label": text}
    suffix = _ZH_BASIS.match(text, cursor)
    if suffix:
        q["period_basis"] = suffix[0]
        origins["period_basis"] = _source(source, suffix.start(), suffix.end())
        if basis:
            controls.append({"text": basis[0], "source": _source(source, basis.start(), basis.end()),
                             "reason": "explicit_period_end_prefix"})
        cursor = suffix.end()
    remainder = text[cursor:].strip()
    if remainder:
        if remainder.startswith(("(", "（")):
            if not (remainder[0] == "(" and remainder[-1] == ")" or remainder[0] == "（" and remainder[-1] == "）"):
                return {"matched": False, "qualifiers": {}, "qualifier_sources": {}, "label": text}
            unit_text = remainder[1:-1].strip()
        else:
            unit_text = remainder
        unit = read_unit_token(unit_text)
        if not unit["matched"]:
            return {"matched": False, "qualifiers": {}, "qualifier_sources": {}, "label": text}
        unit_start = text.find(unit_text, cursor)
        printed = read_unit_token(unit_text, _source(source, unit_start, unit_start + len(unit_text)))
        q["unit"], origins["unit"] = printed["unit"], printed["sources"]["unit"]
        if printed["currency"]:
            q["currency"], origins["currency"] = printed["currency"], printed["sources"]["currency"]
    return {"matched": bool(q), "qualifiers": q, "qualifier_sources": origins, "controls": controls, "label": ""}
