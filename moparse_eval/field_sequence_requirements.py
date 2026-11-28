"""Source-only decoding of bounded, explicitly typed field sequences.

A plain prefix is not automatically an attribute. Complete date selectors
are delegated to the common period reader, and unresolved comparison periods
never come from sorting the years or inspecting the values.
"""

from __future__ import annotations

import copy
import json
import re
from typing import Any

from app.utils.measurement import measurement_kind, unit_applicable, unit_kind

from .measurement_evidence import read_measurement_label, read_measurement_literal, read_unit_token
from .lexical_content import printed_operator
from .period_evidence import DATE_PATTERN, date_interval, full_period_column, read_period_label

_PAIR = re.compile(r"\s*([^:：\n]+?)\s*[:：]\s*(.*?)\s*", re.S)
_ATTRIBUTE_ROLE = re.compile(
    r"(?:primary|main|core)\s+(?:purpose|function|application|use)|purpose|application|"
    r"revenue|profit|amount|sales|income|cost|gross\s+margin|net\s+margin|operating\s+profit|"
    r"total\s+assets|cash\s+flow|count|quantity|status|"
    r"核心用途|主要用途|主要目的|核心功能|收入|營業收入|营业收入|銷售收入|销售收入|"
    r"利潤|利润|金額|金额|成本|毛利率|淨利率|净利率|數量|数量|狀態|状态", re.I)
_DECLARATION = re.compile(r"Metric|Attribute|Property|Indicator|指标|指標|属性|屬性", re.I)
_TIME_CUE = re.compile(r"\b(?:year|period|quarter|month|week)\s+ended\b|\bas\s+of\b|截至|截止|年度|期末|"
                       r"^(?:19|20)\d{2}(?:年|\s*/)|[〇零一二三四五六七八九]{4}年|"
                       r"(?:19|20)\d{2}(?:年.+月|\-\d{1,2}\-\d{1,2})", re.I)
_CHANGE = re.compile(r"Change|(?:YoY|year.over.year)(?:\s+change)?|變動|变动|同比(?:變動|变动)?|"
                     r"金[額额]同比[變变][動动]|本期末?比上年同期末?增[減减]", re.I)
_METADATA = re.compile(r"Units?|Currency|Period|Scope|Note|单位|單位|币种|幣種|期间|期間|口径|口徑|附注|附註", re.I)
_RECORD_ENTITY = re.compile(r'(?:[關关][聯联])?交易方|[關关][聯联]方|交易[對对]手(?:方)?|'
                            r'(?:被投[資资])?[單单]位名[稱称]|(?:子?公司|[项項]目|客[戶户]|供[應应]商)名[稱称]|[資资][產产][類类][別别]|'
                            r'counterparty|related party|(?:company|entity|customer|supplier) name', re.I)
_RECORD_CATEGORY = re.compile(r'[關关][聯联][關关][係系]|[關关][係系]|(?:[業业][務务])?[類类][型別别]|性[質质]|'
                              r'(?:所[處处])?行[業业]|(?:[關关][聯联])?交易(?:[類类]型|[內内]容|定[價价]原[則则])|'
                              r'relationship(?: type)?|category|type', re.I)
_RECORD_AMOUNT = re.compile(r'.+(?:金[額额]|[餘余]額|余额|[發发]生[額额]|balance|amount)|(?:opening|closing) balance', re.I)
_BALANCE_COLUMN = re.compile(r'(?:[资資][产產]|[负負][债債]|[权權]益|assets?|liabilities|equity)', re.I)
_TOTAL_LABEL = re.compile(r'(?:合|[总總]|小)[计計]|(?:grand |sub)?total', re.I)
_PERSON_COLUMN = re.compile(r'姓名|[職职][務务]|Person name|Position', re.I)
_PERSON_PROPERTY = re.compile(r'性[別别]|年[齡龄]|任期(?:起始|[終终]止)日期|是否.{1,35}|[職职][務务]')
_HOLDING_COLUMN = re.compile(r'持股[總总][數数]|比例|[报報]告期[内內]增[減减]|持有.{1,16}股[份分][數数]量|[質质]押或[凍冻][結结]股[份分][數数]')
_PRINTED_MISSING = {'原表留空', '不适用', '不適用', '—', '–', '-', '/'}
_RECORD_METRIC = re.compile(
    r'(?:(?:期初|期末|本期|當期|当期|本年|上期|上年|其他)?'
    r'(?:金額|金额|餘額|余额|變動|变动|公允(?:價值|价值)(?:變動|变动)(?:損益|损益)?|'
    r'(?:計提|计提)的(?:減值|减值)|(?:購買|购买|出售|贖回|赎回)(?:/(?:出售|贖回|赎回))?(?:金額|金额))|'
    r'(?:計入|计入)(?:權益|权益|損益|损益)的(?:累計|累计)(?:公允(?:價值|价值))?(?:變動|变动)|'
    r'(?:營業|营业|銷售|销售|經營|经营|淨|净)?(?:收入|成本|利潤|利润)|(?:毛|淨|净)?利率(?:[（(](?:註|注)[）)])?|'
    r'期[初末][數数]|[註注][冊册][資资]本|[總总淨净][資资][產产]|[佔占]同[類类]交易金[額额]的比例|'
    r'資金來源|资金来源)(?:(?:比上年同期|比上年|比上期)(?:增減|增减))?')


def _result():
    return {"matched": False, "facts": [], "relations": [], "text_atoms": [], "controls": [],
            "consumed_spans": [], "text_projection_complete": False, "blockers": [], "issues": [],
            "pending_requirements": [], "scope": {},
            "projection_inputs": {"objects": [], "locators": [], "source_fragments": []}}


def _offset(source):
    span = source.get("text_span")
    return span[0] if isinstance(span, (list, tuple)) and len(span) == 2 and type(span[0]) is int else 0


def _source(source, start, end):
    offset = _offset(source)
    return {**copy.deepcopy(source), "text_span": [offset + start, offset + end]}


def _trim(text, start, end):
    while start < end and text[start].isspace():
        start += 1
    while end > start and text[end - 1].isspace():
        end -= 1
    return start, end


def printed_field_spans(text):
    """Semicolons inside balanced parentheses belong to the containing field."""
    separators = []
    stack = []
    for index, char in enumerate(text):
        if char in '(（':
            stack.append(char)
        elif stack and (stack[-1], char) in {('(', ')'), ('（', '）')}:
            stack.pop()
        elif char in ';；' and not stack:
            separators.append(index)
    if stack:
        # An unmatched opener cannot claim the rest of the printed row.
        separators = [m.start() for m in re.finditer('[;；]', text)]
    starts = [0, *(i + 1 for i in separators)]
    ends = [*separators, len(text)]
    return [_trim(text, a, b) for a, b in zip(starts, ends, strict=True) if text[a:b].strip()]


def _parallel_field_spans(text):
    pieces = printed_field_spans(text)
    if len(pieces) >= 2:
        start, stop = pieces[0]
        first = _PAIR.fullmatch(text, start, stop)
        if first and _PAIR.fullmatch(text, *first.span(2)):
            return [first.span(1), first.span(2), *pieces[1:]]
    return pieces


def _row_heading_and_columns(text, source):
    from .series_requirements import _period_position

    pieces = _parallel_field_spans(text)
    if len(pieces) < 3:
        return None
    start, stop = pieces[0]
    name = text[start:stop]
    if (len(name) > 90 or re.search(r'[:：,，。!！?？=<>]|(?:如果|除非)|\b(?:when|if|unless|shall|must)\b', name, re.I)
            or not re.search(r'[A-Za-z\u3400-\u9fff]', name)):
        return None
    columns = {}
    continued = False
    for index, (a, b) in enumerate(pieces[1:], 1):
        pair = _PAIR.fullmatch(text, a, b)
        if not pair and columns and index < len(pieces) - 1:
            continued = True
            continue
        if (not pair or not pair[2] or pair[1] in columns or len(pair[1]) > 100 or _METADATA.fullmatch(pair[1])
                or _TIME_CUE.search(pair[1]) or full_period_column(pair[1])
                or read_period_label(pair[1], _source(source, *pair.span(1)))['matched']
                or _CHANGE.fullmatch(pair[1])):
            return None
        # The series reader owns "Q1 2024" and "Total 2024", including the
        # metric's shared unit. An adjacent row can repeat a dated axis too.
        period = _period_position(pair[1], _source(source, *pair.span(1)))
        if period and period['end'] == len(pair[1]):
            return None
        columns[pair[1]] = _source(source, *pair.span(1))
    if len(columns) >= 2:
        return {'row': name, 'row_source': _source(source, start, stop), 'columns': columns, 'continued': continued}


def repeated_column_schemas(entries):
    """A physically adjacent sibling with distinct row text must print the same column labels."""
    previous = None
    for kind, text, parents, band, source in entries:
        lines = source.get('block_lines') or source.get('lines')
        current = _row_heading_and_columns(text, source) if kind in {'item', 'list_item'} and not parents and band and lines else None
        if current and previous:
            last, ancestry, last_band, origin = previous
            prior_lines = origin.get('block_lines') or origin['lines']
            if (lines[0] == prior_lines[1] + 1 and band == last_band and parents == ancestry
                    and source.get('page') == origin.get('page') and current['row'] != last['row']
                    and list(current['columns']) == list(last['columns'])
                    and not (last['continued'] and current['continued'])):
                yield source, last
                yield origin, current
        previous = (current, parents, band, source) if current else None


def _atom(result, text, source, start, end, role):
    if start < end and not any(item["span"] == [start, end] and item["role"] == role for item in result["text_atoms"]):
        result["text_atoms"].append({"text": text[start:end], "role": role, "span": [start, end],
                                     "source": _source(source, start, end)})


def _proof_atom(result, text, source, proof, role):
    a, b = proof["text_span"]
    _atom(result, text, source, a - _offset(source), b - _offset(source), role)


