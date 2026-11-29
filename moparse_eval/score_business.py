"""Answerability after correspondence based on printed labels and positions."""

import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass
from functools import cached_property, lru_cache
from itertools import zip_longest

from rapidfuzz.distance import Levenshtein

from .business_labels import metric_note_parts, role_label
from .equivalence import decide_equivalence
from .lexical_content import clause_decision, lexical_overlap, nominal_metric_label
from .measurement_evidence import read_measurement_literal
from .period_evidence import _MONTH_PATTERN, local_quarter_number
from .quantity import canonical_currency, exact_number, normalize_unit, unit_key
from .score_alignment import (
    _NUMBERED,
    Alignment,
    LabelIndex,
    _rank_shape,
    choice_selection,
    compatible_labels,
    owned_choice,
    position_context,
    text_hit_trace,
)
from .score_document import (
    HEADINGS,
    PAGE_BANDS,
    PAGE_BREAKS,
    View,
    business_text,
    contains_label,
    label_key,
    label_match,
    shape,
)
from .score_evidence import (
    DEFAULT_PARAMETERS,
    assessed,
    calculate,
    calculation,
    common_evidence,
    component,
    compound_calculation,
    result,
    settle,
)
from .score_interpretations import compare_note, compare_paragraph
from .score_patterns import (
    annual_comparison_role,
    labelled_rank,
    paired_period,
    printed_change,
    printed_count_floor,
    printed_quantity,
    rank_history,
    rank_history_literal,
    rank_literal,
    reporting_period,
)
from .score_records import (
    banded_table_fields,
    column_record_fields,
    count_cards,
    crossed_row_column_fields,
    numbered_definition_fields,
    paired_period_fields,
    read_printed_records,
    record_field_options,
    record_fields,
    reference_record,
    serialized_dated_fields,
    split_year_header_fields,
    structural_record_fields,
)
from .score_requirements import source_location
from .score_table_axes import numbered_caption, numbered_table_fields

_META = re.compile(r"(?:股票|证券|證券|优先股|優先股|债券|債券)(?:代码|代碼|简称|簡稱)|公告[编編][号號]")
_NOTICE_NUMBER_LABEL = re.compile(r"公告[编編][号號]")
_NOTICE_NUMBER = re.compile(r"(?:临|臨)?\s*(?:19|20)\d{2}")
_NOTICE_NUMBER_TAIL = re.compile(r"\s*([\-－‐–]\s*\d{1,6})\s*")
_DOT_LEADERS = re.compile(r"(?:[ \t]*\.){2,}")
_DEFINITION_LABEL = re.compile(r"(?:\d{1,4}\s+)?[A-Za-z][A-Za-z0-9 &/()'’\-]*")
_SIGNATORY = re.compile(r"(?:中国|中國)?注册会计师|(?:中國)?註冊會計師|Certified Public Accountant", re.I)
_LICENSE = re.compile(r"^(?P<label>[\u3400-\u9fff]{2,14}(?:证号|證號))\s*[:：]?\s*"
                      r"(?P<value>[\u3400-\u9fff]?[A-Z][A-Z0-9 -]*\d[A-Z0-9 -]*)$")
_INDEX_LINE = re.compile(r"^(?P<page>\d{1,4})(?:[、.]|\s+)\s*(?P<title>\S.{2,85})$")
_CODE = re.compile(r"代码|代碼|(?:stock|security|bond) code", re.I)
_NOTICE_CODE_LABEL = re.compile(r"\b((?:debt\s+)?(?:stock|security|bond)\s+code)\s*[:：]\s*", re.I)
_NOTICE_CODE_ENTRY = r"\d{1,12}(?:\s*\([A-Za-z]{3}\s+counter\))?"
_NOTICE_CODES = re.compile(
    rf"{_NOTICE_CODE_ENTRY}(?:\s*(?:and|[,、;/])\s*{_NOTICE_CODE_ENTRY})*(?![A-Za-z0-9])", re.I,
)
_BADGE = re.compile(r"(?P<sign>[+−-])?\s*(?P<number>\d+(?:\.\d+)?)\s*%")
_RATE = r"percentage points?|per cent|percent|[%‰]|个?百分点"
_SCALE = r"millions?|billions?|thousands?|百[万萬]元|[千萬万億亿]元|[元股人件]"
_CURRENCY = r"(?:HK\$|US\$|RMB|CNY|HKD|USD|[$€£¥￥]|人[民]币|人[民]幣|港[元币幣]|美元|欧元)"
_NUMERIC = r"(?<![A-Za-z0-9])(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
_MEASURE = re.compile(
    rf"(?P<currency>{_CURRENCY})?\s*(?P<value>[+\-−]?{_NUMERIC})"
    rf"\s*(?P<unit>{_RATE}|{_SCALE})?(?P<post_currency>{_CURRENCY})?", re.I,
)
_ANNUAL_CHANGE = re.compile(r"^(?:同比|year[- ](?:on|over)[- ]year)\s*", re.I)
_RECORD_IDENTITY = re.compile(
    r"[关關][联聯](?:[关關]系|(?:交易)?方)|(?:[关關][联聯])?交易(?:[类類][型别別]|[内內]容)|"
    r"年[份度]|承[诺諾](?:方|背景|[类類]型|[时時][间間])|[借贷貸]款(?:人|方)|"
    r"序[号號]|[编編][号號]|[项項]目(?:名[称稱])?|"
    r"股[东東]名[称稱]|shareholder name|"
    r"(?:related )?party|counterparty|year|borrower|(?:transaction|activity) (?:type|category|nature|description)", re.I,
)
_RECORD_ORDINALS = {"序号", "序號", "编号", "編號"}
_RECORD_PROJECTS = {"项目", "項目", "项目名称", "項目名稱"}
_NUMERIC_MARK_SPACING = re.compile(r"(?<=\d)[ \t]*([,.])[ \t]*(?=\d)")
_NOTICE_REFERENCE = re.compile(r"^(?:本次公告|本公告)(?:的|所述|涉及)")
_NOTICE_TITLE = re.compile(r"[^。！？\n]{2,90}公告")
_NOTICE_SIGNER = re.compile(r"(?P<issuer>[^。！？\n]{2,90}?(?:有限公司|有限责任公司|有限責任公司))\s*董事[会會]")
_NOTICE_CLOSE = re.compile(r"特此公告[。.]?")
_PROSE_MARK_SPACING = re.compile(r"""(?<=[\u3400-\u9fff])[ \t]+(?=[，、；：。！？,;:"'])|"""
                                 r"""(?<=["'])[ \t]+(?=[\u3400-\u9fff])|"""
                                 r"(?<=[，、；：。！？,;:])\s+(?=[\u3400-\u9fff])|(?<=[，、；：。！？])\s+(?=[a-z])|"
                                 r"(?<=\d)\s+(?=、)|(?<=、)\s+(?=\d)")
_PROSE_RATE_WRAP = re.compile(r"(增[长長]|上升|下降|降低|提高|增[加幅]|的)\s*\((\d+(?:\.\d+)?%)\)\s*(?=[,，;；。]|$)")
_ENGLISH_RATE_WRAP = re.compile(r"(\b(?:increased|decreased|rose|fell)\s+by)\s*\((\d+(?:\.\d+)?%)\)", re.I)
_SHIPMENT_CHANGE = re.compile(r"出[貨货](?P<measure>金[額额]|[額额]|量)?(?P<trend>增[長长]|增加|下[降滑]|[減减]少|持平)")
_PROSE_DECIMAL_SPACING = re.compile(r"(?<=\d)[ \t]+\.[ \t]+(?=\d+\s*(?:[%‰]|[万萬亿億]))")
_BYLINE_PREFIX = re.compile(r"^(?:文\s*[/／]|作者\s*[:：])\s*")
_BYLINE_NAME = re.compile(r"[\u3400-\u9fff]{2,5}(?:[·・][\u3400-\u9fff]{2,8})?")
_EVENT_DAY = re.compile(rf"(?:0?[1-9]|[12]\d|3[01])\s+{_MONTH_PATTERN}", re.I)
_EVENT_LINE = re.compile(rf"(?P<date>{_EVENT_DAY.pattern})(?:\s*[:：]\s*|\s+)(?P<body>.+)", re.I | re.S)
_CALENDAR_YEAR = re.compile(r"((?:19|20)\d{2})(?:年(?:\d{1,2}月\d{1,2}日)?)?")
_AS_OF_BASIS = re.compile(r"(?:截至|截止|於|于)(\d{1,2}月\d{1,2}日)?")
_FULL_DATE = re.compile(r"((?:19|20)\d{2})年(\d{1,2}月\d{1,2}日)")
_POSITIVE = re.compile(r"^\s*(?:higher|more|up|growth|increase[d]?|提升|增长|增長|增加|上升)", re.I)
_NEGATIVE = re.compile(r"^\s*(?:lower|less|down|decreased?|下降|减少|減少)", re.I)
_HARD_QUALIFIERS = {"period", "period_basis", "reporting_period", "comparison_period", "from_period", "to_period", "note",
                    "condition", "exception", "polarity", "operator", "modality", "tense", "coordination", "change_direction",
                    "column_group_start"}
_POSITION_AXES = ("period", "period_basis", "reporting_period", "comparison_period")
_COMPOUND_RATE = r"複合年增長率|复合年增长率"
_YEAR_PAIR = r"(?P<start>\d{4})年\s*(?:至|到|[-–])\s*(?P<end>\d{4})年"
_TOTAL_SERIES = re.compile(r"(?:合[計计]|總[計计]|总[計计])\s*[:：]\s*(?P<rates>.+)")
_SERIES_RATE = re.compile(rf"{_YEAR_PAIR}\s*(?:[（(](?P<projected>估[計计]|預[計计]|预[計计])[)）])?"
                          r"\s*(?P<rate>\d+(?:\.\d+)?)\s*[%％]")
_COMPOUND_RATE_CLAUSE = re.compile(
    rf"(?:{_YEAR_PAIR}|(?:[從从])(?P<initial>\d{{4}})年[^。；;，]{{1,42}}?至"
    rf"(?P<final>\d{{4}})年[^。；;，]{{1,30}}?[，,])"
    rf"\s*(?:{_COMPOUND_RATE})\s*[為为]\s*(?P<rate>\d+(?:\.\d+)?)\s*[%％]"
)
_TOTAL_SUBJECT = re.compile(r"^\s*(?P<subject>[\u3400-\u9fff、]{3,40}?)合[計计]")
_SUBJECT_JOIN = re.compile(r"[、，,]|(?<=[\u3400-\u9fff])[和及與与](?=[\u3400-\u9fff])")
_FORECAST_MARK = re.compile(r"估[計计]|預[計计]|预[計计]|[预测預測]{2}")
_CAGR_TITLE = re.compile(rf"\s*(?:{_COMPOUND_RATE})\s*[:：]?\s*")
_COPULA = re.compile(r"\s*(?P<subject>[\u3400-\u9fff0-9][\u3400-\u9fff0-9 ]{2,63}?)(?P<label>[為为])\s*"
                     r"(?P<value>[+−-]?\d[^。！？；;\n]{0,35})\s*")


def _normalize_rate(unit):
    if re.fullmatch(r"per ?cent", unit, re.I):
        return "%"
    if re.fullmatch(r"[个個]?百分[点點]", unit):
        return "percentage point"
    return unit


def _comparison(left, right, dimension):
    return decide_equivalence(left, right, dimension, context={"canonicalize": business_text})["equivalent"]


@lru_cache(maxsize=4096)
def _year_in_scope(scopes):
    for label in reversed(scopes):
        years = set(re.findall(r"(?<!\d)(?:19|20)\d{2}(?!\d)", label))
        if years:
            return (next(iter(years)), label) if len(years) == 1 else None
    return None


def qualifier_equal(key, left, right, left_q=None, right_q=None, *, structural=False):
    if right is None or not str(right).strip():
        return False
    if key in {"currency", "column_currency"}:
        return canonical_currency(left) == canonical_currency(right)
    if key == "column_group_start":
        return label_match(role_label(left), role_label(right))
    if structural and key == "period" and (quarter := local_quarter_number(left)):
        return quarter == local_quarter_number(right)
    if structural and key in {"period", "reporting_period", "comparison_period", "from_period", "to_period"}:
        first, second = (reporting_period(business_text(str(value))) for value in (left, right))
        if first or second:
            return bool(first and second and first.group("band", "year") == second.group("band", "year"))
    if key == "period" and (pair := paired_period(str(left))):
        return pair == paired_period(str(right))
    if key in {"period", "from_period", "to_period"} and all(
            re.fullmatch(r"\s*\d{4}(?:\s*年度?)?\s*", str(value)) for value in (left, right)):
        return re.sub(r"\D", "", str(left)) == re.sub(r"\D", "", str(right))
    if key == "period" and left_q and right_q and left_q.get("period_basis") and right_q.get("period_basis"):
        annual = re.fullmatch(r"((?:19|20)\d{2})年?", business_text(str(left)))
        dated = _FULL_DATE.fullmatch(business_text(str(right)))
        if annual and dated and qualifier_equal("period_basis", left_q["period_basis"], right_q["period_basis"]):
            return annual[1] == dated[1]
    if key == "period_basis":
        left_basis, right_basis = [_AS_OF_BASIS.fullmatch(business_text(str(value))) for value in (left, right)]
        if left_basis and right_basis:
            return not left_basis[1] or left_basis[1] == right_basis[1]
    if key == "unit":
        left_q, right_q = left_q or {}, right_q or {}
        first = normalize_unit(_normalize_rate(left), left_q.get("currency"), left_q.get("quantity_role"))
        second = normalize_unit(_normalize_rate(right), right_q.get("currency"), right_q.get("quantity_role"))
        return (first["matched"] and second["matched"] and unit_key(first) == unit_key(second)
                or business_text(left) == business_text(right))
    return _comparison(left, right, key)


