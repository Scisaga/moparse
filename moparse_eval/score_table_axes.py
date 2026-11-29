"""Read numbered statistical tables from native cells and serialized records."""

import re
from bisect import bisect_left
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache

from .measurement_evidence import read_unit_token
from .period_evidence import full_period_column, local_quarter_number
from .quantity import exact_number
from .record_ast import read_record_unit_declaration
from .score_document import PAGE_BANDS, PAGE_BREAKS, Part, business_text, label_key
from .score_records import _make_field, _origin, list_record

_NUMBER = re.compile(r"附表\s*(\d+(?:[.．]\d+)*)(?![\d.．])\s*(.*)")
_ROW = re.compile(r"(?:项\s*目|項\s*目|指\s*[标標]|名\s*[称稱]|items?)", re.I)
_SERIAL = re.compile(r"\s*(?:范围|範圍|scope)\s*[:：]\s*(?P<scope>[^；;]+?)\s*[；;]\s*"
                     r"(?P<key>[^；;：:]+?)\s*[:：]\s*(?P<name>[^；;]+?)\s*[；;]", re.I)
_DATE = re.compile(r"\s*[（(][^()（）；;]{2,36}[)）]\s*")
_LEVEL_HEADER = re.compile(r"(?:第)?([一二三四1-4])[级級](?:[项項]目|分[类類]|指[标標])")


@lru_cache(maxsize=2048)
def numbered_caption(text):
    # Retain dotted table numbers, signs and date delimiters. Only a spaced
    # slash between serialized title components serves as a path separator.
    if not isinstance(text, str) or not text.lstrip().startswith("附表"):
        return None
    cleaned = business_text(re.sub(r"\s+/\s+", " ", text)).strip()
    match = _NUMBER.fullmatch(cleaned)
    if match:
        return match[1], re.sub(r"\s+(?=[(])", "", match[2].strip())
    return None


@dataclass
class _Row:
    key: str
    name: str
    part: Part
    key_source: dict
    name_source: dict
    fields: tuple
    caption: str
    caption_sources: tuple
    group_cells: tuple = ()
    group_headers: tuple = ()


def _serialized(part):
    match = _SERIAL.match(part.text) if not part.table else None
    if not match or not _ROW.fullmatch(match["key"]) or not numbered_caption(match["scope"]):
        return None
    record = list_record(part)
    if not record or business_text(match["name"]) != business_text(record.name):
        return None
    scope = {**_origin(part, *match.span("scope")), "text": match["scope"]}
    return _Row(match["key"], record.name, part, _origin(part, *match.span("key")),
                _origin(part, *match.span("name")), record.fields, match["scope"], (scope,))


def _native_caption(document, first):
    parts, unit, unit_source = [], "", None
    for part in reversed(document.parts[max(0, first.position - 5):first.position]):
        if (part.table or part.role in PAGE_BANDS | PAGE_BREAKS | {"table_footnote", "image_caption"}
                or part.source.get("page") != first.source.get("page")):
            break
        declared = read_record_unit_declaration(part.text, part.source)
        if not parts and declared and not declared["labels"] and not unit:
            entry = declared["roles"]["unit"]
            unit, unit_source = entry["text"], entry["source"]
            continue
        if not (numbered_caption(part.text) or _DATE.fullmatch(part.text) or part.role in {"heading", "table_caption", "title"}):
            break
        parts.insert(0, part)
        if numbered_caption(part.text):
            text = " ".join(p.text.strip() for p in parts)
            if numbered_caption(text)[1]:
                return text, tuple({**p.source, "text": p.text} for p in parts), unit, unit_source
            break
    return None


def _row_key_width(header):
    if _ROW.fullmatch(header[0].text.strip()):
        return 1
    names = [business_text(cell.text) for cell in header]
    if names[0] in {"组别", "組別", "类别", "類別", "大类", "大類"} and _ROW.fullmatch(names[1]):
        depth = 2
    else:
        depth = 0
        for name in names:
            level = _LEVEL_HEADER.fullmatch(name)
            if not level or int(level[1].translate(str.maketrans("一二三四", "1234"))) != depth + 1:
                break
            depth += 1
    return depth if 2 <= depth < len(names) and all(
        full_period_column(name) or local_quarter_number(name) for name in names[depth:]) else 0