def _project(result, text, source):
    owned = {position for item in [*result["text_atoms"], *result["controls"]] for position in range(*item["span"])}
    for match in re.finditer(r"[^\s;；:：()（）,.。，]+|[\s;；:：()（）,.。，]+", text):
        uncovered = [position for position in range(*match.span()) if position not in owned]
        if not uncovered:
            continue
        groups, start = [], uncovered[0]
        previous = start
        for position in uncovered[1:]:
            if position != previous + 1:
                groups.append((start, previous + 1))
                start = position
            previous = position
        groups.append((start, previous + 1))
        for a, b in groups:
            fragment = text[a:b]
            if re.fullmatch(r"[\s;；:：()（）,.。，]+", fragment):
                result["controls"].append({"text": fragment, "span": [a, b], "source": _source(source, a, b),
                                           "reason": "explicit_field_sequence_separator"})
            else:
                _atom(result, text, source, a, b, "unresolved_text")
                _pending(result, "field_sequence_unconsumed_wording", fragment, _source(source, a, b))
    result["consumed_spans"] = [copy.deepcopy(item) for item in [*result["text_atoms"], *result["controls"]]]
    covered = {position for item in result["consumed_spans"] for position in range(*item["span"])}
    result["text_projection_complete"] = all(position in covered for position in range(len(text)))


def _pending(result, reason, text, source, *, kind="field_sequence_role", **detail):
    item = {"kind": kind, "reason": reason, "text": text, "source": copy.deepcopy(source), "layers": ["B", "L"], **detail}
    result["pending_requirements"].append(item)
    result["blockers"].append(copy.deepcopy(item))


def _measurement(text, source, start, end):
    parsed = read_measurement_literal(text[start:end], _source(source, start, end))
    if not parsed["matched"] and text[start:end].endswith((".", "。")):
        shorter = read_measurement_literal(text[start:end - 1], _source(source, start, end - 1))
        if shorter["matched"]:
            parsed, end = shorter, end - 1
    return parsed, end


def _dated_measure_header(field):
    label, origin = field['label'], field['label_source']
    match = re.fullmatch(rf'((?:截至|截止|At\s+|As\s+of\s+){DATE_PATTERN})\s*(.+)', label, re.I)
    if not match:
        return None
    period = read_period_label(match[1], _source(origin, *match.span(1)))
    metric = read_measurement_label(match[2], _source(origin, *match.span(2)))
    if period['matched'] and metric['matched'] and metric['label']:
        return period, metric
    return None


def _dated_row_unit(field):
    """Accept two printed unit spellings only when dimension, currency and scale agree."""
    from .quantity import normalize_unit

    if not re.fullmatch(r'Units?|[單单]位', field['label'], re.I):
        return None
    raw, source = field['value'], field['value_source']
    literal = read_unit_token(raw, source)
    if literal['matched']:
        return literal
    aliases = re.fullmatch(r'(.+?)\s+/\s+(.+)', raw)
    if not aliases:
        return None
    readings = [read_unit_token(aliases[i], _source(source, *aliases.span(i))) for i in (1, 2)]
    if not all(r['matched'] for r in readings):
        return None
    quantities = [normalize_unit(r['unit'], r['currency']) for r in readings]
    if all(q['matched'] for q in quantities) and all(
            quantities[0][k] == quantities[1][k] for k in ('dimension', 'family', 'currency', 'scale')):
        return readings[0]
    return None


def dated_column_default(syntax):
    """Read an explicit amount declaration through contiguous rows of its own dated table."""
    if not syntax or syntax[-1].get('kind') not in {'item', 'parent_label'}:
        return None
    child = syntax[-1]
    path = child['source'].get('path')
    after = (child['source'].get('lines') or [0])[0]
    headings, earlier_axes = [], None
    for row in reversed(syntax[:-1]):
        lines = row['source'].get('lines')
        if row['source'].get('path') != path or not lines or not 0 < after - lines[-1] <= 2:
            return None
        after = lines[0]
        if row['kind'] == 'heading':
            headings.append(row['scope'])
            continue
        if axes := row.get('amount_column_axes'):
            if earlier_axes and earlier_axes != axes:
                return None
            earlier_axes = axes
            continue
        declaration = re.fullmatch(r'Amounts?\s+(?:are\s+)?in\s+(?P<unit>[^.;]+?)'
            r'(?:\s+unless otherwise (?:stated|indicated|specified))?\.\s+Columns?\s+cover\s+(?P<axes>.+?)\.', row['text'], re.I)
        if not declaration or row['kind'] != 'text':
            return None
        axes = [part.strip() for part in declaration['axes'].split(';')]
        root = row['scope']
        if (len(axes) < 2 or len(set(axes)) != len(axes) or not all(full_period_column(p) for p in axes)
                or earlier_axes and earlier_axes != axes or child['scope'][:len(root)] != root or
                any(not root or scope[:len(root)] != root or len(scope) <= len(root) for scope in headings)):
            return None
        unit = read_unit_token(declaration['unit'], _source(row['source'], *declaration.span('unit')))
        if unit['matched'] and unit['currency']:
            return {'axes': axes, 'unit': unit, 'source': row['source']}
        return None
    return None


def _entity_fields(text, source, parts):
    """A named entity column followed by explicitly delimited columns in the same row."""
    fields, unread, name = [], [], None
    first = _PAIR.fullmatch(text, *parts[0])
    project_party = (len(parts) == 3 and first and re.fullmatch(r'[项項]目|Item', first[1], re.I)
                     and (party := _PAIR.fullmatch(text, *parts[1])) and _RECORD_ENTITY.fullmatch(party[1])
                     and (amount := _PAIR.fullmatch(text, *parts[2])) and re.fullmatch(r'(?:本|上)[报報]告期', amount[1]))
    person = first and _PERSON_COLUMN.fullmatch(first[1]) and len(parts) >= 3 and any(
        (p := _PAIR.fullmatch(text, a, b)) and _PERSON_PROPERTY.fullmatch(p[1]) for a, b in parts[1:])
    for index, (a, b) in enumerate(parts):
        if index == 0 and _TOTAL_LABEL.fullmatch(text[a:b]):
            name = (text[a:b], a)
            continue
        pair = _PAIR.fullmatch(text, a, b)
        if not pair or not (label := pair[1].strip()):
            if not index:
                return None
            unread.append((a, b))
            continue
        cut, stop = _trim(text, *pair.span(2))
        stop -= int(b == len(text) and text[stop - 1:stop] in '。.')
        raw = text[cut:stop]
        period = read_period_label(label, _source(source, *pair.span(1))) if index else {}
        item = not index and bool(re.fullmatch(r'[项項]目|Item', label, re.I))
        if item and not project_party and (read_measurement_label(raw)['matched'] or not any(
                (field := _PAIR.fullmatch(text, a, b)) and (
                    _RECORD_AMOUNT.fullmatch(field[1]) or _RECORD_METRIC.fullmatch(field[1])
                    or _BALANCE_COLUMN.fullmatch(field[1])) for a, b in parts[1:])):
            return None
        nominal = bool(item or project_party and index == 1 or (_RECORD_ENTITY if not index else _RECORD_CATEGORY).fullmatch(label))
        if person:
            from .period_evidence import calendar_date

            nominal = nominal or not index or (bool(_PERSON_PROPERTY.fullmatch(label)) and
                (label in {'性别', '性別', '职务', '職務'} or calendar_date(raw) is not None
                 or raw in {'是', '否', '原表留空', '/'}))
        if nominal and re.fullmatch(r'[^:：;；，。!?！？\n]{1,160}', raw) and not re.search(r'如果|除非|\b(?:unless|if)\b', raw, re.I):
            measured = {'value': raw, 'unit': None, 'currency': None,
                        'sources': {'value': _source(source, cut, stop)}, 'nominal': True}
            if not index:
                name = (raw, cut)
        elif index and re.fullmatch(r'[調调]整[說说]明', label) and raw and name:
            measured = {'value': raw, 'unit': None, 'currency': None, 'nominal': True,
                        'sources': {'value': _source(source, cut, stop)}}
        elif index and name and (period.get('matched') or _RECORD_METRIC.fullmatch(label) or _RECORD_AMOUNT.fullmatch(label)
                        or re.fullmatch(r'[\w\s/%（）()、，.\-]{1,65}', label) and not re.search(r'[。!?！？]|如果|除非', label)):
            measured, stop = _measurement(text, source, cut, b)
            if not measured['matched']:
                if raw in _PRINTED_MISSING:
                    stop = cut + len(raw)
                    measured = {'value': raw, 'unit': None, 'currency': None,
                                'sources': {'value': _source(source, cut, stop)}, 'literal_status': True}
                else:
                    unread.append((a, b))
                    continue
        else:
            if not index:
                return None
            unread.append((a, b))
            continue
        if project_party and index == 2:
            if len(fields) != 2 or not fields[1][4].get('nominal'):
                return None
            entity_value = fields[1][4]
            measured['record_party'] = {'text': entity_value['value'], 'source': entity_value['sources']['value']}
        fields.append((pair.start(1), b, label, cut, measured, stop))
    date_with_note = len(fields) >= 2 and any(read_period_label(f[2], source)['qualifiers'].get('period') for f in fields) and any(
        re.fullmatch(r'[調调]整[說说]明', f[2]) for f in fields)
    measured_fields = [f for f in fields if not f[4].get('nominal')]
    one_named_amount = (first and len(parts) == len(fields) == 2 and len(measured_fields) == 1 and not unread
                        and (re.fullmatch(r'[项項]目|Item', first[1], re.I)
                             or _RECORD_ENTITY.fullmatch(first[1]) and re.fullmatch(r'(?:本|上)[报報]告期', fields[1][2])))
    one_total = (_TOTAL_LABEL.fullmatch(text[slice(*parts[0])]) and len(parts) == 2 and len(fields) == 1
                 and re.fullmatch(r'本[报報]告期|上[报報]告期|本期', fields[0][2]) and measured_fields)
    if name and len({f[2] for f in fields}) == len(fields) and (project_party and len(fields) == 3 or date_with_note or len(measured_fields) >= 2
            or person and len(fields) == len(parts) or one_total or one_named_amount):
        return name, fields, unread
    return None


