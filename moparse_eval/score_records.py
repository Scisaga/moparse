"""Read comparable record columns from printed list and table syntax."""

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
from fractions import Fraction
from functools import lru_cache

from .lexical_content import nominal_metric_label
from .matrix_evidence import IDENTITY, participant_header
from .measurement_evidence import (
    _CURRENCY_TEXT,
    _MONEY_SCALE,
    _SCALE,
    adjacent_currency_key,
    read_measurement_literal,
    read_unit_token,
)
from .period_evidence import _MONTH_PATTERN, calendar_date
from .quantity import canonical_currency, exact_number, normalize_quantity, unit_key
from .record_ast import read_record_unit_declaration
from .score_document import HEADINGS, PAGE_BANDS, PAGE_BREAKS, Part, business_text, label_key
from .score_patterns import (
    card_count_label,
    paired_period,
    printed_change,
    printed_quantity,
    reporting_period,
)
from .series_requirements import _DATED_CHANGE, printed_comparison_basis

_COLON = re.compile(r"[:：]")
_SCOPE = re.compile(r"^(?:范围|範圍|Scope)\s*[:：]\s*(.+)$", re.I)
_UNIT = re.compile(r"(?:[(（]\s*)?(?:[单單]位|Units?)\s*[:：]\s*(.*?)\s*[)）]?$", re.I)
_ENGLISH_DATE = re.compile(rf"(?:\b|(?<=\bAt))(?:{_MONTH_PATTERN}\s+\d{{1,2}}\s*,\s*|\d{{1,2}}\s*{_MONTH_PATTERN}\s*)"
                           rf"(?:19|20)\d{{2}}\b", re.I)
_AXIS = re.compile(r"(?<!\d)(?:截至\s*)?(?:\bTotal\s+|Q[1-4]\s*)?(?:19|20)\d{2}"
                   r"(?:\s*年(?:\s*\d{1,2}\s*月?\s*[-–至]\s*\d{1,2}\s*月|"
                   r"\s*\d{1,2}\s*月\s*\d{1,2}\s*日|度)?)?(?!\d)", re.I)
_RATIO = re.compile(r"增减|增減|变动|變動|同比|环比|環比|change|\bvs\b|[占佔]比|%", re.I)
_SHARE_OF_TOTAL = re.compile(r"[占佔][^：:，,；;。%()（）]{0,40}(?:[总總][^：:，,；;。%()（）]{0,26})比重")
_NAMED_PERCENT = re.compile(r"\s*[(（]\s*(?P<symbol>[%％])\s*[)）]\s*$")
_ACCOUNTING_RATE = re.compile(r"(?:\((\d+(?:\.\d+)?)([%‰])\)|（(\d+(?:\.\d+)?)([%‰])）)")
_TOTAL = re.compile(r"(?:合[计計]|[总總][计計]|total)", re.I)
_TRAILING_NUMBER = re.compile(r"(?P<value>\(?[+\-−]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?[%‰]?\)?)\s*[。.]?$")
_PERIOD_BASIS = re.compile(r"(?:截至|截止)[\d年月日\s]+止(?:年度|期間|期间)|\b(?:year|period) ended(?:\s+\d{1,2}\s+\w+)?", re.I)
_AS_OF_DATE = re.compile(r"(截至|截止|於|于)\s*(?:19|20)\d{2}\s*年\s*(\d{1,2}\s*月\s*\d{1,2}\s*日)")
_PHYSICAL_VOLUME = rf"{_SCALE}?(?:立方英尺|立方米)"
_UNIT_WORDS = re.compile(
    rf"(?:(?:{_CURRENCY_TEXT})?\s*{_SCALE}?元\s*/\s*(?:{_PHYSICAL_VOLUME}|{_SCALE}?(?:噸|吨|桶|股))|"
    rf"{_PHYSICAL_VOLUME}|{_SCALE}(?:{_CURRENCY_TEXT})|"
    rf"(?:US|HK)\$\s*m|[$€£](?:\s+in\s+(?:thousands?|millions?|billions?)|\s*(?:mn|bn|m|k))?|"
    rf"(?:{_CURRENCY_TEXT})\s*(?:[百千億亿萬万]*元|{_MONEY_SCALE})?|"
    rf"{_SCALE}?元|%|‰)", re.I,
)
_NOTES = re.compile(r"^(?:附[注註]|notes?)\s*[:：]?\s*([\w.,、－–-]*)$", re.I)
_ROW_ROLE = re.compile(r"^(?:[项目項目指标指標名称名稱]+|(?:主要)?[会會][计計](?:[数据數據指标指標]+)|"
                       r"[\u3400-\u9fff]{0,6}品[类類]|Metrics?|Description|Items?)$", re.I)
_SPLIT_LABEL = re.compile(r"^([^:：\n。！？.!?]{1,75})[:：]\s*$")
_DIRECTION = re.compile(r"^\s*(?:(?P<increase>上升|增加|增[长長]|提高|\bup\b)|"
                        r"(?P<decrease>下降|[减減]少|降低|\bdown\b))\s*", re.I)
_PROSE_COMPARISON = re.compile(r"[，,]\s*(?:比|[较較]|同比|compared\b|versus\b|vs\b)", re.I)
_PRICE_COLUMN = re.compile(r"[價价]格|[單单][價价]|\bprice\b", re.I)
_PER_SHARE = re.compile(r"每股|\bper (?:diluted |basic )?share\b", re.I)
_EXCEPT_PER_SHARE = re.compile(r"\s*[(（]\s*([$€£]\s+in\s+(?:thousands?|millions?|billions?))\s*,\s*except per share data\s*[)）]\s*", re.I)
_TABLE_PERCENT = re.compile(r"\bfollowing table\b[^.!?]{0,175}\bexpressed as a percentage of\b", re.I)
_SPAN_CHANGE = re.compile(r"同比|year.?(?:on|over).?year|^\s*Change\s*$", re.I)
_GROUP_CHANGE = re.compile(r"[变變]化率|rate of change", re.I)
_NAMED_AMOUNT = re.compile(r"金[额額]|(?:[线線][上下]|市[场場])?份[额額]|排名|rank(?:ing)?", re.I)
_SERIALIZED_GROUP = re.compile(r"(?P<group>[^/：:\n]{1,100})\s*[:：]\s+/\s+(?P<name>.+)")
_PRINTED_PAGE_NUMBER = re.compile(r"[0-9]{1,4}")
_REPEATED_BAND = re.compile(r"[a-z\u3400-\u9fff ]{3,38}", re.I)
_PARTY_KEY = re.compile(r"[关關][联聯]方|[贷貸]款方|存款方|授信方")
_TABLE_ORDINAL = re.compile(r"(?:\d+|[一二三四五六七八九十]+)[、.．]\s*([^。！？；:：\n]{2,65})")
_APPLICABILITY_LINE = re.compile(r"(?:\s*[√☑□☐✓✔]\s*(?:不)?适用\s*){2,4}")
_RELATIVE_BALANCE = re.compile(r"(?P<period>期初|期末|本期)(?:合[计計])?(?:[余餘][额額]|[发發]生[额額]|存入金[额額]|取出金[额額])")
_NAMED_GRID_AMOUNT = re.compile(r"[\u3400-\u9fff ]{1,48}(?:金[额額]|限[额額])")
_YEAR = re.compile(r"(?:19|20)\d{2}(?:\s*年度?)?")
_CATEGORY = re.compile(r"(?:category|group|[類类][別别]|[組组][別别])", re.I)
_ROW_KEY = re.compile(r"(?:full name|name|姓名|名稱|名称)", re.I)
_INDEXED_ID = re.compile(r"(?P<index>\d+)[.、]?\s+[A-Za-z\u3400-\u9fff]\S*")
_BILINGUAL_YEAR = re.compile(r"\s*((?:19|20)\d{2})\s*[/／]?\s*([零〇一二三四五六七八九]{4})年")
_CJK_YEAR_DIGITS = str.maketrans("零〇一二三四五六七八九", "00123456789")
_RESTATEMENT = re.compile(r"\(\s*Restated\s*\)\s*[(（]\s*[經经]重述\s*[）)]", re.I)
_NON_MONEY_ROW = re.compile(r"[(（]\s*(?:days?|times|日|倍)\s*[）)]", re.I)
_ROW_SCALE = re.compile(rf"[(（]\s*(?P<scale>{_SCALE})\s*[)）]\s*$")
_CAPTION_SIDE = re.compile(r"[左上下右][图圖]|(?:left|right|top|bottom) (?:image|figure|photo)", re.I)


@dataclass(frozen=True)
class PrintedField:
    label: str
    period: str | None
    column: str
    value: str
    unit: str
    currency: str | None
    source: dict
    label_source: dict
    unit_source: dict | None
    headers: tuple[Part, ...] = ()
    direction: str | None = None
    column_currency: str | None = None
    literal_span: tuple[int, int] | None = None
    value_prefix: Part | None = None
    comparison_context: tuple[Part, Part] | None = None
    currency_source: dict | None = None

    @property
    def axis(self):
        if self.period:
            return "period", calendar_date(self.period) or label_key(self.period), label_key(self.column)
        if share := _share_label(self.label):
            return "share", None, label_key(share)
        if _RATIO.search(self.label):
            return "change", None, ""
        return "field", None, label_key(self.label)


@dataclass(frozen=True)
class PrintedRecord:
    name: str
    part: Part
    scopes: tuple[str, ...]
    fields: tuple[PrintedField, ...]
    table_caption: Part | None = None
    orientation: str = "row"
    section: Part | None = None
    translated_label: Part | None = None
    key_header: Part | None = None
    body_start: int | None = None


def same_column(expected, actual):
    """A named currency column is an axis even when its data is a ratio."""
    return expected.axis == actual.axis and (not expected.column_currency or
        expected.column_currency == (actual.column_currency or actual.currency))


def record_field_options(expected, actual):
    for wanted in expected.fields:
        yield wanted, tuple(field for field in actual.fields if same_column(wanted, field))


def matched_record_fields(expected, actual):
    for wanted, possible in record_field_options(expected, actual):
        yield wanted, possible[0] if len(possible) == 1 else None


def _share_label(label):
    stripped = _NAMED_PERCENT.sub("", label)
    return stripped if _SHARE_OF_TOTAL.fullmatch(stripped) else None


def _named_numeric_slot(label):
    return bool(_NAMED_AMOUNT.fullmatch(label) or _share_label(label))


