"""Source-only explicit period scalar series and printed unit declarations.

This reader has no file or reference-writing interface. Each year is an
explicit position. Multiple values and deictic comparison periods are never
assigned roles merely by their position among numbers.
"""

from __future__ import annotations

import copy
import re
from typing import Any

from app.utils.measurement import unit_kind

from .measurement_evidence import read_measurement_label, read_measurement_literal, read_unit_token
from .period_evidence import DATE_PATTERN, date_interval, month_range, read_period_label
from .quantity import normalize_unit

_YEAR_TEXT = r"(?:19|20)\d{2}(?:年(?:度|末|初)?|(?!\d))"
_YEAR = re.compile(_YEAR_TEXT)
_PAIR = re.compile(r"\s*([^:：;；\n]+?)\s*[:：]\s*(.*)", re.S)
_CURRENCY_TEXT = r"人民币|人民幣|美元|港元|港币|港幣|欧元|歐元|日元|USD|RMB|CNY|HKD|EUR|JPY|[$€£¥]"
_CURRENCY = re.compile(_CURRENCY_TEXT, re.I)
_GROWTH = re.compile(r"本年比上年增[減减]|較上年同期增[減减]|较上年同期增[減减]|金[額额]同比[變变][動动]|同比[變变][動动]|增[減减](?:幅度)?|YoY(?:\s+change)?", re.I)
_DELTA = re.compile(r'(?:[變变]化|[變变][動动])(?:金?[額额])')
_PAIRED_CHANGE = re.compile(r'(?P<basis>增加\s*/\s*[（(]?[減减]少[）)]?)'
    r'(?P<amount>金[額额])\s*[:：]?\s*(?P<number>[^、;；]+)、\s*(?P<percent>百分比)\s*[:：]?\s*(?P<rate>[^、;；]+)')
_COMPARISON_FIELD = re.compile(
    r'(?:percentage\s+|percent\s+|absolute\s+)?(?:change|difference|variation)(?:\s*\(%\))?|'
    r'(?:[变變][动動]|[变變]化|差[异異])(?:率|幅度)?', re.I)
_CHANGE_DIRECTIONS = {"增长": "increase", "增長": "increase", "增加": "increase", "上升": "increase",
                      "下降": "decrease", "减少": "decrease", "減少": "decrease"}
_RELATIVE_PERIOD = r"(?:本|上|前|去|[当當])(?:[报報]告)?(?:年度?|季度?|月|期)(?:年?[末初])?"
_PRINTED_COMPARISON = re.compile(
    rf"(?P<basis>(?:{_RELATIVE_PERIOD})?(?:同比|[环環]比)|{_RELATIVE_PERIOD}(?:比|[较較]){_RELATIVE_PERIOD})"
    r"(?:\s+|\\n)?(?:增[减減](?:幅度)?|[变變][动動](?:幅度)?|[变變]化(?:率)?|增[长長]率)")
_DATED_CHANGE = re.compile(r'(?P<to>(?:19|20)\d{2}年)\s*(?:[較较]|比)\s*(?P<from>(?:19|20)\d{2}年)\s*'
                           r'(?P<label>(?:同比)?(?:[變变][動动]|增[減减]|[變变]化)(?:率|幅度)?)')
