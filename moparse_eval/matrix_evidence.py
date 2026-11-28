"""Candidate-only matrix evidence from saved cells and explicit declarations.

No reference, document identity, PDF, image or parser call is accepted. Rows,
columns and spans identify already printed cells; they never prove business
roles alone. Untyped grids require an independently expressed measurement
schema and repeated compatible records before any role is exposed.
"""

from __future__ import annotations

import copy
import re
from collections import defaultdict
from typing import Any, NamedTuple

from app.utils.measurement import measurement_kind, unit_applicable, unit_kind

from .business_labels import is_amount_role
from .enumeration_context import grid_record_axis, record_key_label
from .measurement_evidence import read_measurement_label, read_measurement_literal, read_unit_token
from .period_evidence import read_period_label
from .series_requirements import printed_comparison_basis

YEAR = re.compile(r"(?<![A-Za-z0-9])((?:19|20)\d{2})(年(?:度|末)?)?(?!\d)")
YOY_COLUMN = re.compile(
    r"(?:同比(?:[变變][动動]|增[减減]|[增升]幅|增[长長]率)?|"
    r"(?:yoy|year[ -]over[ -]year)(?:\s+(?:change|growth))?)(?:\s*[(（]\s*[%％]\s*[)）])?", re.I)
UNIT = re.compile(r"(?:人民币|人民幣|美元|港元|港币|港幣|欧元|歐元)?[十百千万萬亿億]*元|人民币|人民幣|美元|港元|港币|港幣|欧元|歐元|(?:RMB|CNY|USD|HKD|EUR)\s*(?:millions?|thousands?|billions?)?|[%‰]|人|万股|萬股|股|吨|噸|件", re.I)
CURRENCY = re.compile(r"人民币|人民幣|美元|港元|港币|港幣|欧元|歐元|\b(?:RMB|CNY|USD|HKD|EUR)\b", re.I)
SCALE = re.compile(r"[十百千万萬亿億]+元")
NUMBER = re.compile(r"\s*(?:[+\-−]?(?:\d[\d,]*(?:\.\d+)?|\.\d+)(?:\s*[%‰])?|[—–-]|)\s*$")
MEASUREMENT = re.compile(r"金额|金額|收入|利润|利潤|资产|資產|负债|負債|现金|現金|借款|权益|權益|投资|投資|占|佔|同比|比例|比率|数量|數量|\b(?:amount|revenue|profit|sales|balance|cash|assets?|liabilities|ratio|share|count|margin|change|value)\b", re.I)
IDENTITY = re.compile(r"Name|Entity|Company|Subject|名称|名稱|姓名|主体|主體|公司名称|公司名稱", re.I)
_PARTICIPANT = re.compile(
    r"(?:关联|關聯)?交易(?:对|對)?方|交易对手|交易對手|客户名称|客戶名稱|供应商名称|供應商名稱"
    r"|(?:Related[- ]party|Transaction) counterparty|Counterparty", re.I)
FACET = re.compile(r"Role|Type|Market|Region|Code|Ticker|Identifier|ID|职务|職務|类型|類型|市场|市場|地区|地區|代码|代碼", re.I)
PROPERTY = re.compile(r"Metric|Attribute|Property|Field|指标|指標|[项項][ \t\u3000]*目|属性|屬性|字段", re.I)
VALUE = re.compile(r"Value|Amount|值|数值|數值|金额|金額", re.I)
RECORD = re.compile(r"Item|Record|项目名称|項目名稱|记录|記錄|行名", re.I)
GROUP_HEADER = re.compile(r"Group|Section|分组|分組|组别|組別", re.I)
QUALIFIER = re.compile(r"Units?|Currency|Period|Year|Note|Condition|Exception|Scope|单位|單位|币种|幣種|期间|期間|年度|附注|附註|条件|條件|例外|口径|口徑", re.I)
GROUP = re.compile(r"按[^。；;]{1,24}(?:劃分|划分|分类|分類)[:：]?|(?:Group|Section)\s*[:：]\s*.+", re.I)
BASIS = re.compile(r"截至[^。；;]{1,30}(?:止年度|止期间|止期間)|year\s+ended\s+[^;；]{1,35}", re.I)
PERIOD_END_HEADER = re.compile(
    r"(?:for\s+(?:the\s+)?)?(?:fiscal\s+)?(?:years?|periods?|quarters?|months?|weeks?)\s+ended\b",
    re.I,
)
DATE_LITERAL = re.compile(
    r"(?:"
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|"
    r"Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?\s+"
    r"(?:0?[1-9]|[12]\d|3[01]),?\s+(?:19|20)\d{2}"
    r"|(?:0?[1-9]|[12]\d|3[01])\s+"
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|"
    r"Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?\s+(?:19|20)\d{2}"
    r"|(?:19|20)\d{2}-(?:0?[1-9]|1[0-2])-(?:0?[1-9]|[12]\d|3[01])"
    r"|(?:19|20)\d{2}年(?:0?[1-9]|1[0-2])月(?:0?[1-9]|[12]\d|3[01])日"
    r")",
    re.I,
)


def _text(cell: dict[str, Any]) -> str:
    text = cell.get("text")
    return re.sub(r"(?<=[\u3400-\u9fff])[^\S\n]*\r?\n\s*(?=[\u3400-\u9fff])", "", text.strip()) if isinstance(text, str) else ""


def participant_header(text: str) -> bool:
    return bool(_PARTICIPANT.fullmatch(text.strip()))


def _qualifier_key(label: str) -> str:
    for key, pattern in {"unit": r"Units?|单位|單位", "currency": r"Currency|币种|幣種",
                         "period": r"Period|Year|期间|期間|年度", "note": r"Note|附注|附註",
                         "condition": r"Condition|条件|條件", "exception": r"Exception|例外",
                         "scope": r"Scope|口径|口徑"}.items():
        if re.fullmatch(pattern, label, re.I):
            return key
    raise ValueError("unrecognized explicit matrix qualifier")


def _compose_unit(first: str, second: str) -> str | None:
    """Combine only explicitly orthogonal currency and scale declarations."""
    if CURRENCY.fullmatch(first) and SCALE.fullmatch(second):
        return first + second
    if CURRENCY.fullmatch(second) and SCALE.fullmatch(first):
        return second + first
    return None


def _evidence(cell: dict[str, Any], source: dict[str, Any], role: str) -> dict[str, Any]:
    position = cell.get("_original_position", cell)
    source = cell.get("_column_origin", source)
    return {"id": cell.get("id"), "native_id": cell.get("native_id"),
            "native_attributes": copy.deepcopy(cell.get("_original_declarations", cell).get("native_attributes", {})),
            "source": {**source, "cell": cell.get("id", cell.get("native_path")), "native_path": cell.get("native_path"),
                       "row": position["row"], "col": position["col"]},
            "text": cell.get("text", ""), "role": role,
            "row_span": position.get("row_span", 1), "col_span": position.get("col_span", 1),
            "declarations": cell.get("_original_declarations", {key: cell[key] for key in (
                "is_column_header", "is_row_header", "column_header", "row_header", "row_section",
                "native_header_tag", "native_header_section", "native_attributes") if key in cell})}


def _column_role(cell: dict[str, Any]) -> bool:
    attrs = cell.get("native_attributes", {})
    return bool(cell.get("is_column_header") or cell.get("column_header")
                or cell.get("native_header_section") == "thead" and not _row_role(cell)
                or attrs.get("role") == "columnheader" or attrs.get("scope") in {"col", "colgroup"})


def _row_role(cell: dict[str, Any]) -> bool:
    attrs = cell.get("native_attributes", {})
    return bool(cell.get("is_row_header") or cell.get("row_header")
                or attrs.get("role") == "rowheader" or attrs.get("scope") in {"row", "rowgroup"})


def _group_role(cell: dict[str, Any]) -> bool:
    return bool(cell.get("row_section") or cell.get("native_attributes", {}).get("scope") == "rowgroup")


_SUBTOTAL_LABEL = re.compile(r"Total\s+(?P<en>.+)|(?P<zh>.+?)\s*(?:合计|合計|总计|總計|小计|小計)", re.I)


def _closed_subtotal_groups(cells, corner, source):
    """Bind sibling row intervals that close at their own printed totals."""
    from app.services.table_context_service import named_child_group, named_group_total, scalar

    if not corner or len(corner.period_columns) < 2 or corner.invalid_dates:
        return {}
    bands = defaultdict(dict)
    header_end = max(header["row"] for header in corner.headers)
    for cell in cells:
        if cell["row"] > header_end:
            bands[cell["row"]][cell["col"]] = cell
    if not bands:
        return {}
    table_end = max(bands)

    def measured(band):
        return (all(c.get("row_span", 1) == c.get("col_span", 1) == 1 for c in band.values())
                and all(col in band and scalar(_text(band[col])) for col in corner.period_columns))

    result = {}
    for row, band in bands.items():
        anchor = band.get(0)
        if not anchor or any(_text(c) for c in band.values() if c is not anchor):
            continue
        parent = _text(anchor).rstrip(":：")
        if not parent:
            continue
        parts, start, close = [], row + 1, None
        for index in range(start, table_end + 1):
            detail = bands.get(index, {})
            stub = detail.get(0)
            if not stub or not measured(detail):
                break
            label = _text(stub)
            if (not label or any(_group_role(c) for c in detail.values())
                    or re.match(r"(?:注|Notes?|加|减|減|Add|Less)\s*[:：]", label, re.I)):
                break
            if named_group_total(parent, label):
                close = stub if index == start else None
                break
            total = _SUBTOTAL_LABEL.fullmatch(stub["text"].strip())
            if total:
                group = (total["en"] or total["zh"]).strip()
                offset = stub["text"].find(group)
                if not named_child_group(parent, group) or index == start:
                    break
                parts.append((start, stub, group, offset))
                start = index + 1
        if close is None or len(parts) < 2 or len({part[2] for part in parts}) != len(parts):
            continue
        outer = _evidence(anchor, source, "row_group")
        parent_end = _evidence(close, source, "row_group_boundary")["source"]
        previous = outer["source"]
        result[close["row"]] = (outer,)
        for begin, stub, name, offset in parts:
            child = _evidence(stub, source, "row_group")
            child["text"] = name
            child["source"]["text_span"] = [offset, offset + len(name)]
            child["interval"] = {"after": previous, "parent_closes_at": parent_end}
            for index in range(begin, stub["row"] + 1):
                result[index] = (outer, child)
            previous = _evidence(stub, source, "row_group_boundary")["source"]
    return result