def _unit(text):
    match = _UNIT_WORDS.search(text)
    if not match:
        return "", None
    value = match[0].strip()
    probe = read_unit_token(value)
    currency = probe.get("currency") or probe.get("currency_symbol")
    if not currency and (symbol := re.search(r"[$€£]", value)):
        currency = symbol[0]
    if value.startswith("HK$"):
        currency = "HKD"
    if value.startswith("US$"):
        currency = "USD"
    return value, canonical_currency(currency)


def _origin(part, start=None, end=None):
    source = dict(part.source)
    if start is not None:
        source["text_span"] = [start, end]
    return source


def _period_match(label):
    if matched := _ENGLISH_DATE.search(label):
        if calendar_date(re.sub(r",\s*", ", ", matched[0])):
            return matched
    matched = _AXIS.search(label)
    if matched and (not re.search(r"[a-z]", label[:matched.start()], re.I)
                    or re.fullmatch(r"(?:FY|Fiscal(?: Year)?)\s*", label[:matched.start()], re.I)):
        return matched
    return None


@lru_cache(maxsize=4096)
def _axis(label):
    normalized = business_text(label.replace(r"\n", "\n"))
    if pair := paired_period(normalized):
        return " / ".join(pair), ""
    period = None
    for piece in reversed(normalized.split(" / ")):
        if match := _period_match(piece):
            period = match[0].replace("截至", "").strip()
            if _YEAR.fullmatch(period):
                period = period[:4]
            elif _ENGLISH_DATE.fullmatch(period):
                period = re.sub(r",\s*", ", ", period)
            break
    column = re.search(r"(?:[境海][内內外]审计|[境海][内內外]審計|audited|unaudited)", normalized)
    return period, column[0].replace("審計", "审计").replace("內", "内") if column else ""


def _make_field(label, value, source, label_source, explicit_unit="", unit_source=None, *, headers=(), literal_span=None):
    direction = _DIRECTION.match(value)
    cut = source
    if direction:
        start = source.get("text_span", [0])[0]
        cut = {**source, "text_span": [start + direction.end(), start + len(value)]}
    measure_text = value[direction.end():] if direction else value
    if literal_span or label == "definition":
        measure_text = measure_text.rstrip().removesuffix("。").removesuffix(".")
    measurement = read_measurement_literal(measure_text, cut)
    period, column = _axis(label)
    column_unit, column_currency = _unit(label)
    # A named rate's own printed unit takes precedence over the row's amount unit.
    if column_unit in {"%", "‰"}:
        unit, currency, unit_source = column_unit, None, label_source
    else:
        unit, currency = _unit(explicit_unit) if explicit_unit else (column_unit, column_currency)
    if unit and unit_source is None:
        unit_source = label_source
    if measurement["matched"]:
        value = measurement["value"]
        printed = measurement.get("unit") or ""
        # A symbol printed beside a value and the table's explicit scale can
        # both be evidence for that amount. An independently printed unit wins.
        if printed and not (printed in {"$", "€", "£"} and unit.startswith(printed + " in ")):
            unit, unit_source = printed, measurement["sources"].get("unit")
        currency = (None if printed in {"%", "‰"} else
                    measurement.get("currency") or measurement.get("currency_symbol") or currency)
    elif (rate := _ACCOUNTING_RATE.fullmatch(measure_text)) and printed_comparison_basis(label, label_source):
        number, symbol = (1, 2) if rate[1] is not None else (3, 4)
        value = f"({rate[number]})"
        start = source.get("text_span", [0])[0] + rate.start(symbol)
        unit, unit_source, currency = rate[symbol], {**source, "text_span": [start, start + 1]}, None
    if period and _RATIO.search(label) and not unit:
        unit, unit_source = "%", label_source
    return PrintedField(label, period, column, value, unit, currency, source, label_source, unit_source,
                        tuple(headers), direction.lastgroup if direction and measurement["matched"] else None,
                        column_currency if period else None, literal_span)


def _pieces(text):
    depth = 0
    start = 0
    for stop, value in enumerate(text):
        if value in "（(":
            depth += 1
        elif value in "）)" and depth:
            depth -= 1
        elif value in "；;" and not depth:
            yield start, stop
            start = stop + 1
    yield start, len(text)


def _row_label(text):
    for suffix in (re.search(r"[(（]([^）)]*?)[）)]\s*$", text), re.search(r"\s+/\s+([^/]+)$", text)):
        if suffix and read_unit_token(suffix[1])["matched"]:
            return text[:suffix.start()].strip(" -·：:"), suffix
    note = re.search(r"[(（]([^）)]*?)[）)]\s*$", text)
    return (text[:note.start()] if note and _NOTES.fullmatch(note[1]) else text).strip(" -·：:"), None


def _name(text):
    return _row_label(text)[0]


def list_record(part):
    """The label, any printed scope and each value retain separate positions."""
    if part.role in {"heading", "footer", "page_footer", "number", "page_number"} or part.table:
        return None
    raw = part.text
    bounds = list(_pieces(raw))
    scopes = list(part.headings + part.parents)
    if prefix := _SCOPE.fullmatch(raw[bounds[0][0]:bounds[0][1]].strip()):
        scopes.append(prefix[1])
        bounds.pop(0)
    if not bounds:
        return None
    lo, hi = bounds.pop(0)
    first = raw[lo:hi].strip()
    body_start = raw.find(first, lo, hi) if prefix and first else None
    name, inherited_unit, section = first, "", None
    first_colon = _COLON.search(first)
    if not first_colon and _period_match(first) and _PROSE_COMPARISON.search(first):
        return None
    if first_colon:
        label, first_value = first[:first_colon.start()].strip(), first[first_colon.end():].strip()
        if not label or len(label) > 100:
            return None
        name, inherited_unit = label, _unit(label)[0]
        if _ROW_ROLE.fullmatch(label) and first_value:
            name = first_value
            if split := _SERIALIZED_GROUP.fullmatch(name):
                origin = raw.find(first_value, lo + first_colon.end(), hi)
                group = split["group"]
                section = replace(part, text=group, source=_origin(part, origin, origin + len(group)))
                scopes.append(group)
                name = split["name"]
        elif other := _COLON.search(first_value):
            first_start = raw.find(first_value, lo, hi)
            if (_AXIS.search(first_value[:other.start()]) or _period_match(first_value[:other.start()])
                    or _RATIO.search(first_value[:other.start()]) or _named_numeric_slot(first_value[:other.start()].strip())):
                bounds.insert(0, (first_start, hi))
        elif bounds and (_AXIS.match(first_value) or _period_match(first_value) or _RATIO.search(first_value)):
            bounds.insert(0, (raw.find(first_value, lo, hi), hi))
        elif bounds and (amount := _TRAILING_NUMBER.search(first_value)) and _named_numeric_slot(first_value[:amount.start()].strip()):
            bounds.insert(0, (raw.find(first_value, lo, hi), hi))
        elif not bounds and first_value:
            value_offset = raw.find(first_value, lo, hi)
            label_offset = raw.find(label, lo, hi)
            value_source = _origin(part, value_offset, value_offset + len(first_value))
            label_source = _origin(part, label_offset, label_offset + len(label))
            if part.parents and _AXIS.match(business_text(label)) and read_measurement_literal(first_value)["matched"]:
                field = _make_field(label, first_value, value_source, label_source,
                                    literal_span=(label_offset, value_offset + len(first_value)))
                return PrintedRecord(_name(part.parents[-1]), part, tuple(scopes), (field,))
            return PrintedRecord(_name(label), part, tuple(scopes), (
                _make_field("definition", first_value, value_source, label_source),
            ))
    if not name or len(name) > 120 or not bounds:
        return None
    row_name, row_unit = _row_label(name)
    row_unit_source = None
    if row_unit and (start := raw.find(name, lo, hi)) >= 0:
        inherited_unit = row_unit[1]
        row_unit_source = _origin(part, start + row_unit.start(1), start + row_unit.end(1))
    fields = []
    for lo, hi in bounds:
        piece = raw[lo:hi]
        if _NOTES.fullmatch(piece.strip()):
            continue
        colon = _COLON.search(piece)
        if not colon:
            amount = _TRAILING_NUMBER.search(piece)
            if not amount:
                continue
            label = piece[:amount.start()].strip()
            if not (_AXIS.search(label) or _period_match(label) or _RATIO.search(label) or _named_numeric_slot(label)):
                continue
            tail, offset = amount["value"], amount.start()
        else:
            label = piece[:colon.start()].strip()
            tail, offset = piece[colon.end():].strip(" \n。"), colon.end()
        if not tail or len(label) > 112:
            continue
        unit_src = row_unit_source
        own_unit = _UNIT.search(tail)
        if own_unit:
            first_offset = raw.find(tail, lo + offset, hi)
            unit_src = _origin(part, first_offset + own_unit.start(1), first_offset + own_unit.end(1))
            tail = tail[:own_unit.start()].strip()
        label_start = raw.find(label, lo, hi)
        value_start = raw.find(tail, lo + offset, hi)
        fields.append(_make_field(label, tail, _origin(part, value_start, value_start + len(tail)),
                                  _origin(part, label_start, label_start + len(label)),
                                  own_unit[1] if own_unit else inherited_unit, unit_src,
                                  literal_span=(label_start, hi)))
    if first_colon and first_value and fields:
        identifier = first_value.rstrip("：:。")
        identity = _INDEXED_ID.match(fields[0].value) if _CATEGORY.fullmatch(row_name) else None
        if identity or _ROW_KEY.fullmatch(row_name):
            label_start = raw.find(first)
            value_start = raw.find(first_value, label_start + first_colon.end())
            source = _origin(part, value_start, value_start + len(identifier))
            key_label = _origin(part, label_start, label_start + first_colon.start())
            key = _make_field("Category" if identity else row_name, identifier, source, key_label)
            return PrintedRecord(identity["index"] if identity else identifier, part, tuple(scopes),
                                (key, *fields), orientation="indexed_row")
    return PrintedRecord(row_name, part, tuple(scopes), tuple(fields), section=section, body_start=body_start) if fields else None


def _table_unit(first, document):
    if first.position == 0:
        return "", None
    prior = document.parts[first.position - 1]
    if prior.table or first.source.get("page") != prior.source.get("page") or first.headings != prior.headings:
        return "", None
    declared = read_record_unit_declaration(prior.text, prior.source)
    if declared and not declared["labels"]:
        unit = declared["roles"]["unit"]
        return unit["text"], unit["source"]
    if _TABLE_PERCENT.search(prior.text):
        return "%", prior.source
    return "", None