def _contact_fields(text, source, parts):
    from .native_grid_fields import email_token, identifier_label

    start, end = parts[0]
    name = text[start:end]
    if len(parts) < 3 or not re.fullmatch(r'[\u3400-\u9fff]{2,12}|[A-Z][\w’.\-]*(?: [A-Z][\w’.\-]*){1,4}', name):
        return None
    fields, channels = [], set()
    for a, b in parts[1:]:
        pair = _PAIR.fullmatch(text, a, b)
        if not pair or not identifier_label(pair[1]):
            return None
        raw, cut = pair[2], pair.start(2)
        if re.fullmatch(r'e-?mail|电子信箱|電子信箱|邮箱|郵箱', pair[1], re.I) and (email := email_token(raw)):
            raw = email
            channels.add('email')
        elif (re.fullmatch(r'tel\.?|phone|telephone|mobile|电话|電話|联系电话|聯絡電話', pair[1], re.I)
              and re.fullmatch(r'\+?[\d(（][\d()（） .-]{4,30}\d', raw)):
            channels.add('phone')
        else:
            return None
        stop = cut + len(raw)
        fields.append((pair.start(1), b, pair[1], cut, {'value': raw, 'unit': None, 'currency': None,
                       'sources': {'value': _source(source, cut, stop)}, 'nominal': True}, stop))
    return ((name, start), fields, []) if channels == {'phone', 'email'} else None


def _period_fields(text, source, parts):
    """A period is the identity of a row only when the other printed columns are closed scalar fields."""
    if len(parts) < 3:
        return None
    first = _PAIR.fullmatch(text, *parts[0])
    if not first or not re.fullmatch(r'Period|[期區区]間|期间', first[1], re.I) or not date_interval(first[2]):
        return None
    fields = []
    period_origin = _source(source, *first.span(2))
    fields.append((first.start(1), parts[0][1], first[1], first.start(2),
                   {'value': first[2], 'nominal': True, 'unit': None, 'currency': None,
                    'sources': {'value': period_origin}}, first.end(2)))
    for a, b in parts[1:]:
        pair = _PAIR.fullmatch(text, a, b)
        if not pair or pair[1] == first[1] or any(f[2] == pair[1] for f in fields):
            return None
        measured, stop = _measurement(text, source, *pair.span(2))
        if not measured['matched']:
            return None
        fields.append((pair.start(1), b, pair[1], pair.start(2), measured, stop))
    return (first[2], first.start(2)), fields, []


_DEFINITION_SUBJECT = r'For [A-Za-z][A-Za-z -]{0,65}?'
_DEFINITION_CONTEXT = re.compile(r'(?P<note>[¹²³⁴⁵⁶⁷⁸⁹⁰]+\s*)?(?P<subject>' + _DEFINITION_SUBJECT + r')\s*[,，]\s*', re.I)
_DEFINITION_INTRO = re.compile(r'(?P<subject>' + _DEFINITION_SUBJECT + r')\s*[:：]\s*', re.I)
_DEFINITION_HEAD = re.compile(r'(?P<label>(?P<family>class|level|tier|grade|stage|phase|type|category)\s+\d+)\s*(?P<separator>[=:：])\s*', re.I)


def definition_list_subject(syntax):
    """An explicit introductory label can bind only its own consecutive list items."""
    if not syntax:
        return None
    item = syntax[-1]
    first = _DEFINITION_HEAD.match(item['text'])
    if item['kind'] not in {'item', 'list_item'} or not first:
        return None
    evidence = item.get('syntax_evidence', {})
    band, stream = evidence.get('list_span'), evidence.get('list_stream')
    if not band or not stream:
        return None
    for previous in reversed(syntax[:-1]):
        old = previous.get('syntax_evidence', {})
        if (item.get('scope') != previous.get('scope') or previous['source'].get('page') != item['source'].get('page')
                or previous['source'].get('path') != item['source'].get('path') or old.get('list_stream') != stream):
            break
        label = _DEFINITION_INTRO.fullmatch(previous['text'])
        if label and (previous['kind'] == 'text' and not item.get('parents')
                      or previous['kind'] == 'parent_label' and old.get('list_span') == band
                      and item.get('parents') == [*previous.get('parents', []), previous['text']]):
            return {'text': label['subject'], 'source': _source(previous['source'], *label.span('subject'))}
        sibling = _DEFINITION_HEAD.match(previous['text'])
        if (previous['kind'] not in {'item', 'list_item'} or previous.get('parents') != item.get('parents')
                or old.get('list_span') != band or not sibling or sibling['family'].casefold() != first['family'].casefold()):
            break
    return None


def _numbered_definitions(text, source, context):
    """One printed context and one or more distinct labelled definitions within it."""
    from .prose_requirements import _enclosed

    printed = _DEFINITION_CONTEXT.match(text)
    if not printed and not context:
        return None
    owner = ({'text': printed['subject'], 'source': _source(source, *printed.span('subject'))}
             if printed else context)
    start = printed.end() if printed else 0
    fields, labels, separators = [], set(), []
    family = None
    while match := _DEFINITION_HEAD.match(text, start):
        current = match['family'].casefold()
        if (family is not None and current != family) or match['label'].casefold() in labels:
            return None
        family = current
        labels.add(match['label'].casefold())
        # A comma inside a definition stays with its value. A delimiter followed
        # by a complete numbered key introduces the next independent definition.
        boundary = next((m for m in re.finditer(r'[,，;；]\s*', text[match.end():])
                         if _DEFINITION_HEAD.match(text, match.end() + m.end())
                         and not _enclosed(text, match.end() + m.start())), None)
        end = match.end() + boundary.start() if boundary else len(text.rstrip().removesuffix('.'))
        a, b = _trim(text, match.end(), end)
        value = text[a:b]
        if not value or re.search(r'[=;；.!?。！？\n]', value):
            return None
        fields.append((match.start('label'), b, match['label'], a, {
            'value': value, 'unit': None, 'currency': None, 'nominal': True,
            'sources': {'value': _source(source, a, b)}}, b))
        separators.append(match.span('separator'))
        if not boundary:
            break
        start = match.end() + boundary.end()
    if fields:
        return {'owner': owner, 'local_start': printed.start('subject') if printed else None,
                'fields': fields, 'delimiters': separators, 'note_span': printed.span('note') if printed else (-1, -1)}


def bound_numbered_definitions(text, source, facts):
    """Find each locally printed label at its own context, label and value position."""
    if not _DEFINITION_CONTEXT.match(text):
        return []
    record = read_labelled_record(text, source)
    if not record['facts'] or record['blockers']:
        return []
    found = []
    for field in record['facts']:
        matches = [f for f in facts if all(f.get(k) == field[k] for k in (
            'subject', 'attribute', 'value', 'subject_source', 'attribute_source', 'value_source'))]
        if len(matches) != 1:
            return []
        found.extend(matches)
    return found


def _registration_fields(text, source, parts):
    if len(parts) < 3:
        return None
    first = re.fullmatch(r'(?:\s*\d+[、.)）]\s*)?(?P<name>[^，,；;：:。\n]+?公司)\s*[，,]\s*'
                         r'(?P<label>[註注][冊册][資资]本)\s*[:：]?\s*(?P<amount>.+)', text[slice(*parts[0])])
    if not first:
        return None
    offset = parts[0][0]
    a, b = offset + first.start('amount'), parts[0][1]
    amount, stop = _measurement(text, source, a, b)
    if not amount['matched'] or not amount['unit']:
        return None
    fields = [(offset + first.start('label'), b, first['label'], a, amount, stop)]
    labels = set()
    for a, b in parts[1:]:
        pair = _PAIR.fullmatch(text, a, b)
        if not pair or not re.fullmatch(r'[註注][冊册](?:地址|住所)|法定代表人|[經经][營营][範范][圍围]', pair[1]) or pair[1] in labels:
            return None
        labels.add(pair[1])
        start, stop = _trim(text, *pair.span(2))
        stop -= int(text[stop - 1:stop] in '。.')
        if start >= stop:
            return None
        fields.append((pair.start(1), b, pair[1], start, {'value': text[start:stop], 'unit': None,
                       'currency': None, 'nominal': True, 'sources': {'value': _source(source, start, stop)}}, stop))
    return (first['name'], offset + first.start('name')), fields, []


def _holding_fields(text, source, parts, outer):
    """A holder followed by quantities and explicitly shared blank cells."""
    if not outer or not re.match(r'持股[總总][數数]', outer['body']):
        return None
    fields, labels = [], set()
    for index, (a, b) in enumerate(parts):
        a = outer.start('body') if not index else a
        end = b - int(text[b - 1:b] in {'。', '.'})
        group = list(re.finditer(r'[^、]+', text[a:end]))
        shared = re.search(r'均(?:[為为])?(原表留空)$', text[a:end]) if len(group) > 1 else None
        if len(group) > 1 and not shared:
            return None
        for label in group:
            start = a + label.start()
            name = _HOLDING_COLUMN.match(text, start)
            if not name or name[0] in labels:
                return None
            labels.add(name[0])
            cut = a + shared.start(1) if shared else name.end()
            if shared and text[name.end():a + label.end()] not in {'', shared[0]}:
                return None
            raw = text[cut:end]
            if raw in _PRINTED_MISSING:
                measured = {'value': raw, 'unit': None, 'currency': None, 'sources': {'value': _source(source, cut, end)},
                            'literal_status': True}
            else:
                measured, stop = _measurement(text, source, cut, end)
                if not measured['matched'] or stop != end:
                    return None
            fields.append((start, end, name[0], cut, measured, end))
    if len(fields) > 1:
        return (outer['name'].strip(), outer.start('name')), fields, []


def holding_caption(parent, source, labels):
    if (re.fullmatch(r'[^;；:：。\n]{1,55}(?:[情狀状][況况]|明[細细]|[結结][構构])[:：]', parent)
            and '股' in parent and all(_HOLDING_COLUMN.fullmatch(k) for k in labels)):
        return {'text': parent[:-1], 'source': _source(source, 0, len(parent) - 1)}


def dated_record_group(parent, source):
    """A short, printed list heading may own facts in its physically nested rows."""
    name = parent.rstrip('：:').strip()
    if (0 < len(name) <= 60 and re.fullmatch(r'[A-Za-z\u3400-\u9fff][A-Za-z\u3400-\u9fff /、與与及-]*', name)
            and not re.search(r'如果|若|除非|其中|[為为]|\b(?:if|unless|except)\b', name, re.I)):
        start = parent.index(name)
        return {'text': name, 'source': _source(source, start, start + len(name))}


