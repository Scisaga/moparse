"""Answerability after correspondence based on printed labels and positions."""

import json
import re
import unicodedata
from collections import defaultdict

from rapidfuzz.distance import Levenshtein

from .business_labels import metric_note_parts, role_label
from .equivalence import decide_equivalence
from .lexical_content import clause_decision, lexical_overlap
from .measurement_evidence import read_measurement_literal
from .period_evidence import _MONTH_PATTERN
from .quantity import canonical_currency, exact_number, normalize_unit, unit_key
from .score_alignment import _NUMBERED, Alignment, _rank_shape, position_context
from .score_document import View, business_text, contains_label, label_key, label_match, shape
from .score_patterns import (
    annual_comparison_role,
    labelled_rank,
    paired_period,
    printed_change,
    printed_quantity,
    rank_history,
    rank_history_literal,
    rank_literal,
)
from .score_records import (
    matched_record_fields,
    numbered_definition_fields,
    read_printed_records,
    record_fields,
    reference_record,
)
from .score_requirements import source_location

_META = re.compile(r"(?:股票|证券|證券|优先股|優先股|债券|債券)(?:代码|代碼|简称|簡稱)|公告[编編][号號]")
_SIGNATORY = re.compile(r"(?:中国|中國)?注册会计师|(?:中國)?註冊會計師|Certified Public Accountant", re.I)
_LICENSE = re.compile(r"^(?P<label>[\u3400-\u9fff]{2,14}(?:证号|證號))\s*[:：]?\s*"
                      r"(?P<value>[\u3400-\u9fff]?[A-Z][A-Z0-9 -]*\d[A-Z0-9 -]*)$")
_INDEX_LINE = re.compile(r"^(?P<page>\d{1,4})(?:[、.]|\s+)\s*(?P<title>\S.{2,85})$")
_CODE = re.compile(r"代码|代碼|(?:stock|security|bond) code", re.I)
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
    r"(?:related )?party|counterparty|(?:transaction|activity) (?:type|category|nature|description)", re.I,
)
_NOTICE_REFERENCE = re.compile(r"^(?:本次公告|本公告)(?:的|所述|涉及)")
_NOTICE_TITLE = re.compile(r"[^。！？\n]{2,90}公告")
_NOTICE_SIGNER = re.compile(r"(?P<issuer>[^。！？\n]{2,90}?(?:有限公司|有限责任公司|有限責任公司))\s*董事[会會]")
_NOTICE_CLOSE = re.compile(r"特此公告[。.]?")
_PROSE_MARK_SPACING = re.compile(r"(?<=[\u3400-\u9fff])[ \t]+(?=[，、；：。！？,;:])|"
                                 r"(?<=[，、；：。！？,;:])\s+(?=[\u3400-\u9fff])|(?<=[，、；：。！？])\s+(?=[a-z])")
_PROSE_RATE_WRAP = re.compile(r"(增[长長]|上升|下降|降低|提高|增[加幅]|的)\s*\((\d+(?:\.\d+)?%)\)\s*(?=[,，;；。]|$)")
_ENGLISH_RATE_WRAP = re.compile(r"(\b(?:increased|decreased|rose|fell)\s+by)\s*\((\d+(?:\.\d+)?%)\)", re.I)
_PROSE_DECIMAL_SPACING = re.compile(r"(?<=\d)[ \t]+\.[ \t]+(?=\d+\s*(?:[%‰]|[万萬亿億]))")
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


def qualifier_equal(key, left, right, left_q=None, right_q=None):
    if right is None or not str(right).strip():
        return False
    if key in {"currency", "column_currency"}:
        return canonical_currency(left) == canonical_currency(right)
    if key == "column_group_start":
        return label_match(role_label(left), role_label(right))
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


def _field_keys(fact):
    label, _ = metric_note_parts(fact)
    labels = label.split(" / ") if isinstance(label, str) else []
    subject = fact.get("subject", "")
    if fact.get("semantic_type") == "toc_page":
        return {("toc", label_key(subject))}
    result = {("field", label_key(role_label(annual_comparison_role(item)))) for item in labels[-1:] if item}
    result.update(("subject", label_key(printed)) for printed in (subject, fact.get("row_label")) if printed)
    return result


def _read_metadata(document):
    pattern = re.compile(rf"({_META.pattern}|{_SIGNATORY.pattern})\s*[:：]", re.I)
    for part in document.parts:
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
                yield {"attribute": match[1], "subject": "", "scope": [], "value": value, "qualifiers": {},
                       "source": value_source, "value_source": value_source, "attribute_source": label_source,
                       "role": "identity"}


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