def _table_currency_declarations(document):
    """Bind a printed unit and currency to the contiguous table group it introduces."""
    declarations = {}
    active = None
    for part in document.parts:
        if not part.table:
            active = None
            if (key := adjacent_currency_key(part.text)) is not None:
                unit = read_record_unit_declaration(part.text[:key], part.source)
                currency = _COLON.search(part.text, key)
                lo = currency.end()
                value = part.text[lo:].strip().rstrip("。.")
                start = part.text.index(value, lo)
                if unit and unit["roles"].get("unit") and value:
                    active = (part, unit["roles"]["unit"], value, _origin(part, start, start + len(value)))
            continue
        if active and (part.headings, part.source.get("page")) == (
                active[0].headings, active[0].source.get("page")):
            declarations[part.table] = active[1:]
    return declarations


def _scoped_changes(fields):
    """Bind comparison columns where parallel metric bands print the same pattern."""
    axes = {}
    for index in range(2, len(fields)):
        first, second, change = fields[index - 2:index + 1]
        if not (first.period and second.period and first.period != second.period
                and _GROUP_CHANGE.fullmatch(_row_label(change.label.split(" / ")[-1])[0])):
            continue
        col = change.source["column"]
        if (first.source["column"], second.source["column"]) != (col - 2, col - 1):
            continue
        common = [h for h in first.headers if h in second.headers and h.source["column"] == col - 2]
        periods = [h for h in common if _PERIOD_BASIS.fullmatch(h.text.strip())]
        groups = [h for h in common if h not in periods and h.source["col_span"] in (2, 3)
                  and not _RATIO.search(h.text)]
        if len(periods) == len(groups) == 1 and all(h in common or h.source["column"] == col for h in change.headers):
            axes[index] = (groups[0], periods[0])
    if len({label_key(group.text) for group, _ in axes.values()}) < 2:
        return fields
    return [replace(field, comparison_context=axes[index]) if index in axes else field
            for index, field in enumerate(fields)]


def _bilingual_year_columns(cells, headers):
    """Check both printed spellings of the year at each physical column."""
    if len(cells) < 3 or cells[0].source["column"] != 1:
        return False
    years = {header.source["column"]: raw for band in headers for header in band
             if header.source["col_span"] == 1 and (raw := _BILINGUAL_YEAR.match(header.text))}
    dates = [years.get(cell.source["column"]) for cell in cells[1:]]
    return (all(date and date[1] == date[2].translate(_CJK_YEAR_DIGITS) for date in dates)
            and len({date[1] for date in dates}) == len(dates))


def _grid_column_label(part):
    return nominal_metric_label(part.text) or _NAMED_GRID_AMOUNT.fullmatch(part.text.strip())


def _named_grid_header(row):
    if len(row) < 4 or row[0].source["column"] != 0:
        return None
    label = row[0].text.strip()
    if not (IDENTITY.fullmatch(label) or participant_header(label) or _PARTY_KEY.fullmatch(label)):
        return None
    if all(_grid_column_label(cell) for cell in row[1:]):
        return row[0]


def _printed_table_section(first, document):
    for prior in reversed(document.parts[max(0, first.position - 4):first.position]):
        if prior.table or prior.source.get("page") != first.source.get("page"):
            break
        if (adjacent_currency_key(prior.text) is not None or read_record_unit_declaration(prior.text, prior.source)
                or _APPLICABILITY_LINE.fullmatch(prior.text)):
            continue
        if _TABLE_ORDINAL.fullmatch(prior.text.strip()):
            return prior
        break


def _declared_table_currency(unit, source, declaration):
    if declaration:
        return canonical_currency(declaration[1]), declaration[2]
    if unit and source:
        token = read_unit_token(unit, source)
        if token["currency"]:
            return canonical_currency(token["currency"]), token["sources"]["currency"]
    return None, None


def table_records(document):
    declarations = _table_currency_declarations(document)
    for table in document.tables.values():
        rows = table.rows
        headers, seen_values = [], False
        table_caption = None
        section, key_header, table_section = None, None, None
        first = next(iter(rows.values()))[0]
        default_unit, default_source = _table_unit(first, document)
        declaration = declarations.get(first.table)
        currency, currency_source = _declared_table_currency(default_unit, default_source, declaration)
        for _, row in sorted(rows.items()):
            name = row[0]
            labeled = name.source.get("column") == 0
            if name is first and (key_header := _named_grid_header(row)):
                headers.append(row)
                table_section = _printed_table_section(first, document)
                continue
            if key_header and name.row < key_header.row + key_header.source["row_span"]:
                if not labeled and all(any(h.source["column"] <= cell.source["column"]
                    and cell.source["column"] + cell.source["col_span"] <= h.source["column"] + h.source["col_span"]
                    for h in headers[0]) and _grid_column_label(cell) for cell in row):
                    headers.append(row)
                continue
            if (headers and len(row) == 1 and labeled and name.source["col_span"] > 1
                    and all(h.source["column"] + h.source["col_span"] <= name.source["col_span"]
                            for band in headers for h in band) and nominal_metric_label(name.text.rstrip(":"))):
                section = name
                continue
            next_cells = row[1:] if labeled else row
            header = next_cells and all(
                _axis(cell.text)[0] or (not _TRAILING_NUMBER.search(cell.text) and len(cell.text) <= 75)
                for cell in next_cells
            )
            dated = any(_axis(cell.text)[0] for cell in next_cells)
            column_band = not labeled and (headers or any(cell.source["col_span"] > 1 for cell in row))
            following = rows.get(name.row + 1, ())
            following_axes = [cell for cell in following if _axis(cell.text)[0]]
            rating_headers = not headers and labeled and len(following) == len(row) and len(row) > 2 and all(
                re.fullmatch(r"[●○◐]+", cell.text.strip()) for cell in following[1:])
            spanning_unit = next((cell for cell in next_cells
                if len(following_axes) >= 2 and _row_label(cell.text)[1] and all(
                    cell.source["column"] <= axis.source["column"] < cell.source["column"] + cell.source["col_span"]
                    for axis in following_axes)), None)
            if (header or rating_headers) and (dated or not seen_values and
                           (column_band or spanning_unit or rating_headers or _ROW_ROLE.fullmatch(name.text))):
                if dated and seen_values:
                    headers = []
                    table_caption = None
                    section = None
                printed_unit = re.sub(r"^in\s+", "", name.text.strip().strip("()（）").strip(), flags=re.I)
                if dated and labeled and read_unit_token(printed_unit)["matched"]:
                    default_unit = printed_unit
                    offset = name.text.find(printed_unit)
                    default_source = _origin(name, offset, offset + len(printed_unit))
                    currency, currency_source = _declared_table_currency(default_unit, default_source, declaration)
                if not headers and spanning_unit and spanning_unit.source["col_span"] > 1:
                    table_caption = spanning_unit
                headers.append(next_cells)
                continue
            if not labeled or not next_cells or len(name.text) > 140:
                continue
            row_name, row_unit = _row_label(name.text)
            translated_label = None
            translation = next_cells[0]
            if (re.search(r"[A-Za-z]", name.text) and not re.search(r"[\u3400-\u9fff]", name.text)
                    and re.search(r"[\u3400-\u9fff]", translation.text) and not re.search(r"[A-Za-z]", translation.text)
                    and _bilingual_year_columns(next_cells, headers)):
                translated_label = translation
                next_cells = next_cells[1:]
                if not row_unit:
                    row_name, row_unit = _row_label(row_name)
                row_name += " / " + _name(translation.text)
            local_non_money = (translated_label and _NON_MONEY_ROW.search(name.text)
                               and _NON_MONEY_ROW.search(translated_label.text))
            fields = []
            for cell in next_cells:
                col = cell.source["column"]
                covering = [h for band in headers for h in band
                            if h.source["column"] <= col < h.source["column"] + h.source["col_span"]
                            and (not key_header or col + cell.source["col_span"] <= h.source["column"] + h.source["col_span"])
                            and not (_EXCEPT_PER_SHARE.fullmatch(h.text) and _PER_SHARE.search(row_name))]
                if covering:
                    label = " / ".join(h.text for h in covering)
                    header_source = covering[-1].source
                elif len(next_cells) == 1:
                    label, header_source = "definition", name.source
                else:
                    continue
                inherited, unit_source = "", None
                for h in sorted(covering, key=lambda item: (item.source["col_span"], -item.row)):
                    if _unit(h.text)[0]:
                        inherited, unit_source = _unit(h.text)[0], h.source
                        break
                if row_unit and (translated_label or not unit_source) and not _PRICE_COLUMN.search(label):
                    inherited, unit_source = row_unit[1], _origin(name, *row_unit.span(1))
                elif local_non_money:
                    inherited, unit_source = "", None
                    label = _UNIT_WORDS.sub("", label)
                if not unit_source and not local_non_money and not _RATIO.search(label) and not _PER_SHARE.search(row_name):
                    inherited, unit_source = default_unit, default_source
                    if declaration and not unit_source:
                        inherited, unit_source = declaration[0]["text"], declaration[0]["source"]
                field = _make_field(label, cell.text, cell.source, header_source,
                                    inherited, unit_source, headers=covering)
                if (declaration and field.unit_source == declaration[0]["source"]
                        and not field.currency and exact_number(field.value) is not None):
                    field = replace(field, currency=canonical_currency(declaration[1]), currency_source=declaration[2])
                elif not field.column_currency or field.column_currency == currency:
                    field = _with_local_currency(field, currency, currency_source)
                fields.append(field)
            if fields:
                seen_values = True
                scopes = tuple(dict.fromkeys((*name.headings, *(part.text for part in (table_section, section) if part))))
                yield PrintedRecord(row_name, name, scopes, tuple(_scoped_changes(fields)), table_caption,
                                    section=section or table_section, translated_label=translated_label, key_header=key_header)


_RECORD_KEY_HEADER = re.compile(
    r"年[份度]|日[期子]|[类類][型别別]|[组組][别別]|[编編][号號]|序[号號]|[项項]目(?:名[称稱])?|"
    r"(?:承[诺諾]|[贷貸]款|交易|担保|擔保)(?:方|人|背景|[类類]型)|(?:交易|[关關][联聯])(?:对象|對象|方)|"
    r"year|period|date|category|type|name|counterparty|issuer|borrower|item|identifier", re.I)