def _table_slots(rows, width):
    """Return the single original cell at each covered slot, retaining overlaps as unknown."""
    slots = {}
    numbers = [row for row, _ in rows]
    for index, (n, cells) in enumerate(rows):
        for cell in cells:
            col, height, span = (cell.source[k] for k in ("column", "row_span", "col_span"))
            end = n + max(1, height)
            usable = height > 0 and span == 1 and end <= numbers[-1] + 1
            stop = bisect_left(numbers, end, index)
            for row in numbers[index:stop]:
                for c in range(max(0, col), min(width, col + max(1, span))):
                    key = row, c
                    slots[key] = cell if usable and key not in slots else None
    return slots


def _body_bands(rows, header, depth):
    labels = [business_text(c.text) for c in header]
    band = []
    for row, cells in rows:
        wide_title = cells[0].source["column"] == 0 and cells[0].source["col_span"] >= len(header)
        printed = [business_text(c.text) for c in cells]
        another_header = (len(printed) > depth and printed[:depth] == labels[:depth]
                          and (printed == labels or any(exact_number(c.text) is None for c in cells[depth:])
                               or all(full_period_column(s) for s in printed[depth:])))
        if wide_title or another_header:
            if band:
                yield header, band
                band = []
            if wide_title or printed != labels or any(c.source["column"] != i or c.source["row_span"] != 1
                                                     or c.source["col_span"] != 1 for i, c in enumerate(cells)):
                return
            header = cells
        else:
            band.append((row, cells))
    if band:
        yield header, band


def _grid(document, table):
    rows = sorted(table.rows.items())
    if len(rows) < 2:
        return []
    initial_header = rows[0][1]
    if (len(initial_header) < 2 or any(c.source["column"] != i or c.source["row_span"] != 1 or c.source["col_span"] != 1
                                      for i, c in enumerate(initial_header)) or not (depth := _row_key_width(initial_header))):
        return []
    scope = _native_caption(document, initial_header[0])
    if not scope:
        return []
    caption, sources, unit, unit_source = scope
    result = []
    for header, band in _body_bands(rows[1:], initial_header, depth):
        slots = _table_slots(band, len(header))
        for n, _ in band:
            name = slots.get((n, depth - 1))
            if not name or name.row != n or name.source["row_span"] != 1:
                continue
            groups = []
            for col in range(depth - 2, -1, -1):
                if not (group := slots.get((n, col))):
                    break
                groups.append(group)
            groups.reverse()
            columns = tuple(_make_field(h.text, v.text, v.source, h.source, unit, unit_source)
                            for j, h in enumerate(header[depth:], depth) if (v := slots.get((n, j)))
                            and v.row == n and v.source["row_span"] == 1)
            if columns:
                path = " / ".join(c.text.strip() for c in (*groups, name))
                key_header = header[depth - 1]
                result.append(_Row(key_header.text, path, name, key_header.source, name.source, columns, caption, sources,
                                   tuple(groups), tuple(header[:depth]) if depth > 1 else ()))
    return result


def _groups(document):
    current = []
    for part in document.parts:
        row = _serialized(part)
        if current and (not row or numbered_caption(current[-1].caption) != numbered_caption(row.caption)
                        or current[-1].part.source.get("page") != part.source.get("page")
                        or current[-1].key != row.key):
            yield current
            current = []
        if row:
            current.append(row)
    if current:
        yield current
    for table in document.tables.values():
        if rows := _grid(document, table):
            yield rows


