"""Read comparable record columns from printed list and table syntax."""

import re
from dataclasses import dataclass, replace
from functools import lru_cache

from .lexical_content import nominal_metric_label
from .measurement_evidence import (
    _CURRENCY_TEXT,
    _MONEY_SCALE,
    _SCALE,
    read_measurement_literal,
    read_unit_token,
)
from .period_evidence import _MONTH_PATTERN, calendar_date
from .quantity import canonical_currency, exact_number
from .record_ast import read_record_unit_declaration
from .score_document import HEADINGS, PAGE_BANDS, PAGE_BREAKS, Part, business_text, label_key
from .score_patterns import paired_period, printed_change, printed_quantity

_COLON = re.compile(r"[:：]")
_SCOPE = re.compile(r"^(?:范围|範圍|Scope)\s*[:：]\s*(.+)$", re.I)
_UNIT = re.compile(r"(?:[(（]\s*)?(?:[单單]位|Units?)\s*[:：]\s*(.*?)\s*[)）]?$", re.I)
_ENGLISH_DATE = re.compile(rf"(?:\b|(?<=\bAt))(?:{_MONTH_PATTERN}\s+\d{{1,2}}\s*,\s*|\d{{1,2}}\s*{_MONTH_PATTERN}\s*)"
                           rf"(?:19|20)\d{{2}}\b", re.I)
_AXIS = re.compile(r"(?<!\d)(?:截至\s*)?(?:\bTotal\s+|Q[1-4]\s*)?(?:19|20)\d{2}"
                   r"(?:\s*年(?:\s*\d{1,2}\s*月?\s*[-–至]\s*\d{1,2}\s*月|"
                   r"\s*\d{1,2}\s*月\s*\d{1,2}\s*日|度)?)?(?!\d)", re.I)
_RATIO = re.compile(r"增减|增減|变动|變動|同比|环比|環比|change|\bvs\b|[占佔]比|%", re.I)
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
_NAMED_AMOUNT = re.compile(r"(?:[线線][上下]|市[场場])?份[额額]|排名|rank(?:ing)?", re.I)
_YEAR = re.compile(r"(?:19|20)\d{2}(?:\s*年度?)?")
_CATEGORY = re.compile(r"(?:category|group|[類类][別别]|[組组][別别])", re.I)
_ROW_KEY = re.compile(r"(?:full name|name|姓名|名稱|名称)", re.I)
_INDEXED_ID = re.compile(r"(?P<index>\d+)[.、]?\s+[A-Za-z\u3400-\u9fff]\S*")
_BILINGUAL_YEAR = re.compile(r"\s*((?:19|20)\d{2})\s*[/／]?\s*([零〇一二三四五六七八九]{4})年")
_CJK_YEAR_DIGITS = str.maketrans("零〇一二三四五六七八九", "00123456789")
_RESTATEMENT = re.compile(r"\(\s*Restated\s*\)\s*[(（]\s*[經经]重述\s*[）)]", re.I)
_NON_MONEY_ROW = re.compile(r"[(（]\s*(?:days?|times|日|倍)\s*[）)]", re.I)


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

    @property
    def axis(self):
        if self.period:
            return "period", calendar_date(self.period) or label_key(self.period), label_key(self.column)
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


def same_column(expected, actual):
    """A named currency column is an axis even when its data is a ratio."""
    return expected.axis == actual.axis and (not expected.column_currency or
        expected.column_currency == (actual.column_currency or actual.currency))


def matched_record_fields(expected, actual):
    for wanted in expected.fields:
        possible = [field for field in actual.fields if same_column(wanted, field)]
        yield wanted, possible[0] if len(possible) == 1 else None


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
    name, inherited_unit = first, ""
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
        elif other := _COLON.search(first_value):
            first_start = raw.find(first_value, lo, hi)
            if (_AXIS.search(first_value[:other.start()]) or _period_match(first_value[:other.start()])
                    or _RATIO.search(first_value[:other.start()])):
                bounds.insert(0, (first_start, hi))
        elif bounds and (_AXIS.match(first_value) or _period_match(first_value) or _RATIO.search(first_value)):
            bounds.insert(0, (raw.find(first_value, lo, hi), hi))
        elif bounds and (amount := _TRAILING_NUMBER.search(first_value)) and _NAMED_AMOUNT.fullmatch(first_value[:amount.start()].strip()):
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
            if not (_AXIS.search(label) or _period_match(label) or _RATIO.search(label) or _NAMED_AMOUNT.fullmatch(label)):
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
    return PrintedRecord(row_name, part, tuple(scopes), tuple(fields)) if fields else None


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