def _cells(doc):
    """Decode direct two-column records without a required syntax tag."""
    rows = defaultdict(list)
    for part in doc.parts:
        if part.table and part.row is not None:
            rows[part.table, part.row].append(part)
    for (table, _), cells in rows.items():
        if len(cells) != 2:
            continue
        label, value = cells
        if label.source.get("column") != 0 or value.source.get("column") != 1 or exact_number(label.text) is not None:
            continue
        yield {"attribute": label.text, "subject": "", "scope": list(label.headings),
               "value": value.text, "qualifiers": {}, "source": value.source, "value_source": value.source,
               "attribute_source": label.source, "record_id": f"{table}:{label.row}", "role": "metric"}


def _candidate_key(field):
    source = field.get("value_source") or field["source"]
    return (source.get("path"), source.get("cell"), tuple(source.get("block_lines", ())) if source.get("block_lines") != [1, 1] else (),
            tuple(source.get("text_span", ())), source.get("row"))


def _brief(field, document):
    keys = ("attribute", "subject", "row_label", "value", "scope", "qualifiers", "identity_facets", "semantic_type")
    result = {key: field[key] for key in keys if key in field}
    where = field.get("value_source") or field["source"]
    part = document.part_at(where)
    result["source"] = source_location(where)
    if part:
        result["printed"] = part.text
        result["position"] = part.position
    for key in ("attribute_source", "subject_source"):
        if field.get(key):
            result[key] = source_location(field[key])
    for key in ("row_label_sources", "scope_sources"):
        if field.get(key):
            result[key] = [source_location(source) | {"text": source["text"]} for source in field[key]]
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


def _field_check(wanted, field, alignment):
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
        if not same_subject:
            return None
        periods = label_match(wq.get("period"), aq.get("period"))
        if not periods or wanted.get("semantic_type") == "toc_page":
            return None
    elif subject and not same_subject:
        if not (not actual_subject and contains_label(part.text, subject)):
            return None
    group = wanted.get("identity_facets", {}).get("group")
    own_group = field.get("identity_facets", {}).get("group")
    own = [*field.get("scope", ()), *([own_group] if isinstance(own_group, str) else own_group or ())]
    rank, conflict = alignment.field_position(wanted, part, own=own)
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
    qchecks = {key: qualifier_equal(key, value, aq.get(key), wq, aq)
               for key, value in wq.items() if key in _HARD_QUALIFIERS or key in {"currency", "column_currency", "unit"}}
    if field.get("row_label_sources") and "restatement" in wq:
        qchecks["restatement"] = label_match(wq["restatement"], aq.get("restatement"))
    if "column_group_start" in aq and qchecks.get("column_group_start") is False:
        conflict = True
    position_q = ("period", "period_basis", "reporting_period", "comparison_period")
    rank += 3 * sum(qchecks.get(key, False) for key in position_q)
    if any(key in wq and key in aq and not qchecks[key] for key in position_q):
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
        {"value": _signed(actual), "unit": unit_b, "currency": currency_for(unit_b, aq), "quantity_role": aq.get("quantity_role")},
        "quantity",
    )


def _signed(field):
    return f"({field['value']})" if field.get("accounting_sign_sources") else field["value"]


def _field_value(wanted, field, wq, aq):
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


def _measure_credit(left, right):
    a, b = _fold_measures(left), _fold_measures(right)
    if not a or not b or [x["dimension"] for x in a] != [x["dimension"] for x in b]:
        return None
    def without_measurements(text, hits):
        for hit in reversed(hits):
            start, end = hit["span"]
            text = text[:start] + "@" + hit["dimension"] + text[end:]
        return re.sub(r"\s+", " ", text)
    a_body, b_body = without_measurements(left, a), without_measurements(right, b)
    if Levenshtein.normalized_similarity(a_body, b_body) < 0.93:
        return None
    def remaining_years(text):
        return re.findall(r"(?<!\d)(?:19|20)\d{2}(?!\d)", text)
    if remaining_years(a_body) != remaining_years(b_body):
        return None
    results = []
    for expected, actual in zip(a, b, strict=True):
        equal = _comparison(expected, actual, "quantity") and all(
            expected.get(k) == actual.get(k) for k in ("direction", "comparison_year"))
        results.append({"expected": expected, "actual": actual, "credit": float(equal)})
    return sum(item["credit"] for item in results) / len(results), results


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