def _period_metric_fields(text, source, parts, outer):
    """A printed year encloses repeated groups of named measurements."""
    from .series_requirements import _period_position

    if not outer or len(parts) < 2 or '、' not in text or not re.match(r'(?:19|20)\d{2}年', outer['body']):
        return None
    fields, periods, schema = [], set(), None
    for i, (a, b) in enumerate(parts):
        start = outer.start('body') if not i else a
        pos = _period_position(text[start:b], _source(source, start, b))
        if not pos or not pos['valid'] or pos['kind'] != 'year' or pos['text'] in periods:
            return None
        periods.add(pos['text'])
        data = start + pos['end']
        groups = list(re.finditer(r'[^，]+', text[data:b]))
        columns = []
        for group in groups:
            head, leaves = None, []
            for part in re.finditer(r'[^、]+', group[0]):
                c = data + group.start() + part.start()
                field = re.match(r'([^\d，、。；;：:+()（）−\-]+?)\s*[:：]?\s*(?=[(（+−\-]?\d|[—–])', part[0])
                if not field:
                    return None
                name = field[1].strip()
                if not name or name in leaves or len(name) > 48:
                    return None
                leaves.append(name)
                cut = c + field.end()
                measured, end = _measurement(text, source, cut, c + len(part[0]))
                if not measured['matched']:
                    return None
                head = head or {'text': name, 'source': _source(source, c, c + len(name))}
                measured['period_position'] = pos
                if len(groups) > 1:
                    measured['column_group_start'] = head
                fields.append((c, end, name, cut, measured, end))
            if not leaves:
                return None
            columns.append(leaves)
        if sum(map(len, columns)) < 2 or schema is not None and columns != schema:
            return None
        if len({c[0] for c in columns}) != len(columns):
            return None
        schema = columns
    return (outer['name'].strip(), outer.start('name')), fields, []


def _nested_period_fields(text, source, parts, outer):
    """Read a row that prints each metric followed by its own dated amounts."""
    if not outer or len(parts) < 2 or '、' not in text or not re.search(r'(?:19|20)\d{2}年', text):
        return None
    from .series_requirements import _period_position

    fields, names, axes = [], set(), None
    for index, (a, b) in enumerate(parts):
        start = outer.start('body') if not index else a
        label = re.match(r'(?P<name>[^\d:：;；、。！？\n]{1,100}?)(?=(?:19|20)\d{2}年)', text[start:b])
        if not label and (empty := re.fullmatch(r'([^\d:：；;。]{1,80}?)(原表留空)[。.]?', text[start:b])):
            if not axes or empty[1] in names:
                return None
            if '、' in empty[1] and not re.fullmatch(r'[^、]{1,40}前、後比例|[^、]{1,40}前、后比例', empty[1]):
                return None
            cut, stop = start + empty.start(2), start + empty.end(2)
            names.add(empty[1])
            fields.append((start, stop, empty[1], cut, {'value': empty[2], 'unit': None, 'currency': None,
                          'literal_status': True, 'sources': {'value': _source(source, cut, stop)}}, stop))
            continue
        if label:
            name = label['name'].strip()
            label_at = start + label.start('name') + len(label['name']) - len(label['name'].lstrip())
            field_start = start + label.end()
        elif not index and re.match(r'(?:19|20)\d{2}年', text[start:b]):
            name, label_at, field_start = outer['name'].strip(), outer.start('name'), start
        else:
            return None
        if name in names:
            return None
        names.add(name)
        columns = []
        for part in re.finditer(r'[^、]+', text[field_start:b]):
            c, e = _trim(text, field_start + part.start(), field_start + part.end())
            position = _period_position(text[c:e], _source(source, c, e))
            change = re.match(r'(?:[變变]化率|[變变][動动]率|增[減减]率)\s*[:：]?\s*', text[c:e])
            if change and len(columns) == 2 and field_start + part.end() == b:
                cut = c + change.end()
                measured, stop = _measurement(text, source, cut, e)
                if not measured['matched']:
                    return None
                measured['column_group_start'] = {'text': name, 'source': _source(source, label_at, label_at + len(name))}
                fields.append((c, e, change[0].strip(' :：'), cut, measured, stop))
                continue
            if not position or not position['valid'] or position['kind'] not in {'year', 'calendar_day'}:
                return None
            cut = c + position['end']
            while cut < e and text[cut] in ' :：':
                cut += 1
            measured, stop = _measurement(text, source, cut, e)
            if not measured['matched']:
                return None
            measured['period_position'] = position
            columns.append(position['text'][:4])
            fields.append((label_at, e, name, cut, measured, stop))
        if len(set(columns)) != len(columns) or len(columns) < 2 or axes is not None and columns != axes:
            return None
        axes = columns
    if len(names) >= 2:
        return (outer['name'].strip(), outer.start('name') + len(outer['name']) - len(outer['name'].lstrip())), fields, []