_DIRECTED_CHANGE = re.compile("|".join(_CHANGE_DIRECTIONS))
_UNSIGNED_MAGNITUDE = re.compile(r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+")
_CAUSE = re.compile(r"(?:(?:[报報]告期[内內])?[变變][动動](?:的?主要)?|主要)?原因|Reason|Cause", re.I)
_BASIS = re.compile(r"(?:截至|於|于)[^。;；\n，,]{1,35}(?:止年度|止期间|止期間|年度)|(?:於|于)\d{1,2}月\d{1,2}日")
_NONANNUAL = re.compile(r"第?[一二三四1234]季度|全年|(?:月均|年末)(?:余额|餘額|金[額额])|(?:Q[1-4]|Quarter\s+[1-4])", re.I)
_LOCAL_QUARTER = re.compile(r'(?:第?[一二三四1-4]季度|全年)(?=[：:\s(（+−–—0-9-])')
_NARRATIVE_DATE = re.compile(r"\s*(?:(?:19|20)\d{2}年(?:0?[1-9]|1[0-2])月份?|全年|[上下]半年)[，,\s]*")
_IDENTITY = re.compile(r"Name|Entity|Company|Subject|名称|名稱|姓名|主体|主體|公司名称|公司名稱|ID|Code|Ticker", re.I)
_ORDINARY_FIELD = re.compile(
    r"Date(?:\s*Time)?|Time|Timestamp|(?:Issue|Start|End|Maturity|Effective|Settlement)\s+date|"
    r"URL|URI|Website|Link|Identifier|Reference(?:\s+(?:No\.?|Number))?|Serial(?:\s+(?:No\.?|Number))?|"
    r"No\.?|编号|編號|序号|序號|日期|时间|時間|网址|網址|链接|鏈接|"
    r"(?:起息|到期|成立|生效|签署|簽署|发行|發行)日", re.I)
_CALENDAR_VALUE = re.compile(
    rf"{DATE_PATTERN}(?:(?:\s*|T)\d{{1,2}}:\d{{2}}(?::\d{{2}})?(?:Z|[+\-]\d{{2}}:\d{{2}})?)?[。.]?", re.I)
_CALENDAR_PREFIX = re.compile(DATE_PATTERN, re.I)
_YEAR_DIGITS = r"(?:19|20)\d{2}"
_QUARTER_FIRST = re.compile(rf"(?:Q(?P<short>\d+)|Quarter\s+(?P<long>\d+))\s+{_YEAR_DIGITS}(?=$|[\s:：，,])", re.I)
_QUARTER_YEAR_FIRST = re.compile(rf"{_YEAR_DIGITS}(?:\s+Q(?P<short>\d+)|年\s*第?(?P<zh>[一二三四\d]+)季度)(?=$|[\s:：，,])", re.I)
_ANNUAL_TOTAL = re.compile(rf"Total\s+{_YEAR_DIGITS}(?=$|[\s:：，,])", re.I)
_ATTRIBUTION = re.compile(r"(?P<metric>[^:：;；。！？!?\n]+?)(?P<relation>\s+attributable\s+to|[归歸][属屬][于於])\s*[:：]?\s*$", re.I)
_METRIC_PARENT = re.compile(r'(?:營業|营业|經營|经营)(?:收入|利潤|利润)(?:\s*/\s*[（(](?:虧損|亏损)[）)])?|Revenue|Operating\s+profit(?:\s*/\s*loss)?', re.I)


def _ordinary_field(label: str) -> bool:
    # A printed enumeration belongs to this field's label; this view is only
    # used to determine its role and never changes its text or source span.
    role = re.sub(r"^\s*\d+\s*[、.)）]\s*", "", label).strip()
    return bool(_IDENTITY.fullmatch(role) or _ORDINARY_FIELD.fullmatch(role))


def is_ordinary_scalar_field(label: str, value: str) -> bool:
    """Recognize a printed atomic metadata field without interpreting its value.

    This routing guard shares no field answer or expected context. A complete
    calendar-looking value stays intact even if the calendar date is invalid.
    """
    if re.search(r"[;；\n]", value):
        return False
    if _ordinary_field(label) or _CALENDAR_VALUE.fullmatch(value.strip()) or date_interval(value):
        return True
    return _dated_running_prose(value)


def _dated_running_prose(text):
    from .lexical_content import describes_action

    intro = _NARRATIVE_DATE.match(text)
    if not intro:
        return False
    sentence = re.split(r'[。！？;；]', text[intro.end():], maxsplit=1)[0]
    return (bool(re.match(r'[A-Za-z\u3400-\u9fff《“]', sentence)) and not re.search(r'[:：]', sentence)
            and describes_action(sentence))


def _period_position(text: str, source: dict[str, Any], start: int = 0) -> dict[str, Any] | None:
    """Read a printed selector, retaining its role rather than inventing dates."""
    fragment = text[start:]
    basis = re.match(r'(於|于|as\s+(?:of|at)\b|at\b)\s*', fragment, re.I)
    if basis:
        position = _period_position(text, source, start + basis.end())
        if position and position['kind'] == 'calendar_day':
            position['basis'] = {'text': basis[1], 'source': _source(source, start, start + basis.end(1))}
            return position
    months = month_range(text, start)
    if months:
        return {"kind": "month_range", "valid": True, "text": months[0], "end": months.end(),
                "source": _source(source, start, months.end())}
    calendar = _CALENDAR_PREFIX.match(fragment)
    if calendar:
        end = start + calendar.end()
        # A Chinese day marker proves the boundary before an adjacent scalar.
        # Numeric/English endings require a separator; 2028-03-3117 cannot be
        # split into an invented March 31 position followed by 17.
        bounded = calendar[0].endswith("日") or end == len(text) or text[end] in " \t:：，,"
        if bounded:
            label = calendar[0]
            parsed = read_period_label(label, _source(source, start, end))
            return {"kind": "calendar_day", "valid": parsed["matched"], "text": label,
                    "end": end, "source": _source(source, start, end)}
    for expression in (_QUARTER_FIRST, _QUARTER_YEAR_FIRST):
        quarter = expression.match(fragment)
        if quarter:
            number = next(value for value in quarter.groupdict().values() if value is not None)
            return {"kind": "quarter", "valid": number in {"1", "2", "3", "4", "一", "二", "三", "四"},
                    "text": quarter[0], "end": start + quarter.end(), "source": _source(source, start, start + quarter.end())}
    total = _ANNUAL_TOTAL.match(fragment)
    if total:
        return {"kind": "annual_total", "valid": True, "text": total[0], "end": start + total.end(),
                "source": _source(source, start, start + total.end())}
    year = _YEAR.match(fragment)
    if year:
        end = start + year.end()
        if "年" in year[0] and re.match(r"\d{1,2}月", text[end:]):
            return {"kind": "incomplete_calendar_selector", "valid": False, "text": fragment,
                    "end": len(text), "source": _source(source, start, len(text))}
        selector = {"kind": "year", "valid": True, "text": year[0], "end": end, "source": _source(source, start, end)}
        column = re.match(r'金[額额](?=[\s:：]*(?:[+−(（-]?\d|[—–]))', text[end:])
        if column and year[0].endswith('年'):
            selector.update(end=end + column.end(), column_role={'text': column[0], 'source': _source(source, end, end + column.end())})
        return selector
    return None


def _annual_scalar_start(text: str) -> bool:
    """Require a bounded printed selector and a following quantity to route.

    A bare YYYY key/value is still one ordinary scalar. A decimal starting
    with those digits cannot be divided into an invented year and value.
    """
    if _CALENDAR_VALUE.fullmatch(text.strip()):
        return False
    position = _period_position(text, {})
    if position is None:
        return False
    if not position["valid"]:
        return True
    remainder = text[position["end"]:]
    if position.get('basis', {}).get('text', '').isascii() and position.get('basis') and not re.match(r'\s*[:：]', remainder):
        return False
    if position["kind"] == "year" and "年" not in position["text"] and (not remainder or remainder[0] not in " \t:：，,"):
        return False
    payload = remainder.lstrip(" \t:：，,")
    if re.match(rf"(?:{_CURRENCY_TEXT})?\s*(?:[（(][+\-−]?\s*\d|[+\-−]?(?:\d|\.\d)|[—–-])", payload, re.I):
        return True
    # Explicit but unsupported annual multi-role labels remain pending. They
    # carry their own following quantity, rather than being an empty year.
    return bool(re.match(r"(?:余额|餘額|金[額额])\s*[+\-−]?\d", payload))


def _result() -> dict[str, Any]:
    return {"matched": False, "facts": [], "text_atoms": [], "controls": [], "consumed_spans": [],
            "text_projection_complete": False, "blockers": [], "issues": [], "pending_requirements": [], "scope": {}}


def _source(source: dict[str, Any], start: int, end: int) -> dict[str, Any]:
    span = source.get("text_span")
    offset = span[0] if isinstance(span, (tuple, list)) and len(span) == 2 and type(span[0]) is int else 0
    return {**copy.deepcopy(source), "text_span": [offset + start, offset + end]}


def printed_comparison_basis(label, source):
    """Read a relative comparison only when its complete printed column label matches."""
    header = read_measurement_label(label, source)
    text = header['label'] if header['matched'] else label.strip()
    origin = header['sources']['label'] if header['matched'] else _source(source, label.index(text), label.index(text) + len(text))
    match = _PRINTED_COMPARISON.fullmatch(text)
    if match and not _GROWTH.fullmatch(text):
        return {'text': match['basis'], 'source': _source(origin, *match.span('basis'))}


def _trim(text: str, start: int, end: int) -> tuple[int, int]:
    while start < end and text[start].isspace():
        start += 1
    while end > start and (text[end - 1].isspace() or text[end - 1] == "。"):
        end -= 1
    return start, end


def _parts(text: str, start: int = 0) -> list[tuple[int, int]]:
    return [_trim(text, start + match.start(), start + match.end())
            for match in re.finditer(r"[^;；。\n]+", text[start:]) if match[0].strip()]


def _atom(result: dict[str, Any], text: str, source: dict[str, Any], start: int, end: int, role: str) -> None:
    start, end = _trim(text, start, end)
    if start < end:
        result["text_atoms"].append({"text": text[start:end], "span": [start, end], "role": role,
                                     "source": _source(source, start, end)})


def _control(result: dict[str, Any], text: str, source: dict[str, Any], start: int, end: int, reason: str) -> None:
    if start < end:
        result["controls"].append({"text": text[start:end], "span": [start, end], "reason": reason,
                                   "source": _source(source, start, end)})


def _project(result: dict[str, Any], text: str, source: dict[str, Any]) -> None:
    owned = [False] * len(text)
    for item in [*result["text_atoms"], *result["controls"]]:
        for position in range(*item["span"]):
            owned[position] = True
    cursor = 0
    while cursor < len(text):
        if owned[cursor]:
            cursor += 1
            continue
        end = cursor + 1
        while end < len(text) and not owned[end]:
            end += 1
        fragment = text[cursor:end]
        if re.fullmatch(r"[\s:：;；，,。()（）.]+", fragment):
            _control(result, text, source, cursor, end, "explicit_series_separator")
        elif fragment.strip():
            result["blockers"].append({"reason": "series_unconsumed_text", "source": _source(source, cursor, end),
                                       "text": fragment, "layers": ["T", "B"]})
        cursor = end
    result["consumed_spans"] = sorted([
        {"span": item["span"], "text": item["text"], "role": item["role"], "source": item["source"]}
        for item in result["text_atoms"]
    ] + [{"span": item["span"], "text": item["text"], "role": "control", "source": item["source"]}
         for item in result["controls"]], key=lambda item: (item["span"][0], item["span"][1]))
    covered = {position for item in result["consumed_spans"] for position in range(*item["span"])}
    result["text_projection_complete"] = all(position in covered or character.isspace()
                                              for position, character in enumerate(text))


def _block(result: dict[str, Any], reason: str, text: str, source: dict[str, Any], start: int, end: int, **extra: Any) -> None:
    result["blockers"].append({"reason": reason, "source": _source(source, start, end), "layers": ["B"], **extra})
    result["pending_requirements"].append({"text": text[start:end], "source": _source(source, start, end), "reason": reason, **extra})
    _atom(result, text, source, start, end, "pending_requirement")


def _attribution_parent(parents, parent_declarations):
    names = [parent["text"] if isinstance(parent, dict) else parent for parent in parents]
    names = [name for name in names if isinstance(name, str) and (_ATTRIBUTION.fullmatch(name) or _METRIC_PARENT.fullmatch(name))]
    declarations = (list(parent_declarations) if parent_declarations is not None else
                    [parent for parent in parents if isinstance(parent, dict)])
    declared = [item for item in declarations if isinstance(item, dict)
                and isinstance(item.get("text"), str) and (_ATTRIBUTION.fullmatch(item["text"]) or _METRIC_PARENT.fullmatch(item["text"]))]
    if not names and not declared:
        return None
    if len(names) > 1 or len(declared) > 1:
        return {"reason": "series_attribution_parent_ambiguous", "parents": copy.deepcopy(declared), "parent_labels": names}
    if not declared:
        return {"reason": "series_attribution_parent_source_unavailable", "parent_labels": names}
    parent = declared[0]
    origin = parent.get("source")
    if not isinstance(origin, dict) or not origin.get("path") or origin.get("location") == "declared_parent_text":
        return {"reason": "series_attribution_parent_source_unavailable", "parent_labels": names or [parent["text"]]}
    if names and names != [parent["text"]]:
        return {"reason": "series_attribution_parent_path_conflict", "parents": copy.deepcopy(declared), "parent_labels": names}
    raw = parent["text"]
    start = len(raw) - len(raw.lstrip())
    end = len(raw.rstrip().rstrip(":：").rstrip())
    metric_owner = bool(_METRIC_PARENT.fullmatch(raw[start:end]))
    return {"parent": {"text": raw[start:end], "source": _source(origin, start, end)},
            "original": {"text": raw, "source": copy.deepcopy(origin)}, "label_span": [start, end],
            'kind': 'metric_owner' if metric_owner else 'attribution',
            "rule_id": "printed_metric_parent_and_entity_record" if metric_owner else "printed_attribution_parent_and_recipient"}


def _attribution_projection(result, text, source, binding):
    """Expose bounded aliases over only this reader's actual scalar objects."""
    child, parent, original = binding["child"], binding["parent"], binding["original"]
    objects, fields = [], []
    for index, fact in enumerate(result["facts"]):
        if not ({'attribution', 'metric_owner'} & fact.get("role_basis", {}).keys()):
            continue
        fact["id"] = f"series-attribution:{index}"
        fields.append({"fact_id": fact["id"], "attribute_source": copy.deepcopy(fact["attribute_source"]),
                       "value_source": copy.deepcopy(fact["value_source"]), "source": copy.deepcopy(fact["source"])})
        atoms = [{"text": fact["attribute"], "role": "label", "source": copy.deepcopy(fact["attribute_source"])},
                 {"text": fact["value"], "role": "value", "source": copy.deepcopy(fact["value_source"])}]
        for key in ("period", "period_basis", "unit"):
            if key in fact["qualifiers"] and key in fact["qualifier_sources"]:
                atoms.append({"text": fact["qualifiers"][key], "role": key, "source": copy.deepcopy(fact["qualifier_sources"][key])})
        objects.append({"source": copy.deepcopy(fact["source"]), "attribute": fact["attribute"],
                        "attribute_source": copy.deepcopy(fact["attribute_source"]), "value": fact["value"],
                        "value_source": copy.deepcopy(fact["value_source"]), "qualifiers": copy.deepcopy(fact["qualifiers"]),
                        "qualifier_sources": copy.deepcopy(fact["qualifier_sources"]), "text_atoms": atoms})
    if not fields:
        return
    result["parent_bindings"] = [{"kind": binding.get('kind', 'attribution'), "rule_id": binding["rule_id"],
        "parent": copy.deepcopy(parent), "child": copy.deepcopy(child), "facts": fields,
        **({"record_evidence": copy.deepcopy(binding["record_evidence"])} if binding.get("record_evidence") else {})}]
    result["projection_inputs"] = {"objects": objects, "locators": [{**copy.deepcopy(child), "role": "record_label"}],
        "source_fragments": [{"text": text, "source": copy.deepcopy(source)}, copy.deepcopy(original)]}
    a, b = binding["label_span"]
    for lo, hi in ((0, a), (b, len(original["text"]))):
        if hi > lo:
            result["controls"].append({"text": original["text"][lo:hi],
                "source": _source(original["source"], lo, hi), "reason": "explicit_attribution_parent_syntax"})


_CAPTION_WITH_UNIT = re.compile(
    r'(?P<title>[^:：。;；，,\n]+(?:項目|项目|數據|数据|情況|情况|金額|金额|[產产]量|表))'
    r'(?P<separator>[，,。]\s*)?(?:(?P<basis>(?:[於于]|截至)\d{1,2}月\d{1,2}日(?:止年度)?)[，,]\s*)?(?P<markers>(?:(?:[货貨][币幣]|金[额額])?(?:單位|单位)\s*[:：]\s*){1,3})(?P<value>.+)')


def following_table_declaration(text, source):
    """A completed table introduction may share its paragraph with the next table's units."""
    match = re.search(r'(?:列示如下|如下[表所示]*)[。.]\s*((?:(?:截至|[於于])\d{1,2}月\d{1,2}日'
                      r'(?:止年度)?[，,]\s*)?(?:金[額额])?[單单]位[:：][^。；;]+[。.]?)$', text)
    if not match:
        return None
    declaration = read_series_context(match[1], _source(source, *match.span(1)))
    if declaration['text_projection_complete'] and not declaration['blockers'] and 'unit' in declaration['qualifiers']:
        return declaration
    return None


def measure_cutoff_context(text, source):
    """A printed measure, unit and cutoff immediately before repeated date columns."""
    cutoff = re.fullmatch(r'([^，,。：:；;（）()]+)[（(]([^（）()]+)[）)][，,]\s*'
                          r'((?:[於于]|截至|截止)(?:1[0-2]|0?[1-9])月(?:3[01]|[12]\d|0?[1-9])日)[。.]?', text)
    if not cutoff:
        return None
    unit = read_unit_token(cutoff[2], _source(source, *cutoff.span(2)))
    if not unit['matched']:
        return None
    result = _result()
    result.update(matched=True, qualifiers={}, qualifier_sources={}, source=copy.deepcopy(source))
    for role, number in [('table_caption', 1), ('unit', 2), ('period_basis', 3)]:
        result['qualifiers'][role] = cutoff[number]
        result['qualifier_sources'][role] = _source(source, *cutoff.span(number))
        _atom(result, text, source, *cutoff.span(number), role)
    if unit['currency']:
        result['qualifiers']['currency'] = unit['currency']
        result['qualifier_sources']['currency'] = unit['sources']['currency']
    _project(result, text, source)
    return result


def read_series_context(text: str, source: dict[str, Any], *, scope: tuple[str, ...] | list[str] = ()) -> dict[str, Any]:
    """Read only explicit declaration clauses, with property-specific units."""
    caption = _CAPTION_WITH_UNIT.fullmatch(text)
    if caption:
        from .cjk_circumstances import nominal
        from .narrative_requirements import _Reader, _Unknown

        reader = _Reader(text, source, scope)
        try:
            phrase = nominal(reader, *caption.span('title'))
            reader.annotate_sources(phrase)
        except _Unknown:
            caption = None
        else:
            markers = list(re.finditer(r'(?P<key>(?:[货貨][币幣]|金[额額])?(?:單位|单位))\s*[:：]\s*', caption['markers']))
            start = caption.start('basis') if caption['basis'] else caption.start('markers') + markers[-1].start()
            result = read_series_context(text[start:], _source(source, start, len(text)), scope=scope)
            for collection in ('text_atoms', 'controls', 'consumed_spans'):
                for item in result[collection]:
                    item['span'] = [start + a for a in item['span']]
            result['source'] = copy.deepcopy(source)
            result['caption'] = {'text': caption['title'], 'source': _source(source, *caption.span('title')), 'logic': phrase}
            _atom(result, text, source, *caption.span('title'), 'caption')
            if caption['separator']:
                _control(result, text, source, *caption.span('separator'), 'caption_unit_separator')
            for marker in markers:
                a = caption.start('markers') + marker.start()
                _atom(result, text, source, a, a + len(marker['key']), 'label')
            result['qualifiers']['table_caption'] = caption['title']
            result['qualifier_sources']['table_caption'] = _source(source, *caption.span('title'))
            _project(result, text, source)
            return result
    result = _result()
    result.update(qualifiers={}, qualifier_sources={}, attribute_units={}, unit_exceptions=[],
                  comparison_periods={}, scope=list(scope), source=copy.deepcopy(source))
    marker = re.search(r"(?:单位|單位|Units?|币种|幣種|Currency|期间|期間|Period|本年|上年)\s*[:：]", text, re.I)
    printed_year_end = re.fullmatch(r'截至(?:1[0-2]|0?[1-9])月(?:3[01]|[12]\d|0?[1-9])日止年度[。.]?', text.strip())
    if not marker and not printed_year_end:
        return result
    result["matched"] = True
    from .measurement_evidence import adjacent_currency_key

    split = adjacent_currency_key(text)
    segments = _parts(text) if split is None else [*_parts(text[:split]), *_parts(text, split)]
    for start, end in segments:
        fragment = text[start:end]
        basis = _BASIS.match(fragment)
        if basis:
            result["qualifiers"]["period_basis"] = basis[0]
            result["qualifier_sources"]["period_basis"] = _source(source, start, start + basis.end())
            _atom(result, text, source, start, start + basis.end(), "period_basis")
            start += basis.end()
            # A sign convention printed between the date and the unit has
            # its own literal span and does not consume the following declaration.
            sign = re.match(r'[（(][^0-9，,；;：:。()/（）]{1,12}[）)]\s*/\s*[^0-9，,；;：:。()/（）]{1,12}(?=[，,])', text[start:end])
            if sign:
                result['sign_convention'] = {'text': sign[0], 'source': _source(source, start, start + sign.end())}
                _atom(result, text, source, start, start + sign.end(), 'display_sign')
                start += sign.end()
            while start < end and text[start] in " ，,":
                start += 1
            if start == end:
                continue
            fragment = text[start:end]
        year_prefix = re.match(rf"({_YEAR_TEXT})\s*[，,]\s*", fragment)
        if year_prefix:
            result["qualifiers"]["period"] = year_prefix[1]
            result["qualifier_sources"]["period"] = _source(source, start, start + year_prefix.end(1))
            _atom(result, text, source, start, start + year_prefix.end(1), "period")
            start += year_prefix.end()
            fragment = text[start:end]
        pair = _PAIR.fullmatch(fragment)
        if pair and re.fullmatch(r"币种|幣種|Currency", pair[1].strip(), re.I) and _CURRENCY.fullmatch(pair[2].strip()):
            result["qualifiers"]["currency"] = pair[2].strip()
            result["qualifier_sources"]["currency"] = _source(source, start + pair.start(2), start + pair.end(2))
            _atom(result, text, source, start + pair.start(2), start + pair.end(2), "currency")
            _control(result, text, source, start + pair.start(1), start + pair.start(2), "explicit_currency_declaration_key")
            continue
        if pair and re.fullmatch(r"期间|期間|Period", pair[1].strip(), re.I) and _YEAR.fullmatch(pair[2].strip()):
            result["qualifiers"]["period"] = pair[2].strip()
            result["qualifier_sources"]["period"] = _source(source, start + pair.start(2), start + pair.end(2))
            _atom(result, text, source, start + pair.start(2), start + pair.end(2), "period")
            _control(result, text, source, start + pair.start(1), start + pair.start(2), "explicit_period_declaration_key")
            continue
        if pair and pair[1].strip() in {"本年", "上年"} and _YEAR.fullmatch(pair[2].strip()):
            key, value = pair[1].strip(), pair[2].strip()
            result["comparison_periods"]["to_period" if key == "本年" else "from_period"] = {
                "value": value, "source": _source(source, start + pair.start(2), start + pair.end(2))}
            _atom(result, text, source, start + pair.start(2), start + pair.end(2), "period")
            _control(result, text, source, start + pair.start(1), start + pair.start(2), "explicit_comparison_period_label")
            continue
        declaration = re.fullmatch(r"(?P<label>.*?)(?:单位|單位|Units?)\s*[:：]\s*(?P<unit>[^()（）]+?)"
                                   r"(?:[（(](?:(?P<exception>[^()（）]+?)(?:另列)|(?P<override>另[註注]者除外)|"
                                   r"(?P<row>[^()（）:：]+?)(?:另[註注]|[:：]\s*(?P<alternate>[^()（）:：]+)))[)）])?", fragment, re.I)
        if declaration is None or not read_unit_token(declaration["unit"].strip())["matched"]:
            _block(result, "series_context_declaration_unsupported", text, source, start, end)
            continue
        label, unit = declaration["label"].strip(), declaration["unit"].strip()
        unit_start, unit_end = start + declaration.start("unit"), start + declaration.end("unit")
        unit_start, unit_end = _trim(text, unit_start, unit_end)
        unit_source = _source(source, unit_start, unit_end)
        _atom(result, text, source, unit_start, unit_end, "unit")
        _control(result, text, source, start, start + declaration.start("unit"), "explicit_unit_declaration_key")
        if label in {"", "金额", "金額", "Amount"} or label in {"货币", "貨幣"} and unit_kind(unit) == "money":
            result["qualifiers"]["unit"] = unit
            result["qualifier_sources"]["unit"] = unit_source
            printed_unit = read_unit_token(unit, unit_source)
            if printed_unit["currency"]:
                result["qualifiers"]["currency"] = printed_unit["currency"]
                result["qualifier_sources"]["currency"] = printed_unit["sources"]["currency"]
        else:
            result["attribute_units"][label] = {"unit": unit, "source": unit_source}
        if declaration["exception"]:
            exception_start, exception_end = start + declaration.start("exception"), start + declaration.end("exception")
            result["unit_exceptions"].append({"attribute": declaration["exception"].strip(), "source": _source(source, exception_start, exception_end)})
            _atom(result, text, source, exception_start, exception_end, "unit_scope_exception")
            _control(result, text, source, exception_end, start + declaration.end() - 1, "explicit_unit_scope_exception_marker")
        if declaration['override']:
            a, b = start + declaration.start('override'), start + declaration.end('override')
            _atom(result, text, source, a, b, 'unit_scope_exception')
            result.setdefault('explicit_unit_overrides', []).append({'attribute': label, 'text': text[a:b], 'source': _source(source, a, b)})
        if declaration['row']:
            a, b = start + declaration.start('row'), start + declaration.end('row')
            rule = {'row': text[a:b], 'row_source': _source(source, a, b)}
            _atom(result, text, source, a, b, 'unit_scope_exception')
            if declaration['alternate']:
                lo, hi = start + declaration.start('alternate'), start + declaration.end('alternate')
                alternate = read_unit_token(text[lo:hi], _source(source, lo, hi))
                if not alternate['matched']:
                    _block(result, 'series_context_declaration_unsupported', text, source, lo, hi)
                    continue
                rule.update(unit=alternate['unit'], source=alternate['sources']['unit'])
                _atom(result, text, source, lo, hi, 'unit')
            else:
                _control(result, text, source, b, b + 2, 'explicit_local_unit_in_record')
            result.setdefault('row_unit_overrides', {}).setdefault(label, []).append(rule)
    _project(result, text, source)
    return result


def _read_scalar(text: str, source: dict[str, Any], start: int, end: int, result: dict[str, Any],
                 q: dict[str, Any], sources: dict[str, Any], *, note_marks=None) -> tuple[str, dict[str, Any], dict[str, Any], dict[str, Any]] | None:
    start, end = _trim(text, start, end)
    payload = text[start:end]
    if "、" in payload or _NONANNUAL.match(payload):
        _block(result, "series_value_roles_unsupported", text, source, start, end)
        return None
    if re.search(r"約|约|[=×÷]|\bper\b", payload, re.I):
        from .quantity import PHYSICAL_UNITS

        relation = re.fullmatch(r'([^約约=×÷]+?)([約约=])([^約约=×÷]+)', payload)
        if relation:
            left_origin = _source(source, start, start + relation.end(1))
            left = read_measurement_literal(relation[1], left_origin)
            right_start = start + relation.start(3)
            right = read_measurement_literal(relation[3], _source(source, right_start, end))
            if left['unit'] in PHYSICAL_UNITS and right['unit'] in PHYSICAL_UNITS:
                q, sources = dict(q), dict(sources)
                for role in ('unit', 'currency'):
                    q.pop(role, None)
                    sources.pop(role, None)
                for key, role in [('conversion_input', 'value'), ('conversion_input_unit', 'unit')]:
                    q[key], sources[key] = left[role], left['sources'][role]
                    a, b = left[role + '_span']
                    _atom(result, text, source, start + a, start + b, role)
                q['conversion_operator'] = relation[2]
                sources['conversion_operator'] = _source(source, start + relation.start(2), right_start)
                _atom(result, text, source, start + relation.start(2), right_start, 'operator')
                return _read_scalar(text, source, right_start, end, result, q, sources)
        _block(result, "series_compound_measurement_unsupported", text, source, start, end)
        return None
    printed = read_measurement_literal(payload, _source(source, start, end))
    annotated = None
    if (note_marks and not printed['matched'] and (mark := re.fullmatch(r'(.+?[0-9]|[0-9])([⁰¹²³⁴⁵⁶⁷⁸⁹]+)', payload))
            and mark[2].translate(str.maketrans('⁰¹²³⁴⁵⁶⁷⁸⁹', '0123456789')) in note_marks):
        base = read_measurement_literal(mark[1], _source(source, start, start + mark.end(1)))
        if base['matched']:
            printed, annotated = base, mark
    if not printed["matched"] and payload.endswith("."):
        without_terminator = read_measurement_literal(payload[:-1], _source(source, start, end - 1))
        if without_terminator["matched"]:
            printed = without_terminator
            end -= 1
            payload = text[start:end]
    if not printed["matched"] and (missing := re.fullmatch(r"([—–-])\s*(.*)", payload)):
        unit = read_unit_token(missing[2], _source(source, start + missing.start(2), end))
        if not missing[2].strip() or unit["matched"]:
            printed.update(matched=True, value=missing[1], value_span=[0, 1], unit=unit["unit"], currency=unit["currency"])
            printed["unit_span"] = [missing.start(2) + a for a in unit["unit_span"]] if unit["unit_span"] else None
            printed["sources"].update(unit["sources"])
    if not printed["matched"]:
        _block(result, "series_scalar_syntax_unsupported", text, source, start, end)
        return None
    q, sources = copy.deepcopy(q), copy.deepcopy(sources)
    if annotated:
        # A matching printed marker in the adjacent note list identifies
        # this character separately from the digits of the measurement.
        a, b = start + annotated.start(2), start + annotated.end(2)
        q['printed_superscript'], sources['printed_superscript'] = annotated[2], _source(source, a, b)
        _atom(result, text, source, a, b, 'printed_superscript')
    value_start, value_end = [start + a for a in printed["value_span"]]
    value_start, value_end = _trim(text, value_start, value_end)
    value = text[value_start:value_end]
    _atom(result, text, source, value_start, value_end, "value")
    if printed["unit"]:
        unit_start, unit_end = [start + a for a in printed["unit_span"]]
        unit = printed["unit"]
        q["unit"], sources["unit"] = unit, copy.deepcopy(printed["sources"]["unit"])
        _atom(result, text, source, unit_start, unit_end, "unit")
        if printed["currency"]:
            q["currency"] = printed["currency"]
            sources["currency"] = copy.deepcopy(printed["sources"]["currency"])
        elif (unit.endswith("股") or unit in {"%", "‰", "人", "吨", "噸", "件", "天", "次", "户", "戶"}
              or normalize_unit(unit)["dimension"] == "ratio_delta"):
            q.pop("currency", None)
            sources.pop("currency", None)
    return value, q, sources, {"value_source": _source(source, value_start, value_end),
                              "raw_source": _source(source, start, end), "raw_value": text[start:end]}


def _read_growth_scalar(text: str, source: dict[str, Any], start: int, end: int, result: dict[str, Any],
                        q: dict[str, Any], sources: dict[str, Any]
                        ) -> tuple[str, dict[str, Any], dict[str, Any], dict[str, Any]] | None:
    """Keep a printed ratio-change direction separate from unsigned magnitude.

    This finite form does not turn a direction into a numeric sign, infer a
    unit from the annual values, or resolve comparison years. A named shared
    unit is usable only with its own actual source declaration.
    """
    start, end = _trim(text, start, end)
    direction = _DIRECTED_CHANGE.match(text, start, end)
    if direction is None:
        if text[start:end][:1] in {'(', '（'} and text[end - 1:end] == {'(': ')', '（': '）'}[text[start]]:
            inner = read_measurement_literal(text[start + 1:end - 1])
            if inner['matched'] and inner['unit'] in {'%', '‰'} and _UNSIGNED_MAGNITUDE.fullmatch(inner['value']):
                parsed = _read_scalar(text, source, start + 1, end - 1, result, q, sources)
                parsed[3].update(raw_source=_source(source, start, end), raw_value=text[start:end],
                    accounting_sign_sources=[_source(source, start, start + 1), _source(source, end - 1, end)])
                return parsed
        return _read_scalar(text, source, start, end, result, q, sources)
    magnitude_start = direction.end()
    while magnitude_start < end and text[magnitude_start].isspace():
        magnitude_start += 1
    payload = text[magnitude_start:end]
    printed = read_measurement_literal(payload, _source(source, magnitude_start, end))
    if not printed["matched"] and payload.endswith("."):
        printed = read_measurement_literal(payload[:-1], _source(source, magnitude_start, end - 1))
    if not printed["matched"] or _UNSIGNED_MAGNITUDE.fullmatch(printed["value"]) is None:
        _block(result, "series_directed_change_magnitude_unsupported", text, source, start, end)
        return None
    unit = printed["unit"] or q.get("unit")
    unit_source = printed["sources"].get("unit") if printed["unit"] else sources.get("unit")
    if (not unit or normalize_unit(unit)["dimension"] not in {"ratio", "ratio_delta"}
            or not isinstance(unit_source, dict) or not unit_source.get("path")):
        _block(result, "series_directed_change_ratio_unit_unresolved", text, source, start, end)
        return None
    parsed = _read_scalar(text, source, magnitude_start, end, result, q, sources)
    if parsed:
        parsed[1]["change_direction"] = _CHANGE_DIRECTIONS[direction[0]]
        parsed[2]["change_direction"] = _source(source, direction.start(), direction.end())
        _atom(result, text, source, direction.start(), direction.end(), "change_direction")
        # Preserve the complete printed payload while retaining an exact,
        # separate source span for the unsigned numeric token itself.
        raw_end = magnitude_start + len(parsed[3]["raw_value"])
        parsed[3]["raw_source"] = _source(source, start, raw_end)
        parsed[3]["raw_value"] = text[start:raw_end]
    return parsed


def _closed_yoy_periods(facts, label, attribute):
    """Bind explicit YoY to a closed two-position series of this metric.

    The printed comparison operator, complete row membership, consecutive
    calendar years and identical remaining date/basis are all necessary.
    Mere neighboring years, a third position or a generic change label do not
    select a pair. No missing year or change amount is calculated.
    """
    comparison = _PRINTED_COMPARISON.fullmatch(label)
    if (not re.fullmatch(r"(?:金[額额])?同比[變变][動动]|YoY(?:\s+change)?", label, re.I)
            and not (comparison and comparison['basis'] in {'本年同比', '本年度同比'})):
        return {}
    if len(facts) != 2 or any(fact.get("attribute") != attribute for fact in facts):
        return {}
    positions = []
    for fact in facts:
        raw = fact.get("qualifiers", {}).get("period", "")
        match = re.fullmatch(r"((?:19|20)\d{2})(年(?:度|末|初|\d{1,2}月\d{1,2}日)?|)", raw)
        origin = fact.get("qualifier_sources", {}).get("period")
        if match is None or not origin:
            return {}
        positions.append((int(match[1]), match[2], raw, origin))
    positions.sort(key=lambda item: item[0])
    before, current = positions
    if current[0] - before[0] != 1 or before[1] != current[1]:
        return {}
    return {key: {"value": position[2], "source": copy.deepcopy(position[3])}
            for key, position in (("from_period", before), ("to_period", current))}


def closed_date_change_periods(facts, attribute):
    from .period_evidence import calendar_date

    if len(facts) != 2 or any(f.get('attribute') != attribute for f in facts):
        return {}
    positions = []
    for fact in facts:
        label = fact.get('qualifiers', {}).get('period', '')
        origin = fact.get('qualifier_sources', {}).get('period')
        date = calendar_date(label)
        if date is None or not origin:
            return {}
        positions.append((date, label, origin))
    positions.sort()
    if positions[0][0] == positions[1][0]:
        return {}
    return {key: {'value': position[1], 'source': copy.deepcopy(position[2])}
            for key, position in zip(('from_period', 'to_period'), positions, strict=True)}


def _bind_printed_series_parent(result, text, source, parents, declarations, context, qualifiers, qualifier_sources, scope):
    """A printed 其中 member refers to its actual list parent metric label.

    Read the parent independently without its children or their answers. Its
    label supplies membership only, never a year, amount, currency or unit.
    """
    cue = re.match(r"\s*(其中)(?:[，,]|[:：](?=\s*[^:：；;]+[:：]))\s*", text)
    if (cue is None and not parents) or result["blockers"] or not result["facts"]:
        return
    def pending():
        if cue:
            _block(result, "series_membership_parent_unresolved", text, source, *cue.span(1), layers=["B", "L"])

    if not parents or len(parents) != len(declarations):
        pending()
        return
    next_line = (source.get("lines") or [0])[0]
    periods = {f["qualifiers"]["period"] for f in result["facts"] if "period" in f["qualifiers"]}
    rows = []
    for depth in reversed(range(len(parents))):
        name, declaration = parents[depth], declarations[depth]
        if not isinstance(declaration, dict) or declaration.get("text") != name:
            pending()
            return
        origin = declaration.get("source", {})
        same_stream = (origin.get('path') == source.get('path') or origin.get('page') == source.get('page')
                       and all(re.fullmatch(r'markdown:L\d+:\d+', s.get('path') or '') for s in (source, origin)))
        if not same_stream or not origin.get("lines") or origin["lines"][1] >= next_line:
            pending()
            return
        parsed = read_series_requirements(name, origin, context=context, qualifiers=qualifiers,
                                          qualifier_sources=qualifier_sources, scope=scope, parents=parents[:depth],
                                          parent_declarations=declarations[:depth])
        annual = [f for f in parsed["facts"] if f["qualifiers"].get("period")]
        if (rows and re.fullmatch(r'(?:加|[減减]|Add|Less)\s*[:：]', name, re.I)
                and declaration.get('role') == 'list_parent'):
            end = len(name.rstrip('：:').strip())
            rows.append({'role': 'row_group', 'text': name[:end], 'source': _source(origin, 0, end)})
            next_line = origin['lines'][0]
            continue
        if (not parsed["matched"] or parsed["blockers"] or not annual or len({f["attribute"] for f in annual}) != 1
                or len(parents) > 1 and (len(periods) < 2 or {f["qualifiers"]["period"] for f in annual} != periods)):
            pending()
            return
        rows.append({"role": "row_group", "text": annual[0]["attribute"], "source": copy.deepcopy(annual[0]["attribute_source"])})
        next_line = origin["lines"][0]
    rows.reverse()
    owner = rows[-1]
    path = [row["text"] for row in rows]
    old_label = result["facts"][0]["attribute"]
    prefix_end = cue.end() if cue else 0
    if cue and not old_label.startswith(text[:prefix_end]):
        if not text.startswith(old_label, prefix_end):
            return
        label = old_label
    else:
        label = old_label[prefix_end:]
    for fact in result["facts"]:
        if fact["attribute"] == old_label:
            fact["attribute"] = label
            fact["attribute_source"] = _source(source, prefix_end, prefix_end + len(label))
            fact["source"]["attribute_source"] = copy.deepcopy(fact["attribute_source"])
        elif fact["subject"] == old_label:
            fact["subject"] = label
        fact["identity_facets"]["group"] = path.copy() if len(path) > 1 else path[0]
        fact["row_evidence"] = copy.deepcopy(rows)
        fact["qualifiers"].update(parent_metric=owner["text"])
        fact["qualifier_sources"].update(parent_metric=copy.deepcopy(owner["source"]))
        if cue:
            fact["qualifiers"]["membership_operator"] = cue[1]
            fact["qualifier_sources"]["membership_operator"] = _source(source, *cue.span(1))
        fact["source"]["qualifier_sources"] = copy.deepcopy(fact["qualifier_sources"])
    result["series_membership"] = {"parent": copy.deepcopy(declarations[-1]), "ancestors": copy.deepcopy(declarations),
        "metric": owner["text"], "metric_source": copy.deepcopy(owner["source"]), "member": label,
        **({"operator_source": _source(source, *cue.span(1))} if cue else {})}


def repeated_change_columns(entries):
    """Find peer rows which actually print the same two periods and change column."""
    from .enumeration_context import same_printed_stream

    previous = None
    for kind, text, parents, band, source in entries:
        prior, previous = previous, None
        if kind not in {'item', 'list_item'} or not band or not re.search(r'[;；]\s*增[減减]', text):
            continue
        row = _PAIR.fullmatch(text)
        if not row:
            continue
        parts = _parts(text, row.start(2))
        if len(parts) not in {3, 4} or len(parts) == 4 and not (
                (reason := _PAIR.fullmatch(text[parts[3][0]:parts[3][1]])) and _CAUSE.fullmatch(reason[1])):
            continue
        periods = []
        for a, b in parts[:2]:
            pos = _period_position(text[a:b], _source(source, a, b))
            if not pos or pos['kind'] != 'year' or not pos['valid']:
                break
            raw = text[a + pos['end']:b].strip(' :：')
            if raw not in {'-', '–', '—'} and not read_measurement_literal(raw)['matched']:
                break
            periods.append({'text': pos['text'], 'source': pos['source']})
        a, b = parts[2]
        label = re.fullmatch(r'(增[減减](?:幅度)?)[\s:：]*([\d.,%‰()（）−+—–-]+)', text[a:b])
        if len(periods) != 2 or periods[0]['text'] == periods[1]['text'] or not label:
            continue
        lines = source.get('block_lines') or source.get('lines')
        if not lines:
            continue
        own = {'metric': row[1], 'source': source, 'label': label[1], 'label_source': _source(source, a, a + label.end(1)),
               'periods': periods}
        axis = (list(band), list(parents), source.get('page'), label[1], [p['text'] for p in periods])
        if (prior and prior[0] == axis and lines[0] == prior[1] + 1 and own['metric'] != prior[2]['metric']
                and same_printed_stream(source, prior[2]['source'])):
            yield source, prior[2]
            yield prior[2]['source'], own
        previous = (axis, lines[1], own)


def read_series_requirements(text: str, source: dict[str, Any], *, context: dict[str, Any] | None = None, note_marks=None, peer_change=None,
                              subject: str = "", attribute: str | None = None,
                              subject_source: dict[str, Any] | None = None,
                              attribute_source: dict[str, Any] | None = None,
                              parents: tuple[str, ...] | list[str] = (), qualifiers: dict[str, Any] | None = None,
                              parent_declarations: list[dict[str, Any]] | tuple[dict[str, Any], ...] | None = None,
                              qualifier_sources: dict[str, Any] | None = None,
                              identity_facets: dict[str, Any] | None = None,
                              scope: tuple[str, ...] | list[str] = ()) -> dict[str, Any]:
    """Read explicit period scalars; never infer roles from multiple values."""
    result = _result()
    record_subject = subject
    fact_facets = copy.deepcopy(identity_facets or {})
    result["scope"] = {"subject": subject, "attribute": attribute, "identity_facets": copy.deepcopy(identity_facets or {}), "scope": list(scope)}
    pair = _PAIR.fullmatch(text)
    signed = re.fullmatch(r'\s*([加減减]\s*[:：]\s*[^:：;；。\n]+?)\s*[:：]\s*(.+)', text, re.S)
    if signed and _annual_scalar_start(signed[2].strip()):
        pair = signed
    introduction = re.match(r'\s*(?:其中|including)\s*[:：]\s*', text, re.I)
    if introduction:
        named = _PAIR.fullmatch(text, introduction.end())
        if named and _annual_scalar_start(named[2].strip()):
            pair = named
            _atom(result, text, source, 0, introduction.end(), 'membership_operator')
    # A qualified row label can contain its own colon before the explicit
    # unit and the first period. Preserve the entire label and its offset.
    nested = re.fullmatch(r'\s*([^:：;；\n]+[:：]\s*[^:：;；\n]+\s+/\s*[^/:：;；\n]+?)\s*[:：]\s*(.+)', text, re.S)
    if nested and _annual_scalar_start(nested[2]) and read_unit_token(nested[1].rsplit('/', 1)[1].strip())['matched']:
        pair = nested
    if (pair and is_ordinary_scalar_field(pair[1], pair[2])) or (attribute and _ordinary_field(attribute)):
        return result
    body_start = 0
    main_attribute_source = copy.deepcopy(attribute_source)
    field_unit, field_unit_source = None, None
    if (pair and not re.search(r"[。！？!?《》“”「」]", pair[1])
            and (_annual_scalar_start(pair[2].strip()) or _NONANNUAL.match(pair[2].strip()))):
        attribute = pair[1].strip()
        # Locate the match in the unstripped original input for exact spans.
        outer = pair
        body_start = outer.start(2)
        label = outer[1]
        declared = read_measurement_label(label, _source(source, outer.start(1), outer.end(1)))
        if not declared["matched"]:
            suffix = re.fullmatch(r"(?P<label>.+?)\s+/\s+(?P<unit>[^/]+?)\s*", label)
            if suffix:
                unit_source = _source(source, outer.start(1) + suffix.start("unit"), outer.start(1) + suffix.end("unit"))
                unit = read_unit_token(suffix["unit"], unit_source)
                if unit["matched"]:
                    declared = {"matched": True, "label": suffix["label"], "unit": unit["unit"],
                        "label_span": [suffix.start("label"), suffix.end("label")],
                        "unit_span": [suffix.start("unit"), suffix.end("unit")],
                        "sources": {"label": _source(source, outer.start(1) + suffix.start("label"), outer.start(1) + suffix.end("label")),
                                    "unit": copy.deepcopy(unit["sources"]["unit"])}}
                    _control(result, text, source, outer.start(1) + suffix.end("label"), outer.start(1) + suffix.start("unit"),
                             "explicit_unit_suffix_separator")
        if declared["matched"]:
            attribute, field_unit = declared["label"], declared["unit"]
            main_attribute_source = copy.deepcopy(declared["sources"]["label"])
            _atom(result, text, source, *[outer.start(1) + a for a in declared["label_span"]], "label")
            _atom(result, text, source, *[outer.start(1) + a for a in declared["unit_span"]], "unit")
            field_unit_source = copy.deepcopy(declared["sources"]["unit"])
        else:
            main_attribute_source = _source(source, outer.start(1), outer.end(1))
            _atom(result, text, source, outer.start(1), outer.end(1), "label")
    parts = _parts(text, body_start)
    # Bare running prose and a standalone printed month have no value axis.
    # Keep a malformed date followed by a value in the series validator.
    if not attribute and not body_start and (
            re.fullmatch(r'(?:19|20)\d{2}年(?:0?[1-9]|1[0-2])月[。.]?', text.strip())
            or re.match(r'\s*(?:Q[1-4]|Quarter\s+[1-4])\s+[A-Za-z]{2}', text, re.I)):
        return _result()
    if not attribute and not body_start and _dated_running_prose(text):
        return _result()
    if not parts or not (_annual_scalar_start(text[parts[0][0]:parts[0][1]]) or _NONANNUAL.match(text[parts[0][0]:parts[0][1]])):
        return _result()
    result["matched"] = True
    attribution = _attribution_parent(parents, parent_declarations)
    if (attribution and attribution.get('kind') == 'metric_owner'
            and re.fullmatch(r'Sub[- ]?total|小計|小计', attribute or '', re.I)):
        # A printed subtotal metric is not an entity/department record whose
        # metric may be supplied by the parent. Keep its actual field label.
        attribution = None
    if attribution:
        issue = attribution.get("reason")
        if issue or main_attribute_source is None or pair is None:
            result["text_atoms"], result["controls"] = [], []
            _block(result, issue or "series_attribution_recipient_source_unavailable", text, source, 0, len(text),
                   layers=["B", "L"], attribution=copy.deepcopy(attribution))
            _project(result, text, source)
            return result
        child = {"text": attribute, "source": copy.deepcopy(main_attribute_source)}
        attribution["child"] = child
        for atom in result["text_atoms"]:
            if atom["role"] == "label" and atom["source"] == main_attribute_source:
                atom["role"] = "locator"
        subject, attribute = child["text"], attribution["parent"]["text"]
        main_attribute_source = copy.deepcopy(attribution["parent"]["source"])
        result["scope"]["subject"] = subject
        if record_subject:
            proved = isinstance(subject_source, dict) and subject_source.get("path") and subject_source.get("location") != "declared_parent_text"
            conflict = "record_subject" in fact_facets and fact_facets["record_subject"] != record_subject
            if not proved or conflict:
                issue = {"reason": "series_attribution_record_scope_conflict" if conflict else "series_attribution_record_subject_source_unavailable",
                         "kind": "record_subject_scope", "text": text, "source": copy.deepcopy(source),
                         "layers": ["B", "L"], "record_subject": record_subject,
                         "subject_source": copy.deepcopy(subject_source), "identity_facets": copy.deepcopy(fact_facets)}
                result["pending_requirements"].append(issue)
                result["blockers"].append(copy.deepcopy(issue))
                fact_facets.pop("record_subject", None)
            else:
                fact_facets["record_subject"] = record_subject
                attribution["record_evidence"] = {"record_subject": {"text": record_subject, "source": copy.deepcopy(subject_source)},
                                                  "recipient": copy.deepcopy(child)}
    context = copy.deepcopy(context or {})
    year = context.get('qualifiers', {}).get('period', '')
    year_source = context.get('qualifier_sources', {}).get('period')
    local_periods = [_LOCAL_QUARTER.match(text[a:b]) for a, b in parts]
    named_quarters = {m[0] for m in local_periods if m and m[0].startswith('第')}
    year_proved = bool(year_source and _YEAR.fullmatch(year))
    quarters = all(local_periods) and (year_proved or len(named_quarters) >= 2)

    if (not quarters and _NONANNUAL.match(text[parts[0][0]:parts[0][1]])
            and _period_position(text[parts[0][0]:parts[0][1]], {}) is None):
        _block(result, "series_nonannual_period_unsupported", text, source, body_start, len(text))
        _project(result, text, source)
        return result
    inherited = {**context.get("qualifiers", {}), **(qualifiers or {})}
    inherited_sources = {**context.get("qualifier_sources", {}), **(qualifier_sources or {})}
    if context.get("scope") and list(context["scope"]) != list(scope):
        result["blockers"].append({"reason": "series_context_scope_conflict", "source": copy.deepcopy(source), "layers": ["B"],
                                   "required_context_scope": context["scope"], "actual_scope": list(scope)})
        inherited, inherited_sources = dict(qualifiers or {}), dict(qualifier_sources or {})
        context = {}
    if attribute is None:
        typed = [re.fullmatch(r"(?:Metric|指标|指標)\s*[:：]\s*(.+)", parent, re.I) for parent in parents if isinstance(parent, str)]
        attribute = next((match[1].strip() for match in reversed(typed) if match), None)
    for exception in context.get("unit_exceptions", []):
        if attribute == exception["attribute"]:
            for key in ("unit", "currency"):
                inherited.pop(key, None)
                inherited_sources.pop(key, None)
    if field_unit:
        inherited["unit"], inherited_sources["unit"] = field_unit, field_unit_source
        printed_unit = read_unit_token(field_unit, field_unit_source)
        if printed_unit["currency"]:
            inherited["currency"] = printed_unit["currency"]
            inherited_sources["currency"] = printed_unit["sources"]["currency"]
        elif (field_unit.endswith("股") or field_unit in {"%", "‰", "人", "吨", "噸", "件", "天", "次", "户", "戶"}
              or normalize_unit(field_unit)["dimension"] == "ratio_delta"):
            inherited.pop("currency", None)
            inherited_sources.pop("currency", None)
    if not attribute:
        for start, end in parts:
            _block(result, "series_attribute_unavailable", text, source, start, end)
        _project(result, text, source)
        return result
    result["scope"]["attribute"] = attribute
    paired_changes, expanded = {}, []
    for start, end in parts:
        change = _PAIRED_CHANGE.fullmatch(text[start:end])
        if not change:
            expanded.append((start, end))
            continue
        basis = {'text': change['basis'], 'source': _source(source, start, start + change.end('basis'))}
        for pos, col, val in [('basis', 'amount', 'number'), ('percent', 'percent', 'rate')]:
            lo, hi = start + change.start(pos), start + change.end(val)
            expanded.append((lo, hi))
            paired_changes[lo] = (basis, start + change.end(col), start + change.start(val), col)
        _control(result, text, source, start + change.end('number'), start + change.start('percent'), 'printed_sibling_field_separator')
    parts = expanded
    for start, end in parts:
        fragment = text[start:end]
        dated_change = _DATED_CHANGE.match(fragment)
        position = None if dated_change else _period_position(fragment, _source(source, start, end))
        q, sources = copy.deepcopy(inherited), copy.deepcopy(inherited_sources)
        if quarters:
            quarter = _LOCAL_QUARTER.match(fragment)
            position = {'kind': 'annual_total' if quarter[0] == '全年' else 'quarter', 'text': quarter[0],
                        'valid': True, 'source': _source(source, start, start + quarter.end()), 'end': quarter.end()}
            if year_proved:
                q['reporting_year'], sources['reporting_year'] = year, copy.deepcopy(year_source)
        field_subject, field_attribute, role = subject, attribute, "identity" if _IDENTITY.fullmatch(attribute) else "metric"
        field_attribute_source = copy.deepcopy(main_attribute_source)
        if position:
            if not position["valid"]:
                _block(result, "series_period_selector_unresolved", text, source, start, end,
                       layers=["B", "L"], selector=copy.deepcopy(position))
                continue
            q["period"] = position["text"]
            sources["period"] = copy.deepcopy(position["source"])
            if position.get('basis'):
                q['period_basis'] = position['basis']['text']
                sources['period_basis'] = copy.deepcopy(position['basis']['source'])
            if column := position.get('column_role'):
                q['column_role'], sources['column_role'] = column['text'], copy.deepcopy(column['source'])
                split = start + position["end"] - len(column['text'])
                _atom(result, text, source, start, split, "period")
                _atom(result, text, source, split, start + position["end"], "label")
            else:
                _atom(result, text, source, start, start + position["end"], "period")
            value_start = start + position["end"]
            while value_start < end and text[value_start] in " :：，,":
                value_start += 1
            if role == "identity":
                q.pop("unit", None)
                q.pop("currency", None)
                sources.pop("unit", None)
                sources.pop("currency", None)
                value_start, value_end = _trim(text, value_start, end)
                _atom(result, text, source, value_start, value_end, "value")
                parsed = text[value_start:value_end], q, sources, {
                    "value_source": _source(source, value_start, value_end), "raw_source": _source(source, value_start, value_end),
                    "raw_value": text[value_start:value_end]}
            else:
                parsed = _read_scalar(text, source, value_start, end, result, q, sources, note_marks=note_marks)
        else:
            if attribution:
                _block(result, "series_attribution_additional_field_unresolved", text, source, start, end,
                       layers=["B", "L"], attribution=copy.deepcopy(attribution))
                continue
            extra = _PAIR.fullmatch(fragment)
            relative = _PRINTED_COMPARISON.match(fragment)
            growth = relative or _GROWTH.match(fragment) or _DELTA.match(fragment) or _COMPARISON_FIELD.match(fragment)
            empty_note = re.fullmatch(r'([說说]明|附[註注])\s*[:：]?\s*(原表留空|--|—|–)', fragment)
            paired = paired_changes.get(start)
            if paired:
                change_basis, label_end, value_start, change_kind = paired
                label_start, field_attribute = start, text[start:label_end]
            elif dated_change:
                field_attribute = dated_change['label']
                label_start, label_end = start + dated_change.start('label'), start + dated_change.end()
                value_start = label_end
            elif extra:
                field_attribute = extra[1].strip()
                label_start = start + extra.start(1)
                value_start = start + extra.start(2)
                label_end = start + extra.end(1)
            elif empty_note and len(result['facts']) >= 2:
                field_attribute, label_start, label_end = empty_note[1], start, start + empty_note.end(1)
                value_start = start + empty_note.start(2)
            elif growth:
                field_attribute = growth[0]
                label_start = start + growth.start()
                value_start = start + growth.end()
                while value_start < end and text[value_start] in " :：":
                    value_start += 1
                label_end = start + growth.end()
            else:
                _block(result, "series_independent_field_role_unsupported", text, source, start, end)
                continue
            field_subject = attribute
            field_attribute_source = _source(source, label_start, label_end)
            _atom(result, text, source, start, label_end, "label")
            for key in ("unit", "currency"):
                q.pop(key, None)
                sources.pop(key, None)
            if not _CAUSE.fullmatch(field_attribute):
                q.pop("period", None)
                sources.pop("period", None)
            named_unit = context.get("attribute_units", {}).get(field_attribute)
            if named_unit:
                q["unit"], sources["unit"] = named_unit["unit"], copy.deepcopy(named_unit["source"])
            if paired:
                q['comparison_basis'], sources['comparison_basis'] = change_basis['text'], change_basis['source']
                if change_kind == 'amount':
                    for key in ('unit', 'currency'):
                        if key in inherited:
                            q[key], sources[key] = inherited[key], inherited_sources[key]
                else:
                    named_unit = context.get('attribute_units', {}).get(change_basis['text'] + field_attribute)
                    q['unit'] = named_unit['unit'] if named_unit else field_attribute
                    sources['unit'] = named_unit['source'] if named_unit else field_attribute_source
                parsed = _read_scalar(text, source, value_start, end, result, q, sources)
            elif dated_change:
                while value_start < end and text[value_start] in ' :：':
                    value_start += 1
                parsed = _read_growth_scalar(text, source, value_start, end, result, q, sources)
                if parsed:
                    for group, key in (('from', 'from_period'), ('to', 'to_period')):
                        parsed[1][key] = dated_change[group]
                        parsed[2][key] = _source(source, start + dated_change.start(group), start + dated_change.end(group))
            elif _DELTA.fullmatch(field_attribute):
                for key in ('unit', 'currency'):
                    if key in inherited:
                        q[key], sources[key] = inherited[key], copy.deepcopy(inherited_sources[key])
                q.pop('period_basis', None)
                sources.pop('period_basis', None)
                parsed = _read_scalar(text, source, value_start, end, result, q, sources)
                comparison = closed_date_change_periods(result['facts'], attribute)
                if comparison and parsed:
                    for key, compared_position in comparison.items():
                        parsed[1][key], parsed[2][key] = compared_position['value'], copy.deepcopy(compared_position['source'])
                elif parsed:
                    _block(result, 'series_difference_periods_unresolved', text, source, start, end, layers=['B', 'L'])
            elif _CAUSE.fullmatch(field_attribute) or empty_note:
                role = "description"
                value_start, value_end = _trim(text, value_start, end)
                _atom(result, text, source, value_start, value_end, "value")
                parsed = text[value_start:value_end], q, sources, {
                    "value_source": _source(source, value_start, value_end), "raw_source": _source(source, value_start, value_end),
                    "raw_value": text[value_start:value_end]}
            elif relative and relative[0] == field_attribute and not _GROWTH.fullmatch(field_attribute):
                # A printed relative comparison is a field in its own right.
                # Its row and wording support it even in a table with three
                # years and no mapping to absolute comparison dates.
                parsed = _read_growth_scalar(text, source, value_start, end, result, q, sources)
                if parsed:
                    parsed[1]['comparison_basis'] = relative['basis']
                    parsed[2]['comparison_basis'] = _source(source, start + relative.start('basis'), start + relative.end('basis'))
            elif _GROWTH.fullmatch(field_attribute):
                parsed = _read_growth_scalar(text, source, value_start, end, result, q, sources)
                comparison = context.get("comparison_periods", {}) or _closed_yoy_periods(result["facts"], field_attribute, attribute)
                local_periods = [(f['qualifiers'].get('period'), f['qualifier_sources'].get('period'))
                                 for f in result['facts'] if f['attribute'] == attribute]
                peer_columns = (peer_change and field_attribute == peer_change['label'] and len(local_periods) == 2
                                and [v for v, _ in local_periods] == [p['text'] for p in peer_change['periods']])
                if {"from_period", "to_period"} <= comparison.keys():
                    if parsed:
                        for key in ("from_period", "to_period"):
                            parsed[1][key], parsed[2][key] = comparison[key]["value"], copy.deepcopy(comparison[key]["source"])
                elif peer_columns and parsed:
                    for ordinal, (period_text, period_source) in enumerate(local_periods, 1):
                        key = f'comparison_column_{ordinal}'
                        parsed[1][key], parsed[2][key] = period_text, copy.deepcopy(period_source)
                else:
                    if parsed and field_attribute.startswith(("本年比上年", "較上年同期", "较上年同期")):
                        basis = re.match(r"本年比上年|較上年同期|较上年同期", field_attribute)
                        parsed[1]["comparison_basis"] = basis[0]
                        parsed[2]["comparison_basis"] = _source(source, label_start + basis.start(), label_start + basis.end())
                    # With three or more dated fields and an explicit relative
                    # basis, the comparison is a separate named column. Its
                    # relative wording survives without picking two calendar years.
                    multi_period_basis = (parsed and parsed[1].get('comparison_basis') and
                        len({p['text'] for a, _ in parts if (p := _period_position(text, source, a)) and p['valid']}) >= 3)
                    if not multi_period_basis:
                        result["blockers"].append({"reason": "series_comparison_periods_unresolved", "source": _source(source, start, end), "layers": ["B"]})
                        result["pending_requirements"].append({"role": "comparison_period_binding", "attribute": field_attribute,
                                                               "text": fragment, "source": _source(source, start, end)})
            elif (_COMPARISON_FIELD.fullmatch(field_attribute) and not result['blockers']
                  and len({f.get('qualifiers', {}).get('period') for f in result['facts']
                           if f.get('role_basis', {}).get('period_selector')}) >= 2):
                # A separately labelled comparison carries its own printed amount.
                # No baseline, direction or comparison dates are implied by position.
                condition = re.fullmatch(r'(.+?)\s+(if\s+[^;；.。]+)[.。]?\s*', text[value_start:end], re.I)
                scalar_end = value_start + condition.end(1) if condition else end
                scalar_start, scalar_end = _trim(text, value_start, scalar_end)
                if text[scalar_end - 1:scalar_end] in {'.', '。'}:
                    scalar_end -= 1
                raw = text[scalar_start:scalar_end]
                enclosed = ((raw[:1], raw[-1:]) in {('(', ')'), ('（', '）')}
                            and all(normalize_unit(f['qualifiers'].get('unit'))['dimension'] == 'money'
                                    for f in result['facts']))
                inner = read_measurement_literal(raw[1:-1]) if enclosed else {}
                signed = bool(inner.get('unit') and _UNSIGNED_MAGNITUDE.fullmatch(inner['value']))
                bounds = (scalar_start + 1, scalar_end - 1) if signed else (scalar_start, scalar_end)
                parsed = _read_scalar(text, source, *bounds, result, q, sources)
                if parsed and signed:
                    parsed[3].update(raw_source=_source(source, scalar_start, scalar_end), raw_value=raw,
                                     accounting_sign_sources=[_source(source, scalar_start, scalar_start + 1),
                                                              _source(source, scalar_end - 1, scalar_end)])
                if parsed and condition:
                    a, b = value_start + condition.start(2), value_start + condition.end(2)
                    parsed[1]['condition'] = text[a:b]
                    parsed[2]['condition'] = _source(source, a, b)
                    _atom(result, text, source, a, b, 'condition')
            else:
                _block(result, "series_independent_field_role_unsupported", text, source, start, end)
                continue
        if parsed:
            value, q, sources, scalar = parsed
            field_sources = {"attribute_source": copy.deepcopy(field_attribute_source)} if field_attribute_source is not None else {}
            result["facts"].append({"subject": field_subject, "attribute": field_attribute, "value": value, "role": role,
                "qualifiers": q, "identity_facets": copy.deepcopy(fact_facets), "scope": list(scope),
                "source": {**scalar["raw_source"], "qualifier_sources": copy.deepcopy(sources), **field_sources},
                "raw_value": scalar["raw_value"], "value_source": scalar["value_source"],
                "qualifier_sources": copy.deepcopy(sources), **field_sources})
            if 'accounting_sign_sources' in scalar:
                result['facts'][-1]['accounting_sign_sources'] = scalar['accounting_sign_sources']
            if peer_change and 'comparison_column_1' in q:
                result['facts'][-1]['role_basis'] = {'peer_change_columns': copy.deepcopy(peer_change)}
                result['facts'][-1]['subject_source'] = copy.deepcopy(main_attribute_source)
            if position:
                result["facts"][-1]["role_basis"] = {"period_selector": {key: copy.deepcopy(position[key])
                    for key in ("kind", "text", "source")}}
            elif (paired or relative or _COMPARISON_FIELD.fullmatch(field_attribute)) and main_attribute_source is not None:
                result['facts'][-1]['subject_source'] = copy.deepcopy(main_attribute_source)
                if relative and parsed[1].get('comparison_basis') and not _GROWTH.fullmatch(field_attribute):
                    result['facts'][-1].update(series_field_source=_source(source, start, end),
                                                series_record_source=_source(source, 0, len(text)))
            if note_marks and (mark := q.get('printed_superscript')):
                number = mark.translate(str.maketrans('⁰¹²³⁴⁵⁶⁷⁸⁹', '0123456789'))
                result['facts'][-1].setdefault('role_basis', {})['note_reference'] = {
                    'mark': mark, 'source': copy.deepcopy(sources['printed_superscript']),
                    'note': copy.deepcopy(note_marks[number])}
            if attribution:
                fact = result["facts"][-1]
                fact["subject_source"] = copy.deepcopy(attribution["child"]["source"])
                fact.setdefault("role_basis", {})[attribution.get('kind', 'attribution')] = {"rule_id": attribution["rule_id"],
                    "parent": copy.deepcopy(attribution["parent"]), "child": copy.deepcopy(attribution["child"])}
                if attribution.get("record_evidence"):
                    fact["record_evidence"] = copy.deepcopy(attribution["record_evidence"])
    # Additional relative fields follow existing annual votes. Their spans
    # and text projection still preserve the exact physical field order.
    result['facts'].sort(key=lambda field: 'series_field_source' in field)
    dated = [field for field in result['facts'] if field.get('role_basis', {}).get('period_selector')]
    for field in result['facts']:
        if 'series_field_source' in field and not result['blockers']:
            for key, pos in _closed_yoy_periods(dated, field['attribute'], attribute).items():
                field['qualifiers'][key] = pos['value']
                field['qualifier_sources'][key] = copy.deepcopy(pos['source'])
                field['source']['qualifier_sources'][key] = copy.deepcopy(pos['source'])
    _bind_printed_series_parent(result, text, source, parents, parent_declarations, context, qualifiers, qualifier_sources, scope)
    _project(result, text, source)
    if attribution:
        _attribution_projection(result, text, source, attribution)
    return result


def residual_measurement(text, source, dated):
    """Identify the sole remaining labelled quantity of an explicitly named series.

    The existing period children keep their own votes. Every other printable
    part of the record must be accounted for before its content owner can be
    compared as a scalar. Dates of comparison are never inferred here.
    """
    if not dated or not all(isinstance(f.get('role_basis'), dict) and f['role_basis'].get('period_selector') and
                            f.get('attribute_source') == dated[0].get('attribute_source') for f in dated):
        return None
    series = read_series_requirements(text, source)
    pending = series['pending_requirements']
    if (not series['text_projection_complete'] or len(pending) != 1 or len(series['blockers']) != 1
            or pending[0].get('reason') != 'series_independent_field_role_unsupported'):
        return None
    def position(fact):
        return (fact.get('attribute'), fact.get('qualifiers', {}).get('period'),
                tuple(fact.get('value_source', {}).get('text_span', ())))
    if (len(dated) != len(series['facts']) or len({position(f) for f in dated}) != len(dated)
            or {position(f) for f in dated} != {position(f) for f in series['facts']}):
        return None
    owner = dated[0]
    if owner.get('attribute_source') != series['facts'][0].get('attribute_source'):
        return None
    field = pending[0]
    fragment = field['text']
    pair = _PAIR.fullmatch(fragment)
    comparison = _PRINTED_COMPARISON.match(fragment)
    if pair:
        label_span, payload_span = pair.span(1), pair.span(2)
    elif comparison:
        label_span, payload_span = comparison.span(), (comparison.end(), len(fragment))
    else:
        return None
    label = fragment[slice(*label_span)]
    start, end = _trim(fragment, *payload_span)
    if fragment[start:end].endswith('.'):
        end -= 1
    raw = fragment[start:end]
    origin = field['source']
    raw_source = _source(origin, start, end)
    measured = read_measurement_literal(raw, raw_source)
    enclosure = []
    if not measured['matched'] and (raw[:1], raw[-1:]) in {('(', ')'), ('（', '）')}:
        # Only a complete standalone unsigned measurement in a monetary
        # series can use the accounting enclosure as a negative sign.
        if any(normalize_unit(f.get('qualifiers', {}).get('unit'))['dimension'] != 'money' for f in dated):
            return None
        measured = read_measurement_literal(raw[1:-1], _source(origin, start + 1, end - 1))
        if not measured['matched'] or not _UNSIGNED_MAGNITUDE.fullmatch(measured['value']):
            return None
        enclosure = [_source(origin, start, start + 1), _source(origin, end - 1, end)]
    if not measured['matched'] or not measured['unit']:
        return None
    qualifiers = {key: measured[key] for key in ('unit', 'currency') if measured[key]}
    sources = {key: measured['sources'][key] for key in qualifiers}
    if comparison and comparison.span() == label_span:
        qualifiers['comparison_basis'] = comparison['basis']
        sources['comparison_basis'] = _source(origin, *comparison.span('basis'))
    return {'role': 'metric', 'subject': owner['attribute'], 'subject_source': owner['attribute_source'],
            'attribute': label, 'attribute_source': _source(origin, *label_span),
            'value': measured['value'], 'value_source': measured['sources']['value'],
            'raw_value': raw, 'source': raw_source, 'accounting_sign_sources': enclosure,
            'qualifiers': qualifiers, 'qualifier_sources': sources,
            'series_record_source': source, 'series_field_source': origin, 'dated_child_ids': [f['id'] for f in dated],
            'rule_id': 'sole_measured_field_of_source_bound_series'}