def table_records(document):
    for table in document.tables.values():
        rows = table.rows
        headers, seen_values = [], False
        table_caption = None
        section = None
        first = next(iter(rows.values()))[0]
        default_unit, default_source = _table_unit(first, document)
        for _, row in sorted(rows.items()):
            name = row[0]
            labeled = name.source.get("column") == 0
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
                fields.append(_make_field(label, cell.text, cell.source, header_source,
                                          inherited, unit_source, headers=covering))
            if fields:
                seen_values = True
                scopes = (*name.headings, section.text) if section else name.headings
                yield PrintedRecord(row_name, name, scopes, tuple(_scoped_changes(fields)), table_caption,
                                    section=section, translated_label=translated_label)


def metric_columns(document):
    """Read a band of parallel metrics with a caption, amount and change axis."""
    for table in document.tables.values():
        bands = sorted(table.rows.items())
        if len(bands) != 4 or [n for n, _ in bands] != list(range(4)):
            continue
        caption_row, labels, _, _ = (row for _, row in bands)
        if len(caption_row) != 1 or len(labels) < 2:
            continue
        caption = caption_row[0]
        if caption.source["col_span"] != len(labels):
            continue
        axes = table.columns
        fields = []
        for title in labels:
            column = axes[title.source["column"]]
            if not nominal_metric_label(title.text) or any(part.row not in {1, 2, 3} for part in column):
                continue
            by_row = {part.row: part for part in column}
            amount, change = by_row.get(2), by_row.get(3)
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
                yield PrintedRecord(title.text.strip(), title, (*title.headings, caption.text), tuple(printed), caption, "column")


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


def read_printed_records(document):
    yield from (record for part in document.parts if (record := list_record(part)))
    yield from _split_fields(document)
    yield from table_records(document)
    yield from metric_columns(document)
    yield from indexed_table_rows(document)


def reference_record(wanted):
    origin = wanted["source"]
    part = Part(wanted["text"], origin, 0, wanted["role"], tuple(wanted.get("scope", ())), tuple(wanted.get("parents", ())))
    record = list_record(part)
    if record and (context := wanted.get("unit_context")):
        unit, currency = _unit(context["text"])
        if unit:
            return replace(record, fields=tuple(replace(field, unit=unit, currency=currency,
                unit_source=context["source"]) if not field.unit and exact_number(field.value) is not None else field
                for field in record.fields))
    return record


def record_fields(record):
    """Offer typed positions from the record, with independent label and value cuts."""
    if record.orientation == "indexed_row":
        return
    for field in record.fields:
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
        if field.period:
            labels = (*[header.text for header in field.headers], field.label)
            qualifiers["period"] = next((item for item in labels if paired_period(item)), field.period)
            qualifier_sources["period"] = _period_source(field)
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
            period = _period_match(part)
            if period:
                part = part[:period.start()] + part[period.end():]
            part = _UNIT_WORDS.sub("", part).strip(" /：:()（）")
            part = re.sub(r"(?<=[\u3400-\u9fff])\s+(?=[\u3400-\u9fff])", "", part)
            if part:
                pieces.append(part)
        label = " / ".join(pieces)
        if _SPAN_CHANGE.search(label):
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
        if field.currency:
            qualifiers["currency"] = field.currency
            qualifier_sources["currency"] = field.unit_source or field.source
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
        if record.section:
            source["record_section_source"] = record.section.source
        if label and label != "definition":
            if record.part.table:
                source["row_label"] = record.part.text
                source["subject_source"] = record.part.source
            yield {**source, "attribute": label, "subject": record.name, "attribute_source": field.label_source}
        elif field.period or label == "definition":
            yield {**source, "attribute": record.name, "subject": "", "attribute_source": record.part.source}


def _header_source(field, pattern):
    return next((cell.source for cell in field.headers if pattern.search(cell.text)), field.label_source)


def _period_source(field):
    return next((cell.source for cell in reversed(field.headers) if _axis(cell.text)[0] == field.period), field.label_source)