def read_labelled_record(text, source, *, scope=(), qualifiers=None, qualifier_sources=None, parents=(), series_context=None,
                         definition_context=None):
    """Expose every printed label/scalar in a closed record, not an opaque value.

    Only already named financial columns and lossless scalars enter this
    grammar. A nested record must independently retain its own fields and a
    source-proved parent record label; parent amounts never fill child slots.
    """
    result = _result()
    selections = _read_selection_record(text, source, scope=scope)
    if selections['matched']:
        return selections
    outer = re.match(r'(?P<name>[^:：;；。\n]{1,80})[:：](?P<body>.+)', text)
    parts = printed_field_spans(text)
    total = len(parts) >= 2 and _TOTAL_LABEL.fullmatch(text[slice(*parts[0])])
    contact = _contact_fields(text, source, parts) if len(parts) >= 3 and not outer else None
    period_fields = _period_fields(text, source, parts) if outer else None
    registration = _registration_fields(text, source, parts)
    nested = _nested_period_fields(text, source, parts, outer)
    period_metrics = _period_metric_fields(text, source, parts, outer)
    holdings = _holding_fields(text, source, parts, outer)
    definitions = _numbered_definitions(text, source, definition_context)
    defined = ((definitions['owner']['text'], definitions['local_start']), definitions['fields'], []) if definitions else None
    entity = defined or contact or period_fields or registration or nested or period_metrics or holdings or (_entity_fields(text, source, parts)
                         if total or outer and (_RECORD_ENTITY.fullmatch(outer['name'].strip())
                                                or _PERSON_COLUMN.fullmatch(outer['name'].strip())
                                                or re.fullmatch(r'[项項]目|Item', outer['name'].strip(), re.I)) else None)
    if not entity and (outer is None or not re.search(r'[;；]', outer['body'])):
        return result
    if outer and re.search(r'主要|因為|因为|由於|由于|其中|[為为].*\d|https?://', outer['name']):
        return result
    fields, unread = [], []
    for match in ([] if entity else re.finditer(r'[^;；]+', text[outer.start('body'):])):
        a, b = _trim(text, outer.start('body') + match.start(), outer.start('body') + match.end())
        candidates = []
        for cut in range(a + 1, b):
            label = text[a:cut].rstrip(':： ')
            if not (_RECORD_METRIC.fullmatch(label) or re.fullmatch(r'[對对][當当]期(?:利[潤润]|[損损]益)的影[響响]金[額额]', label)):
                continue
            scalar, raw_end = _measurement(text, source, cut, b)
            if scalar['matched']:
                candidates.append((label, cut, scalar, raw_end))
            elif text[cut:b].rstrip('。.') in {'不適用', '不适用', '–', '—', '-'}:
                candidates.append((label, cut, {'matched': True, 'value': text[cut:b].rstrip('。.'), 'unit': None, 'currency': None,
                    'sources': {'value': _source(source, cut, b - int(text[b - 1:b] in '。.'))}}, b - int(text[b - 1:b] in '。.')))
        if len(candidates) != 1:
            unread.append((a, b))
        else:
            fields.append((a, b, *candidates[0]))
    if entity:
        (name, name_start), fields, unread = entity
    else:
        name = outer['name'].strip()
        name_start = outer.start('name') + len(outer['name']) - len(outer['name'].lstrip())
    if len(fields) < 2 and not (definitions or total and entity and fields):
        return result
    result['matched'] = True
    if nested or period_metrics:
        result['dated_matrix'] = True
    name_source = definitions['owner']['source'] if definitions else _source(source, name_start, name_start + len(name))
    rows = [{'role': 'record_label', 'text': name, 'source': copy.deepcopy(name_source)}]
    groups = []
    for parent in parents:
        if not isinstance(parent, dict) or not parent.get('source', {}).get('path'):
            _pending(result, 'labelled_record_parent_source_unavailable', text, source)
            continue
        if (definitions and definition_context and parent['text'].rstrip() in {name + ':', name + '：'}
                and parent['source'].get('path') == name_source.get('path') and parent['source'].get('lines') == name_source.get('lines')):
            continue
        if holdings and (caption := holding_caption(parent['text'], parent['source'], [f[2] for f in fields])):
            rows.append({'role': 'row_group', **caption})
            groups.append(caption['text'])
            continue
        if (nested or period_metrics) and (heading := dated_record_group(parent['text'], parent['source'])):
            rows.append({'role': 'row_group', **heading})
            groups.append(heading['text'])
            continue
        own = read_labelled_record(parent['text'], parent['source'])
        appointment = (own.get('facts') and own['facts'][0]['attribute'] in {'姓名', 'Person name'}
                       and fields and fields[0][2] in {'职务', '職務', 'Position'}
                       and all(_PERSON_PROPERTY.fullmatch(f[2]) for f in fields))
        if not own['matched'] or own['blockers'] or not appointment and {f['attribute'] for f in own['facts']} != {f[2] for f in fields}:
            _pending(result, 'labelled_record_parent_roles_unresolved', text, source, parent=copy.deepcopy(parent))
            continue
        label = own['record_label']
        rows.append({'role': 'row_group', **copy.deepcopy(label)})
        groups.append(label['text'])
    result['record_label'] = {'text': name, 'source': copy.deepcopy(name_source)}
    result['projection_inputs']['locators'] = [{'role': 'record_label', **copy.deepcopy(result['record_label'])}]
    result['projection_inputs']['source_fragments'] = [{'text': text, 'source': copy.deepcopy(source)}]
    if name_start is not None:
        _atom(result, text, source, name_start, name_start + len(name), 'locator')
    if definitions:
        for a, b in definitions['delimiters']:
            result['controls'].append({'text': text[a:b], 'span': [a, b], 'source': _source(source, a, b),
                                       'reason': 'explicit_definition_delimiter'})
        a, b = definitions['note_span']
        if a >= 0:
            _atom(result, text, source, a, b, 'note_marker')
    if holdings:
        for marker in re.finditer(r'、|均[為为]?(?=原表留空)', text):
            result['controls'].append({'text': marker[0], 'span': list(marker.span()), 'source': _source(source, *marker.span()),
                                       'reason': 'explicit_shared_field_status'})
    if nested or period_metrics:
        for separator in re.finditer('、', text[outer.start('body'):]):
            a = outer.start('body') + separator.start()
            result['controls'].append({'text': text[a:a+1], 'span': [a, a+1], 'source': _source(source, a, a+1),
                                       'reason': 'printed_sibling_period_separator'})
    if registration and name_start > parts[0][0]:
        _atom(result, text, source, parts[0][0], name_start, 'list_marker')
    for a, _b, label, cut, measured, raw_end in fields:
        label_source = _source(source, a, a + len(label))
        q, qs = copy.deepcopy(qualifiers or {}), copy.deepcopy(qualifier_sources or {})
        if measured.get('nominal') or measured.get('literal_status') or entity and fields and _PERSON_COLUMN.fullmatch(fields[0][2]):
            q, qs = {}, {}
        if label in {'資金來源', '资金来源'} or re.search(r'比例|率|比上年|比上期', label):
            for key in ('unit', 'currency'):
                q.pop(key, None)
                qs.pop(key, None)
        if (nested or period_metrics) and series_context and not measured.get('literal_status'):
            named = series_context.get('attribute_units', {})
            candidates = [k for k in named if label == k or label.endswith(k) and (k in {'比例', '百分比'} or unit_kind(named[k]['unit']) == 'money' and len(k) >= 4)]
            if len(candidates) == 1:
                prop, = candidates
                printed = named[prop]
                row_header = read_measurement_label(name, name_source)
                row_name = row_header['label'] if row_header['matched'] else name
                for rule in series_context.get('row_unit_overrides', {}).get(prop, []):
                    if row_name == rule['row']:
                        printed = rule if 'unit' in rule else (
                            {'unit': row_header['unit'], 'source': row_header['sources']['unit']} if row_header['matched'] else None)
                        break
                for key in ('unit', 'currency'):
                    q.pop(key, None)
                    qs.pop(key, None)
                if printed:
                    unit = read_unit_token(printed['unit'], printed['source'])
                    for key in ('unit', 'currency'):
                        if unit[key]:
                            q[key], qs[key] = unit[key], unit['sources'][key]
        for key in ('unit', 'currency'):
            if measured[key]:
                q[key], qs[key] = measured[key], copy.deepcopy(measured['sources'][key])
        header = read_measurement_label(label, label_source)
        if header['matched'] and not measured.get('nominal'):
            for key in ('unit', 'currency'):
                if header[key] and not measured[key]:
                    q[key], qs[key] = header[key], header['sources'][key]
        if q.get('unit') in {'%', '‰'}:
            q.pop('currency', None)
            qs.pop('currency', None)
        if pos := measured.get('period_position'):
            q['period'], qs['period'] = pos['text'], copy.deepcopy(pos['source'])
            _proof_atom(result, text, source, qs['period'], 'period')
        if head := measured.get('column_group_start'):
            q['column_group_start'], qs['column_group_start'] = head['text'], head['source']
        if period_fields and cut != name_start:
            q['period'], qs['period'] = name, copy.deepcopy(name_source)
            scale = re.search(r'\(\s*in\s+(thousands?|millions?|billions?)\s*\)$', label, re.I)
            if scale:
                q['scale'] = scale[1]
                qs['scale'] = _source(source, a + scale.start(1), a + scale.end(1))
        dated = read_period_label(label, label_source)
        if dated['matched'] and dated['qualifiers'].get('period'):
            q.update(dated['qualifiers'])
            qs.update(dated['qualifier_sources'])
        position = re.match(r'期初|期末|本期', label)
        if position:
            q['period'] = position[0]
            qs['period'] = _source(source, a, a + position.end())
        if cumulative := re.search(r'累計|累计', label):
            q['aggregation'] = cumulative[0]
            qs['aggregation'] = _source(source, a + cumulative.start(), a + cumulative.end())
        basis = re.search(r'比上年同期|比上年|比上期', label)
        if basis:
            q['comparison_basis'] = basis[0]
            qs['comparison_basis'] = _source(source, a + basis.start(), a + basis.end())
        fact = {'id': f'labelled-record:{len(result["facts"])}', 'subject': name, 'subject_source': copy.deepcopy(name_source),
            'attribute': label, 'attribute_source': copy.deepcopy(label_source), 'value': measured['value'], 'role': 'metric',
            'qualifiers': q, 'qualifier_sources': qs, 'scope': list(scope), 'identity_facets': {'group': groups} if groups else {},
            'source': _source(source, cut, raw_end), 'value_source': copy.deepcopy(measured['sources']['value']),
            'raw_value': text[cut:raw_end], 'row_evidence': copy.deepcopy(rows),
            'header_evidence': [{'role': 'column_header', 'text': label, 'source': copy.deepcopy(label_source)}],
            'record_id': 'labelled-record:' + json.dumps(name_source, sort_keys=True),
            'rule_id': 'explicit_contact_record_field' if contact else 'explicit_entity_record_field' if entity else 'printed_financial_label_scalar_record',
            'semantic_type': ('printed_nominal_value' if measured.get('nominal') else 'printed_unspecified_value' if measured['value'] in {'–', '—', '-', '/', '原表留空'}
                              else 'printed_not_applicable' if measured['value'] in {'不適用', '不适用'} else 'financial_quantity')}
        if header['matched'] and not measured.get('nominal'):
            fact['attribute'], fact['attribute_source'] = header['label'], copy.deepcopy(header['sources']['label'])
        if party := measured.get('record_party'):
            fact['row_evidence'].append({'role': 'row_group', **party})
            fact['identity_facets']['group'] = [*groups, party['text']]
        if entity:
            if measured.get('column_group_start'):
                fact['header_evidence'].insert(0, {'role': 'column_group', **measured['column_group_start']})
            if cut == name_start:
                fact['role'] = 'identity'
                fact['subject'] = ''
            if re.search(r'\s/\s', label):
                headers = []
                for component in re.finditer(r'[^/]+', label):
                    start, end = _trim(text, a + component.start(), a + component.end())
                    headers.append({'role': 'column_group', 'text': text[start:end], 'source': _source(source, start, end)})
                headers[-1]['role'] = 'column_header'
                fact['header_evidence'] = headers
        result['facts'].append(fact)
        _atom(result, text, source, a, a + len(label), 'label')
        va, vb = measured['sources']['value']['text_span']
        _atom(result, text, source, va - _offset(source), vb - _offset(source), 'value')
        if measured['unit']:
            ua, ub = measured['sources']['unit']['text_span']
            _atom(result, text, source, ua - _offset(source), ub - _offset(source), 'unit')
        result['projection_inputs']['objects'].append({k: copy.deepcopy(fact[k]) for k in (
            'source', 'attribute', 'attribute_source', 'value', 'value_source', 'qualifiers', 'qualifier_sources')})
    for a, b in unread:
        _pending(result, 'labelled_record_field_unresolved', text[a:b], _source(source, a, b))
        _atom(result, text, source, a, b, 'unresolved_text')
    _project(result, text, source)
    return result


# A standalone TeX surd is the printed check mark only inside an explicit
# yes/no option pair. Keep the original spelling, including its delimiters.
_POLAR_MARK = r'(?:[√✓☑□☐]|\$\s*\\surd\s*\$|\\\(\s*\\surd\s*\\\))'
_POLAR_OPTIONS = re.compile(rf'\s*(?P<mark1>{_POLAR_MARK})\s*(?P<one>是|否)\s*'
                            rf'(?P<mark2>{_POLAR_MARK})\s*(?P<two>是|否)[。.]?\s*')


def adjacent_printed_choice(question, options, last=None):
    """A complete question and two marked alternatives in contiguous physical fields."""
    if not question or question.get('kind') != 'text':
        return None
    bands = [options, last] if last else [options]
    if any(b.get('kind') not in {'text','checkbox_selected','checkbox_unselected'}
           or b.get('scope') != question.get('scope') or b.get('parents') != question.get('parents')
           or b['source'].get('page') != question['source'].get('page') for b in bands):
        return None
    raw = question['text']
    wording = re.fullmatch(r'\s*([^。;；:：!?！？\n]*?是否[^。;；:：!?！？\n]*?)\s*[?？:：]?\s*', raw)
    pair = _POLAR_OPTIONS.fullmatch(' '.join(b['text'] for b in bands))
    if not wording or not pair:
        return None
    split = len(options['text']) + 1
    def origin_for(key):
        a,b = pair.span(key)
        if not last or b <= len(options['text']):
            return _source(options['source'], a,b)
        if a < split:
            raise ValueError('choice spans two physical option fields')
        return _source(last['source'], a-split,b-split)
    # A token cannot be divided across fields; two rows must each print their own mark.
    if last and not (pair.end('one') <= len(options['text']) and pair.start('mark2') >= split):
        return None
    return _choice_fact(wording[1], _source(question['source'], *wording.span(1)), pair, origin_for, question['scope'])


def _choice_fact(question, origin, pair, origin_for, scope):
    if pair['one'] == pair['two'] or (pair['mark1'] in {'□','☐'}) == (pair['mark2'] in {'□','☐'}):
        return None
    selected = 'two' if pair['mark1'] in {'□','☐'} else 'one'
    value = origin_for(selected)
    choices = [{'mark': pair[m], 'mark_source': origin_for(m),
                'text': pair[k], 'source': origin_for(k)}
               for m,k in (('mark1','one'), ('mark2','two'))]
    return {'id': 'selection:0', 'subject': '', 'subject_source': {}, 'attribute': question, 'attribute_source': origin,
            'role': 'metric', 'value': pair[selected], 'value_source': value, 'source': value,
            'raw_value': pair[selected], 'scope': list(scope), 'qualifiers': {}, 'identity_facets': {},
            'qualifier_sources': {}, 'semantic_type': 'printed_choice_answer', 'rule_id': 'printed_polar_question',
            'role_basis': {'choices': choices}, 'header_evidence': [{'role': 'field_label', 'text': question, 'source': origin}]}