def _covers(cell: dict[str, Any], col: int) -> bool:
    return cell["col"] <= col < cell["col"] + cell.get("col_span", 1)


def _declared_transpose(cells: list[dict[str, Any]]) -> list[dict[str, Any]] | None:
    """Recognize an explicitly transposed Group/Item schema, not value fit."""
    group_keys = [c for c in cells if _row_role(c) and GROUP_HEADER.fullmatch(_text(c))]
    record_keys = [c for c in cells if _row_role(c) and RECORD.fullmatch(_text(c))]
    if len(group_keys) != 1 or len(record_keys) != 1:
        return None
    if not all(any(_column_role(c) and c["row"] == key["row"] and c["col"] > key["col"] for c in cells)
               for key in [*group_keys, *record_keys]):
        return None
    swapped = []
    role_keys = ("is_column_header", "is_row_header", "column_header", "row_header", "row_section",
                 "native_header_tag", "native_header_section", "native_attributes")
    for raw in cells:
        cell = copy.deepcopy(raw)
        cell["_original_position"] = {key: raw.get(key, 1) for key in ("row", "col", "row_span", "col_span")}
        cell["_original_declarations"] = {key: copy.deepcopy(raw[key]) for key in role_keys if key in raw}
        cell["row"], cell["col"] = raw["col"], raw["row"]
        cell["row_span"], cell["col_span"] = raw.get("col_span", 1), raw.get("row_span", 1)
        cell["is_column_header"], cell["is_row_header"] = _row_role(raw), _column_role(raw)
        cell["column_header"], cell["row_header"] = _row_role(raw), _column_role(raw)
        cell["row_section"] = raw.get("native_attributes", {}).get("scope") == "colgroup"
        cell.pop("native_header_section", None)
        if "native_attributes" in cell:
            attrs = cell["native_attributes"]
            attrs["scope"] = {"col": "row", "row": "col", "rowgroup": "colgroup", "colgroup": "rowgroup"}.get(attrs.get("scope"), attrs.get("scope"))
            if attrs.get("role") in {"columnheader", "rowheader"}:
                attrs["role"] = "rowheader" if attrs["role"] == "columnheader" else "columnheader"
        swapped.append(cell)
    return swapped


def _printed_qualifiers(text: str) -> tuple[dict[str, str], str, list[str]]:
    """Read explicit qualifier atoms; never strip units inside business words."""
    q: dict[str, str] = {}
    conflicts = []
    label = text.strip()
    complete_period = read_period_label(label, in_cell=True)
    if complete_period["matched"]:
        return complete_period["qualifiers"], complete_period["label"], []
    bases = list(dict.fromkeys(BASIS.findall(label)))
    if len(bases) == 1:
        q["period_basis"] = bases[0]
        label = label.replace(bases[0], "", 1)
    period_prefix = re.match(r"(?:Period|Year|期间|期間|年度)\s*[:：]\s*", label, re.I)
    if period_prefix:
        label = label[period_prefix.end():]
    period_matches = []
    for match in YEAR.finditer(label):
        before = label[:match.start()].strip(" \t\r\n/,:：，（）()")
        after = label[match.end():].strip(" \t\r\n/,:：，（）()")
        if ((not before and not after)
                or (not before and (MEASUREMENT.search(after) or read_unit_token(after)["matched"]))
                or (not after and (MEASUREMENT.search(before) or read_unit_token(before)["matched"]))):
            period_matches.append(match)
    periods = list(dict.fromkeys(m[1] + (m[2] or "年") for m in period_matches))
    if len(periods) == 1:
        q["period"] = periods[0]
    elif len(periods) > 1:
        conflicts.append("multiple_periods_in_one_header")
    for match in reversed(period_matches):
        label = label[:match.start()] + label[match.end():]
    units, spans = [], []
    for bracket in re.finditer(r"[（(]([^()（）]+)[)）]", label):
        literal = bracket[1].strip()
        if read_unit_token(literal)["matched"]:
            units.append(literal)
            spans.append(bracket.span())
    for start, end in reversed(spans):
        label = label[:start] + label[end:]
    unit_prefix = re.match(r"(?:(?:金额|金額|货币|貨幣)?(?:单位|單位)|Units?|Currency|币种|幣種)\s*[:：]\s*", label, re.I)
    if unit_prefix:
        label = label[unit_prefix.end():]
    # A unit-only declaration may carry a stray display wrapper. Recognize
    # the complete remaining token before consuming it; opaque metric labels
    # keep every parenthesis below.
    unit_body = label.strip(" \t\r\n（）()")
    if read_unit_token(unit_body)["matched"]:
        units.append(unit_body)
        label = ""
    elif len(list(UNIT.finditer(label))) > 1 and not UNIT.sub("", label).strip(" \t\r\n/,:：，（）()"):
        units.extend(match[0] for match in UNIT.finditer(label))
        label = ""
    else:
        # A printed suffix is a unit only with a delimiter or an independently
        # recognizable measurement label. 元器件收入 and 人工成本 stay intact.
        for start in range(len(label)):
            printed_unit = read_unit_token(label[start:])
            before = label[:start]
            if (printed_unit["matched"] and before.strip() and not re.search(r"\d\s*$", before)
                    and (before[-1:].isspace() or before[-1:] in "/,，:：" or MEASUREMENT.search(before))):
                units.append(printed_unit["unit"])
                label = before
                break
    units = list(dict.fromkeys(units))
    if len(units) == 2 and (composed := _compose_unit(units[0], units[1])):
        units = [composed]
    if len(units) == 1:
        q["unit"] = units[0]
    elif len(units) > 1:
        conflicts.append("multiple_units_in_one_header")
    currencies = list(dict.fromkeys(currency for unit in units if (currency := read_unit_token(unit)["currency"])))
    if len(currencies) == 1:
        q["currency"] = currencies[0]
    elif len(currencies) > 1:
        conflicts.append("multiple_currencies_in_one_header")
    label = re.sub(r"[（(]\s*[)）]", "", label)
    return q, label.strip(" \t\r\n,，:：/"), conflicts