def _prose_credit(wanted, actual):
    left, right = business_text(wanted), business_text(actual)
    left, right = left.lstrip("•- ").strip(), right.lstrip("•- ").strip()
    if left.rstrip(" \t:.。") == right.rstrip(" \t:.。"):
        return 1.0, "same_printed_statement", []
    def printed_spelling(text):
        text = re.sub(r"[鑒鑑](?=證)", "鑒", text)
        text = re.sub(r"\bno\.\s+(?=\d)", "no.", text)
        text = re.sub(r"\b(long|short|mid)-(term)\b", r"\1\2", text)
        text = _PROSE_RATE_WRAP.sub(r"\1\2", text)
        text = _ENGLISH_RATE_WRAP.sub(r"\1 \2", text)
        text = _PROSE_DECIMAL_SPACING.sub(".", text)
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
    if len(label_key(left)) <= 12 and not re.search(r"[。.?!？！]", left):
        if label_match(left, right):
            return 1.0, "same_short_printed_identity", []
        if Levenshtein.normalized_similarity(label_key(left), label_key(right)) < 0.75:
            return 0.0, "short_identity_not_preserved", []
    if comparison := _conditional_party(left, right) or clause_decision(left, right):
        if comparison["status"] in {"equivalent", "conflict"}:
            return float(comparison["status"] == "equivalent"), comparison["rule"], []
    if measures := _measure_credit(left, right):
        credit, checks = measures
        if credit == 1 or printed_spelling(left).rstrip("。") != printed_spelling(right).rstrip("。"):
            return credit, "quantity_facts_within_one_statement", checks
    if printed_spelling(left).rstrip("。") == printed_spelling(right).rstrip("。"):
        return 1.0, "same_statement_with_printed_variants", []
    # If the same textual slots contain different numbers or negation the
    # statement is a factual conflict. Similar other prose can earn credit.
    lhs, rhs = [re.findall(r"[+\-−]?\d+(?:,\d{3})*(?:\.\d+)?", text) for text in (left, right)]
    if lhs and lhs != rhs and Levenshtein.normalized_similarity(shape(left), shape(right)) >= 0.90:
        return 0.0, "different_values_in_same_statement", []
    precision = Levenshtein.normalized_similarity(left, right)
    lex = lexical_overlap(left, right)["f1"]
    return min(precision, lex if lex is not None else precision), "located_prose_similarity", []


def _record_field_credit(expected, actual):
    left = {"value": expected.value, "unit": expected.unit, "currency": expected.currency}
    right = {"value": actual.value, "unit": actual.unit, "currency": actual.currency}
    if exact_number(expected.value) is not None:
        return float(_comparison(left, right, "quantity"))
    value, _, _ = _prose_credit(expected.value, actual.value)
    return value


def _field_dict(field):
    return {"label": field.label, "period": field.period, "column": field.column, "value": field.value,
            "unit": field.unit, "currency": field.currency, "column_currency": field.column_currency,
            "source": source_location(field.source),
            "label_source": source_location(field.label_source),
            "unit_source": source_location(field.unit_source) if field.unit_source else None,
            **({"value_prefix": {**field.value_prefix.source, "text": field.value_prefix.text}}
               if field.value_prefix else {})}


def _identity_key(field):
    label = field.get("attribute", "")
    return label_key(label) if isinstance(label, str) and _RECORD_IDENTITY.fullmatch(label.strip()) else None


def _record_site(field, document):
    origin = document.part_at(field.get("value_source") or field["source"])
    if origin is not None and origin.table:
        return origin.table, origin.row
    return field.get("record_id")


def _expected_row_site(field):
    source = field.get("source", {})
    return field.get("record_id"), source.get("path"), tuple(source.get("lines") or ()), source.get("row")