def _metric_label(fact):
    label, _ = metric_note_parts(fact)
    return role_label(annual_comparison_role(label.rsplit(" / ", 1)[-1])) if isinstance(label, str) else ""


def _field_keys(fact):
    subject = fact.get("subject", "")
    if fact.get("semantic_type") == "toc_page":
        return {("toc", label_key(subject))}
    label = _metric_label(fact)
    result = {("field", label_key(label))} if label else set()
    result.update(("subject", label_key(printed)) for printed in (subject, fact.get("row_label")) if printed)
    return result


def _notice_number_tail(part, following, label, value):
    if following is None or following.table or not _NOTICE_NUMBER.fullmatch(value):
        return None
    if not _NOTICE_NUMBER_LABEL.fullmatch(label) or part.source.get("page") != following.source.get("page"):
        return None
    left, right = part.rectangle, following.rectangle
    if not left or not right or not (tail := _NOTICE_NUMBER_TAIL.fullmatch(following.text)):
        return None
    height = min(left[3] - left[1], right[3] - right[1])
    overlap = min(left[3], right[3]) - max(left[1], right[1])
    if overlap >= 0.5 * height and 0 <= right[0] - left[2] <= 2 * height:
        return tail
    return None


def _read_metadata(document):
    pattern = re.compile(rf"({_META.pattern}|{_SIGNATORY.pattern})\s*[:：]", re.I)
    for part, following in zip_longest(document.parts, document.parts[1:]):
        if part.table:
            continue
        matches = list(pattern.finditer(part.text))
        if not matches:
            continue
        for index, match in enumerate(matches):
            signature = _SIGNATORY.fullmatch(match[1])
            if not signature and (part.position > 16 or part.text[:matches[0].start()].strip()):
                continue
            if signature and "。" in part.text[:match.start()]:
                continue
            end = matches[index + 1].start() if index + 1 < len(matches) else len(part.text)
            start = match.end()
            value = part.text[start:end].strip(" \u3000;,；，\n")
            if value and len(value) <= 65:
                offset = part.text.find(value, start, end)
                value_source = {**part.source, "text_span": [offset, offset + len(value)]}
                label_source = {**part.source, "text_span": list(match.span(1))}
                field = {"attribute": match[1], "subject": "", "scope": [], "value": value, "qualifiers": {},
                         "source": value_source, "value_source": value_source, "attribute_source": label_source,
                         "role": "identity"}
                if end == len(part.text) and (tail := _notice_number_tail(part, following, match[1], value)):
                    field["value"] = value + tail[1]
                    field["value_sources"] = [value_source, {**following.source, "text_span": list(tail.span(1))}]
                yield field


def _read_signatory_pairs(document):
    """Bind detached printed role/name pairs by their same-page positions."""
    contexts = document.graph.get("native_context", {}).get("by_block", {})
    for part in document.parts:
        if part.table or not _SIGNATORY.fullmatch(business_text(part.text)):
            continue
        geometry = contexts.get(part.source.get("block"), {}).get("geometry", {})
        a = geometry.get("box")
        if not a:
            continue
        names = []
        for candidate in document.parts[max(0, part.position - 4):part.position + 7]:
            if (candidate.table or candidate.role not in {"text", "paragraph"} or candidate.headings != part.headings
                    or candidate.source.get("page") != part.source.get("page")
                    or not re.fullmatch(r"[\u3400-\u9fff]{2,4}", business_text(candidate.text))):
                continue
            location = contexts.get(candidate.source.get("block"), {}).get("geometry", {})
            b = location.get("box")
            if (b and geometry.get("system") == location.get("system") and b[0] >= a[2]
                    and abs((b[1] + b[3]) - (a[1] + a[3])) <= 3.4 * max(a[3] - a[1], b[3] - b[1])):
                names.append(candidate)
        if len(names) == 1:
            name = names[0]
            yield {"attribute": part.text, "subject": "", "scope": list(part.headings), "value": name.text,
                   "qualifiers": {}, "role": "identity", "source": name.source,
                   "value_source": name.source, "attribute_source": part.source}


def _read_dated_items(document):
    for label, body in zip(document.parts, document.parts[1:], strict=False):
        if (label.role == "heading" and _EVENT_DAY.fullmatch(label.text.strip())
                and body.role == "text" and body.source.get("page") == label.source.get("page")
                and body.headings == label.headings and not body.table):
            yield {"attribute": label.text, "subject": "", "scope": list(label.headings),
                   "value": body.text, "qualifiers": {}, "role": "description",
                   "source": body.source, "value_source": body.source, "attribute_source": label.source}


def _read_licenses(document):
    for part in document.parts:
        match = _LICENSE.fullmatch(part.text)
        if match:
            value, attribute = match["value"].strip(), match["label"]
            value_source = {**part.source, "text_span": list(match.span("value"))}
            attribute_source = {**part.source, "text_span": list(match.span("label"))}
            yield {"attribute": attribute, "subject": "", "qualifiers": {}, "value": value,
                   "source": value_source, "attribute_source": attribute_source, "scope": list(part.headings),
                   "role": "identity"}


def _read_flat_index(document):
    physical = defaultdict(list)
    for part in document.parts:
        if not part.table:
            physical[part.source.get("block")].append(part)
    for parts in physical.values():
        if len(parts) < 6 or not parts[0].headings:
            continue
        readings = [(part, _INDEX_LINE.fullmatch(part.text)) for part in parts]
        if not all(match and not re.search(r"[。？！?!;；]", match["title"]) for _, match in readings):
            continue
        references = [int(match["page"]) for _, match in readings]
        # A leading heading and a regular run with gaps or shared page slots
        # distinguish this printed index from a numbered list of assertions.
        if references != sorted(references) or len(set(references)) < 3:
            continue
        if all(b - a == 1 for a, b in zip(references, references[1:], strict=False)):
            continue
        if len({label_key(match["title"]) for _, match in readings}) != len(readings):
            continue
        for part, match in readings:
            page_source = {**part.source, "text_span": list(match.span("page"))}
            title_source = {**part.source, "text_span": list(match.span("title"))}
            yield {"attribute": "Page", "subject": match["title"], "value": match["page"],
                   "semantic_type": "toc_page", "source": page_source, "value_source": page_source,
                   "subject_source": title_source, "scope": [], "qualifiers": {},
                   "parentage": "unproven", "role": "metric"}


_INDEX_PAGE = re.compile(r"(\d{1,4})(?:\s*[-–—－]\s*(\d{1,4}))?[。.]?")
_INDEX_TITLE = re.compile(r"(?=.{1,100}$)(?=.*[^\W\d_])[^。！？?!；;：:\n]+")
_BLANK_PAGE = re.compile(r"(?:原(?:目[录錄]|索引)?|该|該)?(?:[页頁][码碼])(?:留空|空白|为空|為空)[。.]?")
_BLANK_CELL = re.compile(r"(?:原表(?:[该該][格欄栏])?|此[格欄栏])(?:留空|空白|[為为]空)[。.]?|(?:cell )?left blank[.]?", re.I)
_LATIN_LEGAL_NAME = re.compile(r"([A-Z][A-Z '&.,-]+?)\s+(?:CO\.?[,]?\s*LTD\.?|LIMITED|INC\.?|CORPORATION|PLC)\.?$", re.I)


def _index_ranges(document):
    """Bind an index page to its grid row or the immediately preceding delivered entry."""
    pages = defaultdict(list)
    for part in document.parts:
        pages[part.source.get("page")].append(part)
    for parts in pages.values():
        section = None
        column = None
        for index, part in enumerate(parts):
            key = label_key(part.text)
            if part.table or part.role in PAGE_BREAKS:
                section, column = None, None
                continue
            if key in {"索引", "目录", "目錄", "contents", "index"}:
                section, column = part, None
                continue
            if section is None:
                continue
            if key in {"页码", "頁碼", "page", "pages"}:
                column = part
                continue
            page = _INDEX_PAGE.fullmatch(part.text.strip())
            if part.role == "heading" or not page and not _INDEX_TITLE.fullmatch(part.text.strip()):
                section = None
                continue
            if not column or not page:
                continue
            if part.rectangle and column.rectangle:
                x, y, right, bottom = part.rectangle
                if max(x, column.rectangle[0]) >= min(right, column.rectangle[2]):
                    continue
                names = [peer for peer in parts[:index] if peer.position > column.position and peer.rectangle
                         and _INDEX_TITLE.fullmatch(peer.text.strip()) and peer.rectangle[2] <= x
                         and min(peer.rectangle[3], bottom) - max(peer.rectangle[1], y) >= (bottom - y) / 2]
            elif part.source.get("lines"):
                peer = parts[index - 1]
                names = [peer] if (peer.position > column.position and peer.headings == part.headings
                                   and peer.role in {"text", "paragraph", "item"}
                                   and _INDEX_TITLE.fullmatch(peer.text.strip())) else []
            else:
                names = []
            if len(names) == 1:
                name = names[0]
                record = {"scope": [*section.headings, section.text], "scope_sources": View((section, column)).sources,
                          "subject": "", "qualifiers": {}, "record_group": "index_page_range", "role": "metric"}
                yield {**record, "attribute": name.text.strip(), "value": part.text.strip(), "source": part.source,
                       "attribute_source": name.source}
                if part.source.get("lines") and not part.rectangle:
                    for prior in reversed(parts[:index-1]):
                        if (prior.position <= column.position or prior.headings != name.headings or prior.table
                                or prior.role not in {"text", "paragraph", "item"}
                                or not _INDEX_TITLE.fullmatch(prior.text.strip())):
                            break
                        yield {**record, "attribute": prior.text.strip(), "value": "", "source": prior.source,
                               "attribute_source": prior.source, "record_group": "unpaged_index_entry",
                               "scope_sources": View((section, column, name, part)).sources}


def _definition_line_pairs(label, value):
    """Read paired printed lines when dotted leaders identify separate entries."""
    if label.source["row_span"] != value.source["row_span"] or any(
            part.source["col_span"] != 1 for part in (label, value)):
        return []
    labels, values = [list(re.finditer(r"[^\r\n]+", part.text)) for part in (label, value)]
    if not 2 <= len(labels) == len(values) or not any(_DOT_LEADERS.search(line[0]) for line in labels):
        return []
    if any(re.search(r"(?:\r?\n)[ \t]*(?:\r?\n)", part.text) for part in (label, value)):
        return []
    pairs = []
    for name, definition in zip(labels, values, strict=True):
        key = re.sub(rf"{_DOT_LEADERS.pattern}[ \t]*$", "", name[0]).strip()
        lead = _DOT_LEADERS.match(definition[0])
        statement = definition[0][lead.end() if lead else 0:].strip()
        if (not 1 <= len(key) <= 60 or not (_DEFINITION_LABEL.fullmatch(key) or nominal_metric_label(key))
                or len(statement) < 3):
            return []
        cuts = []
        for part, line, text in ((label, name, key), (value, definition, statement)):
            start = line.start() + line[0].index(text)
            cuts.append({**part.source, "text_span": [start, start + len(text)]})
        pairs.append((key, statement, *cuts))
    return pairs if len({label_key(key) for key, *_ in pairs}) == len(pairs) else []


def _cells(doc, column_tables):
    """Decode direct two-column records without a required syntax tag."""
    rows = defaultdict(list)
    for part in doc.parts:
        if part.table and part.table not in column_tables and part.row is not None:
            rows[part.table, part.row].append(part)
    for (table, _), cells in rows.items():
        if len(cells) != 2:
            continue
        label, value = cells
        if label.source.get("column") != 0 or value.source.get("column") != 1 or exact_number(label.text) is not None:
            continue
        pairs = _definition_line_pairs(label, value) or [(label.text, value.text, label.source, value.source)]
        for name, definition, label_source, value_source in pairs:
            yield {"attribute": name, "subject": "", "scope": list(label.headings),
                   "value": definition, "qualifiers": {}, "source": value_source, "value_source": value_source,
                   "attribute_source": label_source, "record_id": f"{table}:{label.row}", "role": "metric"}


def _brief(field, document):
    keys = ("attribute", "subject", "row_label", "value", "scope", "qualifiers", "identity_facets", "semantic_type",
            "quarter_year_conflict")
    result = {key: field[key] for key in keys if key in field}
    where = field.get("value_source") or field["source"]
    part = document.part_at(where)
    result["source"] = source_location({**part.source, **where} if part else where)
    if part:
        result["printed"] = part.text
        result["position"] = part.position
    for key in ("attribute_source", "subject_source"):
        if field.get(key):
            result[key] = source_location(field[key])
    if field.get("value_sources"):
        result["value_sources"] = [source_location(source) for source in field["value_sources"]]
    for key in ("row_label_sources", "scope_sources", "row_path_sources", "row_header_sources", "axis_sources"):
        if field.get(key):
            result[key] = [source_location(source) | ({"text": source["text"]} if "text" in source else {})
                           for source in field[key]]
    if field.get("row_identity"):
        result["row_identity"] = field["row_identity"]
    if field.get("record_section_source"):
        result["record_section"] = source_location(field["record_section_source"])
    if field.get("record_axis"):
        result["record_axis"] = field["record_axis"]
    if field.get("table_caption_source"):
        result["record_caption"] = source_location(field["table_caption_source"])
    if field.get("semantic_type") == "toc_page":
        result["row_sources"] = [{"text": item.get("text", item.get("title")), "source": source_location(item["source"])}
                                 for item in field.get("row_evidence", ())]
    proof = field.get("qualifier_provenance", {})
    def one_or_many(source):
        if isinstance(source, list):
            return [source_location(item) for item in source if isinstance(item, dict)]
        return source_location(source) if isinstance(source, dict) else {}
    result["qualifier_sources"] = {
        key: one_or_many(proof.get(key, {}).get("source") or source)
        for key, source in field.get("qualifier_sources", {}).items()
    } | {key: one_or_many(value["source"]) for key, value in proof.items() if value.get("source")}
    return result