def column_record_fields(document):
    """Expose the columns of a grid with printed record keys. Preserve explicit row spans."""
    for table in document.tables.values():
        rows = iter(sorted(table.rows.items()))
        _, first = next(rows)
        if (len(first) < 2 or not any(_RECORD_KEY_HEADER.fullmatch(business_text(c.text)) for c in first)
                or any(c.source["col_span"] != 1 or not c.text.strip() or len(c.text.strip()) > 65 for c in first)):
            continue
        headers = {c.source["column"]: c for c in first}
        if len({label_key(c.text) for c in first}) != len(first):
            continue
        ordinals = [col for col, c in headers.items() if re.fullmatch(r"序[号號]|[编編][号號]", c.text.strip())]
        parties = [col for col, c in headers.items() if participant_header(c.text) or _PARTY_KEY.fullmatch(c.text.strip())
                   or re.fullmatch(r"[认認][购購][方人]|受[让讓]方|出[让讓]方|[借贷貸]款人", c.text.strip())]
        active = {}
        for r, cells in rows:
            if any(c.source["col_span"] != 1 or c.source["column"] not in headers for c in cells):
                break
            active = {col: c for col, c in active.items() if c.row + c.source["row_span"] > r}
            active.update({c.source["column"]: c for c in cells})
            active.update({col: c for col, c in document.blank_table_cells.get((cells[0].table, r), {}).items()
                           if col in headers and col not in active})
            if not any(_RECORD_KEY_HEADER.fullmatch(business_text(headers[col].text)) for col in active):
                continue
            for col, cell in active.items():
                header = headers[col]
                field = {"attribute": header.text.strip(), "value": cell.text.strip(), "subject": "",
                         "scope": list(cell.headings), "source": cell.source, "attribute_source": header.source,
                         "qualifiers": {}, "record_group": "keyed_column_grid", "physical_record": (cell.table, r),
                         "record_id": f"{cell.table}:{r}", "role": "metric"}
                if cell.text == "":
                    field["explicit_empty_cell"] = True
                yield field
                unit = re.fullmatch(r"([^()（）]+?)[（(]([^()（）]+)[）)]\s*", header.text)
                if unit and (token := read_unit_token(unit[2])).get("matched"):
                    qualifiers = {"unit": unit[2]}
                    if currency := token.get("currency") or token.get("currency_symbol"):
                        qualifiers["currency"] = currency
                    field = {**field, "attribute": unit[1].strip(), "qualifiers": qualifiers,
                             "qualifier_sources": {k: _origin(header, *unit.span(2)) for k in qualifiers}}
                    yield field
                if len(ordinals) != 1 or len(parties) != 1 or col == ordinals[0]:
                    continue
                seq, name = active.get(ordinals[0]), active.get(parties[0])
                if not seq or not name or not re.fullmatch(r"\d+", seq.text.strip()) or not name.text.strip():
                    continue
                axes = [(headers[ordinals[0]], seq), (headers[parties[0]], name)]
                prefix = f"{axes[0][0].text.strip()}{seq.text.strip()}，{axes[1][0].text.strip()}"
                origins = [{"label": h.text.strip(), "value": v.text.strip(), "source": v.source, "label_source": h.source}
                           for h, v in axes]
                indexed = {**field, "record_group": "ordinal_grid", "row_identity": origins}
                if col == parties[0]:
                    yield {**indexed, "attribute": prefix}
                    continue
                owner = f"{prefix}：{name.text.strip()}"
                yield {**indexed, "identity_facets": {"list_parents": [owner]}}


def crossed_row_column_fields(document):
    """Read a matrix with an explicit blank corner, named columns and named rows."""
    for table_id, table in document.tables.items():
        columns = table.rows.get(0, ())
        if (len(columns) < 2 or 0 not in document.blank_table_cells.get((table_id, 0), {})
                or any(c.source["column"] != i or c.source["col_span"] != 1 or c.source["row_span"] != 1
                       or not re.search(r"[A-Za-z\u3400-\u9fff]", c.text) or len(c.text) > 65
                       for i, c in enumerate(columns, 1))
                or len({label_key(c.text) for c in columns}) != len(columns)):
            continue
        data = []
        for row, cells in sorted(table.rows.items()):
            if row == 0:
                continue
            name = cells[0]
            if (name.source["column"] != 0 or not re.search(r"[A-Za-z\u3400-\u9fff]", name.text)
                    or len(name.text) > 90 or any(c.source["row_span"] != 1 or c.source["col_span"] != 1
                                                  or c.source["column"] > len(columns) for c in cells)):
                break
            data.append((name, cells[1:]))
        if len({label_key(name.text) for name, cells in data if cells}) < 2:
            continue
        for name, values in data:
            for value in values:
                column = columns[value.source["column"] - 1]
                yield {"role": "metric", "record_group": "crossed_axes", "attribute": name.text.strip(),
                       "attribute_source": name.source, "subject": column.text.strip(), "subject_source": column.source,
                       "value": value.text.strip(), "source": value.source, "scope": list(value.headings),
                       "qualifiers": {}}


def serialized_dated_fields(document):
    """Decode a printed row key followed by caption/unit and dated amount paths."""
    section = re.compile(r"[^；;]+")
    named = re.compile(r"\s*([^：:；;]{1,45})[:：]\s*(.+?)[:：]?\s*$")
    dated = re.compile(r"\s*([^()（）/：:]{2,60})[（(]([^()（）]{1,32})[）)]\s*/\s*"
                       r"([於于]|截至)\s*((?:19|20)\d{2}年)(\d{1,2}月\d{1,2}日)\s*[:：]\s*"
                       r"([()（）+\-−\d,.]+)\s*[。.]?\s*$")
    for part in document.parts:
        if part.table or "/" not in part.text:
            continue
        pieces = list(section.finditer(part.text))
        if len(pieces) < 3:
            continue
        start = 1 if pieces[0][0].strip().startswith(("范围：", "範圍：")) else 0
        key = named.fullmatch(pieces[start][0])
        if not key:
            continue
        for piece in pieces[start + 1:]:
            match = dated.fullmatch(piece[0])
            if not match:
                continue
            cuts = {n: {**part.source, "text_span": [piece.start() + p for p in match.span(n)]}
                    for n in range(1, 7)}
            yield {"attribute": key[2].strip().rstrip(":："), "subject": "", "role": "metric",
                   "value": match[6].rstrip("."), "source": cuts[6],
                   "attribute_source": {**part.source, "text_span": [pieces[start].start() + p for p in key.span(2)]},
                   "scope": [*part.headings, match[1].strip()], "qualifiers": {"table_caption": match[1].strip(),
                       "unit": match[2], "period": match[4], "period_basis": match[3] + match[5]},
                   "qualifier_sources": {"table_caption": cuts[1], "unit": cuts[2], "period": cuts[4],
                                         "period_basis": [cuts[3], cuts[5]]}}


def _split_date_band(rows):
    year_tail = re.compile(r"^(.*?)([於于])((?:19|20)\d{2}年)$")
    named_unit = re.compile(r"([^（(）):：]+)[（(]([^()（）]{1,32})[）)]")
    day = re.compile(r"(?:0?[1-9]|1[0-2])月(?:0?[1-9]|[12][0-9]|3[01])日")
    first = [(cell, hit) for cell in rows[0][1] if cell.source["column"] > 0
             and (hit := year_tail.fullmatch(cell.text.strip()))]
    if len(first) < 2 or len({hit[3] for _, hit in first}) != len(first):
        return None
    prefix = "".join(hit[1] for _, hit in first)
    header = named_unit.fullmatch(prefix)
    dates = {cell.source["column"]: cell for cell in rows[1][1] if day.fullmatch(cell.text.strip())}
    if (prefix and not header) or any(cell.source["col_span"] != 1 or cell.source["column"] not in dates for cell, _ in first):
        return None
    band = {}
    sources = [cell.source for cell, _ in first]
    for cell, m in first:
        col = cell.source["column"]
        date = dates[col]
        full_date = m[3] + date.text.strip()
        if not calendar_date(full_date):
            return None
        qualifiers = {"period": m[3] if header else full_date,
                      "period_basis": m[2] + date.text.strip() if header else m[2]}
        origins = {"period": cell.source if header else [cell.source, date.source],
                   "period_basis": [cell.source, date.source] if header else cell.source}
        if header:
            qualifiers.update(table_caption=header[1].strip(), unit=header[2])
            origins.update(table_caption=sources, unit=sources)
        band[col] = qualifiers, origins
    for cell in rows[0][1]:
        col = cell.source["column"]
        if col in band or col == 0 or cell.source["col_span"] != 1:
            continue
        continuation = next((item for item in rows[1][1] if item.source["column"] == col
                             and item.source["col_span"] == 1), None)
        if continuation is None:
            continue
        whole = cell.text + continuation.text
        named_percent = _NAMED_PERCENT.search(whole)
        if named_percent and (comparison := printed_comparison_basis(whole, cell.source)):
            band[col] = ({"comparison_basis": comparison["text"], "unit": "%",
                          "comparison_axis": whole[:named_percent.start()]},
                         {"comparison_basis": [cell.source, continuation.source], "unit": continuation.source})
    return 2, band


def _split_fiscal_band(row):
    # Preserve each year's column. Both the date basis and the currency scale
    # must reconstruct as complete printed expressions in the original order.
    fragments = []
    for cell in row:
        match = re.fullmatch(r"(.*?)((?:19|20)\d{2}年)(.*)", cell.text)
        if match:
            if re.search(r"(?:19|20)\d{2}年", match[3]):
                return None
            fragments.append((cell, match))
    if len(fragments) < 2 or len({m[2] for _, m in fragments}) != len(fragments):
        return None
    cols = [cell.source["column"] for cell, _ in fragments]
    if cols[0] < 1 or cols != list(range(cols[0], cols[-1] + 1)) or any(c.source["col_span"] != 1 for c, _ in fragments):
        return None
    basis = "".join(m[1] for _, m in fragments)
    if not re.fullmatch(r"截至(?:0?[1-9]|1[0-2])月(?:0?[1-9]|[12]\d|3[01])日止(?:年度|[半全]年|季度)", basis):
        return None
    suffix = re.fullmatch(r"[（(]([^()（）]+)[）)]", "".join(m[3] for _, m in fragments))
    if not suffix:
        return None
    unit, currency = _unit(suffix[1])
    if not currency or unit != suffix[1]:
        return None
    basis_sources = [_origin(c, *m.span(1)) for c, m in fragments if m[1]]
    unit_sources = [_origin(c, *m.span(3)) for c, m in fragments if m[3]]
    band = {}
    for cell, m in fragments:
        qualifiers = {"period": m[2], "period_basis": basis, "unit": unit, "currency": currency}
        origins = {"period": _origin(cell, *m.span(2)), "period_basis": basis_sources,
                   "unit": unit_sources, "currency": unit_sources}
        band[cell.source["column"]] = qualifiers, origins
    measures = [c for c in row if c.source["column"] > 0]
    if len(fragments) == 2 and len(measures) == 3 and basis.endswith("年度"):
        change = measures[-1]
        suffix = _NAMED_PERCENT.search(change.text)
        if (suffix and _GROUP_CHANGE.fullmatch(change.text[:suffix.start()].strip())
                and change.source["column"] == cols[-1] + 1 and change.source["col_span"] == 1):
            band[change.source["column"]] = ({"period_basis": basis, "unit": "%"},
                                             {"period_basis": basis_sources, "unit": _origin(change, *suffix.span("symbol"))})
    return 1, band