class Answerability:
    def __init__(self, reference, document):
        self.document = document
        self.reference = reference
        self.fields = defaultdict(list)
        self.records = defaultdict(list)
        self._expected_labels = defaultdict(dict)
        self._candidate_labels = defaultdict(lambda: defaultdict(dict))
        for row in reference["rows"]:
            if row["layer"] == "B" and row["role"] != "source_form_assertion":
                value = row["expected"]
                if value.get("record_id") and (key := _identity_key(value)):
                    self._expected_labels[_expected_row_site(value)][key] = value
        for record in read_printed_records(document):
            self.records[label_key(record.name)].append(record)
        printed_fields = [field for records in self.records.values() for record in records for field in record_fields(record)]
        index = [] if document.graph.get("toc_evidence") else list(_read_flat_index(document))
        metadata = list(_read_metadata(document))
        self.notice_metadata = tuple(field for field in metadata if _META.fullmatch(field["attribute"]))
        metadata_slots = {(field["source"].get("block"), label_key(field["attribute"]))
                          for field in metadata if _META.fullmatch(field["attribute"])}
        native_fields = [field for field in document.graph["business"]
                         if ((field.get("value_source") or field["source"]).get("block"),
                             label_key(field.get("attribute", ""))) not in metadata_slots]
        for field in [*native_fields, *metadata, *_read_dated_items(document), *_read_signatory_pairs(document), *_read_licenses(document),
                      *_read_measured_statements(document),
                      *_cells(document), *numbered_definition_fields(document), *printed_fields, *index]:
            if isinstance(field.get("value"), str):
                for key in _field_keys(field):
                    self.fields[key].append(field)
                if (identity := _identity_key(field)) and (site := _record_site(field, document)):
                    self._candidate_labels[site][identity].setdefault(business_text(field["value"]), field)
        self.used = set()
        self._record_hits = {}
        self.alignment = Alignment(reference, document, self.records)

    def locate_record(self, wanted):
        ident = wanted.get("requirement_id", id(wanted))
        if ident in self._record_hits:
            return self._record_hits[ident]
        reference = reference_record(wanted)
        hit = None
        if reference:
            options = []
            for record in self.records.get(label_key(reference.name), ()):
                if reference.orientation == "indexed_row" and not self._same_indexed_key(reference, record):
                    continue
                rank, conflict = self.alignment.position(wanted, record.part, own=(*record.scopes, record.name))
                if record.orientation == "column" and wanted.get("scope") and rank < 4:
                    continue
                matches = sum(field is not None for _, field in matched_record_fields(reference, record))
                if not conflict and (matches or reference.part.parents and any(f.period for f in reference.fields)):
                    options.append((rank + 8 * self.alignment.on_expected_page(wanted, record.part), matches, record))
            options.sort(key=lambda item: (-item[0], -item[1], item[2].part.position))
            if options and (len(options) == 1 or options[0][:2] > options[1][:2]):
                hit = reference, options[0][2]
        self._record_hits[ident] = hit
        return hit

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

    def _row_identity(self, wanted, field):
        labels = self._expected_labels.get(_expected_row_site(wanted))
        if not labels:
            return [], False
        available = self._candidate_labels.get(_record_site(field, self.document), {})
        support, conflict = [], False
        for key, expected in labels.items():
            candidates = available.get(key, {})
            if matched := candidates.get(business_text(expected["value"])):
                support.append({"label": matched["attribute"], "value": matched["value"],
                                "source": source_location(matched.get("value_source") or matched["source"])})
            elif candidates and expected is not wanted:
                conflict = True
        return support, conflict

    def locate_field(self, row):
        wanted = row["expected"]
        options = []
        seen = set()
        has_record_labels = _expected_row_site(wanted) in self._expected_labels
        for key in sorted(_field_keys(wanted)):
            for field in self.fields.get(key, ()):
                field_id = id(field)
                if field_id in seen:
                    continue
                seen.add(field_id)
                proof = _field_check(wanted, field, self.alignment)
                if proof is not None:
                    if has_record_labels:
                        part, rank, conflict, *rest = proof
                        keys, other_row = self._row_identity(wanted, field)
                        field = {**field, "row_identity": keys}
                        proof = (part, rank + 2 * len(keys), conflict or other_row, *rest)
                    options.append((field, proof))
        options.sort(key=lambda item: (item[1][2], -self.alignment.on_expected_page(wanted, item[1][0]), -item[1][1],
                                       -sum(item[1][3].values()), item[1][0].position))
        return options

    def field(self, row):
        wanted = row["expected"]
        options = self.locate_field(row)
        retrieval = [
            {"source": source_location(field["source"]), "context_support": rank, "scope_conflict": conflict,
             "qualifier_checks": checks, **({"row_identity": field["row_identity"]} if field.get("row_identity") else {})}
            for field, (_, rank, conflict, checks, _, _) in options
        ]
        viable = [(field, proof) for field, proof in options
                  if not proof[2] and _candidate_key(field) not in self.used]
        if not viable:
            return {"credit": 0.0, "actual": [], "reason": "conflicting_record" if options else "field_unlocated",
                    "state": "conflict" if options else "unresolved", "retrieval": retrieval}
        first, proof = viable[0]
        origin, rank, _, checks, wq, aq = proof
        on_page = self.alignment.on_expected_page(wanted, origin)
        top = [(field, evidence) for field, evidence in viable
               if evidence[1] == rank and self.alignment.on_expected_page(wanted, evidence[0]) == on_page]
        same_position = {position.position for _, (position, *_) in top}
        local_value = {(business_text(item["value"]), json.dumps(item.get("qualifiers", {}), sort_keys=True))
                       for item, _ in top}
        if len(same_position) > 1 and len(local_value) > 1:
            siblings = [item for item in self.reference["rows"] if item["layer"] == "B"
                        and isinstance(item["expected"], dict)
                        and item["expected"].get("attribute") == wanted.get("attribute")
                        and item["expected"].get("scope") == wanted.get("scope")]
            if not (_SIGNATORY.fullmatch(wanted.get("attribute", "")) and len(siblings) == len(same_position)):
                return {"credit": 0.0, "actual": [], "reason": "ambiguous_printed_record", "state": "ambiguous",
                        "retrieval": retrieval}
        critical = all(checks.values())
        credit = float(critical and _field_value(wanted, first, wq, aq))
        if not any(key in aq and key in checks and not checks[key] for key in ("period", "column_currency")):
            self.used.add(_candidate_key(first))
        scopes = self.alignment.scope_sources(wanted, origin)
        if scopes:
            first = {**first, "scope_sources": [{**part.source, "text": part.text} for part in scopes]}
        return {"credit": credit, "actual": [_brief(first, self.document)],
                "reason": "record_answers_field" if credit else "value_or_qualifier_differs",
                "state": "supported" if credit else "conflict", "qualifier_checks": checks, "retrieval": retrieval}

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

    def content(self, row):
        wanted = row["expected"]
        if match := self.locate_record(wanted):
            left, right = match
            outcomes = []
            for field, actual in matched_record_fields(left, right):
                outcomes.append({"expected": _field_dict(field), "actual": _field_dict(actual) if actual else None,
                                 "credit": _record_field_credit(field, actual) if actual else 0.0})
            credit = sum(outcome["credit"] for outcome in outcomes) / len(outcomes)
            positions = [{**right.part.source, "text": right.part.text}]
            if right.section:
                positions.append({**right.section.source, "text": right.section.text})
            positions.extend({**part.source, "text": part.text} for part in self.alignment.scope_sources(wanted, right.part))
            return {"credit": credit, "actual": positions,
                    "state": "supported" if credit == 1 else "partial" if credit else "conflict",
                    "reason": "printed_columns_in_named_record", "facts": outcomes}
        if positions := self.conflicting_category(wanted):
            return {"credit": 0.0, "actual": positions, "state": "conflict", "reason": "record_category_conflict"}
        hits = self.alignment.locate(wanted)
        viable = [entry for entry in hits if not entry[3]]
        if (not viable or viable[0][1] < 0.48) and (fragment := self.alignment.boundary_fragment(wanted)):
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
            return {"credit": 0.0, "actual": [], "state": "conflict" if hits else "unresolved",
                    "reason": "mismatched_local_scope" if hits else "statement_unlocated",
                    "retrieval": [{"sources": view.printed_span(span), "context_support": rank, "scope_conflict": conflict}
                                  for view, _, rank, conflict, _, span in hits]}
        view, similarity, rank, _, text, span = viable[0]
        if similarity < 0.48:
            return {"credit": 0.0, "actual": view.printed_span(span), "state": "unresolved", "reason": "statement_identity_unproven"}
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
        else:
            credit, reason, facts = _prose_credit(wanted["text"], text)
        if not credit:
            state = "conflict"
        else:
            state = "supported" if credit == 1 else "partial"
        scope_sources = [source_location(peer.source) | {"text": peer.text}
                         for peer in self.alignment.scope_sources(wanted, view.first)]
        return {
            "credit": credit, "actual": view.printed_span(span), "reason": reason, "state": state,
            "visible_span": span, "context_support": rank, **({"facts": facts} if facts else {}),
            **({"scope_sources": scope_sources} if scope_sources else {}),
        }

    def score(self, rows):
        return [
            {
                **row, **result,
                "outcome": "correct" if result["credit"] == 1 else "partial" if result["credit"] else "incorrect",
            }
            for row in rows
            for result in [self.content(row) if row["role"] == "source_form_assertion" else self.field(row)]
        ]