def _read_measured_statements(document):
    """Read a complete, unconditional printed clause with a numeric predicate."""
    for part in document.parts:
        if (part.role not in {"text", "paragraph", "item"} or part.table
                or ("為" not in part.text and "为" not in part.text)):
            continue
        for sentence in re.finditer(r"[^。！？；;\n]+", part.text):
            hit = _COPULA.fullmatch(sentence[0])
            if not hit or re.search(r"不|未|若|假[如設设]|如果", hit["subject"]):
                continue
            span = {group: {**part.source, "text_span": [sentence.start() + offset for offset in hit.span(group)]}
                    for group in ("value", "label", "subject")}
            value = read_measurement_literal(hit["value"].strip(), span["value"])
            if not value["matched"] or not value["unit"]:
                continue
            qualifiers = {key: item for key, item in (("unit", value["unit"]),
                          ("currency", value["currency"] or value["currency_symbol"])) if item}
            yield {"attribute": hit["label"], "subject": hit["subject"], "value": value["value"],
                   "role": "metric", "source": value["sources"]["value"], "value_source": value["sources"]["value"],
                   "attribute_source": span["label"], "subject_source": span["subject"],
                   "qualifiers": qualifiers, "qualifier_sources": {key: value["sources"]["unit"] for key in qualifiers}}


_PRINTED_TEX_RATE = re.compile(r"\$\s*[+−-]?\d+(?:\.\d+)?\s*\\?%\s*\$")
_TEX_RATE_PADDING = str.maketrans({"$": " ", "\\": " "})


def _printed_rate_statements(document):
    """Read numeric assertions rendered with inline TeX, preserving source offsets."""
    from .cjk_measurement_requirements import read_cjk_measurements
    from .prose_requirements import _sentence_spans

    for part in document.parts:
        if part.table or part.role not in {"text", "paragraph", "item"} or not _PRINTED_TEX_RATE.search(part.text):
            continue
        text = _PRINTED_TEX_RATE.sub(lambda match: match[0].translate(_TEX_RATE_PADDING), part.text)
        for start, end in _sentence_spans(text):
            source = {**part.source, "text_span": [start, end]}
            yield from read_cjk_measurements(text[start:end], source, scope=part.headings)["facts"]


def _field_check(wanted, field, alignment, *, structural=False, approximate=False, proven_row=False):
    document = alignment.document
    part = document.part_at(field.get("value_source") or field["source"])
    if part is None:
        return None
    query_label, wq = metric_note_parts(wanted)
    actual_label, aq = metric_note_parts(field)
    query_label, actual_label = [item.split(" / ")[-1] for item in (query_label, actual_label)]
    if field.get("row_label_sources") and not wq.get("unit") and re.search(r"\(%\)\s*$", unicodedata.normalize("NFKC", query_label)):
        wq = {**wq, "unit": "%"}
    label = label_match(role_label(annual_comparison_role(query_label)), role_label(annual_comparison_role(actual_label)))
    if not label and all(key in wq and key in aq for key in ("from_period", "to_period")):
        label = label_match(role_label(_ANNUAL_CHANGE.sub("", query_label)), role_label(_ANNUAL_CHANGE.sub("", actual_label)))
    subject = wanted.get("subject", "")
    actual_subject = field.get("subject", "")
    same_subject = label_match(subject, actual_subject) or label_match(subject, field.get("row_label"))
    if not label:
        if structural:
            same_period = same_subject and wq.get("period") and qualifier_equal(
                "period", wq["period"], aq.get("period"), wq, aq, structural=True,
            )
            if (not approximate or subject and not same_subject or not (proven_row or same_period)
                    or not compatible_labels(query_label, actual_label)):
                return None
        elif (not same_subject or field.get("record_group") == "named_grid"
              or not label_match(wq.get("period"), aq.get("period")) or wanted.get("semantic_type") == "toc_page"):
            return None
    elif subject and not same_subject:
        if not (not actual_subject and contains_label(part.text, subject)):
            return None
    group = wanted.get("identity_facets", {}).get("group")
    own_group = field.get("identity_facets", {}).get("group")
    own = [*field.get("scope", ()), *([own_group] if isinstance(own_group, str) else own_group or ())]
    rank, conflict = alignment.field_position(wanted, part, own=own, structural=structural)
    if approximate and rank < 4 and not conflict:
        return None
    if field.get("record_group") == "column":
        axis = wanted.get("record_axis", {})
        if field["attribute"] == "year on year" and not label_match(axis.get("text"), field["record_axis"]["text"]):
            return None
        caption = own[-1]
        for expected in wanted.get("scope", ()):
            if shape(expected) == shape(caption) and not label_match(expected, caption):
                if re.findall(r"\d+", expected) != re.findall(r"\d+", caption):
                    conflict = True
    if group:
        groups = [group] if isinstance(group, str) else group
        if not all(any(contains_label(label, name) for label in own + list(document.local_labels(part))) for name in groups):
            conflict = True
    facets = wanted.get("identity_facets", {})
    if (parents := facets.get("list_parents")) and own_group and not part.table:
        groups = [own_group] if isinstance(own_group, str) else own_group
        if label_match(parents[-1], groups[-1]):
            rank += 5
        else:
            conflict = True
    if not subject and field.get("row_label") and (parents := facets.get("list_parents")):
        if not label_match(parents[-1].split(" / ")[-1], actual_subject):
            conflict = True
        else:
            rank += 5
    if wanted.get("semantic_type") == "toc_page":
        expected_parents = facets.get("toc_parent", ())
        actual_parents = field.get("identity_facets", {}).get("toc_parent") or ()
        if expected_parents and actual_parents and expected_parents != actual_parents:
            conflict = True
        rank += sum(p in actual_parents for p in expected_parents)
    for key, value in facets.items():
        if key in {"group", "toc_parent"}:
            continue
        actual = field.get("identity_facets", {}).get(key)
        if actual and not label_match(value, actual):
            conflict = True
    qchecks = {key: qualifier_equal(key, value, aq.get(key), wq, aq, structural=structural)
               for key, value in wq.items() if key in _HARD_QUALIFIERS or key in {"currency", "column_currency", "unit"}}
    if structural and wq.get("table_caption") and aq.get("table_caption"):
        qchecks["table_caption"] = label_match(wq["table_caption"], aq["table_caption"])
        conflict |= not qchecks["table_caption"]
    if field.get("row_label_sources") and "restatement" in wq:
        qchecks["restatement"] = label_match(wq["restatement"], aq.get("restatement"))
    if "column_group_start" in aq and qchecks.get("column_group_start") is False:
        conflict = True
    rank += 3 * sum(qchecks.get(key, False) for key in _POSITION_AXES)
    if any(key in wq and key in aq and not qchecks[key] for key in _POSITION_AXES):
        rank -= 3
    required_year, observed_year = [_CALENDAR_YEAR.fullmatch(business_text(str(q.get("period") or ""))) for q in (wq, aq)]
    if required_year and observed_year:
        rank += 6 if required_year[1] == observed_year[1] else -6
    return part, rank, conflict, qchecks, wq, aq


def _quantity_comparison(wanted, actual, wq, aq):
    unit_a, unit_b = [_normalize_rate(q.get("unit", "")) for q in (wq, aq)]
    def currency_for(unit, qualifiers):
        currency = qualifiers.get("currency")
        # A bare printed symbol is its own currency expression. The
        # readback can expose that same symbol in a separate field.
        if not currency and unit.startswith(("$", "€", "£", "¥", "￥")):
            currency = unit[0]
        return currency
    return all(isinstance(f.get("value"), str) for f in (wanted, actual)) and _comparison(
        {"value": _signed(wanted), "unit": unit_a, "currency": currency_for(unit_a, wq), "quantity_role": wq.get("quantity_role")},
        {"value": _NUMERIC_MARK_SPACING.sub(r"\1", unicodedata.normalize("NFKC", _signed(actual))),
         "unit": unit_b, "currency": currency_for(unit_b, aq), "quantity_role": aq.get("quantity_role")},
        "quantity",
    )


def _signed(field):
    return f"({field['value']})" if field.get("accounting_sign_sources") else field["value"]


def _field_value(wanted, field, wq, aq):
    if field.get("explicit_empty_cell"):
        return bool(_BLANK_CELL.fullmatch(wanted["value"].strip()))
    if field.get("record_group") == "unpaged_index_entry":
        return bool(_BLANK_PAGE.fullmatch(wanted["value"].strip()))
    if field.get("record_group") == "index_page_range":
        left, right = [_INDEX_PAGE.fullmatch(f["value"].strip()) for f in (wanted, field)]
        return bool(left and right and left.groups() == right.groups())
    left, right = str(wanted["value"]), str(field["value"])
    label = unicodedata.normalize("NFKC", field.get("attribute", "")).strip()
    if label.startswith("(") and ")" not in label and (wrapped := re.fullmatch(r"([^()]+)\)\s*", unicodedata.normalize("NFKC", right))):
        right = wrapped[1]
    if field.get("record_group") == "column":
        if field["attribute"] == "year on year":
            before, after = printed_change(left), printed_change(right)
            return bool(before and after and before["direction"] == after["direction"]
                        and _comparison(before, after, "quantity"))
        before, after = printed_quantity(left.rstrip("。.")), printed_quantity(right)
        if before and after:
            return _comparison(before, after, "quantity")
    if _META.fullmatch(wanted.get("attribute", "")):
        left, right = left.rstrip("。"), right.rstrip("。")
    if _CODE.search(wanted.get("attribute", "")):
        return re.split(r"[,、\s]+", business_text(left)) == re.split(r"[,、\s]+", business_text(right))
    if (key := _identity_key(wanted)) in _RECORD_ORDINALS:
        return _identity_value(key, left) == _identity_value(key, right)
    if wanted.get("role") == "metric" and (floor := printed_count_floor(left)) is not None:
        return floor == printed_count_floor(right)
    if exact_number(_signed(wanted)) is not None and wanted.get("semantic_type") != "toc_page":
        return _quantity_comparison(wanted, field, wq, aq)
    if wanted.get("role") == "metric" and _BADGE.fullmatch(business_text(left).rstrip(".。")):
        parsed = read_measurement_literal(left.rstrip(".。"), wanted["source"])
        if parsed["matched"]:
            return _quantity_comparison({**wanted, "value": parsed["value"]}, field, {**wq, "unit": parsed["unit"]}, aq)
    # Annotation symbols vary by syntax. Internal code punctuation and all
    # digits stay literal, including the identity of navigation pages.
    left, right = business_text(left), business_text(right)
    if wanted.get("semantic_type") == "toc_page":
        return left == right
    if _META.fullmatch(wanted.get("attribute", "")) or _LICENSE.match(wanted.get("attribute", "") + left):
        return re.sub(r"\s+", "", left) == re.sub(r"\s+", "", right)
    return left.rstrip(".。").split() == right.rstrip(".。").split()


def _fold_measures(text):
    hits = []
    for match in _MEASURE.finditer(text):
        number, unit = match["value"], match["unit"] or ""
        currency = match["currency"] or match["post_currency"]
        if not unit and not currency:
            continue
        unit = _normalize_rate(unit)
        dimension = ("rate" if unit in {"%", "‰"} else "points" if unit.startswith("percentage point")
                     else "amount" if currency or re.fullmatch(_SCALE, unit, re.I) else unit)
        if currency and currency.startswith(("HK", "US")) and currency.endswith("$"):
            currency = {"HK": "HKD", "US": "USD"}[currency[:2]]
        hit = {"value": number, "unit": unit, "currency": currency, "dimension": dimension,
               "text": match[0].strip(), "span": list(match.span())}
        tail = text[match.end():match.end() + 70]
        if _POSITIVE.match(tail) or _NEGATIVE.match(tail):
            hit["direction"] = "+" if _POSITIVE.match(tail) else "-"
            if comparison := re.search(r"^(?:[^.!?;:，。]*?)\b(?:than|against|from|in)\s+((?:19|20)\d{2})\b", tail):
                hit["comparison_year"] = comparison[1]
        hits.append(hit)
    return hits


def _measure_credit(left, right, parameters):
    a, b = _fold_measures(left), _fold_measures(right)
    if not a or not b or [x["dimension"] for x in a] != [x["dimension"] for x in b]:
        return None
    def without_measurements(text, hits):
        for hit in reversed(hits):
            start, end = hit["span"]
            text = text[:start] + "@" + hit["dimension"] + text[end:]
        return re.sub(r"\s+", " ", text)
    a_body, b_body = without_measurements(left, a), without_measurements(right, b)
    if Levenshtein.normalized_similarity(a_body, b_body) < parameters.measured_statement_similarity:
        return None
    def remaining_years(text):
        return re.findall(r"(?<!\d)(?:19|20)\d{2}(?!\d)", text)
    if remaining_years(a_body) != remaining_years(b_body):
        return None
    results = []
    for expected, actual in zip(a, b, strict=True):
        equal = _comparison(expected, actual, "quantity") and all(
            expected.get(k) == actual.get(k) for k in ("direction", "comparison_year"))
        missing = [key for key in ("unit", "currency", "direction", "comparison_year")
                   if expected.get(key) and not actual.get(key)]
        results.append({"expected": expected, "actual": actual, "credit": float(equal),
                        "state": "supported" if equal else "missing" if missing else "conflict",
                        **({"missing_components": missing} if missing else {})})
    evidence = calculation(parameters, "compound_fact", [
        component("fact", item["expected"], item["actual"], item["credit"]) for item in results
    ])
    return calculate(evidence), results