def _summary_owner(rows, title):
    # A one-measure summary names both its population and measure in its caption.
    # The first row must also print that population as the aggregate on the same axis.
    if len(rows) < 3 or any(len(r.fields) != 1 or not r.name or "/" in r.name for r in rows):
        return False
    first = rows[0]
    measure = first.fields[0].label
    if (exact_number(first.fields[0].value) is None
            or not all(label_key(r.fields[0].label) == label_key(measure) for r in rows)):
        return False
    title = re.sub(r"\((?:19|20)\d{2}年\d{1,2}月\d{1,2}日\)$", "", title)
    return any(title == business_text(first.name + measure + suffix) for suffix in ("简表", "簡表", "汇总表", "彙總表"))


def _row_path_sources(row):
    start, end = row.name_source.get("text_span", (0, len(row.part.text)))
    literal = row.part.text[start:end]
    sources = [{**cell.source, "text": cell.text.strip()} for cell in row.group_cells]
    offset = start
    for index, node in enumerate(re.split(r"(\s+/\s+)", literal)):
        begin = offset + len(node) - len(node.lstrip())
        offset += len(node)
        if index % 2:
            continue
        name = node.strip()
        if not name:
            return []
        sources.append({**row.name_source, "text_span": [begin, begin + len(name)], "text": name})
    return sources


def numbered_table_fields(document):
    for rows in _groups(document):
        caption = numbered_caption(rows[0].caption)
        if not caption[1]:
            continue
        names = Counter(label_key(row.name) for row in rows)
        root = rows[0]
        aggregate = _summary_owner(rows, caption[1]) and names[label_key(root.name)] == 1
        for i, row in enumerate(rows):
            if not row.name:
                continue
            subject, name_sources = row.name, [row.name_source]
            row_path = _row_path_sources(row)
            scope_sources = list(row.caption_sources)
            if aggregate and i:
                subject = root.name + " / " + row.name
                name_sources.insert(0, root.name_source)
                row_path = [*_row_path_sources(root), *row_path]
                scope_sources.append({**root.name_source, "text": root.name})
            base = {"scope": [*row.part.headings, row.caption], "scope_sources": scope_sources,
                    "record_group": "numbered_table", "numbered_caption": caption, "row_path_sources": row_path}
            if row.group_headers:
                base["row_header_sources"] = [{**header.source, "text": header.text} for header in row.group_headers]
                base["incomplete_row_path"] = len(row.group_cells) + 1 < len(row.group_headers)
            if aggregate:
                peers = {j - i: {"value": rows[j].name, "source": rows[j].name_source}
                         for j in range(max(0, i - 2), min(len(rows), i + 3)) if j != i}
                yield {**base, "role": "identity", "attribute": row.key, "subject": "", "value": subject,
                       "attribute_source": row.key_source, "source": row.name_source,
                       "value_sources": name_sources, "qualifiers": {}, "adjacent_rows": peers}
            labels = Counter(label_key(f.label) for f in row.fields)
            for field in row.fields:
                if labels[label_key(field.label)] != 1 or exact_number(field.value) is None:
                    continue
                period = field.label if full_period_column(field.label) or local_quarter_number(field.label) else None
                qualifiers, origins = {}, {}
                if period:
                    qualifiers["period"], origins["period"] = period, field.label_source
                unit = field.unit
                if not unit and field.unit_source and (part := document.part_at(field.unit_source)):
                    span = field.unit_source.get("text_span")
                    literal = part.text[slice(*span)] if span else part.text
                    if read_unit_token(literal)["matched"]:
                        unit = literal
                if unit and field.unit_source:
                    qualifiers["unit"], origins["unit"] = unit, field.unit_source
                if field.currency and (source := field.currency_source or field.unit_source):
                    qualifiers["currency"], origins["currency"] = field.currency, source
                yield {**base, "role": "metric", "attribute": subject if period else field.label,
                       "subject": "" if period else subject, "attribute_source": row.name_source if period else field.label_source,
                       **({} if period else {"subject_source": row.name_source}), "source": field.source, "value": field.value,
                       "qualifiers": qualifiers, "qualifier_sources": origins}