def _unread_date_axis(headers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Detect an explicit period-end/date chain without interpreting its date.

    Header membership has already followed the candidate's own references or
    declared spans. Dates alone, ordinary labels and calendar-year axes do not
    activate this guard. The returned evidence is never a normalized period.
    """
    ranges, dates = [], []
    for header in headers:
        text = _text(header)
        declared_range = PERIOD_END_HEADER.match(text)
        if declared_range:
            remainder = text[declared_range.end():].strip(" \t\r\n:：")
            if not remainder or DATE_LITERAL.fullmatch(remainder):
                ranges.append(header)
        date_text = text[declared_range.end():].strip(" \t\r\n:：") if declared_range else text
        if DATE_LITERAL.fullmatch(date_text) and not _printed_qualifiers(text)[0].get("period"):
            dates.append(header)
    return [header for header in headers if header in ranges or header in dates] if ranges and dates else []


def _untyped_schema(cells: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], str | None]:
    """Require printed period/unit or property/value schema plus repeated data.

    Scalar appearance is corroboration, never the sole evidence. Ambiguous
    Status/Ready grids and layouts containing prose are rejected.
    """
    rows = defaultdict(list)
    for cell in cells:
        rows[cell["row"]].append(cell)
    first = min(rows)
    head = sorted(rows[first], key=lambda c: c['col'])
    single = lambda c: c.get('row_span', 1) == c.get('col_span', 1) == 1
    if (len(head) >= 3 and all(single(c) and _text(c) for c in head)
            and [c['col'] for c in head] == list(range(len(head))) and PROPERTY.fullmatch(_text(head[0]))):
        dates = {c['col']: _printed_qualifiers(_text(c)) for c in head[1:]}
        periods = {col: q['period'] for col, (q, rest, conflicts) in dates.items() if q.get('period') and not rest and not conflicts}
        named = []
        if len(set(periods.values())) == len(periods) >= 2:
            for row, band in sorted(rows.items()):
                if row == first:
                    continue
                own = {c['col']: c for c in band}
                key = own.get(0)
                if not key or not single(key) or not _text(key) or PROPERTY.fullmatch(_text(key)):
                    break
                if any(col not in own or not single(own[col]) or (
                        _text(own[col]) not in {'', '—', '–', '-'} and not read_measurement_literal(_text(own[col]))['matched'])
                       for col in periods):
                    break
                named.append(key)
            else:
                if len({_text(c) for c in named}) >= 2:
                    return head, named, [], 'printed_property_and_period_axes_with_named_records'
    property_row = next((r for r, band in rows.items()
                         if any(PROPERTY.fullmatch(_text(c)) for c in band)
                         and any(VALUE.fullmatch(_text(c)) for c in band)), None)
    if property_row is not None:
        header = rows[property_row]
        key_col = next(c["col"] for c in header if PROPERTY.fullmatch(_text(c)))
        value_col = next(c["col"] for c in header if VALUE.fullmatch(_text(c)))
        data = [band for r, band in rows.items() if r > property_row]
        if len(data) >= 2 and all(
            len([c for c in band if c["col"] == key_col and MEASUREMENT.search(_text(c))]) == 1
            and len([c for c in band if c["col"] == value_col and NUMBER.fullmatch(_text(c))]) == 1
            for band in data):
            return header, [c for band in data for c in band if c["col"] == key_col], [], "printed_property_value_schema_and_repeated_measurements"
    # Identify a complete prefix band by explicit period/unit or metric labels,
    # followed by at least two independently named quantitative records.
    candidates = []
    for row, band in sorted(rows.items()):
        nonempty = [c for c in band if _text(c)]
        numeric = [c for c in nonempty if NUMBER.fullmatch(_text(c))]
        labels = [c for c in nonempty if not NUMBER.fullmatch(_text(c))]
        if len(numeric) >= 2 and len(labels) == 1 and labels[0]["col"] == min(c["col"] for c in band):
            candidates.append((row, labels[0]))
    if len(candidates) < 2:
        return [], [], [], None
    first = candidates[0][0]
    header = [c for c in cells if c["row"] < first and _text(c)]
    years = {m[1] for c in header for m in YEAR.finditer(_text(c))}
    metric_headers = [c for c in header if MEASUREMENT.search(_text(c))]
    has_unit = any(UNIT.search(_text(c)) for c in header)
    row_metrics = sum(bool(MEASUREMENT.search(_text(c))) for _, c in candidates) >= 2
    if not ((len(years) >= 2 and has_unit and row_metrics) or
            (len(years) >= 2 and len(metric_headers) >= 2 and has_unit)):
        return [], [], [], None
    # An unlabeled numerical record before the first named record is not an
    # extra header tier. Preserve that unknown row instead of borrowing its
    # values as schema labels for the good records below it.
    opaque_header_rows = set()
    for header_cell in header:
        text = _text(header_cell)
        q, label, conflicts = _printed_qualifiers(text)
        # A header with two explicit unit literals still proves a measurement
        # role; the assignment is preserved as a local qualifier ambiguity.
        qualifier_ambiguity = conflicts and not label and all(
            conflict in {"multiple_units_in_one_header", "multiple_currencies_in_one_header"} for conflict in conflicts)
        if (conflicts and not qualifier_ambiguity) or (not q and not qualifier_ambiguity and not MEASUREMENT.search(label)
                and not PROPERTY.fullmatch(label) and not VALUE.fullmatch(label)):
            opaque_header_rows.add(header_cell["row"])
    header = [c for c in header if c["row"] not in opaque_header_rows]
    if not header:
        return [], [], [], None
    groups = [c for c in cells if c["row"] >= first and GROUP.fullmatch(_text(c))]
    group_rows = {c["row"] for c in groups}
    data_rows = {row for row, _ in candidates}
    for row, band in rows.items():
        if row < first or row in group_rows:
            continue
        if row not in data_rows or any(_text(c) and not NUMBER.fullmatch(_text(c)) and c["col"] != 0 for c in band):
            return [], [], [], None
    return header, [c for _, c in candidates], groups, "printed_period_unit_measurement_schema_and_repeated_records"


class _DatedCorner(NamedTuple):
    headers: list[dict]
    axis: dict
    row_labels: list[dict]
    period_columns: set[int]
    unit: dict | None
    invalid_dates: dict[int, str]


def _contact_band(cells):
    """Prove a local office/field grid by its printed header, spans and repeated channels."""
    from .business_labels import contact_channel, contact_office

    bands = defaultdict(list)
    for cell in cells:
        bands[cell['row']].append(cell)
    for index, row in bands.items():
        header = [c for c in row if _text(c)]
        if (len(header) < 2 or header[0]['col'] != 0
                or any(c.get('row_span', 1) != 1 or _row_role(c) for c in header)
                or not re.fullmatch(r'(?:[联聯][系繫]人(?:和|及|与|與)?)?[联聯][系繫]方式|contact (?:information|details)', _text(header[0]), re.I)
                or not all(contact_office(_text(c)) for c in header[1:])
                or len({_text(c) for c in header[1:]}) != len(header)-1):
            continue
        geometry = {c['col']: c.get('col_span', 1) for c in header}
        bindings, labels, extras, channels = {}, [], [], set()
        for row_number in range(index+1, max(bands)+1):
            band = bands.get(row_number, [])
            own = {c['col']: c for c in band if c['col'] in geometry}
            if (own.keys() != geometry.keys()
                    or any(c.get('row_span', 1) != 1 or c.get('col_span', 1) != geometry[col]
                           or _column_role(c) or c.get('native_attributes', {}).get('headers') for col,c in own.items())):
                break
            key = own[0]
            channel = contact_channel(_text(key))
            if not channel and not re.fullmatch(r'姓|名|姓\s*名|姓氏|name|surname|given name', _text(key), re.I):
                break
            if channel:
                channels.add(channel)
            labels.append(key)
            extras.extend(c for c in band if c['col'] not in geometry and _text(c))
            for office in header[1:]:
                bindings[id(own[office['col']])] = (office, key)
        if len(channels) >= 2:
            return bindings, labels, header, extras
    return {}, [], [], []


def _printed_listing_pairs(cells, before_row):
    """Read adjacent name, code or exchange fields preceding a contact form."""
    bands = defaultdict(list)
    for c in cells:
        if c['row'] < before_row and _text(c):
            bands[c['row']].append(c)
    pairs, unbound = {}, []
    field = re.compile(r'(?:(?:股票|[证證]券|[债債]券)(?:[简簡][称稱]|代[码碼]|(?:上市)?交易所)|stock (?:symbol|code|exchange)|security (?:code|name))', re.I)
    for band in bands.values():
        pos = 0
        while pos+1 < len(band):
            key, value = band[pos:pos+2]
            if (field.fullmatch(_text(key)) and not field.fullmatch(_text(value))
                    and key['col']+key.get('col_span', 1) == value['col']
                    and key.get('row_span',1) == value.get('row_span',1) == 1
                    and not value.get('native_attributes', {}).get('headers')):
                pairs[id(value)] = key
                pos += 2
            else:
                pos += 1
        remaining = [c for c in band if id(c) not in pairs and c not in pairs.values()]
        if remaining and field.fullmatch(_text(remaining[0])) and all(not field.fullmatch(_text(c)) for c in remaining[1:]):
            unbound.append(remaining)
    return pairs, unbound


def _dated_unit_corner(cells, source, *, allow_printed_label=False):
    """A printed unit axis, distinct period columns and repeated named measurements."""
    bands = defaultdict(list)
    for cell in cells:
        bands[cell["row"]].append(cell)
    first = min(bands)
    header = bands[first]
    corner = header[0]
    date_headers, last_header = header[1:], first
    simple = all(c.get('row_span', 1) == c.get('col_span', 1) == 1 for c in header)
    if not simple and allow_printed_label and len(header) == 2:
        parent = header[1]
        qualifiers, remaining, conflicts = _printed_qualifiers(_text(parent))
        leaves = bands.get(first + 1, [])
        axis = corner
        if (corner.get('row_span', 1) == 1 and not _text(corner)
                and leaves and leaves[0]['col'] == corner['col'] and _text(leaves[0])
                and leaves[0].get('row_span', 1) == leaves[0].get('col_span', 1) == 1):
            # The row axis may be printed beside the years, below a blank
            # corner. The period band must still cover just the year columns.
            axis, leaves = leaves[0], leaves[1:]
        if ((corner.get('row_span') == 2 or axis is not corner) and corner.get('col_span', 1) == 1
                and parent.get('row_span', 1) == 1 and parent['col'] == corner['col'] + 1
                and set(qualifiers) == {'period_basis'} and not remaining and not conflicts
                and len(leaves) >= 2 and all(c.get('row_span', 1) == c.get('col_span', 1) == 1 for c in leaves)
                and [c['col'] for c in leaves] == list(range(parent['col'], parent['col'] + parent.get('col_span', 1)))):
            header, corner, date_headers, last_header = [*header, *bands[first + 1]], axis, leaves, first + 1
    if (len(date_headers) < 2 or not simple and last_header == first):
        return None
    match = re.fullmatch(r"\s*[（(]?\s*(?P<token>[^（）()]+?)\s*[）)]?\s*", corner.get("text", ""))
    origin = _evidence(corner, source, "unit_declaration")["source"]
    token = None
    if match:
        token_start = origin.get("text_span", [0])[0] + match.start("token")
        found = read_unit_token(match["token"], {**origin, "text_span": [token_start, token_start + len(match["token"])]})
        token = found if found["matched"] else None
    label = _text(corner)
    printed_label = allow_printed_label and (PROPERTY.fullmatch(label) or RECORD.fullmatch(label)
        or re.fullmatch(r'(?:(?:现金|現金)流量)?主要[项項]目|(?:main |major )?line items', label, re.I))
    incomplete_currency = not label.endswith((')', '）')) and re.match(
        r'^[（(]\s*(?:人民币|人民幣|美元|港元|RMB\b|USD\b|HKD\b)', label, re.I)
    if not token and label and not (_column_role(corner) or printed_label or incomplete_currency):
        return None
    dates, invalid = {}, {}
    for cell in date_headers:
        label = _text(cell)
        # A printed YoY label describes the comparison column, not another period.
        # The same table must still prove the two dated columns and its named rows.
        if (YOY_COLUMN.fullmatch(label) or re.fullmatch(r"Notes?|附注|附註", label, re.I) or _column_role(cell)
                and re.fullmatch(r"(?:change|changes|[变變][动動]|[增升]幅)(?:\s*[(（]\s*%\s*[)）])?", label, re.I)):
            continue
        qualifiers, rest, conflicts = _printed_qualifiers(label)
        if rest or conflicts or set(qualifiers) - {"period", "period_basis", "unit", "currency"} or not (period := qualifiers.get("period")):
            if not (_column_role(cell) and re.fullmatch(r'(?:19|20)\d{2}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日', label)):
                return None
            # A declared column can print an impossible calendar date. Its
            # literal identifies this column; no nearby date supplies its day.
            period = invalid[cell['col']] = label
        dates[cell["col"]] = period
    if len(dates) < 2 or len(set(dates.values())) != len(dates):
        return None
    keys, named_measurements = [], set()
    for row, band in sorted(bands.items()):
        if row <= last_header:
            continue
        key = next((c for c in band if c["col"] == corner["col"]), None)
        entries = [c for c in band if c["col"] in dates and _text(c)]
        if (not key or not _text(key)) and entries and any(read_unit_token(_text(c))["matched"] for c in entries):
            return None  # The multi-level reader owns an additional local unit band.
        # A replacement declaration ends this band, including a partial header.
        repeated_dates = len(entries) >= 2 and all(YEAR.fullmatch(_text(c)) for c in entries)
        if repeated_dates and key and (not _text(key) or read_unit_token(_text(key).strip("（）() "))["matched"]
                                        or _column_role(key)):
            return None
        if any(_column_role(c) or (read_period_label(_text(c), in_cell=True)["matched"] or YEAR.fullmatch(_text(c)))
               and not _text(c).isdigit() for c in entries):
            return None
        if (key and not _group_role(key) and not read_measurement_literal(_text(key))["matched"]
                and key.get("col_span", 1) == key.get("row_span", 1) == 1):
            keys.append(key)
            if _text(key) and entries and all(read_measurement_literal(_text(c))["matched"] or _text(c) in {"—", "–", "-"} for c in entries):
                named_measurements.add(_text(key))
    if len(named_measurements) < 2:
        return None
    return _DatedCorner(header, corner, keys, set(dates), token, invalid)


def _unlabelled_quantitative_columns(cells, source):
    """Locate named measurement rows when no field names the physical value columns."""
    bands = defaultdict(list)
    for cell in cells:
        bands[cell['row']].append(cell)
    rows, anchors = [], []
    width = None
    unit_seen = False
    for index, band in enumerate(bands.values()):
        key, *values = band
        if index == 0 and all(not _text(c) for c in band):
            anchors.extend(_evidence(c, source, 'blank_prefix_cell') for c in band)
            continue
        if (_text(key).endswith((':','：')) and (not values and key.get('col_span',1) >= 3
                or values and not any(_text(c) for c in values))):
            if width is not None and key.get('col_span',1) != width and len(band) != width:
                return
            anchors.append(_evidence(key, source, 'printed_group_label'))
            continue
        if (len(values) < 2 or (width is not None and width != len(band)) or not _text(key)
                or [c['col'] for c in band] != list(range(len(band))) or not re.search(r'[A-Za-z\u3400-\u9fff]', _text(key))
                or any(c.get('row_span', 1) != 1 or c.get('col_span', 1) != 1 for c in band)
                or PROPERTY.fullmatch(_text(key)) or read_period_label(_text(key), in_cell=True)['matched']):
            return
        width = len(band)
        numeric_header = index == 0 and all(_column_role(c) for c in values)
        witnessed = []
        measured = 0
        for cell in values:
            raw = _text(cell)
            if (YEAR.fullmatch(raw) or _column_role(cell) and not numeric_header or cell.get('native_attributes', {}).get('headers') or _row_role(cell)
                    or _group_role(cell)):
                return
            data = _evidence(cell, source, 'printed_numeric_header' if numeric_header else 'unbound_column_value')
            reading = read_measurement_literal(raw, data['source'])
            wrapped = re.fullmatch(r'[(]\s*[\d,]+(?:\.\d+)?\s*[%‰]\s*[)]|（\s*[\d,]+(?:\.\d+)?\s*[%‰]\s*）', raw)
            if reading['matched'] or wrapped:
                measured += 1
            elif raw not in {'', '—', '–', '-'} and not re.fullmatch(r'[（(+-]?[\d,]+(?:\.[\d]+)?[%‰]?[)）]?', raw):
                return
            unit_seen |= bool(reading.get('unit') or wrapped)
            witnessed.append(data)
        if measured < 2:
            return
        if numeric_header:
            anchors.extend([_evidence(key, source, 'printed_first_row_label'), *witnessed])
            continue
        rows.append({'label': _evidence(key, source, 'printed_row_label'), 'values': witnessed})
    if unit_seen and len({r['label']['text'] for r in rows}) >= 2:
        return rows, anchors


_GLOSSARY = re.compile(r'definitions?|glossary(?: of terms)?|释义|釋義|术语和定义|術語和定義', re.I)
_GLOSSARY_BASIS = 'printed_glossary_heading_and_repeated_term_leaders'


def _printed_definitions(cells, source, heading):
    """Read a titled glossary whose repeated dot leaders join terms and definitions in the same rows."""
    if (not heading or heading.get('kind') != 'heading' or not heading.get('source', {}).get('path')
            or not _GLOSSARY.fullmatch(heading.get('text', '').strip())):
        return None
    if len(cells) < 4 or len(cells) % 2:
        return None
    pairs = list(zip(cells[::2], cells[1::2], strict=True))
    if any(label['row'] != value['row'] or (label['col'], value['col']) != (0, 1)
           or any(c.get('row_span', 1) != 1 or c.get('col_span', 1) != 1 or
                  _column_role(c) or _group_role(c) or not _text(c).strip() for c in (label, value))
           for label, value in pairs):
        return None
    leader = re.compile(r'\s+(?:\.[ \t]*){3,}\s*$')
    if sum(bool(leader.search(label['text'])) for label, _ in pairs) < 2:
        return None
    facts, relations, terms = [], [], []
    for label, value in pairs:
        raw = label['text']
        marker = leader.search(raw)
        name = (raw[:marker.start()] if marker else raw).strip()
        if not name:
            return None
        term = _evidence(label, source, 'field_label')
        data = _evidence(value, source, 'data_value')
        start = len(raw) - len(raw.lstrip())
        label_source = {**term['source'], 'text_span': [start, start + len(name)]}
        terms.append(term)
        facts.append({'id': f'definition:{data["id"]}', 'attribute': name, 'attribute_source': label_source,
            'subject': '', 'value': value['text'].strip(), 'role': 'metric', 'qualifiers': {},
            'source': data['source'], 'data_evidence': data, 'header_evidence': [term], 'row_evidence': [term],
            'row_path': [name], 'column_path': [], 'record_id': f'{source["path"]}::row:{label["row"]}',
            'role_basis': _GLOSSARY_BASIS,
            'record_evidence': {'heading_text': heading['text'], 'heading_source': heading['source'],
                                'term_source': label_source, 'definition_source': data['source']}})
        relations.append({'type': 'matrix_header_binding', 'source': term['source'], 'target': data['source'],
                          'endpoint': {'subject': '', 'attribute': name, 'identity_facets': {}}, 'evidence': term})
    return {'facts': facts, 'relations': relations, 'roles': terms, 'complete': True,
            'role_basis': _GLOSSARY_BASIS}


def validate_definition_records(graph):
    """Recover every titled glossary row from original cell text and the adjacent syntax heading."""
    syntax = graph.get('syntax', [])
    actual = [f for f in graph.get('business', []) if f.get('role_basis') == _GLOSSARY_BASIS]
    pairs = [(heading, table) for heading, table in zip(syntax, syntax[1:])
             if heading.get('kind') == 'heading' and table.get('kind') == 'table'
             and table.get('scope', [])[-1:] == [heading['text']]
             and heading['source'].get('page') == table['source'].get('page')
             and _GLOSSARY.fullmatch(heading['text'].strip())]
    expected = []
    for heading, table in pairs:
        origin = table['source']
        cells = []
        for cell in graph.get('text_projection', {}).get('source_cells', []):
            src = cell['source']
            if any(src.get(key) != origin.get(key) for key in ('path', 'block', 'page', 'lines', 'block_lines')):
                continue
            cells.append({**cell.get('native_declarations', {}), 'id': src.get('cell'), 'native_path': src.get('native_path'),
                          'row': src['row'], 'col': src['col'], 'row_span': cell['row_span'], 'col_span': cell['col_span'],
                          'text': cell['text']})
        parsed = _printed_definitions(sorted(cells, key=lambda c: (c['row'], c['col'])), origin, heading)
        if parsed:
            expected.extend(parsed['facts'])
    keys = ('attribute', 'value', 'source', 'record_id', 'attribute_source', 'record_evidence')
    if [[f.get(k) for k in keys] for f in actual] != [[f.get(k) for k in keys] for f in expected]:
        raise ValueError('glossary field differs from its printed term, definition or table scope')


def read_matrix(cells: list[dict[str, Any]], *, source: dict[str, Any],
                context: tuple[dict[str, Any], ...] | list[dict[str, Any]] = (),
                heading: dict[str, Any] | None = None, candidate_row_units: bool = False,
                printed_participants: bool = False) -> dict[str, Any]:
    """Read one physical candidate matrix, never join another table or fill a gap."""
    result: dict[str, Any] = {"facts": [], "relations": [], "issues": [], "blockers": [], "roles": [], "unresolved_cells": [],
                              "pending_requirements": [], "complete": False,
                              "source": copy.deepcopy(source), "reader": "candidate_matrix_evidence"}

    def block(reason: str, *, category: str = "software_unsupported",
              affected_data_sources: list[dict[str, Any]] | None = None,
              header_ids: list[str] | None = None, **detail: Any) -> dict[str, Any]:
        if category not in {"software_unsupported", "candidate_ambiguity", "unadjudicated_extra_content"}:
            raise ValueError("unknown matrix issue category")
        if affected_data_sources is None:
            affected_data_sources = [{**source, "cell": c.get("id", c.get("native_path")),
                                      "row": c.get("_original_position", c).get("row"),
                                      "col": c.get("_original_position", c).get("col")}
                                     for c in cells if isinstance(c, dict)]
        if header_ids is None:
            header_ids = [c.get("id") for c in cells if isinstance(c, dict) and any(
                c.get(key) for key in ("is_column_header", "column_header", "native_header_tag"))]
        issue = {"id": f"matrix-issue:{len(result['issues'])}", "category": category,
                 "reason": reason, "source": copy.deepcopy(source),
                 "affected_data_sources": copy.deepcopy(affected_data_sources),
                 "header_ids": list(header_ids), **detail}
        result["issues"].append(issue)
        if category == "software_unsupported":
            result["blockers"].append(issue)
        return issue

    if not cells:
        block("matrix_has_no_readable_cells")
        return result
    if any(not isinstance(cell, dict) for cell in cells):
        block("matrix_cell_is_not_an_object")
        return result
    if any(type(cell.get(key)) is not int or cell[key] < 0 for cell in cells for key in ("row", "col")):
        block("matrix_cell_position_unavailable")
        return result
    if not any("_original_position" in cell for cell in cells):
        transposed = _declared_transpose(cells)
        if transposed is not None:
            result = read_matrix(transposed, source=source, context=context, candidate_row_units=candidate_row_units,
                                 printed_participants=printed_participants)
            result["orientation"] = "explicit_transposed_group_item_schema"
            return result
    ordered = sorted(copy.deepcopy(cells), key=lambda c: (c.get("row", -1), c.get("col", -1)))
    occupied = {}
    for index, cell in enumerate(ordered):
        if cell.get("text") is not None and not isinstance(cell["text"], str):
            block("matrix_nonliteral_cell_text", cell=cell.get("id"))
            return result
        if any(type(cell.get(key)) is not int or cell[key] < 0 for key in ("row", "col")):
            block("matrix_cell_position_unavailable", cell=cell.get("id"))
            return result
        for key in ("row_span", "col_span"):
            if type(cell.get(key, 1)) is not int or not 1 <= cell.get(key, 1) <= 2000:
                block("matrix_cell_span_invalid", cell=cell.get("id"))
                return result
        if len(occupied) + cell.get("row_span", 1) * cell.get("col_span", 1) > 200_000:
            block("matrix_grid_exceeds_reader_budget", cell=cell.get("id"))
            return result
        for row in range(cell["row"], cell["row"] + cell.get("row_span", 1)):
            for col in range(cell["col"], cell["col"] + cell.get("col_span", 1)):
                if (row, col) in occupied:
                    block("matrix_cells_overlap", cells=[occupied[row, col], cell.get("id")])
                    return result
                occupied[row, col] = cell.get("id", index)
        if cell.get("native_header_role_conflict"):
            block("matrix_explicit_roles_conflict", cell=cell.get("id"))
    ids = defaultdict(list)
    # HTML's th is an explicit header declaration even without scope/thead.
    # A leading contiguous all-header band supplies the column direction;
    # td-only rows do not acquire this role from their position.
    leading_headers = True
    for row_number in sorted({c["row"] for c in ordered}):
        band = [c for c in ordered if c["row"] == row_number and _text(c)]
        if leading_headers and band and all(
                _column_role(c) or ((c.get("native_header_tag") or c.get("native_tag") == "th") and not _row_role(c))
                for c in band):
            for header in band:
                if not _row_role(header):
                    header["is_column_header"] = True
                    header["header_role_evidence"] = "native_th_in_leading_header_band"
        else:
            leading_headers = False
    for cell in ordered:
        if cell.get("native_id"):
            ids[str(cell["native_id"])].append(cell)
    if any(len(matches) != 1 for matches in ids.values()):
        block("matrix_duplicate_native_ids", ids=[key for key, values in ids.items() if len(values) != 1])
        return result
    printed = _printed_definitions(ordered, source, heading)
    if printed:
        result.update(printed)
        return result
    columns = [c for c in ordered if _column_role(c)]
    rows = [c for c in ordered if _row_role(c) and not _group_role(c)]
    groups = [c for c in ordered if _group_role(c) and _text(c)]
    role_basis = "explicit_candidate_header_declarations"
    if (not any(c.get('native_attributes', {}).get('headers') for c in ordered)
            and (unknown := _unlabelled_quantitative_columns(ordered, source))):
        local_rows, section = unknown
        values = [item for row in local_rows for item in row['values']]
        result['roles'] = [*section, *(row['label'] for row in local_rows)]
        result['unresolved_cells'] = values
        block('named_rows_without_printed_column_selectors', category='candidate_ambiguity',
              affected_data_sources=[item['source'] for item in values],
              binding_scope={'rows': local_rows, 'section': section, 'column_selectors': []})
        result.update(complete=True, has_candidate_ambiguity=True, role_basis='named_measurements_without_column_selectors')
        return result
    contacts, contact_labels, contact_headers, contact_extras = _contact_band(ordered)
    listing, unbound_listing = {}, []
    if contact_headers:
        first = contact_headers[0]['row']
        listing, unbound_listing = _printed_listing_pairs(ordered, first)
        # Earlier physical bands can be standalone listing fields, even when
        # an exporter marks their cells as part of a single column-header band.
        columns = [c for c in columns if c['row'] >= first]
        columns.extend(c for c in contact_headers if c not in columns)
    for extra in contact_extras:
        data = _evidence(extra, source, 'unbound_contact_fragment')
        result['unresolved_cells'].append(data)
        block('contact_value_outside_printed_office_columns', category='candidate_ambiguity', cell=data['id'],
              affected_data_sources=[data['source']], header_ids=[h['id'] for h in contact_headers],
              binding_scope={'offices':[_evidence(h,source,'office') for h in contact_headers[1:]], 'unbound':data})
    dated_corner = _dated_unit_corner(ordered, source, allow_printed_label=candidate_row_units)
    if dated_corner:
        if not columns or all(c in dated_corner.headers for c in columns):
            columns = dated_corner.headers
            rows.extend(c for c in dated_corner.row_labels if c not in rows)
            role_basis = ("printed_unit_corner_period_columns_and_repeated_named_measurements" if dated_corner.unit
                          else "printed_period_columns_and_repeated_named_measurements")
        else:
            dated_corner = None
    if not columns:
        columns, rows, groups, inferred = _untyped_schema(ordered)
        if inferred is None:
            result["unresolved_cells"] = [_evidence(c, source, "unresolved_role") for c in ordered]
            block("matrix_data_roles_unproven", unresolved_cell_ids=[c.get("id") for c in ordered])
            return result
        role_basis = inferred
    subtotal_groups = {}
    if candidate_row_units and dated_corner:
        from .financial_group_context import financial_statement_kind

        if financial_statement_kind(heading) == "position":
            subtotal_groups = _closed_subtotal_groups(ordered, dated_corner, source)
    if columns:
        top = min(c['row'] for c in columns)
        for corner in ordered:
            if (corner['row'] == top and corner['col'] == 0 and corner not in columns and PROPERTY.fullmatch(_text(corner))
                    and corner.get('row_span', 1) == corner.get('col_span', 1) == 1 and
                    len({_text(k) for k in rows if k['col'] == corner['col'] and k['row'] > top and _text(k)}) >= 2):
                columns.append(corner)
                break
    rows.extend(c for c in contact_labels if c not in rows)
    column_ids = {id(c) for c in columns}
    row_ids = {id(c) for c in rows}
    group_ids = {id(c) for c in groups}
    group_rows = {c["row"] for c in groups}
    section_rows = {row for row in group_rows if not any(c["row"] == row and _text(c)
        and id(c) not in group_ids and not _column_role(c) for c in ordered)}
    header_bottom = max(c["row"] + c.get("row_span", 1) for c in columns)
    result["role_basis"] = role_basis
    result["roles"] = [_evidence(c, source, "column_header") for c in columns]
    result["roles"].extend(_evidence(c, source, "row_header") for c in rows)
    result["roles"].extend(_evidence(c, source, "row_group") for c in groups)
    role_ids = column_ids | row_ids | group_ids
    listing_cells = set(listing) | {id(c) for c in listing.values()}
    for band in unbound_listing:
        key = _evidence(band[0], source, 'printed_field_label')
        pieces = [_evidence(c, source, 'unbound_field_fragment') for c in band[1:]]
        result['roles'].append(key)
        result['unresolved_cells'].extend(pieces)
        listing_cells.update(id(c) for c in band)
        block('printed_form_field_without_a_unique_adjacent_value', category='candidate_ambiguity',
              header_ids=[key['id']], affected_data_sources=[item['source'] for item in pieces] or [key['source']],
              binding_scope={'label':key, 'fragments':pieces})
    # On multi-level native column bands a row axis can also print its name
    # in the same column as the independently declared row keys below it.
    top = min(c['row'] for c in columns)
    for col in {r['col'] for r in rows}:
        keys = [c for c in ordered if c['row'] >= header_bottom and c['col']==col]
        axis = [c for c in ordered if top <= c['row'] < header_bottom and c['col']==col and id(c) not in role_ids]
        if (header_bottom-top >= 2 and len(keys) >= 2 and all(_row_role(c) for c in keys)
                and len(axis)==header_bottom-top and len({_text(c) for c in axis})==1 and _text(axis[0])
                and all(c.get('col_span',1)==c.get('row_span',1)==1 for c in axis)
                and all(any(h['col']>col and h['row']==c['row'] and _column_role(h) for h in columns) for c in axis)):
            result['roles'].extend(_evidence(c,source,'row_axis_label') for c in axis)
            role_ids.update(id(c) for c in axis)
    opaque_prefix = [c for c in ordered if c["row"] < header_bottom and id(c) not in role_ids | listing_cells and _text(c)]
    if listing:
        result['roles'].extend(_evidence(c, source, 'field_label') for c in listing.values())
    if opaque_prefix:
        result["unresolved_cells"].extend(_evidence(c, source, "unresolved_prefix_role") for c in opaque_prefix)
        numeric_prefix = all(NUMBER.fullmatch(_text(c)) for c in opaque_prefix)
        block("matrix_prefix_roles_unproven", category="unadjudicated_extra_content" if numeric_prefix else "software_unsupported",
              affected_data_sources=[_evidence(c, source, "unbound_prefix_value")["source"] for c in opaque_prefix],
              header_ids=[c.get("id") for c in columns],
              unresolved_cell_ids=[c.get("id") for c in opaque_prefix],
              binding_scope={"role_basis": role_basis, "named_record_sources": [_evidence(c, source, "row_header")["source"] for c in rows],
                             "observation": "prefix_has_no_record_binding"})
    properties = [c for c in columns if PROPERTY.fullmatch(_text(c))]
    value_headers = [c for c in columns if VALUE.fullmatch(_text(c))]
    vertical = len(properties) == len(value_headers) == 1 and len(columns) == 2
    field_headers = [c for c in columns if c not in properties]
    dated_headers = [c for c in field_headers if _printed_qualifiers(_text(c))[0].get('period')
                     and not _printed_qualifiers(_text(c))[1]]
    key_cells = [c for c in ordered if len(properties) == 1 and c['col'] == properties[0]['col']
                 and c['row'] >= header_bottom and c not in columns]
    declared_row_headers = bool(key_cells) and all(_row_role(c) or c.get('native_header_tag')
                                                   or c.get('native_tag') == 'th' for c in key_cells)
    # A declared Metric axis still names the row when independent labelled
    # fields share the band with years. Do not give these fields a year.
    simple_band = (len({c['row'] for c in columns}) == 1
                   and all(_text(c) and c.get('row_span', 1) == c.get('col_span', 1) == 1 for c in columns)
                   and len({_text(c).casefold() for c in columns}) == len(columns))
    mixed_band = simple_band and (len(dated_headers) >= 2 or dated_headers and declared_row_headers)
    # Even a damaged column label can coexist with a clearly declared
    # property axis. Keep its literal as a field name, without repairing a year.
    named_axis = (simple_band and len(properties) == 1 and all(_column_role(c) for c in columns)
                  and len(field_headers) >= 2 and len({_text(c) for c in key_cells if _text(c)
                           and not read_measurement_literal(_text(c))['matched']
                           and c.get('row_span', 1) == c.get('col_span', 1) == 1}) >= 2)
    annual_axis = (len(properties) == 1 and not value_headers and (named_axis or mixed_band
                   or dated_headers and len(dated_headers) == len(field_headers)))
    if annual_axis:
        rows.extend(cell for cell in key_cells if cell not in rows)
        row_ids.update(id(cell) for cell in key_cells)
        result["roles"].extend(_evidence(cell, source, "row_header") for cell in key_cells)
    if vertical:
        for key_cell in ordered:
            if key_cell["col"] == properties[0]["col"] and key_cell["row"] >= header_bottom:
                qualifier = bool(QUALIFIER.fullmatch(_text(key_cell)))
                result["roles"].append(_evidence(key_cell, source, "qualifier_label" if qualifier else "row_header"))
                if qualifier:
                    literals = [c for c in ordered if c["row"] == key_cell["row"] and c["col"] == value_headers[0]["col"]]
                    result["roles"].extend(_evidence(c, source, "qualifier_value") for c in literals)
    def is_identity(label):
        return IDENTITY.fullmatch(label) or printed_participants and participant_header(label)

    identity_headers = [c for c in columns if is_identity(_text(c))]
    facet_headers = [c for c in columns if FACET.fullmatch(_text(c))]
    record_headers = [c for c in columns if RECORD.fullmatch(_text(c))]
    group_headers = [c for c in columns if GROUP_HEADER.fullmatch(_text(c))]
    qualifier_headers = [c for c in columns if QUALIFIER.fullmatch(_text(c))]
    explicit_years = list(dict.fromkeys(m[1] + (m[2] or "年") for c in columns for m in YEAR.finditer(_text(c))))
    contexts = []
    for item in context:
        if not isinstance(item, dict) or not isinstance(item.get("source"), dict):
            block("matrix_context_has_no_candidate_source")
            continue
        if item.get("qualifier") in {"unit", "currency"}:
            q, conflicts = {item["qualifier"]: item["text"]}, []
        else:
            q, _, conflicts = _printed_qualifiers(item.get("text", ""))
        if conflicts:
            block("matrix_context_qualifier_conflict", conflicts=conflicts)
        contexts.append((q, item))
    # A labelled category column supplies both its own printed field and the
    # position of the other fields in that record. Qualifiers stay local.
    position_headers = [h for h in columns if record_key_label(_text(h)) and h.get('col_span', 1) == 1]
    positions = {}
    if len(position_headers) == 1 and not identity_headers and not record_headers and not vertical:
        header = position_headers[0]
        for c in ordered:
            if (c['row'] < header_bottom or c['row'] in section_rows or c['col'] != header['col']
                    or c.get('row_span', 1) != 1 or c.get('col_span', 1) != 1 or id(c) in group_ids):
                continue
            axis = grid_record_axis(_evidence(header, source, 'column_header'), _evidence(c, source, 'row_header'), '')
            if axis:
                positions[c['row']] = (c, axis)
    position_ids = {id(c) for c, _ in positions.values()}
    data_cells = [c for c in ordered if id(c) not in column_ids | group_ids and (id(c) not in row_ids or id(c) in position_ids)
                  and c["row"] >= header_bottom and c["row"] not in section_rows]
    data_cells.extend(c for c in ordered if id(c) in listing)
    for cell in data_cells:
        listing_key = listing.get(id(cell))
        contact = contacts.get(id(cell))
        if (contact_headers and not contact and (not _text(cell) or cell in contact_extras) and cell['row'] in {c['row'] for c in contact_labels}
                and not any(_covers(c, cell['col']) for c in contact_headers)):
            continue  # All populated office fields have their own printed columns.
        record_anchor = None
        vertical_facets = []
        local_issues = []
        ambiguous_qualifiers = {}
        unit_components = []
        if not contact and any(_covers(header, cell["col"]) for header in [*record_headers, *group_headers, *qualifier_headers]):
            continue
        # An identity/facet column is an actual named record field. It is not
        # a second arbitrary label for another column's numerical value.
        own_rows = [r for r in rows if r["row"] <= cell["row"] < r["row"] + r.get("row_span", 1)]
        own_rows.sort(key=lambda c: c["col"])
        explicit = str(cell.get("native_attributes", {}).get("headers", "")).split()
        if explicit:
            if any(key not in ids for key in explicit):
                block("matrix_header_reference_unavailable", cell=cell.get("id"), references=explicit)
                continue
            selected = [ids[key][0] for key in explicit]
            if any(c not in columns and c not in rows and c not in groups for c in selected):
                block("matrix_reference_target_not_a_header", cell=cell.get("id"), references=explicit)
                continue
            own_rows = [r for r in selected if r in rows] or own_rows
            headers = [h for h in selected if h in columns]
            # Explicit leaf references retain their own declared ancestor
            # bands, including after a deliberate column-reference change.
            leaves = list(headers)
            headers.extend(h for h in columns if h not in headers and any(
                h["row"] < leaf["row"] and h["col"] <= leaf["col"]
                and leaf["col"] + leaf.get("col_span", 1) <= h["col"] + h.get("col_span", 1)
                for leaf in leaves))
        else:
            headers = [h for h in columns if h["row"] < cell["row"] and _covers(h, cell["col"])]
        headers.sort(key=lambda c: (c["row"], c["col"]))
        record_axis = None
        position_key = id(cell) in position_ids
        if position_key:
            own_rows = [r for r in own_rows if r is not cell]
        elif cell['row'] in positions:
            key_cell, axis = positions[cell['row']]
            if not own_rows and not explicit:
                own_rows = [key_cell]
            if any(r is key_cell for r in own_rows):
                record_axis = axis
        if vertical:
            if cell["col"] != value_headers[0]["col"]:
                continue
            own_rows = [c for c in ordered if c["row"] == cell["row"] and c["col"] == properties[0]["col"]]
            headers = []
            if len(own_rows) == 1 and QUALIFIER.fullmatch(_text(own_rows[0])):
                continue
        if listing_key:
            headers = [listing_key]
        if not headers and not vertical:
            if _text(cell):
                block("matrix_value_column_role_unavailable", cell=cell.get("id"))
            continue
        identity_values = [(h, occupied.get((cell["row"], h["col"]))) for h in identity_headers]
        identity_cells = [c for h, _ in identity_values for c in ordered
                          if c["row"] <= cell["row"] < c["row"] + c.get("row_span", 1)
                          and c["col"] == h["col"] and c not in columns]
        if not own_rows:
            own_rows = [c for header in record_headers for c in ordered if c["row"] == cell["row"]
                        and c["col"] == header["col"] and c not in columns]
        if listing_key:
            own_rows, identity_cells = [listing_key], []
        if contact:
            office, field = contact
            own_rows, headers, identity_cells = [office], [field], []
        unread_dates = _unread_date_axis(headers)
        if unread_dates:
            data_evidence = _evidence(cell, source, "data_value")
            header_evidence = [_evidence(header, source, "unresolved_period_axis") for header in unread_dates]
            issue = block("matrix_date_period_axis_unsupported", layers=["L", "B"],
                          affected_data_sources=[data_evidence["source"]],
                          header_ids=[header.get("id") for header in unread_dates],
                          cell=cell.get("id"), header_evidence=copy.deepcopy(header_evidence))
            local_issues.append(issue)
            result["pending_requirements"].append({
                "reason": issue["reason"], "category": "software_unsupported", "layers": ["L", "B"],
                "source": copy.deepcopy(data_evidence["source"]), "text": cell.get("text", ""),
                "data_evidence": copy.deepcopy(data_evidence), "header_evidence": header_evidence,
                "affected_data_sources": copy.deepcopy(issue["affected_data_sources"]),
                "header_ids": list(issue["header_ids"]),
            })
            for header in unread_dates:
                if not any(entry.get("id") == header.get("id") for entry in result["unresolved_cells"]):
                    result["unresolved_cells"].append(_evidence(header, source, "unresolved_period_axis"))
        q, labels, evidence = {}, [], []
        for header in headers:
            found, label, conflicts = _printed_qualifiers(_text(header))
            if dated_corner and header in dated_corner.headers and header['col'] in dated_corner.invalid_dates:
                found, label = {'period': dated_corner.invalid_dates[header['col']]}, ''
            if conflicts:
                unit_alternatives = list(dict.fromkeys(UNIT.findall(_text(header))))
                currency_alternatives = list(dict.fromkeys(CURRENCY.findall(_text(header))))
                alternatives = {key: values for key, values in (("unit", unit_alternatives), ("currency", currency_alternatives)) if len(values) > 1}
                issue = block("matrix_header_qualifier_ambiguous", category="candidate_ambiguity",
                    affected_data_sources=[_evidence(cell, source, "data_value")["source"]],
                    header_ids=[header.get("id")], cell=cell.get("id"), header=header.get("id"),
                    conflicts=conflicts, alternatives=alternatives,
                    observation="multiple_printed_qualifiers_have_no_independent_column_assignment")
                local_issues.append(issue)
                ambiguous_qualifiers.update(alternatives)
                if not any(e.get("id") == header.get("id") for e in result["unresolved_cells"]):
                    result["unresolved_cells"].append(_evidence(header, source, "ambiguous_qualifier"))
            for key, value in found.items():
                if key == "unit":
                    unit_components.append({"literal": value, "source": _evidence(header, source, "unit_declaration")["source"]})
                if key == "unit" and key in q and (composed := _compose_unit(q[key], value)):
                    q[key] = composed
                    continue
                if key in q and q[key] != value:
                    block("matrix_conflicting_header_qualifiers", cell=cell.get("id"), key=key, values=[q[key], value])
                q[key] = value
            if label:
                labels.append(label)
            evidence.append(_evidence(header, source, "column_header"))
        field_units = [header for header in headers
                       if (printed := _printed_qualifiers(_text(header)))[0].get("unit") and printed[1]]
        header_unit = q.get("unit") if field_units else None
        applied_context = {}
        for defaults, item in (() if contact or listing_key else contexts):
            for key, value in defaults.items():
                if (printed_participants and (key == "currency" or key == "unit" and unit_kind(value) == "money")
                        and not (measurement_kind(labels) == "money" or any(is_amount_role(label) for label in labels))):
                    continue
                if dated_corner and dated_corner.unit and cell["col"] in dated_corner.period_columns and key in {"unit", "currency"}:
                    continue
                if key == "unit" and key in q and (composed := _compose_unit(q[key], value)):
                    q[key] = composed
                    unit_components.append({"literal": value, "source": item["source"]})
                    evidence.append({"text": item.get("text", ""), "source": item["source"], "role": "printed_context"})
                    continue
                if key not in q:
                    q[key] = value
                    evidence.append({"text": item.get("text", ""), "source": item["source"], "role": "printed_context"})
                    if item.get("qualifier") == key:
                        applied_context[key] = item
        for header in (() if contact or listing_key else qualifier_headers):
            literals = [c for c in ordered if c["row"] == cell["row"] and c["col"] == header["col"] and c not in columns]
            if len(literals) == 1 and _text(literals[0]):
                dimension = _qualifier_key(_text(header))
                proof = {**_evidence(literals[0], source, "record_qualifier"), "qualifier": dimension}
                if dimension == "unit" and header_unit:
                    proof.update(status="not_applied", application="field_explicit_unit_takes_precedence_over_record_default")
                else:
                    q[dimension] = _text(literals[0])
                evidence.append(proof)
        group = [g for g in groups if g["row"] <= cell["row"] < g["row"] + g.get("row_span", 1)]
        if not group:
            preceding = [g for g in groups if g["row"] < cell["row"]]
            group = [max(preceding, key=lambda g: g["row"])] if preceding else []
        if contact or listing_key:
            group = []
        row_labels = [_text(c) for c in own_rows if _text(c)]
        attribute = " / ".join(labels)
        subject = " / ".join(_text(c) for c in identity_cells) or " / ".join(row_labels)
        role = "metric"
        if listing_key:
            subject, record_anchor = '', listing_key
        if contact and re.fullmatch(r'姓\s*名|name', _text(field), re.I):
            attribute, subject = _text(office), ""
            record_anchor = office
        if not labels and row_labels:
            # A matrix of only periods/units declares row metrics, rather
            # than entities with a fictional empty property.
            attribute, subject = " / ".join(row_labels), ""
        if vertical:
            attribute, subject = " / ".join(row_labels), ""
            name_keys = [c for c in ordered if c["col"] == properties[0]["col"] and IDENTITY.fullmatch(_text(c))
                         and c["row"] < cell["row"] and c not in columns]
            current_name = max(name_keys, key=lambda c: c["row"]) if name_keys else None
            next_names = [c for c in ordered if c["col"] == properties[0]["col"] and IDENTITY.fullmatch(_text(c))
                          and c["row"] > (current_name["row"] if current_name else cell["row"]) and c not in columns]
            limit = min((c["row"] for c in next_names), default=float("inf"))
            start = current_name["row"] if current_name else cell["row"]
            all_names = [c for c in ordered if c["col"] == properties[0]["col"] and IDENTITY.fullmatch(_text(c)) and c not in columns]
            if not all_names:
                start, limit = header_bottom, float("inf")
            if IDENTITY.fullmatch(attribute):
                start = cell["row"]
                limit = min((c["row"] for c in next_names if c["row"] > start), default=float("inf"))
                record_anchor = own_rows[0] if own_rows else None
            elif current_name:
                record_anchor = current_name
            if current_name:
                names = [c for c in ordered if c["row"] == current_name["row"] and c["col"] == value_headers[0]["col"]]
                if len(names) == 1:
                    subject = _text(names[0])
                    identity_cells = [*identity_cells, names[0]]
            for key_cell in ordered:
                global_prefix = bool(all_names and key_cell["row"] < min(c["row"] for c in all_names))
                if key_cell["col"] == properties[0]["col"] and (start <= key_cell["row"] < limit or global_prefix) and QUALIFIER.fullmatch(_text(key_cell)):
                    literals = [c for c in ordered if c["row"] == key_cell["row"] and c["col"] == value_headers[0]["col"]]
                    if len(literals) == 1:
                        dimension = _qualifier_key(_text(key_cell))
                        q[dimension] = _text(literals[0])
                        evidence.append({**_evidence(literals[0], source, "record_qualifier"), "qualifier": dimension})
                if key_cell["col"] == properties[0]["col"] and start <= key_cell["row"] < limit and FACET.fullmatch(_text(key_cell)):
                    literals = [c for c in ordered if c["row"] == key_cell["row"] and c["col"] == value_headers[0]["col"]]
                    if len(literals) == 1:
                        vertical_facets.append((_text(key_cell), literals[0]))
        if not attribute:
            key_axis = dated_corner.axis if dated_corner else properties[0] if annual_axis else None
            keys = [k for k in ordered if key_axis and k["row"] == cell["row"] and k["col"] == key_axis["col"]
                    and k.get("col_span", 1) == k.get("row_span", 1) == 1]
            if (len(keys) == 1 and not _text(keys[0]) and not explicit and not identity_cells
                    and not row_labels and q.get("period") and not ambiguous_qualifiers
                    and all(not _text(c) or (c['col'] in dated_corner.period_columns if dated_corner
                                             else any(h['col'] == c['col'] for h in dated_headers))
                            for c in ordered if c['row'] == cell['row'])
                    and (read_measurement_literal(_text(cell))["matched"] or re.fullmatch(r'[,，.。…()（）+−–—-]+', _text(cell))
                         and any(c['row'] == cell['row'] and c is not cell and read_measurement_literal(_text(c))['matched']
                                 for c in ordered))):
                data = _evidence(cell, source, "unbound_record_value")
                empty = _evidence(keys[0], source, "empty_row_label")
                block("matrix_printed_row_label_empty", category="candidate_ambiguity", cell=cell.get("id"),
                      affected_data_sources=[data["source"]], header_ids=[h.get("id") for h in headers],
                      binding_scope={"blank_label": empty, "period": q["period"], "period_headers": evidence,
                                     "group_sources": [_evidence(g, source, "row_group") for g in group]})
                result["unresolved_cells"].append(data)
            elif (key_axis and not _text(cell) and dated_corner and cell["col"] in dated_corner.period_columns):
                result["unresolved_cells"].append(_evidence(cell, source, "unbound_empty_slot"))
            else:
                block("matrix_metric_or_record_role_unavailable", cell=cell.get("id"))
            continue
        if is_identity(attribute):
            role, subject = "identity", ""
        elif FACET.fullmatch(attribute):
            role = "identity"
        if not vertical and (subject or identity_cells):
            record_anchor = (identity_cells or own_rows or [None])[0]
        if not position_key and not subject and not own_rows and not identity_cells and len(data_cells) > 1 and not is_identity(attribute):
            # A plain column schema can be one anonymous record, but multiple
            # anonymous rows need an independently named record role.
            row_numbers = {c["row"] for c in data_cells}
            if len(row_numbers) > 1:
                if not _text(cell):
                    result["unresolved_cells"].append(_evidence(cell, source, "unbound_empty_slot"))
                    continue
                named_rows = [c["row"] for c in rows if _text(c)]
                row_atoms = [_text(c) for c in ordered if c["row"] == cell["row"] and c not in columns and _text(c)]
                extra_prefix = bool(named_rows and cell["row"] < min(named_rows)
                                    and row_atoms and all(NUMBER.fullmatch(atom) for atom in row_atoms))
                block("matrix_record_identity_unavailable",
                      category="unadjudicated_extra_content" if extra_prefix else "software_unsupported",
                      affected_data_sources=[_evidence(cell, source, "unbound_record_value")["source"]],
                      header_ids=[c.get("id") for c in headers], cell=cell.get("id"),
                      binding_scope={"role_basis": role_basis, "named_record_sources": [_evidence(c, source, "row_header")["source"] for c in rows],
                                     "observation": "prefix_has_no_record_binding" if extra_prefix else "record_identity_not_established"})
                result["unresolved_cells"].append(_evidence(cell, source, "unresolved_record_value"))
                continue
        value = _text(cell)
        record_units = [proof for proof in evidence if proof.get("role") == "record_qualifier" and proof.get("qualifier") == "unit"]
        if vertical and len(own_rows) == 1:
            declared = read_measurement_label(attribute, _evidence(own_rows[0], source, "unit_declaration")["source"])
            if declared["matched"]:
                attribute, q["unit"] = declared["label"], declared["unit"]
                if declared["currency"]:
                    q["currency"] = declared["currency"]
                field_units.append(own_rows[0])
                for proof in record_units:
                    proof.update(status="not_applied", application="field_explicit_unit_takes_precedence_over_record_default")
        unit_level = "header_explicit" if field_units else "record_explicit" if record_units else "caption_shared"
        row_declaration = None
        if (candidate_row_units and dated_corner and len(own_rows) == 1 and not labels
                and role == "metric" and not q.get("unit") and not q.get("currency")):
            row_origin = _evidence(own_rows[0], source, "unit_declaration")["source"]
            printed_row = read_measurement_label(own_rows[0]["text"], row_origin)
            if printed_row["matched"] and not printed_row.get("conflicts"):
                row_declaration = printed_row
                attribute = printed_row["label"]
                q["unit"] = printed_row["unit"]
                if printed_row["currency"]:
                    q["currency"] = printed_row["currency"]
                unit_level = "row_explicit"
        value_position = cell.get("_original_position", cell)
        value_source = {**source, "cell": cell.get("id", cell.get("native_path")),
                        "native_path": cell.get("native_path"), "row": value_position["row"], "col": value_position["col"]}
        raw_measurement = cell.get("text", "")
        if not isinstance(raw_measurement, str):
            raw_measurement = value
        printed_value = read_measurement_literal(raw_measurement, value_source) if role != "identity" else None
        numeric_slot = NUMBER.fullmatch(value) or candidate_row_units and printed_value and printed_value["matched"]
        if q.get("unit") and (role == "identity" or unit_level == "caption_shared" and
                               (not numeric_slot or not unit_applicable(q["unit"], [attribute], [subject]))):
            q.pop("unit")
        if printed_value and not printed_value["matched"] and (missing := re.fullmatch(r"\s*([—–-])\s*(.+?)\s*", raw_measurement)):
            parent_span = value_source.get("text_span")
            offset = parent_span[0] if isinstance(parent_span, (list, tuple)) and len(parent_span) == 2 and type(parent_span[0]) is int else 0
            printed_unit = read_unit_token(missing[2], {**value_source, "text_span": [offset + missing.start(2), offset + missing.end(2)]})
            if printed_unit["matched"]:
                printed_value.update(matched=True, value=missing[1], value_span=list(missing.span(1)), unit=printed_unit["unit"], currency=printed_unit["currency"])
                for key in ("unit", "currency"):
                    printed_value[key + "_span"] = [missing.start(2) + a for a in printed_unit[key + "_span"]] if printed_unit[key + "_span"] else None
                printed_value["sources"] = {"value": {**value_source, "text_span": [offset + missing.start(1), offset + missing.end(1)]}, **printed_unit["sources"]}
        if printed_value and printed_value["matched"]:
            value = printed_value["value"]
        corner_unit = None
        if (dated_corner and dated_corner.unit and cell["col"] in dated_corner.period_columns and role == "metric" and own_rows
                and not q.get("unit") and not q.get("currency") and not ambiguous_qualifiers
                and printed_value and printed_value["matched"] and not printed_value["unit"]
                and unit_applicable(dated_corner.unit["unit"], [attribute], [subject])):
            corner_unit = dated_corner.unit
            q["unit"] = corner_unit["unit"]
            if corner_unit["currency"]:
                q["currency"] = corner_unit["currency"]
            unit_level = "table_corner"
            evidence.append(_evidence(dated_corner.axis, source, "unit_declaration"))
        if printed_value and printed_value["matched"] and printed_value["unit"]:
            q["unit"] = printed_value["unit"]
            unit_level = "field_inline"
            printed_currency = printed_value["currency"]
            if printed_currency:
                q["currency"] = printed_currency
        if q.get("unit") in {"%", "‰"} and q.get("currency"):
            q["column_currency"] = q.pop("currency")
        relative = [proof for h in headers if (proof := printed_comparison_basis(_text(h), _evidence(h, source, 'column_header')['source']))]
        comparison = relative[0] if len(relative) == 1 and relative[0]['text'] in attribute else None
        if comparison:
            q['comparison_basis'] = comparison['text']
        if (re.search(r"同比|\byoy\b|year.over.year", attribute, re.I)
                and (not comparison or comparison['text'] in {'本年同比', '本年度同比'})):
            if len(explicit_years) == 2 and int(explicit_years[0][:4]) - int(explicit_years[1][:4]) == 1:
                # Interpretation of the explicitly printed YoY relation and
                # its two consecutive periods, never a calculation of values.
                q["from_period"], q["to_period"] = explicit_years[1], explicit_years[0]
                evidence.extend(_evidence(h, source, "comparison_period") for h in columns if YEAR.search(_text(h))
                                and h not in headers)
                period_nodes = [h for h in columns if _printed_qualifiers(_text(h))[0].get("period") in explicit_years]
                basis_sets = []
                basis_sources = []
                for period_node in period_nodes:
                    ancestors = [h for h in columns if h["row"] < period_node["row"]
                                 and h["col"] <= period_node["col"]
                                 and period_node["col"] + period_node.get("col_span", 1) <= h["col"] + h.get("col_span", 1)]
                    declared = [(h, _printed_qualifiers(_text(h))[0].get("period_basis")) for h in [period_node, *ancestors]]
                    basis_sets.append({basis for _, basis in declared if basis})
                    basis_sources.extend(h for h, basis in declared if basis)
                common_basis = set.intersection(*basis_sets) if basis_sets else set()
                if len(common_basis) == 1 and "period_basis" not in q:
                    q["period_basis"] = next(iter(common_basis))
                    for basis_node in basis_sources:
                        if not any(item.get("id") == basis_node.get("id") for item in evidence):
                            evidence.append(_evidence(basis_node, source, "comparison_period_basis"))
            elif not comparison:
                block("matrix_yoy_period_relation_unavailable", cell=cell.get("id"), periods=explicit_years)
        facets = {"group": _text(group[0]).rstrip(":：")} if group else {}
        facet_sources = []
        for header in group_headers:
            printed = [c for c in ordered if c["row"] == cell["row"] and c["col"] == header["col"] and c not in columns]
            if len(printed) == 1 and _text(printed[0]):
                facets["group"] = _text(printed[0])
                facet_sources.append(_evidence(printed[0], source, "row_group_value"))
        if role != "identity":
            for header in facet_headers:
                printed = [c for c in ordered if c["row"] == cell["row"] and c["col"] == header["col"] and c not in columns]
                if len(printed) == 1:
                    facets[_text(header)] = _text(printed[0])
                    facet_sources.append(_evidence(printed[0], source, "identity_facet"))
            for key, printed in vertical_facets:
                facets[key] = _text(printed)
                facet_sources.append(_evidence(printed, source, "identity_facet"))
        row_evidence = [_evidence(r, source, "row_header") for r in own_rows]
        row_evidence.extend(_evidence(g, source, "row_group") for g in group)
        row_evidence.extend(_evidence(c, source, "identity_value") for c in identity_cells)
        row_evidence.extend(facet_sources)
        closed_groups = subtotal_groups.get(cell["row"])
        if closed_groups and role == "metric" and cell["col"] in dated_corner.period_columns and not facet_sources and (
                not group or len(group) == 1 and _text(group[0]) == closed_groups[0]["text"].strip()):
            facets = {**facets, "group": [e["text"].strip().rstrip(":：") for e in closed_groups]}
            row_evidence = [e for e in row_evidence if e["role"] != "row_group"] + list(closed_groups)
        position = cell.get("_original_position", cell)
        table_key = f"{source.get('path')}:{source.get('block', source.get('lines', []))}"
        record_key = record_anchor.get("id", record_anchor.get("native_path")) if record_anchor else "anonymous"
        fact = {"id": f"matrix:{len(result['facts'])}", "subject": subject, "attribute": attribute,
                "value": value, "raw_value": cell.get("text", ""), "role": role, "qualifiers": q,
                "qualifier_provenance": {"unit": {"level": unit_level, "text": q["unit"],
                    "sources": copy.deepcopy([_evidence(h, source, "unit_declaration") for h in field_units]
                                             if field_units else record_units)}}
                if q.get("unit") else {},
                "record_id": f"{table_key}::record:{record_key}",
                "issue_ids": [issue["id"] for issue in local_issues],
                "ambiguous_qualifiers": ambiguous_qualifiers,
                "qualifier_compositions": {"unit": {"value": q["unit"], "components": unit_components}}
                if len(unit_components) > 1 and q.get("unit") and any(CURRENCY.fullmatch(c["literal"]) for c in unit_components)
                and any(SCALE.fullmatch(c["literal"]) for c in unit_components) else {},
                "source": {**source, "cell": cell.get("id", cell.get("native_path")), "native_path": cell.get("native_path"),
                           "row": position["row"], "col": position["col"]},
                "header_evidence": evidence, "row_evidence": row_evidence,
                "data_evidence": _evidence(cell, source, "data_value"),
                "identity_facets": facets, "row_path": row_labels,
                "column_path": [_text(h) for h in headers], "role_basis": role_basis}
        fact["qualifier_sources"] = {}
        for key, proof in applied_context.items():
            if q.get(key) == proof["text"]:
                fact["qualifier_sources"][key] = proof["source"]
                fact["qualifier_provenance"][key] = {k: proof[k] for k in ("source", "text", "level")}
        if row_declaration:
            fact["attribute_source"] = row_declaration["sources"]["label"]
            for key in ("unit", "currency"):
                if key in row_declaration["sources"] and key in q and q[key] == row_declaration[key]:
                    origin = row_declaration["sources"][key]
                    fact["qualifier_provenance"][key] = {"text": q[key], "source": origin, "level": "row_explicit"}
                    fact["qualifier_sources"][key] = origin
        if corner_unit:
            fact["qualifier_sources"].update(copy.deepcopy(corner_unit["sources"]))
            for key in ("unit", "currency"):
                if key in corner_unit["sources"]:
                    fact["qualifier_provenance"][key] = {"level": unit_level, "text": q[key],
                        "source": copy.deepcopy(corner_unit["sources"][key])}
        if record_axis:
            fact['record_axis'] = copy.deepcopy(record_axis)
        if comparison:
            fact['qualifier_sources']['comparison_basis'] = comparison['source']
        for header in headers:
            header_origin = _evidence(header, source, "column_header")["source"]
            if dated_corner and header in dated_corner.headers and header['col'] in dated_corner.period_columns:
                raw_header = header.get('text', '')
                local = _printed_qualifiers(raw_header)[0]
                for key in ('unit', 'currency'):
                    literal = local.get(key)
                    if literal and q.get(key) == literal and raw_header.count(literal) == 1:
                        a = raw_header.index(literal) + header_origin.get('text_span', [0])[0]
                        cut = {**header_origin, 'text_span': [a, a + len(literal)]}
                        fact['qualifier_sources'][key] = cut
                        fact['qualifier_provenance'][key] = {'level': 'header_explicit', 'text': literal, 'source': cut}
            period = read_period_label(header.get("text", ""), header_origin, in_cell=True)
            if dated_corner and header in dated_corner.headers and header['col'] in dated_corner.invalid_dates:
                raw = header['text']
                start = len(raw) - len(raw.lstrip())
                literal = dated_corner.invalid_dates[header['col']]
                origin = {**header_origin, 'text_span': [start, start + len(literal)]}
                fact['qualifier_sources']['period'] = origin
                fact['qualifier_provenance']['period'] = {'level': 'header_explicit', 'text': literal,
                                                          'source': origin, 'calendar_valid': False}
            if period["matched"]:
                for key, literal in period["qualifiers"].items():
                    if q.get(key) == literal:
                        fact["qualifier_sources"][key] = copy.deepcopy(period["qualifier_sources"][key])
                        fact["qualifier_provenance"].setdefault(key, {
                            "level": "header_explicit", "text": literal,
                            "source": copy.deepcopy(period["qualifier_sources"][key])})
        # Combined metric/year headers and comparison columns retain the
        # actual year token, rather than an unsourced normalized period.
        for header in evidence:
            header_origin, header_text = header["source"], header.get("text", "")
            locations = list(re.finditer(re.escape(attribute), header_text)) if attribute else []
            if len(locations) == 1 and "attribute_source" not in fact and header.get("role") in {"column_header", "row_header"}:
                match = locations[0]
                offset = header_origin.get("text_span", [0])[0]
                fact["attribute_source"] = {**copy.deepcopy(header_origin),
                    "text_span": [offset + match.start(), offset + match.end()]}
            for match in YEAR.finditer(header_text):
                period = match[1] + (match[2] or "年")
                for key in ("period", "from_period", "to_period"):
                    if q.get(key) != period or key in fact["qualifier_sources"]:
                        continue
                    if key != "period" and header.get("role") != "comparison_period":
                        continue
                    offset = header_origin.get("text_span", [0])[0]
                    fact["qualifier_sources"][key] = {**copy.deepcopy(header_origin),
                        "text_span": [offset + match.start(), offset + match.end()]}
            labelled = read_measurement_label(header_text, header_origin)
            if labelled["matched"]:
                for key in ("unit", "currency"):
                    if labelled[key] and q.get(key) == labelled[key] and key not in fact["qualifier_sources"]:
                        fact["qualifier_sources"][key] = copy.deepcopy(labelled["sources"][key])
        if printed_value and printed_value["matched"]:
            fact["value_source"] = {**copy.deepcopy(printed_value["sources"]["value"]),
                                    "cell_text_span": list(printed_value["value_span"])}
            fact["qualifier_sources"].update({key: {**copy.deepcopy(printed_value["sources"][key]),
                                               "cell_text_span": list(printed_value[key + "_span"])}
                                         for key in ("unit", "currency") if key in printed_value["sources"]})
        result["facts"].append(fact)
        for issue in local_issues:
            issue.setdefault("affected_fact_ids", []).append(fact["id"])
        for item in [*evidence, *row_evidence]:
            result["relations"].append({"type": "matrix_header_binding", "source": item["source"],
                "target": fact["source"], "endpoint": {"subject": subject, "attribute": attribute,
                                                       "identity_facets": facets}, "evidence": item})
    amount_records = {fact["record_id"] for fact in result["facts"] if is_amount_role(fact["attribute"])}
    for fact in result["facts"]:
        unit = fact["qualifiers"].get("unit")
        proof = fact.get("qualifier_provenance", {}).get("unit", {})
        if (unit and unit_kind(unit) == "money" and fact["record_id"] in amount_records
                and proof.get("level") == "record_explicit" and not unit_applicable(unit, [fact["attribute"]])):
            fact["qualifiers"].pop("unit")
            proof["application"] = "shared_amount_role_does_not_qualify_this_non_amount_field"
            proof["status"] = "not_applied"
    result["complete"] = not result["blockers"]
    result["has_candidate_ambiguity"] = any(issue["category"] == "candidate_ambiguity" for issue in result["issues"])
    return result