def _percent_from_statement(wanted, text):
    badge = _BADGE.fullmatch(business_text(wanted["text"]))
    if not badge or not wanted.get("scope"):
        return None
    label = wanted["scope"][-1]
    if not contains_label(text, label):
        return None
    hits = [m for m in _fold_measures(business_text(text))
            if m["dimension"] == "rate" and m.get("direction")]
    if len(hits) != 1:
        return None
    hit = hits[0]
    same = (exact_number(badge["number"]) == exact_number(hit["value"])
            and (badge["sign"] or "+").replace("−", "-") == hit["direction"])
    return float(same), hit


_CONTRACT_PARTY = {
    "买方": "buyer", "買方": "buyer", "buyer": "buyer", "purchaser": "buyer",
    "卖方": "seller", "賣方": "seller", "seller": "seller", "vendor": "seller",
    "借款人": "borrower", "借款方": "borrower", "borrower": "borrower",
    "贷款人": "lender", "貸款人": "lender", "贷款方": "lender", "貸款方": "lender", "lender": "lender",
    "担保人": "guarantor", "擔保人": "guarantor", "guarantor": "guarantor",
    "发行人": "issuer", "發行人": "issuer", "issuer": "issuer",
}
_PARTY_EN = "|".join(key for key in _CONTRACT_PARTY if key.isascii())
_PARTY_CJK = "|".join(key for key in _CONTRACT_PARTY if not key.isascii())
_GUARDED_PARTY = re.compile(
    rf"\b(?:if|when|unless|provided that)\s+(?:the\s+)?(?P<en>{_PARTY_EN})\b"
    rf"|(?:[仅僅只][在当當]|如果|若|在(?=[^；;。]+[时時]))\s*(?P<cjk>{_PARTY_CJK})", re.I,
)


def _conditional_party(required, actual):
    """Compare expressly named participants in the same printed condition."""
    from .prose_requirements import _enclosed

    left, right = [[hit for hit in _GUARDED_PARTY.finditer(text) if not _enclosed(text, hit.start())]
                   for text in (required, actual)]
    if len(left) != 1 or len(right) != 1:
        return None
    a, b = left[0], right[0]
    a_start, a_end = a.span(a.lastgroup)
    b_start, b_end = b.span(b.lastgroup)
    if (required[:a_start], required[a_end:]) != (actual[:b_start], actual[b_end:]):
        return None
    same = _CONTRACT_PARTY[a[a.lastgroup].casefold()] == _CONTRACT_PARTY[b[b.lastgroup].casefold()]
    return {"status": "equivalent" if same else "conflict",
            "rule": "same_condition_participant" if same else "different_condition_participant",
            "required_span": [a_start, a_end], "actual_span": [b_start, b_end]}


def _prose_credit(wanted, actual, parameters=DEFAULT_PARAMETERS):
    if (expected_choice := choice_selection(wanted)) is not None and (actual_choice := choice_selection(actual)) is not None:
        return float(expected_choice == actual_choice), "printed_applicability_choice", []
    left, right = business_text(wanted), business_text(actual)
    left, right = [re.sub(r"^[■▪●•]\s*", "", text).lstrip("- ").strip() for text in (left, right)]
    if left.rstrip(" \t:.。") == right.rstrip(" \t:.。"):
        return 1.0, "same_printed_statement", []
    if _SHIPMENT_CHANGE.search(left) and _SHIPMENT_CHANGE.search(right):
        # Compare a quantity of goods and its direction inside the owning sentence.
        # The wording for shipment value explicitly introduces a monetary measure.
        def shipment_claim(match):
            dimension = "amount" if match["measure"] not in (None, "量") else "volume"
            direction = "up" if match["trend"].startswith("增") else "flat" if match["trend"] == "持平" else "down"
            return dimension, direction
        def statements(text):
            return [s.strip() for s in re.split(r"[。！？]", text) if s.strip()]
        first, second = statements(left), statements(right)
        if len(first) == len(second) and all(_SHIPMENT_CHANGE.sub("␟", a) == _SHIPMENT_CHANGE.sub("␟", b)
                                              for a, b in zip(first, second, strict=True)):
            facts = [int([shipment_claim(m) for m in _SHIPMENT_CHANGE.finditer(a)]
                         == [shipment_claim(m) for m in _SHIPMENT_CHANGE.finditer(b)])
                     for a, b in zip(first, second, strict=True)]
            return sum(facts) / len(facts), "printed_shipment_measure_and_direction", []
    def printed_spelling(text):
        text = text.replace("減少", "减少")
        text = re.sub(r'(?<=[\u3400-\u9fff])\s+(?=["\'][\u3400-\u9fff])', "", text)
        text = re.sub(r"[鑒鑑](?=證)", "鑒", text)
        text = re.sub(r"\bno\.\s+(?=\d)", "no.", text)
        text = re.sub(r"\b(long|short|mid)-(term)\b", r"\1\2", text)
        text = _PROSE_RATE_WRAP.sub(r"\1\2", text)
        text = _ENGLISH_RATE_WRAP.sub(r"\1 \2", text)
        text = _PROSE_DECIMAL_SPACING.sub(".", text)
        text = re.sub(r"超[过過](?=[0-9一二两兩三四五六七八九十百千万萬亿億])", "超", text)
        text = re.sub(r"^(注\s*\d+)\s*:?\s*(?=[\u3400-\u9fff])", r"\1 ", text)
        return _PROSE_MARK_SPACING.sub("", text)
    left_event, right_event = [_EVENT_LINE.fullmatch(text) for text in (left, right)]
    if (left_event and right_event and left_event["date"] == right_event["date"]
            and left_event["body"].rstrip(".").split() == right_event["body"].rstrip(".").split()):
        return 1.0, "same_printed_dated_item", []
    if "\n" in actual and re.search(r"[，,]", left) and len(left) <= 90:
        rewrapped = re.sub(r"(?<=[\u3400-\u9fff])[^\S\n]*\n[^\S\n]*(?=[\u3400-\u9fff])", ",", actual)
        if left == business_text(rewrapped):
            return 1.0, "same_words_with_printed_wrap", []
    if re.sub(r"(?<=[a-z])\s+—\s+(?=[a-z])", " ", left) == re.sub(r"(?<=[a-z])\s+—\s+(?=[a-z])", " ", right):
        return 1.0, "same_statement_with_editorial_dash", []
    citation_dash = r'((?:\bsee|\brefer to)\s+")\s*[—–]\s+(?=[a-z]+(?:\s+[a-z]+)+\b)'
    if re.sub(citation_dash, r"\1", left) == re.sub(citation_dash, r"\1", right):
        return 1.0, "same_printed_reference_title", []
    if len(label_key(left)) <= parameters.short_label_length and not re.search(r"[。.?!？！]", left):
        if label_match(left, right):
            return 1.0, "same_short_printed_identity", []
        if Levenshtein.normalized_similarity(label_key(left), label_key(right)) < parameters.short_text_similarity:
            return 0.0, "short_identity_not_preserved", []
    if comparison := _conditional_party(left, right) or clause_decision(left, right):
        if comparison["status"] in {"equivalent", "conflict"}:
            return float(comparison["status"] == "equivalent"), comparison["rule"], []
    if measures := _measure_credit(left, right, parameters):
        credit, checks = measures
        if credit == 1 or printed_spelling(left).rstrip("。") != printed_spelling(right).rstrip("。"):
            return credit, "quantity_facts_within_one_statement", checks
    typed = [printed_spelling(text).rstrip("。") for text in (left, right)]
    if typed[0] == typed[1]:
        return 1.0, "same_statement_with_printed_variants", []
    grammar = re.compile(rf"(?P<number>[+\-−]?{_NUMERIC})(?![A-Za-z0-9]|[.,]\d)")
    # Group separators and explicitly printed decimal points change spelling,
    # but a missing decimal mark or a second independent number changes the fact.
    if grammar.sub("@", typed[0]) == grammar.sub("@", typed[1]):
        amounts = [[exact_number(match["number"]) for match in grammar.finditer(text)] for text in typed]
        if amounts[0] and None not in amounts[0] and amounts[0] == amounts[1]:
            return 1.0, "same_statement_with_printed_quantities", []
    # If the same textual slots contain different numbers or negation the
    # statement is a factual conflict. Similar other prose can earn credit.
    lhs, rhs = [re.findall(r"[+\-−]?\d+(?:,\d{3})*(?:\.\d+)?", text) for text in typed]
    if lhs and lhs != rhs and Levenshtein.normalized_similarity(shape(left), shape(right)) >= parameters.conflicting_statement_similarity:
        return 0.0, "different_values_in_same_statement", []
    precision = Levenshtein.normalized_similarity(left, right)
    lex = lexical_overlap(left, right)["f1"]
    features = [component("character_similarity", left, right, precision)]
    if lex is not None:
        features.append(component("term_f1", left, right, lex))
    evidence = calculation(parameters, "located_prose", features)
    return calculate(evidence), "located_prose_similarity", features


def _prose_components(parameters, reason, facts, *, sources=None):
    if reason == "located_prose_similarity":
        return {"calculation": calculation(parameters, "located_prose", facts)}
    if facts and all("credit" in item for item in facts):
        return {"calculation": compound_calculation(parameters, facts, sources=sources)}
    return {}


def _record_field_credit(expected, actual, parameters):
    left = {"value": expected.value, "unit": expected.unit, "currency": expected.currency}
    right = {"value": actual.value, "unit": actual.unit, "currency": actual.currency}
    if exact_number(expected.value) is not None:
        return float(_comparison(left, right, "quantity"))
    value, _, _ = _prose_credit(expected.value, actual.value, parameters)
    return value


def _field_dict(field):
    return {"label": field.label, "period": field.period, "column": field.column, "value": field.value,
            "unit": field.unit, "currency": field.currency, "column_currency": field.column_currency,
            "source": source_location(field.source),
            "label_source": source_location(field.label_source),
            "unit_source": source_location(field.unit_source) if field.unit_source else None,
            **({"currency_source": source_location(field.currency_source)} if field.currency_source else {}),
            **({"value_prefix": {**field.value_prefix.source, "text": field.value_prefix.text}}
               if field.value_prefix else {})}


def _record_fact(wanted, fields, parameters):
    if not fields:
        return result(0, [], "named_record_column_unproven")
    alternatives = []
    for field in fields:
        credit = _record_field_credit(wanted, field, parameters)
        alternatives.append({
            "actual": [_field_dict(field)], "credit": credit, "reason": "named_record_field_compared",
            "state": "supported" if credit == 1 else "partial" if credit else "conflict",
        })
    return common_evidence(alternatives, agreement="same_record_fact_at_equally_aligned_positions",
                           ambiguity="ambiguous_named_record_field", contradictory_values=_incompatible_numbers(fields))


def _incompatible_numbers(fields):
    if len(fields) < 2:
        return False
    axes = {(f.axis, f.unit, f.currency, f.column_currency, f.direction) for f in fields}
    values = {exact_number(f.value) for f in fields}
    return len(axes) == 1 and None not in values and len(values) > 1


def _identity_key(field):
    label = field.get("attribute", "")
    return label_key(label) if isinstance(label, str) and _RECORD_IDENTITY.fullmatch(business_text(label)) else None


def _identity_value(key, value):
    value = business_text(value)
    if key in _RECORD_ORDINALS and (ordinal := re.fullmatch(r"(\d+)\s*[.、)]?", value)):
        return ordinal[1]
    return value


def _record_site(field, document):
    if "physical_record" in field:
        return field["physical_record"]
    origin = document.part_at(field.get("value_source") or field["source"])
    if origin is not None and origin.table:
        return origin.table, origin.row
    return field.get("record_id")


def _expected_row_site(field):
    source = field.get("source", {})
    return field.get("record_id"), source.get("path"), tuple(source.get("lines") or ()), source.get("row")


@dataclass(frozen=True)
class FieldHit:
    field: dict
    proof: tuple | None
    method: str
    similarity: float = 1.0

    @property
    def occurrence(self):
        part = self.proof[0]
        where = self.field.get("value_source") or self.field["source"]
        if self.field.get("explicit_empty_cell"):
            return (part.table, part.row, part.source["column"]), (0, 1)
        return part.position, tuple(where.get("text_span") or (0, len(part.text)))

    @property
    def source_order(self):
        part = self.proof[0]
        return part.position, part.source.get("column", -1), self.occurrence[1]

    def overlaps(self, spans):
        position, (start, end) = self.occurrence
        return any(start < high and low < end for low, high in spans.get(position, ()))