def _read_selection_record(text, source, *, scope=()):
    """Read a labelled row of checkmarks or a position with grouped marks."""
    from .equivalence import SELECTION_STATES

    result = _result()
    parts = printed_field_spans(text)
    polar = re.fullmatch(r'\s*(?P<question>[^：:;；。!?！？\n]+?)\s*(?:[:：]\s*|(?=[√✓☑□☐]))'
                         + _POLAR_OPTIONS.pattern, text)
    if polar and ('是否' in polar['question'] or re.search(r'[:：]', text[:polar.start('mark1')])):
        origin = _source(source, *polar.span('question'))
        fact = _choice_fact(polar['question'], origin, polar, lambda k: _source(source, *polar.span(k)), scope)
        if fact is None:
            return result
        result.update(matched=True, scope={'scope': list(scope)}, record_label={'text': polar['question'], 'source': origin})
        result['projection_inputs']['source_fragments'] = [{'source': copy.deepcopy(source), 'text': text}]
        result['facts'].append(fact)
        for key in ('question', 'mark1', 'one', 'mark2', 'two'):
            _atom(result, text, source, *polar.span(key), 'value' if _source(source, *polar.span(key)) == fact['value_source'] else 'label')
        _project(result, text, source)
        return result
    if len(parts) < 3 or not re.search(r'[√✓☑×✗☒]', text):
        return result
    identity = _PAIR.fullmatch(text, *parts[0])
    flat = []
    if identity:
        # Require a named row and two or more distinct, explicitly marked
        # columns. A blank declaration preserves its own state, including when
        # another column contains an explicit cross.
        if not re.fullmatch(r'[^;；:：,，。!?！？\n]{1,160}', identity[2]):
            return result
        for a, b in parts[1:]:
            end = b - int(b == len(text) and text[b - 1] in '.。')
            pair = _PAIR.fullmatch(text, a, end)
            if pair is None or pair[2] not in SELECTION_STATES:
                return result
            flat.append(pair)
        if len({pair[1].casefold() for pair in flat}) != len(flat):
            return result
        name_span = identity.span(2)
    else:
        if not re.fullmatch(r'[\u3400-\u9fffA-Za-z .·]{2,80}', text[slice(*parts[0])]):
            return result
        position = _PAIR.fullmatch(text[slice(*parts[1])])
        if position is None or position[1] not in {'職位', '职位', '職務', '职务'}:
            return result
        name_span = parts[0]
    name = text[slice(*name_span)]
    name_source = _source(source, *name_span)
    result.update(matched=True, record_label={'text': name, 'source': name_source}, scope={'subject': name, 'scope': list(scope)})
    result['projection_inputs']['source_fragments'] = [{'text': text, 'source': copy.deepcopy(source)}]
    _atom(result, text, source, *name_span, 'locator')

    def field(label, label_source, a, b, *, domain=None, domain_source=None, nominal=False, row_identity=False):
        raw = text[a:b]
        headers = ([{'role': 'column_group', 'text': domain, 'source': copy.deepcopy(domain_source)}] if domain else [])
        headers.append({'role': 'column_header', 'text': label, 'source': copy.deepcopy(label_source)})
        fact = {'id': f'labelled-record:{len(result["facts"])}', 'subject': name, 'subject_source': copy.deepcopy(name_source),
                'attribute': label, 'attribute_source': copy.deepcopy(label_source), 'value': raw, 'raw_value': raw,
                'role': 'metric', 'semantic_type': 'printed_position_list' if nominal else 'printed_selection_state',
                'source': _source(source, a, b), 'value_source': _source(source, a, b), 'qualifiers': {}, 'qualifier_sources': {},
                'identity_facets': {'field_domain': domain} if domain else {}, 'scope': list(scope),
                'row_evidence': [{'role': 'record_label', 'text': name, 'source': copy.deepcopy(name_source)}],
                'header_evidence': headers, 'record_id': 'selection-record:' + json.dumps(name_source, sort_keys=True),
                'rule_id': 'printed_position_and_hierarchical_selection_fields'}
        if identity:
            fact['rule_id'] = 'explicit_row_and_marked_columns'
            fact['identity_facets']['record_role'] = identity[1]
            fact['row_evidence'].insert(0, {'role': 'row_header', 'text': identity[1],
                                            'source': _source(source, *identity.span(1))})
        if row_identity:
            # The printed identity's attribute is already the role of the row.
            # Only its dependent fields need that role as a separate facet.
            fact.update(role='identity', subject='', semantic_type='printed_nominal_value', identity_facets={})
        if nominal:
            from .cjk_circumstances import nominal as read_nominal
            from .cjk_narrative_requirements import _CJKReader
            from .narrative_requirements import _Unknown

            if not all(re.fullmatch(r'(?:副)?董事長|(?:獨立|独立)?(?:非)?[執执]行董事|董事|(?:高[級级])?副[總总]裁|[總总]裁|[董監监]事[會会]秘[書书]', item)
                       for item in re.split('、', raw)):
                _pending(result, 'position_list_roles_unresolved', raw, fact['value_source'])
                return
            reader = _CJKReader(raw, fact['value_source'], scope)
            try:
                logic = read_nominal(reader, 0, len(raw))
                reader.annotate_sources(logic)
            except _Unknown:
                _pending(result, 'position_list_roles_unresolved', raw, fact['value_source'])
                return
            fact['value_logic'] = logic
            members = [n for part in logic.get('parts', []) if part.get('kind') == 'coordination'
                       for n in part['children']]
            for member in members:
                result['relations'].append({'type': 'record_position_member', 'left': {'position': member['head']},
                    'right': {'subject': name, 'attribute': label, 'scope': list(scope), 'identity_facets': copy.deepcopy(fact['identity_facets'])}, 'fact_id': fact['id'],
                    'source': copy.deepcopy(member['source']), 'object_anchor': None,
                    'binding_evidence': {'statement_source': copy.deepcopy(fact['source']),
                                         'member_source': copy.deepcopy(member['source']), 'value_logic': copy.deepcopy(logic)},
                    'rule_id': 'printed_position_list_member'})
            result['record_composition'] = True
        result['facts'].append(fact)
        result['record_composition'] = True
        if not row_identity:
            result['relations'].append({'type': 'record_label_scope', 'left': {'record_subject': name},
                'right': {'subject': name, 'attribute': label, 'scope': list(scope), 'identity_facets': copy.deepcopy(fact['identity_facets'])}, 'source': copy.deepcopy(name_source),
                'fact_id': fact['id'], 'object_anchor': None,
                'binding_evidence': {'statement_source': copy.deepcopy(fact['source']), 'row_label_source': copy.deepcopy(name_source),
                                     'headers': copy.deepcopy(headers)}, 'rule_id': 'printed_person_record_prefix'})
        result['projection_inputs']['objects'].append({k: copy.deepcopy(fact[k]) for k in (
            'source', 'attribute', 'attribute_source', 'value', 'value_source', 'qualifiers', 'qualifier_sources')})
        _atom(result, text, source, a, b, 'value')

    if flat:
        _atom(result, text, source, *identity.span(1), 'label')
        field(identity[1], _source(source, *identity.span(1)), *name_span, row_identity=True)
        for pair in flat:
            _atom(result, text, source, *pair.span(1), 'label')
            field(pair[1], _source(source, *pair.span(1)), *pair.span(2))
        _project(result, text, source)
        return result

    pa, pb = parts[1]
    la, lb = pa + position.start(1), pa + position.end(1)
    va, vb = pa + position.start(2), pa + position.end(2)
    _atom(result, text, source, la, lb, 'label')
    field(position[1], _source(source, la, lb), va, vb, nominal=True)
    for pa, pb in parts[2:]:
        pair = _PAIR.fullmatch(text[pa:pb].rstrip('。.'))
        if pair is None:
            _pending(result, 'selection_domain_unresolved', text[pa:pb], _source(source, pa, pb))
            continue
        da, db = pa + pair.start(1), pa + pair.end(1)
        _atom(result, text, source, da, db, 'label')
        for mark in re.finditer(r'[^，,]+', pair[2]):
            item = re.fullmatch(r'(?P<method>[^√✓☑×✗☒]+)(?P<state>[√✓☑×✗☒])', mark[0])
            base = pa + pair.start(2) + mark.start()
            if item is None:
                _pending(result, 'selection_method_or_state_unresolved', mark[0], _source(source, base, base + len(mark[0])))
                continue
            a, b = base + item.start('method'), base + item.end('method')
            _atom(result, text, source, a, b, 'label')
            field(item['method'], _source(source, a, b), b, b + 1, domain=pair[1], domain_source=_source(source, da, db))
    _project(result, text, source)
    return result