_FISCAL_FIRST = re.compile(r"(?P<axis>.*?)(?P<date>截至\d{1,2}月\d{1,2}日?)(?P<year>(?:19|20)\d{2}年)(?P<unit>.*)")
_FISCAL_SECOND = re.compile(r"(?P<axis>.*?)(?P<basis>日?止(?:年度|[半全]年|季度))(?P<year>(?:19|20)\d{2}年)(?P<unit>.*)")


def _band_unit(text):
    parsed = read_unit_token(text)
    if not parsed["matched"]:
        return "", None
    return text, canonical_currency(parsed.get("currency") or parsed.get("currency_symbol"))


def _paired_fiscal_columns(row, default_unit, default_source):
    """Read contiguous year pairs with their own metric, period and unit fragments."""
    columns = {}
    for left, right in zip(row[1::2], row[2::2], strict=False):
        if left.source["column"] + 1 != right.source["column"] or any(
                cell.source["col_span"] != 1 for cell in (left, right)):
            continue
        first, second = _FISCAL_FIRST.fullmatch(left.text), _FISCAL_SECOND.fullmatch(right.text)
        if not first or not second or first["year"] == second["year"]:
            continue
        basis = first["date"] + second["basis"]
        if not re.fullmatch(r"截至\d{1,2}月\d{1,2}日止(?:年度|[半全]年|季度)", basis):
            continue
        metric = (first["axis"] + second["axis"]).strip()
        printed_unit = first["unit"] + second["unit"]
        declaration = re.fullmatch(r"[（(]([^()（）]+)[）)]", printed_unit)
        unit, currency = _band_unit(declaration[1] if declaration else default_unit)
        if printed_unit and not unit:
            continue
        unit_sources = [_origin(cell, *match.span("unit")) for cell, match in ((left, first), (right, second))
                        if match["unit"]] if declaration else default_source
        basis_sources = [_origin(left, *first.span("date")), _origin(right, *second.span("basis"))]
        axis_sources = [_origin(cell, *match.span("axis")) for cell, match in ((left, first), (right, second))
                        if match["axis"]]
        for cell, hit in ((left, first), (right, second)):
            qualifiers = {"period": hit["year"], "period_basis": basis}
            sources = {"period": _origin(cell, *hit.span("year")), "period_basis": basis_sources}
            if unit:
                qualifiers["unit"], sources["unit"] = unit, unit_sources
            if currency:
                qualifiers["currency"], sources["currency"] = currency, unit_sources
            columns[cell.source["column"]] = (metric, axis_sources, qualifiers, sources)
    return columns