class Answerability:
    def __init__(self, reference, document, parameters=DEFAULT_PARAMETERS):
        self.document = document
        self.reference = reference
        self.parameters = parameters
        self.fields = defaultdict(list)
        self.records = defaultdict(list)
        self._expected_labels = defaultdict(dict)
        self._candidate_labels = defaultdict(lambda: defaultdict(dict))
        for row in reference["rows"]:
            if row["layer"] == "B" and row["role"] != "source_form_assertion":
                value = row["expected"]
                if value.get("record_id") and (key := _identity_key(value)) and not _BLANK_CELL.fullmatch(str(value["value"])):
                    self._expected_labels[_expected_row_site(value)][key] = value
        # A project column can supplement an ordinal. Alone it can also name a
        # member of a hierarchical table, whose own row-path proof takes precedence.
        for site, labels in tuple(self._expected_labels.items()):
            if not _RECORD_ORDINALS.intersection(labels):
                for key in _RECORD_PROJECTS:
                    labels.pop(key, None)
                if not labels:
                    del self._expected_labels[site]
        for record in read_printed_records(document):
            self.records[label_key(record.name)].append(record)
        column_tables = {record.part.table for records in self.records.values() for record in records
                         if record.orientation == "column"}
        printed_fields = [field for records in self.records.values() for record in records for field in record_fields(record)]
        printed_fields.extend(field for record in count_cards(document) for field in record_fields(record))
        index = [] if document.graph.get("toc_evidence") else list(_read_flat_index(document))
        metadata = list(_read_metadata(document))
        self.notice_metadata = tuple(field for field in metadata if _META.fullmatch(field["attribute"]))
        metadata_slots = {(field["source"].get("block"), label_key(field["attribute"]))
                          for field in metadata if _META.fullmatch(field["attribute"])}
        native_fields = []
        for field in document.graph["business"]:
            where = field.get("value_source") or field["source"]
            if (where.get("block"), label_key(field.get("attribute", ""))) in metadata_slots:
                continue
            if column_tables and (part := document.part_at(where)) and part.table in column_tables:
                continue
            native_fields.append(field)
        for field in [*native_fields, *metadata, *_index_ranges(document), *_read_dated_items(document), *_read_signatory_pairs(document), *_read_licenses(document),
                      *_read_measured_statements(document),
                      *_cells(document, column_tables), *numbered_definition_fields(document), *printed_fields, *index]:
            if isinstance(field.get("value"), str):
                for key in _field_keys(field):
                    self.fields[key].append(field)
                if (identity := _identity_key(field)) and (site := _record_site(field, document)):
                    self._candidate_labels[site][identity].setdefault(_identity_value(identity, field["value"]), field)
        self.used = defaultdict(list)
        self._record_hits = {}
        self._grid_rows_by_name = None
        self._field_hits = {}
        self._paired_row_groups = {}
        self.alignment = Alignment(reference, document, self.records, parameters)

    @cached_property
    def _keyed_grid(self):
        return tuple(column_record_fields(self.document))

    @cached_property
    def _numbered_owners(self):
        return {field["physical_record"]: (parents[-1], field["row_identity"]) for field in self._keyed_grid
                if (parents := field.get("identity_facets", {}).get("list_parents", []))}

    @cached_property
    def _numbered_table_fields(self):
        return tuple(numbered_table_fields(self.document))

    @cached_property
    def _numbered_table_sites(self):
        sites = {}
        for field in self._numbered_table_fields:
            part = self.document.part_at(field["source"])
            if part:
                sites[part.table or part.position] = field["numbered_caption"]
        return sites

    @cached_property
    def _numbered_table_owners(self):
        owners = defaultdict(set)
        for row in self.reference["rows"]:
            if row["layer"] == "B" and (scope := row["expected"].get("scope")) and (caption := numbered_caption(scope[-1])):
                owners[caption].add(tuple(label_key(label) for label in scope[:-1]))
        return owners

    def _table_owner_matches(self, wanted, caption, part):
        owners = self._numbered_table_owners.get(caption, ())
        if len(owners) < 2:
            return True
        printed = tuple(label_key(label) for label in part.headings) if part else ()
        def supported(path):
            start = score = 0
            for label in path:
                if label in printed[start:]:
                    start = printed.index(label, start) + 1
                    score += 1
            return score
        ranks = {path: supported(path) for path in owners}
        best = max(ranks.values())
        wanted_owner = tuple(label_key(label) for label in wanted["scope"][:-1])
        return best > 0 and [owner for owner, rank in ranks.items() if rank == best] == [wanted_owner]

    @cached_property
    def _summary_identities(self):
        series = defaultdict(list)
        for row in self.reference["rows"]:
            fact = row["expected"]
            if row["layer"] == "B" and fact.get("role") == "identity" and (scope := fact.get("scope")):
                if caption := numbered_caption(scope[-1]):
                    series[caption, label_key(fact["attribute"])].append(fact)
        return {k: sorted(items, key=lambda f: f["source"]["lines"]) for k, items in series.items()}

    def _summary_neighbors(self, wanted, field):
        peers = field["adjacent_rows"]
        series = self._summary_identities.get((field["numbered_caption"], label_key(wanted["attribute"])), ())
        names = [label_key(item["value"].rsplit(" / ", 1)[-1]) for item in series]
        if len(series) < 3 or len(set(names)) != len(series):
            return []
        idx = next((i for i, item in enumerate(series) if item.get("id") == wanted.get("id")), None)
        if idx is None or bool(idx) != (-1 in peers) or (idx + 1 < len(series)) != (1 in peers):
            return []
        steps = (1, 2) if idx == 0 else (-2, -1) if idx + 1 == len(series) else (-1, 1)
        if not all(step in peers and names[idx + step] == label_key(peers[step]["value"]) for step in steps):
            return []
        return [{"label": field["attribute"], "value": peers[step]["value"], "source": source_location(peers[step]["source"])}
                for step in steps]

    @cached_property
    def _typed_fields(self):
        fields = defaultdict(list)
        for projection in (self._keyed_grid, self._numbered_table_fields, crossed_row_column_fields(self.document),
                           banded_table_fields(self.document), paired_period_fields(self.document),
                           split_year_header_fields(self.document), serialized_dated_fields(self.document),
                           _printed_rate_statements(self.document)):
            for field in projection:
                for key in _field_keys(field):
                    fields[key].append(field)
                if (key := _identity_key(field)) and not field.get("explicit_empty_cell"):
                    self._candidate_labels[_record_site(field, self.document)][key].setdefault(_identity_value(key, field["value"]), field)
        for records in self.records.values():
            for record in records:
                for field in structural_record_fields(record):
                    for key in _field_keys(field):
                        fields[key].append(field)
        return fields

    @cached_property
    def _metric_labels(self):
        labels = {}
        for index in (self.fields, self._typed_fields):
            for (kind, label), fields in index.items():
                if kind == "field":
                    labels.setdefault(label, _metric_label(fields[0]))
        return LabelIndex(labels, self.parameters)

    @cached_property
    def _expected_metric_labels(self):
        return {label for row in self.reference["rows"] if row["layer"] == "B"
                for kind, label in _field_keys(row["expected"]) if kind == "field"}

    def record_options(self, wanted, *, structural=False):
        ident = wanted.get("requirement_id", id(wanted)), structural
        if ident in self._record_hits:
            return self._record_hits[ident]
        reference = reference_record(wanted)
        hit = None
        if reference:
            options = []
            for record in self.records.get(label_key(reference.name), ()):
                if reference.orientation == "indexed_row" and not self._same_indexed_key(reference, record):
                    continue
                rank, conflict = self.alignment.position(wanted, record.part, own=(*record.scopes, record.name),
                                                         structural=structural)
                if record.orientation == "column" and wanted.get("scope") and rank < 4:
                    continue
                matches = sum(bool(fields) if structural else len(fields) == 1
                              for _, fields in record_field_options(reference, record))
                if not conflict and (matches or reference.part.parents and any(f.period for f in reference.fields)):
                    options.append((rank + 8 * self.alignment.on_expected_page(wanted, record.part), matches, record))
            options.sort(key=lambda item: (-item[0], -item[1], item[2].part.position))
            if options:
                hit = reference, tuple(record for rank, matches, record in options if (rank, matches) == options[0][:2])
        self._record_hits[ident] = hit
        return hit

    def locate_record(self, wanted):
        if match := self.record_options(wanted):
            reference, options = match
            if len(options) == 1:
                return reference, options[0]
        return None

    def serialized_scope_matches(self, wanted, record):
        scope = wanted.get("scope") or ()
        caption = numbered_caption(scope[-1]) if scope else None
        if caption and record.body_start is not None:
            printed = next((c for s in reversed(record.scopes) if (c := numbered_caption(s))), None)
            return printed == caption and self._table_owner_matches(wanted, caption, record.part)
        return True

    @cached_property
    def _serialized_records(self):
        records = defaultdict(list)
        by_position = {}
        for key, candidates in self.records.items():
            for record in candidates:
                if record.body_start is not None:
                    records[key].append(record)
                    by_position[record.part.position] = record
        if by_position:
            for field in self._numbered_table_fields:
                if field["role"] != "identity" or len(field.get("value_sources", ())) < 2:
                    continue
                part = self.document.part_at(field["source"])
                if part and (record := by_position.get(part.position)):
                    records[label_key(field["value"])].append(record)
        return records

    def serialized_record_span(self, wanted):
        if not (scope := wanted.get("scope")) or not (reference := reference_record(wanted)):
            return None
        candidates = []
        for record in self._serialized_records.get(label_key(reference.name), ()):
            if not self.serialized_scope_matches(wanted, record):
                continue
            rank, conflict = self.alignment.position(wanted, record.part, own=record.scopes, structural=True)
            if not conflict and (rank or numbered_caption(scope[-1])):
                candidates.append(((self.alignment.on_expected_page(wanted, record.part), rank), record))
        if candidates:
            best = max(rank for rank, _ in candidates)
            matched = [record for rank, record in candidates if rank == best]
            if len(matched) == 1:
                record, = matched
                return [(record.part, record.body_start, len(record.part.text))]
        return None

    @staticmethod
    def _same_indexed_key(reference, record):
        return (record.orientation == "indexed_row" and reference.fields[0].axis == record.fields[0].axis
                and label_match(reference.fields[0].value, record.fields[0].value))

    def conflicting_category(self, wanted):
        reference = reference_record(wanted)
        if not reference or reference.orientation != "indexed_row" or reference.fields[0].label != "Category":
            return []
        return [{**part.source, "text": part.text} for record in self.records.get(label_key(reference.name), ())
                if record.orientation == "indexed_row" and not self._same_indexed_key(reference, record)
                if (part := record.section or record.part)]

    def _row_identity(self, wanted, field, *, skip_target=False):
        labels = self._expected_labels.get(_expected_row_site(wanted))
        if not labels:
            return [], False
        available = self._candidate_labels.get(_record_site(field, self.document), {})
        support, conflict, own_key = [], False, None
        for key, expected in labels.items():
            candidates = available.get(key, {})
            if matched := candidates.get(_identity_value(key, expected["value"])):
                identity = {"label": matched["attribute"], "value": matched["value"],
                            "source": source_location(matched.get("value_source") or matched["source"])}
                if skip_target and expected is wanted:
                    own_key = identity
                else:
                    support.append(identity)
            elif candidates and expected is not wanted:
                conflict = True
        if own_key and support:
            # A printed part of a compound row key can identify the row when
            # another independently printed part of the same key agrees.
            support.append(own_key)
        return support, conflict

    @cached_property
    def _year_records(self):
        series = defaultdict(list)
        for row in self.reference["rows"]:
            fact = row["expected"]
            if row["layer"] == "B" and fact.get("record_id") and _identity_key(fact) in {"年份", "年度", "year"}:
                series[tuple(fact.get("scope", ())), _identity_key(fact)].append(fact)
        return {k: sorted(items, key=lambda f: f["source"]["lines"]) for k, items in series.items()}

    def _year_neighbors(self, wanted, field):
        key = _identity_key(wanted)
        series = self._year_records.get((tuple(wanted.get("scope", ())), key), ())
        if len(series) < 3 or len({f["value"] for f in series}) != len(series):
            return []
        index = next((i for i, fact in enumerate(series) if fact["id"] == wanted.get("id")), None)
        if index is None:
            return []
        table, row = field["physical_record"]
        rows = self.document.tables[table].rows
        if index == 0 and row != min(rows) + 1 or index == len(series) - 1 and row != max(rows):
            return []
        offsets = (1, 2) if index == 0 else (-2, -1) if index == len(series) - 1 else (-1, 1)
        peers = []
        for step in offsets:
            value = business_text(series[index + step]["value"])
            matched = self._candidate_labels.get((table, row + step), {}).get(key, {}).get(value)
            if not matched:
                return []
            peers.append({"label": matched["attribute"], "value": matched["value"],
                          "source": source_location(matched["source"])})
        return peers

    @cached_property
    def _repeated_group_labels(self):
        by_table = defaultdict(set)
        for row in self.reference["rows"]:
            if row["layer"] != "B":
                continue
            fact = row["expected"]
            parent = fact.get("identity_facets", {}).get("group")
            caption = fact.get("qualifiers", {}).get("table_caption")
            if not parent or not caption or not fact.get("subject"):
                continue
            if isinstance(parent, str):
                parent = [parent]
            if len(parent) == 1:
                by_table[label_key(caption), label_key(fact["subject"])].add(label_key(parent[0]))
        return {key: parents for key, parents in by_table.items() if len(parents) > 1}

    def _group_from_repeated_rows(self, field):
        """Bind flattened repeated children to their adjacent, distinct group rows."""
        if field.get("record_group") != "banded_grid" or field.get("identity_facets", {}).get("group"):
            return field
        caption = field["qualifiers"].get("table_caption")
        subject = label_key(field["subject"])
        parents = self._repeated_group_labels.get((label_key(caption), subject)) if caption else None
        if not parents:
            return field
        part = self.document.part_at(field["source"])
        if not part or not part.table:
            return field
        key = (part.table, label_key(caption), subject)
        if key not in self._paired_row_groups:
            labels = {index: cell for index, cells in self.document.tables[part.table].rows.items()
                      for cell in cells if cell.source["column"] == 0 and cell.source.get("row_span", 1) == 1}
            children = [index for index, cell in labels.items() if label_key(cell.text) == subject]
            adjacent = {index: labels[index - 1] for index in children if index - 1 in labels}
            actual_parents = Counter(label_key(cell.text) for cell in adjacent.values())
            declared_parents = Counter(label_key(cell.text) for cell in labels.values() if label_key(cell.text) in parents)
            expected_parents = Counter({parent: 1 for parent in parents})
            self._paired_row_groups[key] = (adjacent if len(children) == len(parents)
                                             and actual_parents == declared_parents == expected_parents else {})
        if not (owner := self._paired_row_groups[key].get(part.row)):
            return field
        facets = {**field.get("identity_facets", {}), "group": [owner.text]}
        return {**field, "identity_facets": facets,
                "scope_sources": [*field.get("scope_sources", ()), {**owner.source, "text": owner.text}]}

    def _field_proof(self, wanted, field, *, structural=False, approximate=False):
        if wanted.get("identity_facets", {}).get("group"):
            field = self._group_from_repeated_rows(field)
        scoped = field.get("record_group") == "numbered_table"
        expected_table = numbered_caption(wanted["scope"][-1]) if structural and wanted.get("scope") else None
        if scoped and (field.get("incomplete_row_path") or field["numbered_caption"] != expected_table
                       or business_text(field["attribute"]) != business_text(wanted.get("attribute", ""))
                       or business_text(field["subject"]) != business_text(wanted.get("subject", ""))):
            return field, None
        neighboring = []
        if expected_table:
            part = self.document.part_at(field.get("value_source") or field["source"])
            site = self._numbered_table_sites.get(part.table or part.position) if part else None
            if site is None:
                scopes = [*(part.headings if part else ()), *field.get("scope", ())]
                site = next((c for s in reversed(scopes) if (c := numbered_caption(s))), None)
            if (site and site != expected_table) or not self._table_owner_matches(wanted, expected_table, part):
                return field, None
            for axis in ("subject", "attribute"):
                path = wanted.get(axis) or ""
                if " / " in path and business_text(path) != business_text(field.get(axis, "")):
                    return field, None
            if scoped and field["role"] == "identity":
                neighboring = self._summary_neighbors(wanted, field)
                if not neighboring:
                    return field, None
        if field.get("record_group") == "crossed_axes" and not (
            label_match(wanted.get("subject"), field["subject"])
            and label_match(wanted.get("attribute"), field["attribute"])
        ):
            return field, None
        required_parents = wanted.get("identity_facets", {}).get("list_parents", [])
        numbered = required_parents and re.fullmatch(r"(?:序[号號]|[编編][号號])\s*\d+\s*[,，、][^:：]+[:：].+", required_parents[-1])
        row_axes = None
        if numbered:
            row_axes = self._numbered_owners.get(_record_site(field, self.document))
            if not row_axes and not field.get("identity_facets", {}).get("list_parents"):
                return field, None
        if field.get("record_group") == "ordinal_grid":
            required = wanted.get("identity_facets", {}).get("list_parents", [])
            printed = field.get("identity_facets", {}).get("list_parents", [])
            if bool(required) != bool(printed) or not printed and not label_match(field["attribute"], wanted.get("attribute")):
                return field, None
        has_row_labels = _expected_row_site(wanted) in self._expected_labels
        labels, other_row = self._row_identity(wanted, field, skip_target=structural) if has_row_labels else ([], False)
        if (field.get("record_group") == "keyed_column_grid" and not labels and not other_row
                and _identity_key(wanted) in {"年份", "年度", "year"} and _identity_key(field) == _identity_key(wanted)):
            labels = self._year_neighbors(wanted, field)
        proof = _field_check(wanted, field, self.alignment, structural=structural, approximate=approximate,
                             proven_row=bool(labels))
        if (proof and structural and local_quarter_number(wanted.get("qualifiers", {}).get("period"))
                and local_quarter_number(field.get("qualifiers", {}).get("period"))):
            part, rank, conflict, checks, wq, aq = proof
            left = _year_in_scope(tuple(wanted.get("scope", ())))
            right = _year_in_scope((*part.headings, *field.get("scope", ())))
            if left and right and left[0] != right[0]:
                proof = (part, rank, True, checks, wq, aq)
                if checks.get("period") and label_key(left[1].replace(left[0], "")) == label_key(right[1].replace(right[0], "")):
                    sources = list(field.get("scope_sources", ()))
                    sources.extend(View(self.alignment.scope_sources({"scope": [right[1]]}, part, structural=True)).sources)
                    if origin := next((s for s in sources if label_key(s["text"]) == label_key(right[1])), None):
                        field = {**field, "scope_sources": sources, "quarter_year_conflict": {
                            "expected_year": left[0], "candidate_year": right[0], "heading_source": source_location(origin)}}
        if proof and scoped:
            part, rank, conflict, *rest = proof
            proof = (part, rank + 5, conflict, *rest)
            if neighboring:
                field = {**field, "row_identity": neighboring}
        if proof and proof[0].table and proof[0].text == "":
            if field["value"].strip():
                return field, None
            field = {**field, "explicit_empty_cell": True}
        if proof and row_axes:
            part, rank, conflict, *rest = proof
            field = {**field, "row_identity": row_axes[1]}
            proof = (part, rank + 4, conflict or not label_match(required_parents[-1], row_axes[0]), *rest)
        if field.get("record_group") == "keyed_column_grid" and (not labels or other_row):
            return field, None
        if proof is not None and has_row_labels:
            part, rank, conflict, *rest = proof
            if labels and not field.get("row_identity"):
                field = {**field, "row_identity": labels}
            proof = (part, rank + 2 * len(labels), conflict or other_row, *rest)
        return field, proof

    def locate_field(self, row):
        """Exact positions used by the literal T comparison."""
        wanted = row["expected"]
        options = []
        seen = set()
        for key in sorted(_field_keys(wanted)):
            for field in self.fields.get(key, ()):
                field_id = id(field)
                if field_id in seen:
                    continue
                seen.add(field_id)
                field, proof = self._field_proof(wanted, field)
                if proof is not None:
                    options.append((field, proof))
        options.sort(key=lambda item: (item[1][2], -self.alignment.on_expected_page(wanted, item[1][0]), -item[1][1],
                                       -sum(item[1][3].values()), item[1][0].position))
        return options

    def field_hits(self, row):
        """Keep the exact, typed and approximate label hits before value checking."""
        identity = row.get("id")
        if identity and identity in self._field_hits:
            return self._field_hits[identity]
        wanted = row["expected"]
        keys = _field_keys(wanted)
        attribute = wanted.get("attribute", "")
        identity = _identity_key(wanted)
        strict_identity = identity and (identity not in _RECORD_PROJECTS
                                        or identity in self._expected_labels.get(_expected_row_site(wanted), {}))
        strict_label = (strict_identity or _META.fullmatch(attribute) or _CODE.search(attribute)
                        or wanted.get("semantic_type") == "toc_page")
        label = _metric_label(wanted)
        nearby = {} if strict_label else dict(self._metric_labels.nearby(label_key(label), label))
        seen, hits = set(), []
        for key in sorted(keys | {("field", label) for label in nearby}):
            for method, index in (("typed", self._typed_fields), ("label", self.fields)):
                for field in index.get(key, ()):
                    if id(field) in seen:
                        continue
                    seen.add(id(field))
                    label = label_key(_metric_label(field))
                    similarity = nearby.get(label)
                    if similarity is not None and label in self._expected_metric_labels:
                        checked, proof = field, None
                    else:
                        checked, proof = self._field_proof(wanted, field, structural=True, approximate=similarity is not None)
                    hits.append(FieldHit(checked, proof, "similar_label" if similarity is not None else method,
                                         similarity if similarity is not None else 1.0))
        if identity:
            self._field_hits[identity] = hits
        return hits

    def best_field_hits(self, wanted, hits):
        """Decide positions by evidence. Alias readings of one cut share that cut."""
        choices = []
        for hit in hits:
            if hit.proof is None or hit.proof[2]:
                continue
            origin, rank, _, checks, _, _ = hit.proof
            priority = (self.alignment.on_expected_page(wanted, origin), rank, hit.method != "similar_label")
            _, (start, end) = hit.occurrence
            detail = (sum(checks.values()), hit.method == "typed", start - end)
            choices.append((priority, detail, hit))
        best = max((priority for priority, _, _ in choices), default=None)
        preferred = [(detail, hit) for priority, detail, hit in choices if priority == best]
        used, unique = defaultdict(list), []
        for _, hit in sorted(preferred, key=lambda item: item[0], reverse=True):
            if not hit.overlaps(used):
                position, span = hit.occurrence
                used[position].append(span)
                unique.append(hit)
        return unique

    def other_quarter_year(self, wanted, hits):
        positions = {}
        for hit in hits:
            if hit.field.get("quarter_year_conflict"):
                positions.setdefault(hit.occurrence, hit)
        if positions:
            return {"credit": 0.0, "state": "conflict", "reason": "quarter_in_different_reporting_year",
                    "actual": [self.field_evidence(wanted, hit) for hit in positions.values()],
                    "retrieval": self.field_trace(hits)}

    def local_dated_column(self, wanted, hits, qualifier):
        """A unique labeled row under its printed table section can prove its own column axis."""
        group = wanted.get("identity_facets", {}).get("group")
        scopes = wanted.get("scope", ())
        if not scopes or not group or qualifier not in {"period", "period_basis", "unit", "currency"}:
            return []
        local = [hit for hit in hits if hit.proof and hit.field.get("record_group") == "dated_grid"
                 and not hit.field.get("identity_facets", {}).get("group")
                 and hit.proof[0].headings and label_match(scopes[-1], hit.proof[0].headings[-1])
                 and label_match(hit.field["attribute"], wanted["attribute"]) and hit.proof[3].get("period")]
        if len(local) != 1:
            return []
        hit = local[0]
        # Reject other records with the same printed name. A missing grouping
        # level can only be ignored for the directly inspected local column.
        part = hit.proof[0]
        if any((peer.table, peer.row) != (part.table, part.row)
               for peer in self._named_grid_rows.get((part.headings, label_key(wanted["attribute"])), ())):
            return []
        identity = (tuple(scopes), wanted["attribute"], wanted.get("subject"), wanted["qualifiers"].get("period"))
        if self._dated_row_counts[identity] != 1:
            return []
        ungrouped = {**wanted, "identity_facets": {k: v for k, v in wanted["identity_facets"].items() if k != "group"}}
        proof = _field_check(ungrouped, hit.field, self.alignment, structural=True)
        if proof is None or proof[2]:
            return []
        return [FieldHit(hit.field, proof, "local_dated_column", hit.similarity)]

    @cached_property
    def _numbered_row_suffixes(self):
        counts = Counter()
        for row in self.reference["rows"]:
            fact = row["expected"]
            if row["layer"] == "B" and fact.get("scope") and fact.get("qualifiers", {}).get("period"):
                if numbered_caption(fact["scope"][-1]):
                    period = fact["qualifiers"]["period"]
                    path = tuple(label_key(node) for node in fact["attribute"].split(" / "))
                    for start in range(len(path)):
                        counts[tuple(fact["scope"]), path[start:], local_quarter_number(period) or business_text(period)] += 1
        return counts

    def local_numbered_column(self, wanted, hits):
        """A printed suffix identifies a local row only if both table readings distinguish it."""
        path = tuple(label_key(node) for node in (wanted.get("attribute") or "").split(" / "))
        period = wanted.get("qualifiers", {}).get("period")
        if len(path) < 2 or not period or wanted.get("subject") or not wanted.get("scope"):
            return None
        scope = numbered_caption(wanted["scope"][-1])
        if not scope:
            return None
        candidates = [(h, tuple(label_key(node["text"]) for node in h.field["row_path_sources"])) for h in hits
                      if h.field.get("numbered_caption") == scope and h.field.get("role") == "metric"
                      and not h.field.get("subject") and h.field.get("row_path_sources")
                      and qualifier_equal("period", period, h.field["qualifiers"].get("period"), structural=True)
                      and self._table_owner_matches(wanted, scope, self.document.part_at(h.field["source"]))]
        axis = local_quarter_number(period) or business_text(period)
        suffix_counts = Counter(printed[start:] for _, printed in candidates for start in range(len(printed)))
        local = [hit for hit, suffix in candidates if len(suffix) < len(path) and path[-len(suffix):] == suffix
                 and self._numbered_row_suffixes[tuple(wanted["scope"]), suffix, axis] == 1
                 and suffix_counts[suffix] == 1]
        if len(local) != 1:
            return None
        field = local[0].field
        proof = _field_check({**wanted, "attribute": field["attribute"]}, field, self.alignment, structural=True)
        if not proof or proof[2]:
            return None
        return FieldHit(field, proof, "local_numbered_column", 1.0)

    @cached_property
    def _dated_row_counts(self):
        return Counter((tuple(fact.get("scope", ())), fact["attribute"], fact.get("subject"), fact["qualifiers"]["period"])
                       for row in self.reference["rows"] if row["layer"] == "B" and (fact := row["expected"]).get("attribute")
                       and fact.get("qualifiers", {}).get("period"))

    @cached_property
    def _named_grid_rows(self):
        result = defaultdict(list)
        for table in self.document.tables.values():
            for cells in table.rows.values():
                first = cells[0]
                if first.source["column"] == 0:
                    result[first.headings, label_key(first.text)].append(first)
        return result

    @staticmethod
    def field_trace(hits, selected=None):
        trace = []
        for hit in hits:
            field = hit.field
            entry = {"source": source_location(field.get("value_source") or field["source"]),
                     "label": field["attribute"], "method": hit.method, "label_similarity": hit.similarity}
            if field.get("attribute_source"):
                entry["label_source"] = source_location(field["attribute_source"])
            if hit.proof is None:
                entry["decision"] = "identity_or_position_unproven"
            else:
                _, rank, conflict, checks, _, _ = hit.proof
                entry.update(context_support=rank, scope_conflict=conflict, qualifier_checks=checks,
                             decision="scope_conflict" if conflict else "used" if hit is selected else "considered")
                if field.get("row_identity"):
                    entry["row_identity"] = field["row_identity"]
            trace.append(entry)
        return trace

    def field_evidence(self, wanted, hit):
        field = hit.field
        scopes = self.alignment.scope_sources(wanted, hit.proof[0], structural=True)
        if scopes:
            origins = list(field.get("scope_sources", ()))
            for origin in View(scopes).sources:
                if origin not in origins:
                    origins.append(origin)
            field = {**field, "scope_sources": origins}
        return _brief(field, self.document)

    def _field_result(self, wanted, hit):
        _, _, _, checks, wq, aq = hit.proof
        actual = [self.field_evidence(wanted, hit)]
        proof = actual[0]
        if hit.field.get("conflicting_statement_value"):
            return {"credit": 0.0, "actual": actual, "reason": "incompatible_values_of_same_fact",
                    "state": "conflict", "qualifier_checks": checks}
        value = _field_value(wanted, hit.field, wq, aq)
        features = [component("value", wanted["value"], hit.field["value"], value, sources=[proof["source"]])]
        features.extend(component(key, wq[key], aq.get(key), matched, sources=proof["qualifier_sources"].get(key))
                        for key, matched in checks.items())
        evidence = calculation(self.parameters, "field_fact", features, reducer="all")
        credit = calculate(evidence)
        state = "supported" if credit else "missing" if any(not aq.get(k) and not ok for k, ok in checks.items()) else "conflict"
        if hit.field.get("explicit_empty_cell"):
            reason, state = "empty_cell_in_identified_row", "supported" if credit else "missing"
        elif hit.field.get("record_group") == "unpaged_index_entry":
            reason, state = "index_entry_has_no_page", "supported" if credit else "missing"
        else:
            reason = "record_answers_field" if credit else "value_or_qualifier_differs"
        return result(credit, actual, reason, state, evidence=evidence) | {"qualifier_checks": checks}

    def same_slot_conflict(self, hits):
        if len(hits) < 2:
            return False
        keys, values = set(), set()
        for hit in hits:
            part, _, _, checks, _, qualifiers = hit.proof
            if not all(checks.values()) or hit.method == "similar_label":
                return False
            field = hit.field
            keys.add((part.table, tuple(part.headings), tuple(part.parents), field.get("subject"),
                      field.get("attribute"), str(field.get("identity_facets")), tuple(sorted(
                          (key, str(value)) for key, value in qualifiers.items()))))
            values.add(exact_number(field.get("value")))
        return len(keys) == 1 and None not in values and len(values) > 1

    def field(self, row):
        wanted = row["expected"]
        hits = self.field_hits(row)
        top = self.best_field_hits(wanted, hits)
        if not top:
            retrieval = self.field_trace(hits)
            conflict = any(hit.proof and hit.proof[2] for hit in hits)
            if different_year := self.other_quarter_year(wanted, hits):
                return different_year
            if local_column := self.local_numbered_column(wanted, hits):
                return {"credit": 0.0, "actual": [self.field_evidence(wanted, local_column)], "reason": "record_parent_unproven",
                        "state": "missing", "retrieval": self.field_trace([*hits, local_column], local_column)}
            if conflict and (local := self.local_dated_column(wanted, hits, "period")):
                return {"credit": 0.0, "actual": [self.field_evidence(wanted, local[0])], "reason": "record_parent_unproven",
                        "state": "missing", "retrieval": retrieval}
            if not conflict and (positions := self.unbound_grid_row(wanted)):
                return {"credit": 0.0, "actual": positions, "reason": "named_row_columns_unproven",
                        "state": "missing", "retrieval": retrieval}
            return {"credit": 0.0, "actual": [], "reason": "conflicting_record" if conflict else "field_unlocated",
                    "state": "conflict" if conflict else "missing", "retrieval": retrieval}
        if len(top) > 1 and _SIGNATORY.fullmatch(wanted.get("attribute", "")):
            siblings = [item for item in self.reference["rows"] if item["layer"] == "B"
                        and item["expected"].get("attribute") == wanted.get("attribute")
                        and item["expected"].get("scope") == wanted.get("scope")]
            if len(siblings) == len(top):
                top = sorted((hit for hit in top if not hit.overlaps(self.used)), key=lambda hit: hit.source_order)[:1]
        available = [hit for hit in top if not hit.overlaps(self.used)]
        if not available:
            return {"credit": 0.0, "actual": [self.field_evidence(wanted, hit) for hit in top],
                    "reason": "printed_field_already_used", "state": "missing",
                    "retrieval": self.field_trace(hits)}
        result = common_evidence(
            [self._field_result(wanted, hit) for hit in top],
            agreement="same_fact_at_equally_aligned_positions", ambiguity="ambiguous_printed_record",
            contradictory_values=(wanted.get("semantic_type") != "toc_page" and wanted.get("role") != "identity"
                                  and self.same_slot_conflict(top)),
        )
        selected = None
        if result["state"] != "ambiguous":
            selected = min(available, key=lambda hit: hit.source_order)
            _, _, _, checks, _, aq = selected.proof
            if not any(key in aq and key in checks and not checks[key] for key in ("period", "column_currency")):
                position, span = selected.occurrence
                self.used[position].append(span)
        return {**result, "retrieval": self.field_trace(hits, selected)}

    def unbound_grid_row(self, wanted):
        """Retain the located row for review when the owning column cannot be authenticated."""
        subject = wanted.get("subject")
        if not subject:
            return []
        if self._grid_rows_by_name is None:
            self._grid_rows_by_name = defaultdict(list)
            for table in self.document.tables.values():
                for cells in table.rows.values():
                    self._grid_rows_by_name[label_key(cells[0].text)].append(cells)
        locations = []
        for cells in self._grid_rows_by_name.get(label_key(subject), ()):
            first = cells[0]
            rank, conflict = self.alignment.field_position(wanted, first)
            if not conflict and (rank >= 4 or not wanted.get("scope")):
                locations.append((self.alignment.on_expected_page(wanted, first), rank, cells))
        locations.sort(key=lambda item: (-item[0], -item[1]))
        if locations and (len(locations) == 1 or locations[0][:2] > locations[1][:2]):
            return View(locations[0][2]).sources
        return []

    def notice_endpoint(self, wanted):
        """Locate an explicit reference to an already identified notice."""
        target = business_text(wanted["text"])
        signer = _NOTICE_SIGNER.fullmatch(target)
        closing = _NOTICE_CLOSE.fullmatch(target)
        if not (signer or closing or _NOTICE_REFERENCE.match(target)):
            return None
        scope = wanted.get("scope", ())
        titles = [label for label in scope if "公告" in label and not _NUMBERED.match(label)]
        if not titles:
            return None
        labels = [*self.document.document_labels.items()]
        for part in self.document.parts[:16]:
            if part.role == "heading" and _NUMBERED.match(part.text):
                break
            if part.role == "heading":
                labels.append((part.text, (part,)))
        ancestors = scope[:scope.index(titles[0]) + 1]
        if not all(any(contains_label(label, ancestor) for label, _ in labels) for ancestor in ancestors):
            return None
        roots = {part.position: part for label, parts in labels
                 if any(contains_label(label, ancestor) for ancestor in ancestors) for part in parts}
        start = max(roots)
        contexts = self.document.graph.get("native_context", {}).get("by_block", {})
        segments = {contexts.get(part.source.get("block"), {}).get("segment") for part in roots.values()}
        for view, _, _, _, text, span in self.alignment.locate(wanted):
            if business_text(text) != target:
                continue
            part, *_ = next(view.covered_parts(*span))
            segment = contexts.get(part.source.get("block"), {}).get("segment")
            if segment is None or segment not in segments or part.position <= start:
                continue
            if any(head.role == "heading" and _NOTICE_TITLE.fullmatch(business_text(head.text))
                   and not _NUMBERED.match(head.text) and not any(label_match(head.text, title) for title in titles)
                   for head in self.document.parts[start + 1:part.position]):
                continue
            extra = []
            if signer or closing:
                if not label_match(part.text, target):
                    continue
                nearby = self.document.parts[max(0, part.position - 1):part.position + 2]
                for adjacent in nearby:
                    if adjacent is part or adjacent.table or adjacent.source.get("page") != part.source.get("page"):
                        continue
                    pair = _NOTICE_SIGNER.fullmatch(business_text(adjacent.text)) if closing else signer
                    if pair and (closing or _NOTICE_CLOSE.fullmatch(business_text(adjacent.text))):
                        if any(contains_label(label, pair["issuer"]) for label in ancestors):
                            extra.append(adjacent)
                if not extra:
                    continue
            return view, span, [{**p.source, "text": p.text} for p in (*roots.values(), *extra)]
        return None

    def compound_rate_series(self, wanted):
        series = _TOTAL_SERIES.fullmatch(wanted["text"].strip().rstrip("。"))
        if not series or not wanted.get("scope"):
            return None
        measures = [_SERIES_RATE.fullmatch(item.strip()) for item in re.split(r"[；;]", series["rates"])]
        if len(measures) < 2 or not all(measures):
            return None
        block = wanted["block_index"]
        if not any(item.get("scope") == wanted["scope"] and 0 < block - item.get("block_index", block) <= 6
                   and _CAGR_TITLE.fullmatch(item["text"]) for item in self.reference["content"].values()):
            return None

        topic = tuple(map(label_key, _SUBJECT_JOIN.split(wanted["scope"][-1])))
        options = []
        for part in self.document.parts:
            if part.table or part.role in HEADINGS | PAGE_BANDS or self.alignment.position(wanted, part)[1]:
                continue
            subject = _TOTAL_SUBJECT.match(part.text)
            if not subject:
                continue
            identity = tuple(map(label_key, _SUBJECT_JOIN.split(subject["subject"])))
            if (len(identity) != len(topic) or identity[:-1] != topic[:-1]
                    or not identity[-1] or not topic[-1].startswith(identity[-1])):
                continue
            clauses = []
            start = subject.end()
            stop = part.text.find("。", start)
            if stop < 0:
                stop = len(part.text)
            for clause in _COMPOUND_RATE_CLAUSE.finditer(part.text, start, stop):
                context = part.text[start:clause.start()]
                if re.search(r"並非|并非|假[設设]|若|如果|不再|未達|未达", context):
                    start = clause.end()
                    continue
                years = (clause["start"] or clause["initial"], clause["end"] or clause["final"])
                clauses.append((years, bool(_FORECAST_MARK.search(context)), clause, start))
                start = clause.end()
            if clauses:
                options.append((part, subject, clauses))
        if len(options) != 1:
            if options:
                return {"credit": 0.0, "actual": [source for part, _, _ in options for source in View((part,)).sources],
                        "state": "ambiguous", "reason": "multiple_printed_rate_series"}
            return None
        part, subject, clauses = options[0]
        view = View((part,))
        facts = []
        actual = view.printed_span(subject.span())
        for measure in measures:
            hits = [(projected, clause, start) for years, projected, clause, start in clauses
                    if years == (measure["start"], measure["end"])]
            entry = {"period": [measure["start"], measure["end"]], "expected": measure["rate"], "credit": 0.0}
            if len(hits) == 1:
                projected, clause, start = hits[0]
                source = view.printed_span((start if projected else clause.start(), clause.end()))
                actual.extend(source)
                entry.update(actual=clause["rate"], projected=projected, source=source,
                             credit=float(projected == bool(measure["projected"])
                                          and exact_number(clause["rate"]) == exact_number(measure["rate"])))
            facts.append(entry)
        credit = sum(entry["credit"] for entry in facts) / len(facts)
        return {"credit": credit, "actual": actual, "state": "supported" if credit == 1 else "partial" if credit else "conflict",
                "reason": "printed_compound_rate_series", "facts": facts}

    def split_byline(self, wanted):
        if not _BYLINE_PREFIX.match(wanted["text"]):
            return None
        reference = wanted["text"].rsplit(maxsplit=1)
        if len(reference) != 2 or not _BYLINE_NAME.fullmatch(reference[1]):
            return None
        matches = []
        for affiliation, signer in zip(self.document.parts, self.document.parts[1:], strict=False):
            if not (affiliation.rectangle and signer.rectangle and not affiliation.table and not signer.table
                    and _BYLINE_PREFIX.match(affiliation.text) and _BYLINE_NAME.fullmatch(signer.text)
                    and affiliation.source.get("page") == signer.source.get("page")
                    and label_match(reference[0], affiliation.text) and not self.alignment.position(wanted, affiliation)[1]):
                continue
            a, b = affiliation.rectangle, signer.rectangle
            if 0 <= b[1] - a[3] <= a[3] - a[1] and abs(a[0] - b[0]) <= (a[2] - a[0]) * .1:
                matches.append((affiliation, signer))
        if len(matches) == 1:
            affiliation, signer = matches[0]
            credit = 1.0 if signer.text == reference[1] else .5
            return {"credit": credit, "actual": View((affiliation, signer)).sources,
                    "reason": "adjacent_printed_byline_details", "state": "supported" if credit == 1 else "partial",
                    "facts": [{"expected": reference[0], "actual": affiliation.text, "credit": 1.0},
                              {"expected": reference[1], "actual": signer.text, "credit": float(credit == 1)}]}

    def figure_source(self, wanted):
        marker = re.compile(r"^\s*(?:图表?|圖表?|figure|fig\.|graph|chart)\s*(\d+(?:\s*[-.－–]\s*\d+)*)", re.I)
        source = re.compile(r"[（(]?\s*(?:数据来源|數據來源|资料来源|資料來源|sources?)\s*[:：]\s*([^）)\n]+)", re.I)
        expected = source.fullmatch(wanted["text"].strip("（）() "))
        caption = marker.match(wanted["preceding_caption"]["text"])
        if not expected or not caption:
            return None
        matches, other = [], []
        for part in self.document.parts:
            note = source.search(part.text)
            if not note:
                continue
            owner = part
            if not marker.match(part.text) and part.position:
                owner = self.document.parts[part.position - 1]
                if owner.source.get("page") != part.source.get("page"):
                    continue
            actual_marker = marker.match(owner.text)
            if not actual_marker:
                continue
            raw = View((part,)).printed_span(note.span())
            if owner is not part:
                raw += View((owner,)).sources
            if label_key(actual_marker[0]) != label_key(caption[0]) or (
                    re.sub(r"\s+", "", actual_marker[1]) != re.sub(r"\s+", "", caption[1])):
                other.extend(raw)
                continue
            credit = float(label_match(expected[1], note[1]))
            matches.append({"credit": credit, "actual": raw, "reason": "source_of_numbered_figure",
                            "state": "supported" if credit else "conflict"})
        if matches:
            return common_evidence(matches, agreement="source_of_numbered_figure", ambiguity="ambiguous_figure_source")
        return result(0, other, "figure_source_owner_unproven", "conflict" if other else "missing")

    def _compound_record(self, wanted, reference, options):
        comparisons = [list(record_field_options(reference, record)) for record in options]
        owners = {(record.part.table, record.scopes, record.name, record.section.position if record.section else None)
                  for record in options}
        facts = []
        for paired in zip(*comparisons, strict=True):
            field = paired[0][0]
            alternatives = [_record_fact(field, fields, self.parameters) for _, fields in paired]
            same_slot = len(owners) == 1 and all(len(fields) == 1 for _, fields in paired)
            result = common_evidence(alternatives, agreement="same_record_fact_at_equally_aligned_positions",
                                     ambiguity="ambiguous_named_record_field", contradictory_values=(
                                         same_slot and _incompatible_numbers([fields[0] for _, fields in paired])))
            actual = result["actual"]
            facts.append({**result, "expected": _field_dict(field), "actual": actual[0] if len(actual) == 1 else None})
        positions = []
        for record in options:
            parts = [record.part]
            if record.section:
                parts.append(record.section)
            parts.extend(self.alignment.scope_sources(wanted, record.part, structural=True))
            positions.extend(View(tuple(parts)).sources)
        evidence = compound_calculation(self.parameters, facts)
        reason = "printed_columns_in_named_record" if len(options) == 1 else "facts_across_equally_aligned_records"
        return assessed(evidence, positions, reason) | {"facts": facts}

    def _notice_codes(self, wanted):
        text = wanted["text"].strip().rstrip(".。")
        if text.startswith("(") and text.endswith(")"):
            text = text[1:-1].strip()
        label = _NOTICE_CODE_LABEL.match(text)
        if label is None:
            return None
        expected = _NOTICE_CODES.fullmatch(text[label.end():])
        if expected is None:
            return None
        alternatives = []
        for part in self.document.parts[:24]:
            if part.table:
                continue
            rank, conflict = self.alignment.position(wanted, part, structural=True)
            if conflict or wanted.get("scope") and rank < 4:
                continue
            for printed in _NOTICE_CODE_LABEL.finditer(part.text):
                if not label_match(label[1], printed[1]):
                    continue
                value = _NOTICE_CODES.match(part.text, printed.end())
                if value:
                    span = View((part,)).printed_span((printed.start(), value.end()))
                    same = re.sub(r"\s+", "", business_text(expected[0])) == re.sub(r"\s+", "", business_text(value[0]))
                    alternatives.append(result(same, span, "own_notice_code", "supported" if same else "conflict"))
        if not alternatives:
            return None
        return common_evidence(alternatives, agreement="own_notice_code", ambiguity="multiple_printed_notice_codes")

    def content(self, row):
        wanted = row["expected"]
        if codes := self._notice_codes(wanted):
            return codes
        rule = wanted.get("readings") or {}
        if rule.get("kind") == "note_owner" and (note := compare_note(wanted, self)):
            branch, evidence = note
            credit = branch["B"]
            return {"credit": credit, "state": "supported" if credit == 1 else "partial" if credit else "conflict",
                    "reason": "printed_note_at_authorized_owner", "actual": branch["actual"], "interpretations": evidence}
        if wanted.get("preceding_caption") and (note := self.figure_source(wanted)):
            return note
        if (expected_choice := choice_selection(wanted["text"])) is not None:
            if (choices := owned_choice(wanted, self.alignment)) is not None:
                states = []
                for view, span, proof in choices:
                    actual = view.printed_span(span) + proof
                    selection = choice_selection(view.text[slice(*span)])
                    credit = float(selection == expected_choice)
                    states.append({"credit": credit, "actual": actual, "reason": "printed_applicability_choice",
                                   "state": "missing" if selection is None else "supported" if credit else "conflict"})
                if states:
                    return common_evidence(states, agreement="same_applicability_at_equally_aligned_positions",
                                           ambiguity="ambiguous_item_choice")
                return {"credit": 0.0, "actual": [], "state": "missing", "reason": "item_choice_unlocated",
                        "retrieval": text_hit_trace(self.alignment.locate(wanted, structural=True))}
        if byline := self.split_byline(wanted):
            return byline
        if endpoint := self.alignment.clause_endpoint(wanted):
            view, span, evidence = endpoint
            credit, reason, facts = _prose_credit(wanted["text"], view.text[slice(*span)], self.parameters)
            actual = view.printed_span(span) + evidence
            return result(credit, actual, reason) | {"facts": facts} | _prose_components(self.parameters, reason, facts, sources=actual)
        if wanted.get("requirement_id") in self.alignment.clause_slots:
            return {"credit": 0.0, "actual": [], "reason": "lettered_clause_owner_unproven", "state": "missing",
                    "retrieval": [{"sources": view.printed_span(span), "context_support": rank, "scope_conflict": conflict}
                                  for view, _, rank, conflict, _, span in self.alignment.locate(wanted)]}
        if not rule and (match := self.record_options(wanted, structural=True)):
            return self._compound_record(wanted, *match)
        if positions := self.conflicting_category(wanted):
            return {"credit": 0.0, "actual": positions, "state": "conflict", "reason": "record_category_conflict"}
        # A compound amount/share record needs its own column labels. An unlabeled
        # continuation may print all the digits, but a nearby different row cannot
        # establish their bindings.
        reference = reference_record(wanted)
        if reference and any(field.axis[0] == "share" for field in reference.fields):
            positions = [
                {**cell.source, "text": cell.text}
                for table in self.document.tables.values() for cells in table.rows.values()
                if label_match(reference.name, cells[0].text)
                for cell in cells
            ]
            if positions:
                return {"credit": 0.0, "actual": positions, "state": "missing",
                        "reason": "named_row_columns_unproven",
                        "facts": [{"expected": _field_dict(field), "actual": None, "credit": 0.0}
                                  for field in reference.fields]}
        hits = self.alignment.locate(wanted, structural=True)
        viable = [entry for entry in hits if not entry[3]]
        if (not viable or viable[0][1] < 0.95) and (series := self.compound_rate_series(wanted)):
            return series
        if (not viable or viable[0][1] < self.parameters.structural_text_similarity) and (fragment := self.alignment.boundary_fragment(wanted)):
            return {"credit": len(label_key(fragment.text)) / len(label_key(wanted["text"])),
                    "actual": View((fragment,)).sources, "state": "partial", "reason": "visible_input_boundary_fragment"}
        if (not viable or viable[0][1] < 1) and (notice := self.notice_endpoint(wanted)):
            view, span, notice_sources = notice
            return {"credit": 1.0, "state": "supported", "reason": "explicit_statement_of_own_notice",
                    "actual": view.printed_span(span), "notice_sources": notice_sources}
        if _BADGE.fullmatch(wanted["text"].strip()):
            # The assertion is the rate on its own metric. The independent
            # card slot is still evaluated in T and L.
            for found in viable:
                view, _, rank, _, text, _ = found
                if rank >= 4 and (actual_badge := _BADGE.fullmatch(business_text(text))):
                    target_badge = _BADGE.fullmatch(business_text(wanted["text"]))
                    credit = float(exact_number(target_badge["number"]) == exact_number(actual_badge["number"])
                                   and (target_badge["sign"] or "+") == (actual_badge["sign"] or "+"))
                    label = self.document.cards.get(view.first.position)
                    scope_proof = [{**label.source, "text": label.text}] if label else []
                    return {"credit": credit, "actual": view.sources + scope_proof,
                            "state": "supported" if credit else "conflict", "reason": "printed_card_rate"}
            for part in self.document.parts:
                if percentage := _percent_from_statement(wanted, part.text):
                    credit, measure = percentage
                    rank, conflict = position_context(wanted, self.document, part)
                    if not conflict and (rank or contains_label(part.text, wanted["scope"][-1])):
                        return {"credit": credit, "actual": [{**part.source, "text": part.text}],
                                "state": "supported" if credit else "conflict",
                                "reason": "rate_answered_in_card_statement", "facts": [measure]}
        if not viable:
            name = _LATIN_LEGAL_NAME.fullmatch(wanted["text"].strip())
            if name and (inventory := self.document.isolated_latin_letters):
                required = set(re.findall(r"[a-z]", name[1].casefold()))
                absent = required.difference(inventory["letters_printed"])
                if len(absent) >= 3:
                    return {"state": "missing", "reason": "registered_name_letters_absent", "credit": 0.0,
                            "actual": [], "retrieval": text_hit_trace(hits),
                            "absence_check": {**inventory, "required_but_unprinted": sorted(absent)}}
            return {"credit": 0.0, "actual": [], "state": "conflict" if hits else "missing",
                    "reason": "mismatched_local_scope" if hits else "statement_unlocated",
                    "retrieval": text_hit_trace(hits)}
        choices = self.alignment.competing_text_hits(wanted, viable)
        compared = [self._content_at(wanted, rule, selected) for selected in choices]
        return common_evidence(compared, agreement="same_assertion_at_equally_aligned_positions",
                               ambiguity="ambiguous_printed_statement") | {
            "retrieval": text_hit_trace(hits, choices[0] if len(choices) == 1 else None),
        }

    def _content_at(self, wanted, rule, selected):
        view, similarity, rank, _, text, span = selected
        comparison = (compare_paragraph(wanted["text"], text, rule, _prose_credit, self.parameters)
                      if rule.get("kind") == "coordinated_head" else None)
        anchored_sentence = comparison and rank >= 4 and any(
            fact["credit"] == 1 for branch in comparison[1]["branches"] for fact in branch["facts"])
        if similarity < self.parameters.structural_text_similarity and not anchored_sentence:
            return result(0, view.printed_span(span), "statement_identity_unproven")
        primary, expected_history = rank_history(wanted["text"])
        expected_rank = labelled_rank(primary) if view.relation == "ranking_card" else None
        description, history = rank_history(view.parts[-1].text)
        if expected_rank and _rank_shape(expected_rank[0]) == _rank_shape(description):
            mark = rank_literal(view.first.text)
            value = int(mark["number"] or mark["ordinal"])
            credit = float(expected_rank[1] == value)
            reason = "ranking_card_fact"
            facts = [{"expected": expected_rank[1], "actual": value, "credit": credit,
                      "source": source_location(view.first.source)}]
            if expected_history is not None:
                history_part = view.parts[-1]
                if history is None and len(view.parts) == 3:
                    history_part = view.parts[1]
                    history = rank_history_literal(history_part.text)
                facts.append({"expected": expected_history, "actual": history, "credit": float(history == expected_history),
                              "source": source_location(history_part.source) if history is not None else None})
                credit = sum(fact["credit"] for fact in facts) / len(facts)
        elif comparison:
            credit, interpretations = comparison
            reason, facts = "source_supported_nominal_reading", []
        else:
            credit, reason, facts = _prose_credit(wanted["text"], text, self.parameters)
        if not credit:
            state = "conflict"
        else:
            state = "supported" if credit == 1 else "partial"
        scope_sources = [source_location(peer.source) | {"text": peer.text}
                         for peer in self.alignment.scope_sources(wanted, view.first, structural=True)]
        actual = view.printed_span(span)
        if reason == "quantity_facts_within_one_statement":
            for fact in facts:
                literal = fact["actual"]["text"]
                matches = list(re.finditer(re.escape(literal), view.text[slice(*span)], re.I))
                fact["source"] = view.printed_span([span[0] + offset for offset in matches[0].span()]) \
                    if len(matches) == 1 else actual
        return {
            "credit": credit, "actual": actual, "reason": reason, "state": state,
            "visible_span": span, "context_support": rank, **({"facts": facts} if facts else {}),
            **({"scope_sources": scope_sources} if scope_sources else {}),
            **({"interpretations": interpretations, "calculation": next(
                branch["calculation"] for branch in interpretations["branches"] if branch["credit"] == credit
            )} if reason == "source_supported_nominal_reading" else {}),
            **_prose_components(self.parameters, reason, facts, sources=actual),
        }

    def score(self, rows):
        return [
            settle(row, self.content(row) if row["role"] == "source_form_assertion" else self.field(row), self.parameters)
            for row in rows
        ]