def read_field_sequence_requirements(text: str, source: dict[str, Any], *, scope=(), schema=None,
                                     subject="", subject_source=None, qualifiers=None, qualifier_sources=None,
                                     identity_facets=None, record_id=None, amount_columns=None, peer_schema=None) -> dict[str, Any]:
    result = _result()
    pieces = _parallel_field_spans(text) if peer_schema else printed_field_spans(text)
    if peer_schema and (header := _row_heading_and_columns(text, source)) and header['continued']:
        if list(header['columns']) == list(peer_schema['columns']):
            fields = [pieces[0]]
            for a, b in pieces[1:]:
                if _PAIR.fullmatch(text, a, b):
                    fields.append((a, b))
                else:
                    fields[-1] = (fields[-1][0], b)
            pieces = fields
    if len(pieces) < 2:
        return result
    first_start, first_end = pieces[0]
    first = text[first_start:first_end]
    typed = _PAIR.fullmatch(first)
    signed_row = bool(typed and re.fullmatch(r'加|減|减', typed[1]) and typed[2].strip())
    if signed_row:
        typed = None  # The printed sign belongs to the row label.
    item_axis = bool(typed and re.fullmatch(r'[项項]目|Item', typed[1], re.I))
    if typed and not (_DECLARATION.fullmatch(typed[1]) or item_axis):
        return result
    attribute_start, attribute_end = ((first_start + typed.start(2), first_start + typed.end(2))
                                      if typed else (first_start, first_end))
    attribute_start, attribute_end = _trim(text, attribute_start, attribute_end)
    prefix = {"text": text[attribute_start:attribute_end], "source": _source(source, attribute_start, attribute_end)}
    declared_label = read_measurement_label(prefix["text"], prefix["source"])
    attribute = declared_label["label"] if declared_label["matched"] else prefix["text"]
    attribute_source = declared_label["sources"]["label"] if declared_label["matched"] else prefix["source"]
    declaration_ok = False
    if isinstance(schema, dict) and isinstance(schema.get("text"), str) and schema.get("source", {}).get("path"):
        declaration = _PAIR.fullmatch(schema["text"])
        declaration_ok = bool(declaration and _DECLARATION.fullmatch(declaration[1]) and declaration[2].strip() == attribute)
    role_proved = bool(attribute) and bool(typed or _ATTRIBUTE_ROLE.fullmatch(attribute) or declaration_ok)
    fields, unread = [], []
    for a, b in pieces[1:]:
        pair = _PAIR.fullmatch(text[a:b])
        if pair is None or not pair[2].strip():
            unread.append((a, b))
            continue
        la, lb = _trim(text, a + pair.start(1), a + pair.end(1))
        va, vb = _trim(text, a + pair.start(2), a + pair.end(2))
        fields.append({"label": text[la:lb], "value": text[va:vb], "label_span": [la, lb], "value_span": [va, vb],
                       "label_source": _source(source, la, lb), "value_source": _source(source, va, vb), "span": [a, b]})
    if not fields:
        return result
    period_fields = [f for f in fields if full_period_column(f['label'])
                     or read_period_label(f['label'], f['label_source'])['qualifiers'].get('period')]
    date_row = len(period_fields) >= 2 and len({f['label'] for f in period_fields}) == len(period_fields)
    unit_field = fields[0] if date_row and len(period_fields) == len(fields) - 1 else None
    row_unit = _dated_row_unit(unit_field) if unit_field else None
    if row_unit:
        fields = fields[1:]
        _atom(result, text, source, *unit_field['label_span'], 'label')
        _atom(result, text, source, *unit_field['value_span'], 'unit_declaration')
    notes = [f for f in fields if re.fullmatch(r'[附備备][注註](?:[（(]如[適适]用[)）])?', f['label'])
             and f['value'].rstrip('。.') in _PRINTED_MISSING]
    dated_notes = (date_row and len(notes) == 1 and len(notes) + len(period_fields) == len(fields)
                   and all(re.fullmatch(r'(?:19|20)\d{2}年金[額额]', f['label']) for f in period_fields))
    if signed_row and not dated_notes:
        return result
    if dated_notes and all(_measurement(text, source, *f['value_span'])[0]['matched']
                           or f['value'].rstrip('。.') in _PRINTED_MISSING for f in period_fields):
        role_proved = True
    if item_axis and not (attribute and len(fields) >= 2 and not unread
                          and len({f['label'] for f in fields}) == len(fields)
                          and all(full_period_column(f['label']) and _measurement(text, source, *f['value_span'])[0]['matched']
                                  for f in fields)):
        return result
    dated_totals = {}
    if not unread and _TOTAL_LABEL.fullmatch(attribute):
        for f in fields:
            header = _dated_measure_header(f)
            if header and _measurement(text, source, *f['value_span'])[0]['matched']:
                dated_totals[f['label']] = header
        if len(dated_totals) == len(fields):
            role_proved = True
        else:
            dated_totals.clear()
    repeated = (peer_schema and not subject and not unread and not typed and not declared_label['matched']
                and peer_schema['row'] != attribute and list(peer_schema['columns']) == [f['label'] for f in fields])
    if repeated:
        role_proved = True
    comma_name = ',' in attribute and re.fullmatch(r'[A-Za-z ()/,&-]+', attribute)
    if comma_name:
        from .lexical_content import describes_action

        comma_name = not describes_action(attribute) and not re.search(r'\b(?:is|are|was|were|will|must|may|not)\b', attribute, re.I)
    if (not role_proved and not unread and attribute and len(fields) >= 2
            and len({f['label'] for f in fields}) == len(fields)
            and (',' not in attribute or comma_name)
            and not any(printed_operator(attribute, token) for token in re.finditer(
                r'[:：，。;；!?！？\n]|如果|除非|\b(?:if|when|unless)\b', attribute, re.I))):
        # An explicit run of distinct date/value columns identifies the row
        # axis without assigning a business role to an arbitrary prefix.
        dated = [f for f in fields if full_period_column(f['label'])
                 or (not subject and read_period_label(f['label'], f['label_source'])['qualifiers'].get('period'))]
        extras = [f for f in fields if f not in dated]
        if len(dated) >= 2 and all(_CHANGE.fullmatch(re.split(r'\s*[(（]', f['label'])[0]) for f in extras):
            readings = [_measurement(text, source, *f['value_span'])[0]['matched'] for f in dated]
            role_proved = any(readings) and all(read or f['value'].rstrip('。.') in _PRINTED_MISSING | {'N/A'}
                                               for f, read in zip(dated, readings))
    result["matched"] = True
    result["scope"] = {"attribute": attribute, "scope": list(scope), "attribute_source": copy.deepcopy(attribute_source)}
    if declaration_ok:
        result["scope"]["attribute_declaration"] = copy.deepcopy(schema)
    result["projection_inputs"]["source_fragments"] = [{"text": text, "source": copy.deepcopy(source)}]
    if typed:
        result["controls"].append({"text": text[first_start:attribute_start], "span": [first_start, attribute_start],
            "source": _source(source, first_start, attribute_start), "reason": "printed_attribute_role_declaration"})
    if declared_label["matched"]:
        _proof_atom(result, text, source, declared_label["sources"]["label"], "label")
        _proof_atom(result, text, source, declared_label["sources"]["unit"], "unit")
        for control in declared_label['controls']:
            a, b = control['source']['text_span']
            result['controls'].append({**control, 'span': [a - _offset(source), b - _offset(source)]})
    else:
        _atom(result, text, source, attribute_start, attribute_end, "label")
    if not role_proved or unread:
        for field in fields:
            _atom(result, text, source, *field["label_span"], "unresolved_label")
            _atom(result, text, source, *field["value_span"], "value")
        for a, b in unread:
            _atom(result, text, source, a, b, "unresolved_text")
        _pending(result, "field_sequence_prefix_role_unresolved" if not role_proved else "field_sequence_value_boundary_unresolved",
                 text, _source(source, 0, len(text)), prefix=copy.deepcopy(prefix), segments=copy.deepcopy(fields))
        _project(result, text, source)
        return result
    inherited, inherited_sources = copy.deepcopy(qualifiers or {}), copy.deepcopy(qualifier_sources or {})
    if row_unit:
        for key in ('unit', 'currency'):
            if row_unit[key]:
                inherited[key], inherited_sources[key] = row_unit[key], row_unit['sources'][key]
    if amount_columns and [f['label'] for f in fields] == amount_columns['axes']:
        result['amount_column_axes'] = amount_columns['axes']
        if not declared_label['matched']:
            # Numbered note marks and quoted names do not declare a unit.
            # An unrecognized parenthetical can be an exception to the default.
            annotations = re.findall(r'[(（]([^()（）]+)[)）]', attribute)
            if all(re.fullmatch(r'\d+|“[^”]+”|"[^"]+"', s) for s in annotations) and re.search(
                    r'\b(?:amounts?|profits?|earnings|revenues?|income|costs?|expenses?|assets?|liabilit(?:y|ies)|equity|value|margin)\b', attribute, re.I
                    ) and not re.search(r'\b(?:number|count|ratios?|rates?|percent|per)\b|[%‰]', attribute, re.I):
                for key in ('unit', 'currency'):
                    inherited[key] = amount_columns['unit'][key]
                    inherited_sources[key] = amount_columns['unit']['sources'][key]
            else:
                _pending(result, 'dated_table_amount_applicability_unresolved', attribute, attribute_source)
    if declared_label["matched"]:
        for key in ("unit", "currency"):
            if declared_label[key]:
                inherited[key], inherited_sources[key] = declared_label[key], declared_label["sources"][key]
    for field in fields:
        label, label_source = field["label"], field["label_source"]
        field_label = read_measurement_label(label, label_source)
        core_label = field_label["label"] if field_label["matched"] else label
        core_label_source = field_label["sources"]["label"] if field_label["matched"] else label_source
        va, vb = field["value_span"]
        period = read_period_label(label, label_source)
        if not period["matched"] and full_period_column(core_label):
            period = {"matched": True, "qualifiers": {"period": core_label}, "qualifier_sources": {"period": core_label_source}}
            if field_label["matched"]:
                for key in ("unit", "currency"):
                    if field_label[key]:
                        period["qualifiers"][key] = field_label[key]
                        period["qualifier_sources"][key] = field_label["sources"][key]
        change = bool(_CHANGE.fullmatch(core_label))
        temporal = not change and bool(period["matched"] or _TIME_CUE.search(label))
        q, qs = copy.deepcopy(inherited), copy.deepcopy(inherited_sources)
        own_subject, own_subject_source = subject, copy.deepcopy(subject_source)
        note_field = bool(dated_notes and field is notes[0])
        dated_header = dated_totals.get(label)
        if dated_header:
            date, metric = dated_header
            own_subject, own_subject_source = attribute, attribute_source
            q.update(date['qualifiers'])
            qs.update(date['qualifier_sources'])
            for key in ('unit', 'currency'):
                if metric[key]:
                    q[key], qs[key] = metric[key], metric['sources'][key]
            _proof_atom(result, text, source, metric['sources']['label'], 'label')
            for key in ('period', 'period_basis', 'unit'):
                if key in qs:
                    _proof_atom(result, text, source, qs[key], key)
        elif temporal:
            if not period["matched"] or "period" not in period["qualifiers"]:
                _atom(result, text, source, *field["label_span"], "unresolved_period_selector")
                _atom(result, text, source, va, vb, "value")
                _pending(result, "field_sequence_period_selector_unresolved", text[slice(*field["span"])],
                         _source(source, *field["span"]), kind="period_selector", **{k: copy.deepcopy(field[k]) for k in
                             ("label", "value", "label_source", "value_source")})
                continue
            q.update(period["qualifiers"])
            qs.update(period["qualifier_sources"])
            for control in period.get("controls", []):
                a, b = control["source"]["text_span"]
                result["controls"].append({**copy.deepcopy(control), "span": [a - _offset(source), b - _offset(source)]})
            for key in ("period", "period_basis", "unit", "restatement", "column_role"):
                if key in period["qualifier_sources"]:
                    _proof_atom(result, text, source, period["qualifier_sources"][key], key)
        elif change:
            _proof_atom(result, text, source, core_label_source, "label")
            if (not own_subject and len(fields) == 3 and field is fields[-1] and len(result['facts']) == 2
                    and len({f['qualifiers'].get('period_basis') for f in result['facts']}) == 1):
                from .series_requirements import closed_date_change_periods

                comparison = closed_date_change_periods(result['facts'], attribute)
                for key, endpoint in comparison.items():
                    q.setdefault(key, endpoint['value'])
                    qs.setdefault(key, endpoint['source'])
                if comparison:
                    own_subject, own_subject_source = attribute, attribute_source
            if field_label["matched"]:
                for key in ("unit", "currency"):
                    if field_label[key]:
                        q[key], qs[key] = field_label[key], field_label["sources"][key]
                _proof_atom(result, text, source, field_label["sources"]["unit"], "unit")
            relative = re.fullmatch(r'(本期末?比上年同期末?)增[減减]', core_label)
            if relative:
                q['comparison_basis'] = relative[1]
                qs['comparison_basis'] = _source(core_label_source, *relative.span(1))
                own_subject, own_subject_source = attribute, attribute_source
            elif not all(key in q and key in qs and qs[key].get("path") for key in ("from_period", "to_period")):
                _atom(result, text, source, va, vb, "value")
                _pending(result, "field_sequence_comparison_periods_unresolved", text[slice(*field["span"])],
                         _source(source, *field["span"]), kind="comparison_period_binding", **{k: copy.deepcopy(field[k]) for k in
                             ("label", "value", "label_source", "value_source")})
                continue
        elif note_field:
            own_subject, own_subject_source = attribute, attribute_source
            q, qs = {}, {}
            _atom(result, text, source, *field['label_span'], 'label')
        elif _METADATA.fullmatch(label):
            _atom(result, text, source, *field["label_span"], "label")
            _atom(result, text, source, va, vb, "value")
            _pending(result, "field_sequence_metadata_scope_unresolved", text[slice(*field["span"])],
                     _source(source, *field["span"]), kind="qualifier_scope", **{k: copy.deepcopy(field[k]) for k in
                         ("label", "value", "label_source", "value_source")})
            continue
        else:
            own_subject, own_subject_source = label, label_source
            _atom(result, text, source, *field["label_span"], "locator")
            result["projection_inputs"]["locators"].append({"text": label, "source": copy.deepcopy(label_source), "role": "record_label"})
        value_start = va
        direction = re.match(r'(Up\b|Down\b|增加|增[长長]|上升|下降|[減减]少)\s*', text[va:vb], re.I) if change else None
        if direction and re.fullmatch(r'\d+(?:\.\d+)?\s*(?:%|‰|pts?\.?|percentage points?|[個个]百分[点點])[。.]?',
                                      text[va + direction.end():vb], re.I):
            q['change_direction'] = 'increase' if direction[1].casefold() in {'up', '增加', '增长', '增長', '上升'} else 'decrease'
            qs['change_direction'] = _source(source, va, va + direction.end(1))
            _proof_atom(result, text, source, qs['change_direction'], 'change_direction')
            value_start = va + direction.end()
        measured, raw_end = _measurement(text, source, value_start, vb)
        if (field_label['matched'] and not change and not temporal and not note_field and
                (measured['matched'] or text[va:vb].rstrip('。.') in _PRINTED_MISSING)):
            for key in ('unit', 'currency'):
                if field_label[key]:
                    q[key], qs[key] = field_label[key], field_label['sources'][key]
        if repeated and not declared_label['matched'] and not row_unit:
            # A table-wide monetary declaration qualifies amounts in the
            # repeated columns. Text, names and lengths of service have
            # the same columns but retain their own local value types.
            money = q.get('unit') or q.get('currency')
            if money and unit_kind(money) == 'money' and (not unit_applicable(money, [attribute]) or
                    (not measured['matched'] and measurement_kind([attribute]) != 'money')):
                for key in ('unit', 'currency'):
                    q.pop(key, None)
                    qs.pop(key, None)
        if measured["matched"]:
            value, value_source = measured["value"], measured["sources"]["value"]
            _proof_atom(result, text, source, value_source, "value")
            for key in ("unit", "currency"):
                if measured[key]:
                    if key == 'unit' and measured['unit'] == measured.get('currency_symbol') and q.get('unit'):
                        declared = read_unit_token(q['unit'])
                        if declared['currency_symbol'] == measured['currency_symbol']:
                            continue  # The printed value repeats the symbol of its scaled column.
                    q[key], qs[key] = measured[key], measured["sources"][key]
            if measured["unit"]:
                _proof_atom(result, text, source, measured["sources"]["unit"], "unit")
        elif (temporal or re.fullmatch(r'(?:增[減减]|[變变][動动]|增[長长])率', core_label)) and text[va:vb].rstrip('。.') in _PRINTED_MISSING:
            raw_end = va + len(text[va:vb].rstrip('。.'))
            value, value_source = text[va:raw_end], _source(source, va, raw_end)
            _atom(result, text, source, va, raw_end, 'value')
        else:
            value, value_source, raw_end = text[va:vb], _source(source, va, vb), vb
            _atom(result, text, source, va, vb, "value")
        local_ratio = unit_kind(q.get('unit') or '') == 'ratio'
        missing_rate = value in _PRINTED_MISSING and re.fullmatch(r'(?:增[減减]|[變变][動动]|增[長长])率', core_label)
        if (local_ratio or missing_rate) and qs.get('currency') == inherited_sources.get('currency'):
            q.pop('currency', None)
            qs.pop('currency', None)
        if missing_rate and unit_kind(q.get('unit') or '') == 'money':
            q.pop('unit')
            qs.pop('unit', None)
        own_attribute, own_attribute_source = (core_label, core_label_source) if change or note_field else (attribute, attribute_source)
        if dated_header:
            own_attribute, own_attribute_source = metric['label'], metric['sources']['label']
        raw_source = _source(source, va, raw_end)
        missing_sources = [key for key in q if not isinstance(qs.get(key), dict) or not qs[key].get("path")]
        if missing_sources:
            _pending(result, "field_sequence_qualifier_source_unresolved", text[slice(*field["span"])],
                     _source(source, *field["span"]), kind="qualifier_source", qualifiers=copy.deepcopy(q),
                     missing_qualifier_sources=missing_sources)
        if own_subject and (not isinstance(own_subject_source, dict) or not own_subject_source.get("path")):
            _pending(result, "field_sequence_subject_source_unresolved", text[slice(*field["span"])],
                     _source(source, *field["span"]), kind="subject_source", subject=own_subject)
        record_source = own_subject_source or prefix["source"]
        record_locator = {key: record_source[key] for key in ("path", "lines", "block", "cell", "native_path", "row", "col", "text_span")
                          if key in record_source}
        own_record = record_id or "field-sequence-record:" + json.dumps(record_locator, sort_keys=True, ensure_ascii=False)
        rows = [{"text": own_subject, "source": copy.deepcopy(own_subject_source), "role": "record_label"}] if own_subject_source else []
        headers = [{"text": own_attribute, "source": copy.deepcopy(own_attribute_source), "role": "attribute_declaration"}]
        fact = {"id": f"field-sequence:{len(result['facts'])}", "subject": own_subject, "attribute": own_attribute,
                "value": value, "role": "metric", "qualifiers": q, "qualifier_sources": copy.deepcopy(qs),
                "identity_facets": copy.deepcopy(identity_facets or {}), "scope": list(scope), "record_id": own_record,
                "attribute_source": copy.deepcopy(own_attribute_source), "value_source": copy.deepcopy(value_source),
                "source": {**raw_source, "attribute_source": copy.deepcopy(own_attribute_source), "qualifier_sources": copy.deepcopy(qs)},
                "raw_value": text[va:raw_end], "row_evidence": rows, "header_evidence": headers,
                "rule_id": "printed_attribute_and_independent_field_sequence"}
        if own_subject_source:
            fact["subject_source"] = copy.deepcopy(own_subject_source)
        if repeated:
            fact['role_basis'] = {'parallel_list_columns': {
                'row': peer_schema['row'], 'row_source': peer_schema['row_source'],
                'column': label, 'column_source': peer_schema['columns'][label]}}
        result["facts"].append(fact)
        endpoint = {key: copy.deepcopy(fact[key]) for key in ("subject", "attribute", "qualifiers", "identity_facets", "scope")}
        result["relations"].append({"type": "field_binding", "left": {"subject": own_subject, "attribute": own_attribute},
                                    "right": endpoint, "source": copy.deepcopy(raw_source),
                                    "binding_evidence": {"rows": copy.deepcopy(rows), "headers": copy.deepcopy(headers)}})
        result["relations"].extend({"type": "qualifier_scope", "left": {"type": key, "text": item},
                                    "right": copy.deepcopy(endpoint), "source": copy.deepcopy(qs[key])}
                                   for key, item in q.items() if key not in missing_sources)
        result["projection_inputs"]["objects"].append({"source": copy.deepcopy(raw_source), "attribute": own_attribute,
            "attribute_source": copy.deepcopy(own_attribute_source), "value": value, "value_source": copy.deepcopy(value_source),
            "qualifiers": copy.deepcopy(q), "qualifier_sources": copy.deepcopy(qs), "row_sources": copy.deepcopy(rows)})
    _project(result, text, source)
    return result