def _nested_count_columns(rows):
    """A repeated terminal band authenticates the year groups in a split count table."""
    if len(rows) < 3:
        return {}
    top, names = rows[0][1], rows[1][1]
    cols = len(top) - 1
    if cols < 4 or cols % 2 or len(names) != len(top) or any(
        part.source["column"] != i or part.source["col_span"] != 1
        for row in (top, names) for i, part in enumerate(row)
    ):
        return {}
    half = cols // 2
    labels = [cell.text.strip() for cell in names[1:]]
    if labels[:half] != labels[half:] or not all(
            re.fullmatch(r"[\u3400-\u9fff]{1,20}", label) for label in labels):
        return {}
    if top[0].text.strip() or not re.fullmatch(r"[\u3400-\u9fff]{2,30}", names[0].text.strip()):
        return {}
    years = [(i, cell) for i, cell in enumerate(top[1:]) if re.fullmatch(r"(?:19|20)\d{2}年", cell.text.strip())]
    if len(years) != 2 or years[1][0] - years[0][0] != half or years[0][1].text == years[1][1].text:
        return {}
    pieces = [cell.text.strip() for cell in top[1:]]
    date_sources = []
    for i, cell in enumerate(top[1:]):
        date = re.match(r"截至\d{1,2}月(?:\d{1,2}日)?", pieces[i])
        if not date:
            continue
        basis = date[0]
        date_sources = [_origin(cell, *date.span())]
        pieces[i] = pieces[i][date.end():]
        if not basis.endswith("日") and i + 1 < len(pieces) and (day := re.match(r"\d{1,2}日", pieces[i + 1])):
            basis += day[0]
            date_sources.append(_origin(top[i + 2], *day.span()))
            pieces[i + 1] = pieces[i + 1][day.end():]
        break
    if not date_sources or not re.fullmatch(r"截至\d{1,2}月\d{1,2}日", basis):
        return {}
    for i, _ in years:
        pieces[i] = ""
    if pieces[:half] != pieces[half:] or any(piece and not re.fullmatch(r"[\u3400-\u9fff]{1,20}", piece)
                                             for piece in pieces):
        return {}
    columns = {}
    group = None
    for i, label in enumerate(labels):
        year = years[i // half][1]
        if i % half == 0:
            group = None
        sources = [names[i + 1].source]
        qualifiers = {"period": year.text, "period_basis": basis, "table_caption": names[0].text}
        origins = {"period": year.source, "period_basis": date_sources, "table_caption": names[0].source}
        if pieces[i]:
            label = pieces[i] + label
            sources = [top[i + 1].source, *sources]
            group = (label, sources)
        if group:
            qualifiers["column_group_start"], origins["column_group_start"] = group
        columns[i + 1] = (label, sources, qualifiers, origins)
    return columns


def _fields_from_bands(rows, columns, *, first_group=None):
    """Bind each data cell to its printed row name, local group and header cuts."""
    group = first_group
    for _, row in rows:
        name = row[0]
        if name.source["column"] != 0 or not name.text.strip():
            continue
        cells = row[1:]
        if all(not cell.text.strip() for cell in cells):
            group = name if first_group is not None else None
            continue
        subject, row_unit = _row_label(name.text)
        if not subject or not any(exact_number(cell.text.strip()) is not None for cell in cells):
            continue
        for cell in cells:
            col = cell.source["column"]
            if col not in columns or cell.source["col_span"] != 1:
                continue
            metric, axis_sources, qualifiers, origins = columns[col]
            qualifiers, origins = qualifiers.copy(), origins.copy()
            if row_unit and "unit" not in qualifiers:
                unit, currency = _band_unit(row_unit[1])
                qualifiers["unit"], origins["unit"] = unit, _origin(name, *row_unit.span(1))
                if currency:
                    qualifiers["currency"], origins["currency"] = currency, origins["unit"]
            label_source = _origin(name, 0, len(subject))
            # Preserve an explicit note marker in the row key. It is part of
            # the printed identity when represented as an unnumbered suffix.
            if not row_unit:
                subject, label_source = name.text.strip().rstrip(":："), name.source
            scope = [*name.headings]
            if caption := qualifiers.get("table_caption"):
                scope.append(caption)
            if group:
                scope.append(group.text.strip())
            yield {"attribute": metric or subject, "subject": subject if metric else "", "role": "metric",
                   "scope": scope, "value": cell.text.strip(), "source": cell.source,
                   "attribute_source": axis_sources[-1] if metric else label_source,
                   "axis_sources": axis_sources, "subject_source": label_source,
                   "qualifiers": qualifiers, "qualifier_sources": origins, "record_group": "banded_grid",
                   **({"identity_facets": {"group": group.text.strip()},
                       "scope_sources": [{**group.source, "text": group.text}]} if group else {})}


def _band_rows(document, table):
    for index, parts in sorted(table.rows.items()):
        block = parts[0].source["block"]
        blanks = document.blank_table_cells.get((block, index), {}).values()
        yield index, tuple(sorted((*parts, *blanks), key=lambda cell: cell.source["column"]))


def banded_table_fields(document):
    for table in document.tables.values():
        rows = list(_band_rows(document, table))
        if len(rows) < 2:
            continue
        if columns := _nested_count_columns(rows):
            yield from _fields_from_bands(rows[2:], columns)
            continue
        first = rows[0][1][0]
        unit, origin = _table_unit(first, document)
        columns = _paired_fiscal_columns(rows[0][1], unit, origin)
        if not columns or (not any(metric for metric, *_ in columns.values()) and
                           not any(not cell.text.strip() for _, row in rows[1:] for cell in row[1:]) and
                           _split_fiscal_band(rows[0][1])):
            continue
        has_group_rows = any(all(not cell.text.strip() for cell in row[1:]) for _, row in rows[1:])
        group = first if first.text.strip() and has_group_rows and not _ROW_ROLE.fullmatch(first.text.strip()) else None
        yield from _fields_from_bands(rows[1:], columns, first_group=group)


_INLINE_ROW_SCALE = re.compile(r"\s*[（(]in\s+(thousands?|millions?|billions?)\s*[）)]\s*$", re.I)
_PAIRED_YEAR_PREFIX = re.compile(r"\s*((?:19|20)\d{2})\s*/\s*([A-Za-z]+\.?)\s*")


def _paired_table_headers(rows):
    columns = {}
    ordinary = {}
    for _, row in rows:
        amounts = [part for part in row if part.source["column"] > 0 and exact_number(part.text) is not None]
        if len(amounts) >= 2:
            break
        for part in row:
            col = part.source["column"]
            if col <= 0 or part.source["col_span"] != 1:
                continue
            if paired_period(part.text):
                columns[col] = part.text, part.source
            elif prefix := _PAIRED_YEAR_PREFIX.fullmatch(part.text):
                ordinary[col] = prefix, part
            elif col not in columns and col in ordinary:
                prefix, first = ordinary[col]
                if not part.text.strip().casefold().startswith(prefix[2].casefold()):
                    continue
                combined = f"{prefix[1]} / {part.text.strip()}"
                if paired_period(combined):
                    columns[col] = combined, [first.source, part.source]
    return columns


def _scaled_record_field(part, name, scope, unit, period, label_source, period_source, value, source, unit_source):
    return {"attribute": name, "subject": "", "value": value, "role": "metric", "source": source,
            "attribute_source": label_source, "scope": [*part.headings, *scope],
            "qualifiers": {"unit": unit, "period": period},
            "qualifier_sources": {"unit": unit_source, "period": period_source},
            "record_group": "paired_period"}


def paired_period_fields(document):
    """Read a row-specific printed scale with a year and date in each column."""
    for part in document.parts:
        if part.table or "/" not in part.text:
            continue
        spans = list(_pieces(part.text))
        if len(spans) < 3:
            continue
        start, stop = spans[0]
        if not (caption := _SCOPE.fullmatch(part.text[start:stop].strip())):
            continue
        start, stop = spans[1]
        printed = part.text[start:stop]
        if not (scale := _INLINE_ROW_SCALE.search(printed)):
            continue
        owners = [p.strip() for p in printed[:scale.start()].split(" / ") if p.strip()]
        if not owners:
            continue
        name = owners.pop()
        at = part.text.rfind(name, start, stop)
        label_source = _origin(part, at, at + len(name))
        unit_source = _origin(part, start + scale.start(1), start + scale.end(1))
        for lo, hi in spans[2:]:
            pair = re.fullmatch(r"\s*(.+?)\s*[:：]\s*([^:：]+)", part.text[lo:hi])
            if not pair or not paired_period(pair[1]) or exact_number(pair[2].strip().rstrip("。")) is None:
                continue
            yield _scaled_record_field(part, name, [caption[1], *owners], scale[1], pair[1],
                                       label_source, _origin(part, lo + pair.start(1), lo + pair.end(1)),
                                       pair[2].strip().rstrip("。"), _origin(part, lo + pair.start(2), lo + pair.end(2)),
                                       unit_source)
    for table in document.tables.values():
        rows = sorted(table.rows.items())
        columns = _paired_table_headers(rows)
        if len(columns) < 2:
            continue
        owner = None
        for _, row in rows:
            label = row[0]
            if label.source["column"] != 0:
                continue
            values = [p for p in row[1:] if p.source["column"] in columns and p.source["col_span"] == 1
                      and exact_number(p.text) is not None]
            if not values:
                lines = label.text.strip().splitlines()
                if lines and re.fullmatch(r"[A-Z][A-Z &/-]{3,80}", lines[-1].strip()):
                    owner = lines[-1].strip()
                continue
            if not (scale := _INLINE_ROW_SCALE.search(label.text)):
                continue
            prefix = label.text[:scale.start()]
            labels = [line.strip() for line in prefix.splitlines() if line.strip()]
            if not labels:
                continue
            name = labels.pop()
            at = prefix.rfind(name)
            owners = labels or ([owner] if owner else [])
            for value in values:
                period, period_source = columns[value.source["column"]]
                yield _scaled_record_field(label, name, owners, scale[1], period,
                                           _origin(label, at, at + len(name)), period_source,
                                           value.text.strip(), value.source, _origin(label, *scale.span(1)))


def _following_section_owner(document, data, columns):
    """Bind the opening statement to the cells its date and comparison actually cover."""
    last = max(cell.position for _, row in data for cell in row)
    after = document.parts[last + 1:last + 3]
    if len(after) != 2:
        return {}
    heading, statement = after
    page = document.parts[last].source.get("page")
    if (heading.role not in HEADINGS or statement.table or statement.parents
            or statement.role in HEADINGS | PAGE_BANDS | PAGE_BREAKS | {"table_footnote", "caption", "image", "image_caption"}
            or any(p.source.get("page") != page for p in after)):
        return {}
    title = re.fullmatch(r"\s*[（(]\s*\d+\s*[)）]\s*(?P<name>[^：:。；;]+?)\s*", heading.text)
    # The child must itself be the subject of the opening clause. A mention
    # in a comparison, a negation or another company's statement cannot bind it.
    clause = re.match(r"\s*(?P<year>(?:19|20)\d{2}年)\s*[,，]\s*(?:本公司|本集[团團])?"
                      r"(?P<name>[\u3400-\u9fff]{2,55}?)(?:[为為是]|[达達]到?)\s*(?=[人民幣币港美元英鎊镑￥¥$€£\d])",
                      statement.text)
    if not title or not clause:
        return {}
    tail = statement.text[clause.end():]
    literal = re.split(r"[，。；;]|,(?!\d{3}(?:\D|$))", tail, maxsplit=1)[0].rstrip(" .")
    amount_source = _origin(statement, clause.end(), clause.end() + len(literal))
    amount = read_measurement_literal(literal, amount_source)
    if not amount["matched"] or not amount["unit"]:
        return {}
    names = defaultdict(list)
    for _, row in data:
        cell = row[0]
        if cell.source["column"] == 0 and cell.source["col_span"] == 1:
            names[label_key(cell.text)].append(cell)
    parents, children = names[label_key(title["name"])], names[label_key(clause["name"])]
    if len(parents) != 1 or len(children) != 1 or parents[0].row >= children[0].row:
        return {}
    parent = parents[0]
    evidence = [{**parent.source, "text": parent.text}, {**_origin(heading, *title.span("name")), "text": title["name"]},
                {**_origin(statement, *clause.span("year")), "text": clause["year"]},
                {**_origin(statement, *clause.span("name")), "text": clause["name"]},
                {**amount_source, "text": literal}]
    row = children[0].row
    cells = {v.source["column"]: v for v in dict(data)[row] if v.source["col_span"] == 1}
    dates = {q["period"]: col for col, (q, _) in columns.items() if "period" in q}
    current = dates.get(clause["year"])
    if current not in cells:
        return {}
    conflict = _printed_amount_conflict(cells[current].text.strip(), columns[current][0], amount)
    if conflict is None:
        return {}
    owner = parent.text.strip()
    witnesses = {(row, current): (owner, evidence, conflict)}
    prior = dates.get(f'{int(clause["year"][:4]) - 1}年')
    rate_col = next((col for col, (q, _) in columns.items() if "period" not in q), None)
    if prior is None or rate_col is None:
        return witnesses
    comparison = re.match(r"\s*[,，]\s*(?P<change>[^。；;，,\n]+)", tail[len(literal):])
    rate = printed_change(comparison["change"]) if comparison else None
    if not rate or rate["axis"] != "year on year" or rate["unit"] != "%":
        return witnesses
    magnitude = exact_number(rate["value"])
    if magnitude is None or magnitude < 0:
        return witnesses
    start = clause.end() + len(literal) + comparison.start("change")
    sources = [*evidence, {**_origin(statement, start, start + len(comparison["change"])), "text": comparison["change"]},
               *({**columns[col][1]["period"], "text": columns[col][0]["period"]} for col in (current, prior))]
    witnesses[row, prior] = owner, sources, False
    if rate_col in cells and (printed := exact_number(cells[rate_col].text.strip())) is not None:
        signed = -magnitude if rate["direction"] == "decrease" else magnitude
        witnesses[row, rate_col] = owner, sources, signed != printed
    return witnesses


def _printed_amount_conflict(value, qualifiers, statement):
    """Compare two candidate printings only. A coarser display never supplies the table value."""
    readings = ({"value": value, **qualifiers}, statement)
    amounts = [normalize_quantity(item) for item in readings]
    if not all(a["matched"] for a in amounts) or unit_key(amounts[0]["unit"]) != unit_key(amounts[1]["unit"]):
        return None
    exact, resolution = [], []
    for reading, amount in zip(readings, amounts, strict=True):
        exact.append(Fraction(**amount["value"]))
        digits = reading["value"].strip("()（）").partition(".")[2]
        resolution.append(Fraction(**amount["unit"]["scale"]) / 10 ** len(digits))
    if resolution[0] == resolution[1]:
        return exact[0] != exact[1]
    # Allow truncation or rounding of the finer printing to the coarser
    # printing only when identifying an internal contradiction.
    coarse = int(resolution[1] > resolution[0])
    step = resolution[coarse]
    fine = exact[1 - coarse] / step
    return not (exact[coarse] == int(fine) * step or abs(exact[coarse] - fine * step) <= step / 2)


def split_year_header_fields(document):
    """Decode shared header fragments and keep each amount in its own dated column."""
    for table in document.tables.values():
        rows = list(_band_rows(document, table))
        if len(rows) < 2:
            continue
        band = _split_date_band(rows) or _split_fiscal_band(rows[0][1])
        if not band:
            continue
        start, columns = band
        contextual = _following_section_owner(document, rows[start:], columns) if rows[start:] else {}
        header = {c.source["column"]: c for c in rows[0][1]}
        section = None
        for _, row in rows[start:]:
            label = row[0]
            if label.source["column"] != 0 or label.source["col_span"] != 1:
                break
            marked = _SPLIT_LABEL.fullmatch(label.text.strip())
            if marked:
                section = None
            for value in row[1:]:
                col = value.source["column"]
                if col not in columns or value.source["col_span"] != 1 or exact_number(value.text.strip()) is None:
                    continue
                qualifiers, origins = columns[col]
                caption = qualifiers.get("table_caption")
                owner = section.text.strip().rstrip(":：") if section else None
                evidence = [{**section.source, "text": section.text}] if section else []
                disagreement = False
                if not owner and not marked and (witness := contextual.get((label.row, col))):
                    owner, evidence, disagreement = witness
                if owner:
                    qualifiers = {**qualifiers, "parent_metric": owner}
                    origins = {**origins, "parent_metric": section.source if section else evidence}
                name, row_unit = _row_label(label.text)
                if row_unit and "unit" not in qualifiers:
                    unit, currency = _band_unit(row_unit[1])
                    unit_source = _origin(label, *row_unit.span(1))
                    qualifiers = {**qualifiers, "unit": unit}
                    origins = {**origins, "unit": unit_source}
                    if currency:
                        qualifiers["currency"], origins["currency"] = currency, unit_source
                change = "period" not in qualifiers
                change_label = qualifiers.get("comparison_axis") or _NAMED_PERCENT.sub("", header[col].text).strip()
                yield {"attribute": change_label if change else name,
                       "subject": name if change else "", "role": "metric",
                       "scope": [*label.headings, *(s for s in (caption, owner) if s)], "value": value.text.strip(),
                       "source": value.source, "attribute_source": header[col].source if change else label.source,
                       **({"subject_source": label.source} if change else {}), "qualifiers": qualifiers,
                       "qualifier_sources": origins, "record_group": "dated_grid",
                       **({"conflicting_statement_value": True} if disagreement else {}),
                       **({"identity_facets": {"group": owner}, "scope_sources": evidence}
                          if owner else {})}
            if marked:
                section = label


def metric_columns(document):
    """Read a band of parallel metrics with a caption, amount and change axis."""
    for table in document.tables.values():
        rows = sorted(table.rows)
        offset = len(rows) - 3
        if offset not in (0, 1) or rows != list(range(len(rows))):
            continue
        labels = table.rows[offset]
        if len(labels) < 2 or any(label.source["column"] != i or label.source["col_span"] != 1
                                  for i, label in enumerate(labels)):
            continue
        if offset:
            caption_row = table.rows[0]
            if len(caption_row) != 1 or caption_row[0].source["col_span"] != len(labels):
                continue
            caption = caption_row[0]
        else:
            first = labels[0]
            if not first.position or not first.headings:
                continue
            caption = document.parts[first.position - 1]
            if (caption.role != "heading" or caption.text != first.headings[-1]
                    or caption.source.get("page") != first.source.get("page")):
                continue
        axes = table.columns
        fields = []
        for title in labels:
            column = axes[title.source["column"]]
            if not nominal_metric_label(title.text) or any(
                    not offset <= part.row <= offset + 2 or part.source["col_span"] != 1 for part in column):
                continue
            by_row = {part.row: part for part in column}
            amount, change = by_row.get(offset + 1), by_row.get(offset + 2)
            quantity = printed_quantity(amount.text) if amount else None
            rate = printed_change(change.text) if change else None
            fields.append((title, amount, change, quantity, rate))
        if len(fields) < 2 or not any(quantity and rate and rate["axis"] for _, _, _, quantity, rate in fields):
            continue
        for title, amount, change, quantity, rate in fields:
            printed = []
            if amount and quantity:
                printed.append(PrintedField("definition", None, "", amount.text.strip(), quantity["unit"], quantity["currency"],
                                            amount.source, title.source, amount.source))
            if change and rate and rate["axis"]:
                printed.append(PrintedField(rate["axis"], None, "", change.text.strip(), rate["unit"], None, change.source,
                                            change.source, change.source, direction=rate["direction"]))
            if printed:
                scopes = tuple(dict.fromkeys((*title.headings, caption.text)))
                yield PrintedRecord(title.text.strip(), title, scopes, tuple(printed), caption, "column")


def indexed_table_rows(document):
    """Read records keyed by a printed name, or by an index under a category band."""
    for table in document.tables.values():
        headers = table.rows.get(0, ())
        named = bool(headers and headers[0].source["column"] == 0 and _ROW_KEY.fullmatch(headers[0].text.strip()))
        first_column = 0 if named else 1
        width = len(headers) + first_column
        if len(headers) < 3 or not all(
            header.source["column"] == col and header.source["col_span"] == 1 and nominal_metric_label(header.text)
            for col, header in enumerate(headers, first_column)
        ):
            continue
        section = None
        for number, row in sorted(table.rows.items()):
            if not number:
                continue
            start = row[0]
            if len(row) == 1 and start.source["column"] == 0 and start.source["col_span"] == width:
                section = start
                continue
            if start.source["column"] != 0 or not named and (section is None or not re.fullmatch(r"\d+", start.text.strip())):
                continue
            category = section.text.strip().rstrip("：:") if section else ""
            fields = [_make_field("Category", category, section.source, section.source)] if not named else []
            for cell in row if named else row[1:]:
                col = cell.source["column"]
                if not first_column <= col < width or cell.source["col_span"] != 1:
                    continue
                header = headers[col - first_column]
                field = _make_field(header.text, cell.text.strip(), cell.source, header.source)
                if not named and col == 1:
                    field = replace(field, value=f"{start.text.strip()} {field.value}", value_prefix=start)
                fields.append(field)
            if len(fields) > 1:
                scopes = (*start.headings, category) if category else start.headings
                yield PrintedRecord(start.text.strip(), start, scopes, tuple(fields),
                                    orientation="indexed_row", section=section)


def numbered_definition_fields(document):
    """Read complete index/label/value tables without synthesizing a field value."""
    for table in document.tables.values():
        rows = list(table.rows.values())
        if len(rows) < 2 or not all(
            len(row) == 3 and all(p.source["column"] == col and p.source["col_span"] == 1
                                 for col, p in enumerate(row))
            and re.fullmatch(r"\d{1,3}", row[0].text.strip())
            and re.fullmatch(r"[^.:：。!?！？;；\n]{2,42}", row[1].text.strip())
            for row in rows
        ):
            continue
        for number, label, value in rows:
            yield {
                "role": "metric", "attribute": f"{number.text.strip()} {label.text.strip()}", "subject": "",
                "scope": list(label.headings), "value": value.text.strip(), "qualifiers": {},
                "source": value.source, "value_source": value.source, "attribute_source": label.source,
                "record_axis": {"role": "ordinal", "text": number.text, "source": number.source},
            }


def _box(part):
    coords = part.source.get("bbox")
    if isinstance(coords, dict):
        coords = [coords.get(key) for key in ("l", "t", "r", "b")]
    if isinstance(coords, (list, tuple)) and len(coords) == 4 and all(isinstance(v, (int, float)) for v in coords):
        x1, y1, x2, y2 = coords
        if x2 > x1 and y1 != y2:
            return x1, min(y1, y2), x2, max(y1, y2)
    return None


def _field_neighbors(label, value):
    a, b = _box(label), _box(value)
    if a is None or b is None:
        return True
    height = max(a[3] - a[1], b[3] - b[1])
    vertical_overlap = min(a[3], b[3]) - max(a[1], b[1])
    horizontal_overlap = min(a[2], b[2]) - max(a[0], b[0])
    inline = vertical_overlap >= 0.5 * min(a[3] - a[1], b[3] - b[1]) and 0 <= b[0] - a[2] <= 5 * height
    wrapped = (horizontal_overlap >= 0.5 * min(a[2] - a[0], b[2] - b[0])
               and 0 <= -vertical_overlap <= 1.5 * height)
    return inline or wrapped


def _split_fields(document):
    for label, value in zip(document.parts, document.parts[1:], strict=False):
        if label.table or value.table or label.role in HEADINGS | PAGE_BANDS | PAGE_BREAKS:
            continue
        if (value.role in HEADINGS | PAGE_BANDS | PAGE_BREAKS or label.headings != value.headings
                or label.parents != value.parents or label.source.get("page") != value.source.get("page")):
            continue
        match = _SPLIT_LABEL.fullmatch(label.text.strip())
        if (match and 0 < len(value.text) <= 65 and not re.search(r"[\n：:。！？!?]", value.text)
                and _field_neighbors(label, value)):
            yield PrintedRecord(match[1].strip(), label, label.headings + label.parents, (
                _make_field("definition", value.text.strip(), value.source, label.source),
            ))


def count_cards(document):
    """Read detached counts only when the label and count pair uniquely."""
    labels_by_page = defaultdict(list)
    badges = []
    for part in document.parts:
        if part.table or part.role in HEADINGS | PAGE_BANDS | PAGE_BREAKS:
            continue
        if (box := _box(part)) is None:
            continue
        if card_count_label(part.text):
            badges.append((part, box))
        elif len(part.text) <= 80:
            labels_by_page[part.source.get("page")].append((part, box))
    options = defaultdict(list)
    badge_counts = defaultdict(int)
    for badge, (x, top, right, bottom) in badges:
        for label, (lx, ltop, lright, lbottom) in labels_by_page[badge.source.get("page")]:
            height = bottom - top
            gap = max(ltop - bottom, top - lbottom)
            if (badge.headings == label.headings and badge.parents == label.parents
                    and abs(x - lx) <= height * 0.6 and min(right, lright) > max(x, lx)
                    and 0 <= gap <= height * 1.2 and nominal_metric_label(label.text)):
                options[badge.position].append((badge, label))
                badge_counts[label.position] += 1
    for pairs in options.values():
        if len(pairs) != 1:
            continue
        badge, label = pairs[0]
        if badge_counts[label.position] == 1:
            yield PrintedRecord(" ".join(label.text.split()), label, label.headings + label.parents, (
                _make_field("definition", badge.text, badge.source, label.source),
            ))


def _list_page_bands(parts):
    repeated = Counter(part.text for part in parts if part.role == "text" and part.source.get("lines")
                       and _REPEATED_BAND.fullmatch(part.text))
    positions = {part.position for part in parts if part.role in PAGE_BANDS | PAGE_BREAKS}
    for number, banner in zip(parts, parts[1:], strict=False):
        if (number.role == "text" and number.source.get("lines") and _PRINTED_PAGE_NUMBER.fullmatch(number.text)
                and banner.role == "text" and repeated[banner.text] >= 2 and banner.headings == number.headings):
            positions.update((number.position, banner.position))
    return positions


def _resolve_list_group(records, declaration):
    """Propagate only currency or percent scale witnessed by this printed record group."""
    currency_token = declaration and declaration["roles"].get("currency")
    currency = canonical_currency(currency_token["text"]) if currency_token else None
    if currency and any(canonical_currency(field.currency) != currency
                        for record in records for field in record.fields if field.currency):
        currency = None
    totals = [record for record in records if _TOTAL.fullmatch(record.name)]
    denominator = {
        field.axis: field.source for field in totals[0].fields
        if field.axis[0] == "share" and field.unit in {"", "%"} and exact_number(field.value) == 100
    } if len(totals) == 1 else {}
    for record in records:
        fields = []
        for field in record.fields:
            if currency:
                field = _with_local_currency(field, currency, currency_token["source"])
            if not field.unit and (total_source := denominator.get(field.axis)) is not None:
                field = replace(field, unit="%", unit_source=total_source)
            fields.append(field)
        yield replace(record, fields=tuple(fields))


def _listed_records(document):
    bands = _list_page_bands(document.parts)
    declaration, signature = None, None
    records = []
    for part in document.parts:
        record = list_record(part)
        if part.position in bands:
            if record:
                yield record
            continue
        reading = read_record_unit_declaration(part.text, part.source) if not part.table else None
        if record is None or reading:
            if records:
                yield from _resolve_list_group(records, declaration)
                records = []
            if record:
                yield record
            declaration = reading if reading and not reading["labels"] else None
            signature = None
            continue
        scopes = record.scopes[:-1] if record.section else record.scopes
        scope_key = tuple(dict.fromkeys(map(label_key, scopes)))
        key = (scope_key, tuple(field.axis for field in record.fields))
        if key != signature:
            if records:
                yield from _resolve_list_group(records, declaration)
                declaration, records = None, []
            heading_key = tuple(dict.fromkeys(map(label_key, part.headings)))
            if (heading_key != scope_key or sum(field.period is not None for field in record.fields) < 2):
                declaration = None
            signature = key
        records.append(record)
    if records:
        yield from _resolve_list_group(records, declaration)


def read_printed_records(document):
    columns = list(metric_columns(document))
    column_tables = {record.part.table for record in columns}
    yield from _listed_records(document)
    yield from _split_fields(document)
    yield from (record for record in table_records(document) if record.part.table not in column_tables)
    yield from columns
    yield from indexed_table_rows(document)


def reference_record(wanted):
    origin = wanted["source"]
    part = Part(wanted["text"], origin, 0, wanted["role"], tuple(wanted.get("scope", ())), tuple(wanted.get("parents", ())))
    record = list_record(part)
    if record and _CAPTION_SIDE.fullmatch(record.name):
        return None
    if record and (context := wanted.get("unit_context")):
        declaration = read_record_unit_declaration(context["text"], context["source"])
        unit, currency = _unit(context["text"])
        if unit:
            currency_token = declaration and declaration["roles"].get("currency")
            fields = []
            for field in record.fields:
                if not field.unit and field.axis[0] != "share" and exact_number(field.value) is not None:
                    field = replace(field, unit=unit, currency=currency, unit_source=context["source"])
                elif currency_token:
                    field = _with_local_currency(field, currency, currency_token["source"])
                fields.append(field)
            return replace(record, fields=tuple(fields))
    return record


def _with_local_currency(field, currency, source):
    if currency and not field.currency and field.period and re.sub(r"\s+", "", field.unit) in {"元", "元/股"}:
        return replace(field, currency=currency, currency_source=source)
    return field


def _printed_row_scale(record):
    """A bare scale applies only to the row whose own label prints it."""
    match = _ROW_SCALE.search(record.name)
    if not match:
        return None
    part = record.part
    bounds = iter(_pieces(part.text))
    start, end = next(bounds)
    if _SCOPE.fullmatch(part.text[start:end].strip()):
        start, end = next(bounds, (end, end))
    offset = part.text.rfind(record.name, start, end)
    if offset < 0:
        return None
    name = record.name[:match.start()].rstrip()
    return name, _origin(part, offset, offset + len(name)), match["scale"], _origin(
        part, offset + match.start("scale"), offset + match.end("scale"),
    )


def _printed_reporting_axis(field):
    for header in reversed(field.headers):
        if match := reporting_period(header.text):
            return match, _origin(header, *match.span())
    if not field.headers and (match := reporting_period(field.label)):
        source = field.label_source
        start = source.get("text_span", [0])[0]
        return match, {**source, "text_span": [start + match.start(), start + match.end()]}
    return None


def structural_record_fields(record):
    """Additional typed readings of the same candidate positions for L and B."""
    row_scale = _printed_row_scale(record)
    axes = [_printed_reporting_axis(field) for field in record.fields]
    comparisons = [_printed_dated_change(field) for field in record.fields]
    if row_scale or any(axes) or any(comparisons):
        yield from record_fields(record, row_scale=row_scale, reporting_axes=axes, dated_comparisons=comparisons)


def _printed_dated_change(field):
    for header in reversed(field.headers):
        label = _NAMED_PERCENT.sub("", header.text).strip()
        if match := _DATED_CHANGE.fullmatch(label):
            return header, match


def record_fields(record, *, row_scale=None, reporting_axes=(), dated_comparisons=()):
    """Offer typed positions from the record, with independent label and value cuts."""
    if record.orientation == "indexed_row":
        return
    if record.key_header:
        yield {"attribute": record.key_header.text, "subject": "", "role": "identity", "value": record.part.text,
               "scope": list(record.scopes), "source": record.part.source, "value_source": record.part.source,
               "attribute_source": record.key_header.source, "qualifiers": {}, "qualifier_sources": {},
               "row_label": record.part.text}
    for index, field in enumerate(record.fields):
        if record.orientation == "column":
            measure = {"role": "measure", "text": record.name, "source": record.part.source}
            qualifiers = {key: value for key, value in (("unit", field.unit), ("currency", field.currency),
                                                        ("change_direction", field.direction)) if value}
            yield {
                "role": "metric", "attribute": record.name if field.label == "definition" else field.label,
                "subject": "", "scope": list(record.scopes), "value": field.value, "source": field.source,
                "value_source": field.source, "attribute_source": field.label_source, "qualifiers": qualifiers,
                "qualifier_sources": dict.fromkeys(qualifiers, field.source),
                "record_axis": measure, "record_group": "column", "table_caption_source": record.table_caption.source,
            }
            continue
        label = field.label.strip().replace(r"\n", "\n")
        qualifier_sources = {}
        qualifiers = {}
        caption = record.table_caption
        if caption and caption in field.headers:
            qualifiers["table_caption"] = _name(caption.text)
            qualifier_sources["table_caption"] = caption.source
            label = " / ".join(header.text for header in field.headers if header is not caption)
        printed_axis = reporting_axes[index] if reporting_axes else None
        if printed_axis:
            period, origin = printed_axis
            qualifiers["period"] = f"{period['band'].upper()} {period['year']}"
            qualifier_sources["period"] = origin
        elif field.period:
            labels = (*[header.text for header in field.headers], field.label)
            qualifiers["period"] = next((item for item in labels if paired_period(item)), field.period)
            qualifier_sources["period"] = _period_source(field)
        elif record.key_header:
            for header in reversed(field.headers):
                if match := _RELATIVE_BALANCE.fullmatch(header.text.strip()):
                    qualifiers["period"] = match["period"]
                    start = header.text.index(match["period"])
                    qualifier_sources["period"] = _origin(header, start, start + len(match["period"]))
                    break
        if basis := printed_comparison_basis(field.label, field.label_source):
            qualifiers["comparison_basis"] = basis["text"]
            qualifier_sources["comparison_basis"] = basis["source"]
        if (translation := record.translated_label) and field.period:
            if caveat := _RESTATEMENT.search(field.label):
                qualifiers["restatement"] = caveat[0]
                qualifier_sources["restatement"] = _header_source(field, _RESTATEMENT)
            if field.unit:
                qualifiers["unit"] = field.unit
                qualifier_sources["unit"] = field.unit_source
            if field.currency:
                qualifiers["currency"] = field.currency
                qualifier_sources["currency"] = field.unit_source
            yield {
                "attribute": f"{record.part.text} / {translation.text}", "subject": "", "role": "metric", "value": field.value,
                "source": field.source, "value_source": field.source, "attribute_source": translation.source,
                "scope": list(record.scopes), "qualifiers": qualifiers, "qualifier_sources": qualifier_sources,
                "row_label_sources": [{**part.source, "text": part.text} for part in (record.part, translation)],
            }
            continue
        if basis := _PERIOD_BASIS.search(label):
            qualifiers["period_basis"] = basis[0]
            qualifier_sources["period_basis"] = _header_source(field, _PERIOD_BASIS)
            label = label.replace(basis[0], "", 1)
        elif basis := _AS_OF_DATE.search(label):
            qualifiers["period_basis"] = basis[1] + basis[2]
            qualifier_sources["period_basis"] = _header_source(field, _AS_OF_DATE)
            label = label.replace(basis[0], "", 1)
        if field.comparison_context:
            group, period = field.comparison_context
            qualifiers["column_group_start"] = _row_label(group.text)[0]
            qualifier_sources["column_group_start"] = group.source
            qualifiers["period_basis"] = period.text.strip()
            qualifier_sources["period_basis"] = period.source
        pieces = []
        label_pieces = [label] if paired_period(label) else label.split(" / ")
        for part in label_pieces:
            if _EXCEPT_PER_SHARE.fullmatch(part):
                continue
            if paired_period(part):
                continue
            if (wrapped := _row_label(part))[1]:
                part = wrapped[0]
            period = (reporting_period(part) if printed_axis else None) or _period_match(part)
            if period:
                part = part[:period.start()] + part[period.end():]
            part = _UNIT_WORDS.sub("", part).strip(" /：:()（）")
            part = re.sub(r"(?<=[\u3400-\u9fff])\s+(?=[\u3400-\u9fff])", "", part)
            if part:
                pieces.append(part)
        label = " / ".join(pieces)
        if dated_comparisons and (explicit_change := dated_comparisons[index]):
            header, change = explicit_change
            for key, group in (("from_period", "from"), ("to_period", "to")):
                qualifiers[key] = change[group]
                qualifier_sources[key] = _origin(header, *change.span(group))
            label = change["label"]
        elif _SPAN_CHANGE.search(label):
            axes = {column.period: column for column in record.fields if column.period}
            if len(axes) == 2:
                periods = sorted(axes, key=lambda value: calendar_date(value) or value)
                years = [int(date[:4]) if (date := calendar_date(p)) else int(p) if p.isdigit() else 0 for p in periods]
                if years[0] and years[1] - years[0] == 1:
                    for key, period in zip(("from_period", "to_period"), periods, strict=True):
                        qualifiers[key], qualifier_sources[key] = period, _period_source(axes[period])
                    bases = [match[0] for column in axes.values() if (match := _PERIOD_BASIS.search(column.label))]
                    if len(set(bases)) == 1 and label.casefold() != "change":
                        qualifiers["period_basis"], qualifier_sources["period_basis"] = bases[0], _header_source(axes[periods[-1]], _PERIOD_BASIS)
        if field.unit:
            qualifiers["unit"] = field.unit
            qualifier_sources["unit"] = field.unit_source
        elif row_scale and "period" in qualifiers and exact_number(field.value) is not None:
            qualifiers["unit"], qualifier_sources["unit"] = row_scale[2:]
        if field.currency:
            qualifiers["currency"] = field.currency
            qualifier_sources["currency"] = field.currency_source or field.unit_source or field.source
        elif field.column_currency:
            qualifiers["column_currency"] = field.column_currency
            qualifier_sources["column_currency"] = _header_source(field, _UNIT_WORDS)
        if field.direction:
            qualifiers["change_direction"] = field.direction
            qualifier_sources["change_direction"] = field.source
        source = {
            "scope": list(record.scopes), "role": "metric", "value": field.value,
            "source": field.source, "value_source": field.source, "qualifiers": qualifiers,
            "qualifier_sources": qualifier_sources,
        }
        if record.key_header:
            source["record_group"] = "named_grid"
        if record.section:
            source["record_section_source"] = record.section.source
            if record.section.position == record.part.position and not record.part.table:
                source["identity_facets"] = {"group": [record.section.text]}
        if label and label != "definition":
            if record.part.table:
                source["row_label"] = record.part.text
                source["subject_source"] = record.part.source
            yield {**source, "attribute": label, "subject": row_scale[0] if row_scale else record.name,
                   "attribute_source": field.label_source}
        elif field.period or printed_axis or label == "definition":
            name, origin = row_scale[:2] if row_scale else (record.name, record.part.source)
            yield {**source, "attribute": name, "subject": "", "attribute_source": origin}


def _header_source(field, pattern):
    return next((cell.source for cell in field.headers if pattern.search(cell.text)), field.label_source)


def _period_source(field):
    return next((cell.source for cell in reversed(field.headers) if _axis(cell.text)[0] == field.period), field.label_source)
