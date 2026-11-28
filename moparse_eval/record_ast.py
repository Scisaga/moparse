"""Read a record's printed row path, fields and period groups from its own syntax."""

from __future__ import annotations

import re
from collections import defaultdict

from .measurement_evidence import _CURRENCY_TEXT, read_measurement_label, read_measurement_literal, read_unit_token
from .period_evidence import calendar_date, full_period_column, period_column as _period

_PAIR = re.compile(r"\s*([^;；:：\n]+?)\s*[:：]\s*(.+)", re.S)
_BASIS = re.compile(r"年末|月均|年初|期末|期初|日均|季末|季均|期均")
_OPERATOR = re.compile(r"(?:>=|<=|≥|≤|>|<|=)")
_STATUS = re.compile(r"不[适適]用|N/?A|—|–|-", re.I)
_COLUMN_CURRENCY = re.compile(rf'\s*[,，]\s*({_CURRENCY_TEXT})\s*列*\s*[:：]\s*', re.I)
_UNIT_AXIS = re.compile(
    r"(?:(?:财务|財務|主要|金融|业务|業務)*)?(?:指标|指標|项目|項目)|(?:financial\s+)?(?:metrics?|items?|indicators?)",
    re.I,
)


def _token(text, origin, start, stop):
    while start < stop and text[start].isspace():
        start += 1
    while stop > start and text[stop - 1].isspace():
        stop -= 1
    base = origin.get("text_span", [0])[0]
    return {
        "text": text[start:stop],
        "source": {**origin, "text_span": [base + start, base + stop]},
    }


def _field(label, value, *, explicit_cell=False):
    """A status is a printed value. An empty/unsupported operand has no numeric reading."""
    raw = value["text"]
    op = _OPERATOR.match(raw)
    offset = op.end() if op else 0
    value_start, value_end = value["source"]["text_span"]
    operand_source = {**value["source"], "text_span": [value_start + offset, value_end]}
    measured = read_measurement_literal(raw[offset:], operand_source)
    field = {"kind": "field", "label": label, "value": value}
    header = read_measurement_label(label["text"], label["source"], scalar_field=measured["matched"])
    if header["matched"]:
        field["printed_label"] = label
        field["label"] = {"text": header["label"], "source": header["sources"]["label"]}
    if measured["matched"]:
        field["number"] = {"text": measured["value"], "source": measured["sources"]["value"]}
        if op:
            field["operator"] = _token(raw, value["source"], 0, op.end())
        qualifier = (
            measured
            if measured["unit"] or measured["currency"] or measured["currency_symbol"]
            else header
        )
        for key in ("unit", "currency", "currency_symbol"):
            if qualifier[key]:
                field[key] = {"text": qualifier[key], "source": qualifier["sources"][key]}
    elif _STATUS.fullmatch(raw):
        field["status"] = value
    elif explicit_cell:
        field["reading"] = "opaque" if raw else "empty"
    else:
        return None
    return field


def _named_field(part):
    text, source = part["text"], part["source"]
    pair = _PAIR.fullmatch(text)
    if pair:
        return _field(_token(text, source, *pair.span(1)), _token(text, source, *pair.span(2)))
    # A printed bound separates a column name from its inequality operand.
    op = _OPERATOR.search(text)
    basis = _BASIS.match(text)
    cut = op.start() if op and op.start() else basis.end() if basis else None
    if cut is None and (status := re.fullmatch(r"(.+?)(不[适適]用|N/?A)", text, re.I)):
        cut = status.end(1)
    if not cut or cut >= len(text):
        return None
    return _field(_token(text, source, 0, cut), _token(text, source, cut, len(text)))


def _weight_printed_fields(text, fields_and_ends):
    from .three_layer import canonical

    start = 0
    for index, (field, end) in enumerate(fields_and_ends):
        stop = len(text) if index == len(fields_and_ends) - 1 else end
        field['source_weight'] = len(canonical(text[start:stop]))
        start = stop


def read_explicit_column_record(text, source):
    """Read a named row with repeated 'date / field: value (unit: ...)' slots."""
    if not re.search(r'[;；]', text) or not _UNIT_AXIS.match(text.strip()):
        return None
    pieces = [_token(text, source, *m.span()) for m in re.finditer(r'[^;；]+', text.rstrip().removesuffix('。'))]
    if len(pieces) < 4 or len(pieces) != len(re.findall(r'[;；]', text)) + 1:
        return None
    row = _PAIR.fullmatch(pieces[0]['text'])
    if not row or not _UNIT_AXIS.fullmatch(row[1].strip()):
        return None
    name = _token(pieces[0]['text'], pieces[0]['source'], *row.span(2))
    row_path, offset = [], 0
    for split in re.finditer(r'\s+/\s+', name['text']):
        token = _token(name['text'], name['source'], offset, split.start())
        end = len(token['text'].rstrip(':：'))
        row_path.append(_token(token['text'], token['source'], 0, end))
        offset = split.end()
    label = _token(name['text'], name['source'], offset, len(name['text']))
    row_path.append(label)
    if any(not part['text'] or re.search(r'[:：]', part['text']) for part in row_path):
        return None
    if (not re.search(r' / |[（(](?:单位|單位|units?)\s*[:：]', text, re.I)
            and not read_measurement_label(label['text'],label['source'])['matched']):
        return None
    children, periods, paths = [], {}, set()
    weighted_fields = []
    for part in pieces[1:]:
        raw, origin = part['text'], part['source']
        pair = _PAIR.fullmatch(raw)
        if not pair:
            return None
        key = _token(raw, origin, *pair.span(1))
        value = _token(raw, origin, *pair.span(2))
        period = None
        single = False
        selector = re.fullmatch(r'(.+?)\s+/\s+([^/]+)', key['text'])
        if selector:
            period = _token(key['text'], key['source'], *selector.span(1))
            if not full_period_column(period['text']):
                return None
            key = _token(key['text'], key['source'], *selector.span(2))
        elif full_period_column(key['text']):
            period, key, single = key, label, True
        elif '/' in key['text'] or _period(key['text']):
            return None
        unit = re.fullmatch(r'(.+?)\s*([（(](?:单位|單位|units?)\s*[:：][^()（）]+[）)])', value['text'], re.I)
        declaration = None
        if unit:
            suffix = _token(value['text'], value['source'], *unit.span(2))
            declaration = read_record_unit_declaration(suffix['text'], suffix['source'])
            if not declaration:
                return None
            value = _token(value['text'], value['source'], *unit.span(1))
        field = _field(key, value)
        if not field:
            from .series_requirements import printed_comparison_basis

            if (period or not printed_comparison_basis(key['text'], key['source'])
                    or not re.fullmatch(r'[(]\d+(?:\.\d+)?[%‰][)]|（\d+(?:\.\d+)?[%‰]）', value['text'])):
                return None
            inner = _token(value['text'], value['source'], 1, len(value['text'])-1)
            field = _field(key, inner)
            if not field:
                return None
            field.update(value=value, accounting_sign_sources=[
                _token(value['text'], value['source'], i,i+1)['source'] for i in (0,len(value['text'])-1)])
        if single:
            field['period_value'] = True
        if declaration:
            for role, token in declaration['roles'].items():
                if role in field and field[role]['text'] != token['text']:
                    return None
                field[role] = token
        path = (period['text'] if period else None, key['text'])
        if path in paths:
            return None
        paths.add(path)
        weighted_fields.append((field, origin['text_span'][1] - source.get('text_span', [0])[0]))
        if not period:
            children.append(field)
            continue
        if period['text'] not in periods:
            node = {'kind': 'period', 'label': period, 'children': []}
            periods[period['text']] = node
            children.append(node)
        field['period_source'] = period['source']
        periods[period['text']]['children'].append(field)
    if len(periods) < 2:
        return None
    if any(child.get('accounting_sign_sources') for child in children):
        from app.utils.measurement import unit_kind

        if any(unit_kind(f.get('unit', {}).get('text', '')) != 'money' for node in periods.values() for f in node['children']):
            return None
    _weight_printed_fields(text, weighted_fields)
    return {'kind': 'record', 'row_path': row_path, 'children': children, 'source': source}


def read_axis_record(text, source):
    """Read a printed metric row with full period and category paths per cell."""
    if len(re.findall(r'[;；]', text)) < 2 or not re.search(r'\s/\s', text):
        return None
    from .source_spans import identity_text

    body = text.rstrip()
    if body.endswith(('。', '.')):
        body = body[:-1]
    parts = re.split(r'[;；]', body)
    if any(not part.strip() for part in parts):
        return None
    label = _token(body, source, 0, len(parts[0]))
    if not any(c.isalpha() for c in label['text']) or re.search(r'[:：\n。！？!?]', label['text']):
        return None
    cursor = len(parts[0]) + 1
    fields, paths = [], set()
    for raw in parts[1:]:
        part = _token(body, source, cursor, cursor + len(raw))
        cursor += len(raw) + 1
        pair = _PAIR.fullmatch(part['text'])
        if not pair:
            return None
        key = _token(part['text'], part['source'], *pair.span(1))
        value = _token(part['text'], part['source'], *pair.span(2))
        # Compact rendering appends a unit to the last column-header token.
        # Keep its cut separate from the category label this cell belongs to.
        field = _field(label, value)
        if not field:
            return None
        unit = re.fullmatch(r'(.+?)([$¥￥€£](?:[a-zA-Z]+|[’\x27]000)?)', key['text'])
        if unit:
            token = _token(key['text'], key['source'], *unit.span(2))
            measure = read_unit_token(token['text'], token['source'])
            if not measure['matched']:
                return None
            key = _token(key['text'], key['source'], *unit.span(1))
            for role in ('unit', 'currency', 'currency_symbol'):
                if measure[role]:
                    if role in field and field[role]['text'] != measure[role]:
                        return None
                    field[role] = {'text': measure[role], 'source': measure['sources'][role]}
        path, start = [], 0
        for separator in re.finditer(r'\s+/\s+', key['text']):
            path.append(_token(key['text'], key['source'], start, separator.start()))
            start = separator.end()
        path.append(_token(key['text'], key['source'], start, len(key['text'])))
        if (len(path) < 2 or not full_period_column(path[0]['text'])
                or any(not p['text'] or not any(c.isalpha() for c in p['text']) for p in path[1:])):
            return None
        identity = tuple(identity_text(p['text']) for p in path)
        if identity in paths:
            return None
        paths.add(identity)
        headers = [{'role': 'period' if i == 0 else 'column_group', **token} for i, token in enumerate(path)]
        fields.append({**field, 'column_path': headers, 'column_label': key})
    if not any(field.get('number') for field in fields):
        return None
    return {'kind': 'record', 'row_path': [label], 'fields': fields, 'source': source}


def validate_axis_records(evidence):
    """Check that flattened record bindings still read their own printed axes."""
    from .source_spans import _identity

    units = [u for u in evidence['syntax'] if u.get('printed_axis_record')]
    facts, bindings = defaultdict(list), defaultdict(list)
    for item in evidence['business']:
        if item.get('printed_column_path'):
            facts[_identity(item['source'])].append(item)
    if not (units or facts):
        return
    for edge in evidence['relations']:
        if edge['type'] == 'field_binding':
            bindings[edge.get('fact_id')].append(edge)
    for unit in units:
        parsed = read_axis_record(unit['text'], unit['source'])
        items = facts.pop(_identity(unit['source']), ())
        if parsed is None or len(items) != len(parsed['fields']):
            raise ValueError('printed axis record differs from its original cells')
        for field, item in zip(parsed['fields'], items, strict=True):
            column, headers = field['column_label'], field['column_path']
            value = field.get('number') or field['value']
            qualifier_sources = {key: field[key]['source'] for key in ('unit', 'currency') if field.get(key)}
            links = bindings[item['id']]
            if (item['attribute'] != field['label']['text'] or item['attribute_source'] != field['label']['source']
                    or item['identity_facets'].get('list_parents') != [column['text']]
                    or item['printed_column_path'] != column or item['header_evidence'] != headers
                    or item['value'] != value['text'] or item['value_source'] != value['source']
                    or any(item['qualifiers'].get(key) != field[key]['text']
                           or item['qualifier_sources'].get(key) != source for key, source in qualifier_sources.items())
                    or len(links) != 1 or links[0]['binding_evidence'].get('headers') != headers
                    or links[0]['right']['identity_facets'].get('list_parents') != [column['text']]):
                raise ValueError('printed axis field is detached from its own header or value')
    if facts:
        raise ValueError('printed column evidence has no original record')


def read_list_record(text, source):
    if explicit := read_explicit_column_record(text, source):
        return explicit
    if not re.search(r"[;；]", text):
        return None
    row = re.match(r"\s*([^:：;；\n]+?)\s*[:：;；]\s*", text)
    if not row:
        return None
    label = _token(text, source, *row.span(1))
    cursor, end = row.end(), len(text.rstrip())
    if text[end - 1 : end] in {".", "。"}:
        end -= 1
    named_metric = False
    if _UNIT_AXIS.fullmatch(label['text']) and re.search(r'[:：]', row[0]):
        metric = re.match(r'([^;；:：\n]+?)\s*[;；]\s*', text[cursor:end])
        if metric and not _period(metric[1]):
            label = _token(text, source, cursor + metric.start(1), cursor + metric.end(1))
            cursor += metric.end()
            named_metric = True
    children, dates, paths = [], set(), set()
    for part in re.finditer(r"[^;；]+", text[cursor:end]):
        piece = _token(text, source, cursor + part.start(), cursor + part.end())
        content, origin = piece["text"], piece["source"]
        period = _period(content)
        if not period:
            child = _named_field(piece)
            if not child or child["label"]["text"] in paths:
                return None
            paths.add(child["label"]["text"])
            children.append(child)
            continue
        marker = _token(content, origin, *period.span())
        if marker["text"] in dates:
            return None
        dates.add(marker["text"])
        begin = period.end()
        if sep := re.match(r"\s*[:：]\s*", content[begin:]):
            begin += sep.end()
        # An enumeration delimiter splits sibling fields only within this period.
        scalar = _field(label, _token(content, origin, begin, len(content)))
        members = [scalar] if scalar else []
        if not scalar:
            for segment in re.finditer(r"[^、|]+", content[begin:]):
                field = _named_field(
                    _token(content, origin, begin + segment.start(), begin + segment.end())
                )
                if not field or any(m["label"]["text"] == field["label"]["text"] for m in members):
                    return None
                members.append(field)
        if not members:
            return None
        children.append({"kind": "period", "label": marker, "children": members})
    if not dates or (named_metric and len(dates) < 2):
        return None
    fields = [f for c in children for f in (c["children"] if c["kind"] == "period" else [c])]
    _weight_printed_fields(text, [(f, f['value']['source']['text_span'][1] - source.get('text_span',[0])[0]) for f in fields])
    first = fields[0]
    metric = first['label'] if first.get('printed_label') == label else label
    return {"kind": "record", "row_path": [metric], "children": children, "source": source}


def read_scoped_year_fields(text, source):
    """Read a flat list record with a printed scope and individually qualified years."""
    if not re.match(r"\s*(?:范围|範圍|Scope)\s*[:：]", text, re.I):
        return None
    end = len(text.rstrip().removesuffix("。").removesuffix(".")) if text.rstrip().endswith(("。", ".")) else len(text)
    pieces = [_token(text, source, m.start(), m.end()) for m in re.finditer(r"[^；;]+", text[:end])]
    if len(pieces) < 4 or len(re.findall(r"[；;]", text[:end])) != len(pieces) - 1:
        return None
    declaration = re.fullmatch(r"(?:范围|範圍|Scope)\s*[:：]\s*(.+)", pieces[0]["text"], re.I)
    metric = pieces[1]
    row_path = []
    previous = 0
    for split in re.finditer(r'\s+/\s+', metric['text']):
        row_path.append(_token(metric['text'], metric['source'], previous, split.start()))
        previous = split.end()
    row_path.append(_token(metric['text'], metric['source'], previous, len(metric['text'])))
    if not declaration or any(not part["text"] or re.search(r"[:：].", part["text"]) for part in row_path):
        return None
    scope = _token(pieces[0]["text"], pieces[0]["source"], *declaration.span(1))
    note, note_label, seen_note, fields, periods = None, None, False, [], set()
    for part in pieces[2:]:
        literal, origin = part["text"], part["source"]
        marker = re.fullmatch(r"(附注|附註|Notes?)\s*[:：]\s*(.*)", literal, re.I)
        if marker and not seen_note:
            note_label = _token(literal, origin, *marker.span(1))
            note = _token(literal, origin, *marker.span(2)) if marker[2] else None
            seen_note = True
            continue
        field = re.fullmatch(r"(?P<period>[^:：]+?)\s*[:：]\s*(?P<value>.*?)"
                             r"(?:\s*(?P<open>[（(])\s*(?:单位|單位|Units?)\s*[:：]\s*(?P<unit>.*?)\s*(?P<close>[)）]))?",
                             literal, re.I)
        if not field or not full_period_column(field["period"]) or field["period"] in periods:
            return None
        value = _token(literal, origin, *field.span("value"))
        reading = read_measurement_literal(value["text"], value["source"])
        if value["text"] and not reading["matched"]:
            return None
        measurement = reading if reading.get('unit') else None
        if field["open"]:
            if {"(": ")", "（": "）"}[field["open"]] != field["close"] or measurement:
                return None
            start, stop = field.span("unit")
            if literal[start:stop].startswith(("(", "（")):
                if {"(": ")", "（": "）"}[literal[start]] != literal[stop - 1]:
                    return None
                start, stop = start + 1, stop - 1
            unit = _token(literal, origin, start, stop)
            measurement = read_unit_token(unit["text"], unit["source"])
            if not measurement["matched"]:
                return None
        periods.add(field["period"])
        fields.append({"period": _token(literal, origin, *field.span("period")), "value": value, "measurement": measurement})
    if len(fields) < 2:
        return None
    return {"scope": scope, "metric": row_path[-1], "groups": row_path[:-1],
            "note": note, "note_label": note_label, "fields": fields}


def _annual_grid(table, by_row, top, heads):
    """One explicit column-header band with dated columns and a local metric."""
    if (len(heads) < 2 or [h['col'] for h in heads] != list(range(len(heads)))
            or any(h['row_span'] != 1 or h['col_span'] != 1 or not (
                h['native_declarations'].get('native_header_tag') or h['native_declarations'].get('is_column_header'))
                   for h in heads)):
        return
    dates = [h['text'].strip() for h in heads[1:]]
    if len(set(dates)) != len(dates) or not all(full_period_column(d) for d in dates):
        return
    for row in sorted(r for r in by_row if r > top):
        cells = sorted(by_row[row], key=lambda c: c['col'])
        if (len(cells) != len(heads) or [c['col'] for c in cells] != list(range(len(heads)))
                or any(c['row_span'] != 1 or c['col_span'] != 1 for c in cells)
                or any(c['native_declarations'].get('native_header_tag') for c in cells[1:])):
            break
        label = _cell_label(cells[0])
        if not label['text']:
            continue
        fields = [_field(label, _cell_label(cell), explicit_cell=True) for cell in cells[1:]]
        if not any(f.get('number') or f.get('status') for f in fields):
            break
        yield cells[0]['index'], {'kind': 'record', 'source': cells[0]['source'], 'table_source': table,
            'row_axis': _cell_label(heads[0]), 'row_path': [fields[0]['label']], 'children': [
                {'kind': 'period', 'label': _cell_label(h), 'children': [f]} for h, f in zip(heads[1:], fields)]}


def _grid_records(table, cells):
    """Accept two explicit header levels and a named row axis in one physical table."""
    by_row = defaultdict(list)
    for c in cells:
        if not all(type(c.get(k)) is int for k in ("row", "col")):
            return
        by_row[c["row"]].append(c)
    if len(by_row) < 2:
        return
    top = min(by_row)
    heads = sorted(by_row[top], key=lambda c: c["col"])
    if not heads or heads[0]["col"] != 0:
        return
    axis = heads[0]
    yield from _grid_note_records(table, by_row, heads)
    if axis['row_span'] == 1 and all(full_period_column(h['text'].strip()) for h in heads[1:]):
        yield from _annual_grid(table, by_row, top, heads)
        return
    if len(by_row) < 3:
        return
    corner = None
    if axis["row_span"] == 1 and not axis["text"].strip():
        below = [
            c
            for c in by_row[top + 1]
            if c["col"] == 0
            and c["row_span"] == 1
            and c["col_span"] == axis["col_span"]
            and c["text"].strip()
        ]
        if len(below) != 1:
            return
        corner, axis = axis, below[0]
    elif axis["row_span"] != 2 or not axis["text"].strip():
        return
    decl = axis.get("native_declarations", {})
    if not (
        decl.get("native_header_tag")
        or decl.get("is_column_header")
        or _UNIT_AXIS.fullmatch(axis["text"].strip())
    ):
        return
    width, columns, groups, dated = axis["col_span"], {}, [], set()
    plain_headers, subcolumns = set(), set()
    if width < 1:
        return
    end = width
    for head in heads[1:]:
        col, span = head["col"], head["col_span"]
        if col != end or span < 1:
            return
        end += span
        name = head["text"].strip()
        if not name:
            return
        period = _period(name)
        if period and period.end() == len(name) and span >= 2 and head["row_span"] == 1:
            identity = calendar_date(name) or name
            if identity in dated:
                return
            dated.add(identity)
            leaves = sorted(
                (c for c in by_row[top + 1] if col <= c["col"] < end),
                key=lambda c: c["col"],
            )
            if (
                [c["col"] for c in leaves] != list(range(col, end))
                or any(
                    c["row_span"] != 1 or c["col_span"] != 1 or not c["text"].strip()
                    for c in leaves
                )
                or len({c["text"].strip() for c in leaves}) != span
            ):
                return
            groups.append((head, leaves))
            columns.update((c["col"], c) for c in leaves)
            subcolumns.update(range(col, end))
        elif head["row_span"] == 2 and span == 1 and not period:
            if name in plain_headers:
                return
            plain_headers.add(name)
            groups.append((None, [head]))
            columns[col] = head
        else:
            return
    if (
        len(dated) < 2
        or set(columns) != set(range(width, end))
        or sorted(c["col"] for c in by_row[top + 1] if c is not axis) != sorted(subcolumns)
    ):
        return
    label_cells = [c for c in cells if c["row"] >= top + 2 and c["col"] < width]
    for row in sorted(r for r in by_row if r >= top + 2):
        local = by_row[row]
        if any(
            c["native_declarations"].get("native_attributes", {}).get("scope")
            in {"col", "colgroup"}
            or c["col_span"] > 1
            and _period(c["text"].strip())
            for c in local
        ):
            break
        if any(_UNIT_AXIS.fullmatch(c["text"].strip()) for c in local if c["col"] == 0):
            break
        if any(c["col"] >= end for c in local):
            break
        labels = sorted(
            (c for c in label_cells if c["row"] <= row < c["row"] + c["row_span"]),
            key=lambda c: c["col"],
        )
        coverage = [i for c in labels for i in range(c["col"], c["col"] + c["col_span"])]
        if coverage != list(range(width)) or any(not c["text"].strip() for c in labels):
            continue
        data = {c["col"]: c for c in local if c["col"] >= width}
        if len(data) != len([c for c in local if c["col"] >= width]):
            continue
        if set(data) != set(columns) or any(
            c["row_span"] != 1
            or c["col_span"] != 1
            or c["native_declarations"].get("native_attributes", {}).get("headers")
            for c in data.values()
        ):
            continue
        children = []
        for parent, headers in groups:
            fields = [
                _field(_cell_label(h), _cell_label(data[h["col"]]), explicit_cell=True)
                for h in headers
            ]
            children.extend(
                [{"kind": "period", "label": _cell_label(parent), "children": fields}]
                if parent
                else fields
            )
        anchor = labels[-1]
        if anchor["row"] == row and anchor["row_span"] == 1:
            split_parent = None
            # Separate native row keys can contain opposite pieces of a book
            # title. A following data row cannot complete the parent of this one.
            if len(labels) > 1:
                parent = labels[-2]
                following = [c for c in label_cells if c['row'] == row+1 and c['col'] == parent['col']]
                next_names = [c for c in label_cells if c['row'] == row+1 and c['col'] == anchor['col']]
                if (parent['row'] == row and parent['row_span'] == 1 and parent['text'].count('《')>parent['text'].count('》')
                        and len(following) == len(next_names) == 1 and following[0]['row_span'] == 1
                        and following[0]['text'].count('》')>following[0]['text'].count('《')
                        and next_names[0]['text'].strip() and next_names[0]['text'] != anchor['text']
                        and any(c['col'] in columns and c['text'].strip() for c in by_row.get(row+1, []))):
                    split_parent = {'first':_cell_label(parent), 'following':_cell_label(following[0]),
                                    'following_row':_cell_label(next_names[0]), 'table':table}
            yield (
                anchor["index"],
                {
                    "kind": "record",
                    "row_path": [_cell_label(c) for c in labels],
                    "children": children,
                    "source": anchor["source"],
                    "table_source": table,
                    "row_axis": _cell_label(axis),
                    **({"split_parent_cells":split_parent} if split_parent else {}),
                    **({"blank_corner": _cell_label(corner)} if corner else {}),
                },
            )


def _cell_label(cell):
    return _token(cell["text"], cell["source"], 0, len(cell["text"]))


def _note_record(label, field=None):
    """A list can put a note inside the metric qualifier that a table prints separately."""
    raw, origin = label['text'], label['source']
    if field is None:
        form = re.fullmatch(r'(?P<name>[^()（）:：；;。]+?)\s*[（(](?:(?P<basis>[^()（）,，；;。]+?)\s*[,，]\s*)?'
                            r'(?P<label>附[注註]|Note)\s*(?P<id>\d+)[)）]', raw, re.I)
        if not form or not (raw.endswith('）') if '（' in raw else raw.endswith(')')):
            return None
        field = {'kind': 'field', 'label': _token(raw, origin, *form.span('label')),
                 'value': _token(raw, origin, *form.span('id')), 'note_identifier': True}
    else:
        form = re.fullmatch(r'(?P<name>[^()（）:：；;。]+?)(?:\s*[（(](?P<basis>[^()（）；;。]+?)[)）])?', raw)
        if not form:
            return None
    path = [_token(raw, origin, *form.span(k)) for k in ('name', 'basis') if form[k]]
    return {'kind': 'record', 'note_record': True, 'source': origin, 'row_path': path, 'children': [field]}


def _grid_note_records(table, by_row, heads):
    columns = sorted(heads, key=lambda c: c['col'])
    if (len(columns) < 4 or [h['col'] for h in columns] != list(range(len(columns))) or
            not re.fullmatch(r'附[注註]|Notes?', columns[1]['text'].strip(), re.I)
            or not all(full_period_column(c['text'].strip()) for c in columns[2:])
            or any(c['row_span'] != 1 or c['col_span'] != 1 for c in columns)):
        return
    for r in sorted(by_row)[1:]:
        row = sorted(by_row[r], key=lambda c: c['col'])
        if (len(row) != len(columns) or [c['col'] for c in row] != list(range(len(columns)))
                or any(c['row_span'] != 1 or c['col_span'] != 1 for c in row)):
            break
        if not row[0]['text'].strip() or any(c['text'].strip() for c in row[2:]):
            continue
        note = _cell_label(row[1])
        if not note['text'].isdigit():
            continue
        field = {'kind': 'field', 'label': _cell_label(columns[1]), 'value': note, 'note_identifier': True}
        if record := _note_record(_cell_label(row[0]), field):
            yield row[0]['index'], {**record, 'table_source': table, 'row_axis': _cell_label(columns[0])}


def _dated_fields(block, text, facts, literals):
    """Expose already bound values as children, retaining each independent owner."""
    if len(facts) < 2:
        return None
    source = block["content"]["source"]
    label_source = facts[0].get("attribute_source")
    if not label_source or not label_source.get("text_span"):
        return None
    from .source_spans import _identity

    def printed(token):
        origin = token["source"]
        if not origin.get("text_span"):
            return False
        a, b = origin["text_span"]
        return any(
            offset <= a <= b <= offset + len(raw) and raw[a - offset : b - offset] == token["text"]
            for offset, raw in literals.get(_identity(origin), ())
        )

    if _identity(source) != _identity(label_source) or any(
        f.get("attribute_source") != label_source for f in facts
    ):
        return None
    offset = source["text_span"][0]
    a, b = label_source["text_span"]
    if not source["text_span"][0] <= a < b <= source["text_span"][1]:
        return None
    label = _token(text, source, a - offset, b - offset)
    if label["text"] != facts[0]["attribute"]:
        return None
    children = []
    for fact in facts:
        period = fact["role_basis"]["period_selector"]
        cut = fact.get("value_source", {})
        if not cut.get("text_span") or _identity(cut) != _identity(source):
            return None
        lo, hi = cut["text_span"]
        if (
            not b <= lo < hi <= source["text_span"][1]
            or text[lo - offset : hi - offset] != fact["value"]
        ):
            return None
        child = {"kind": "field", "label": label, "value": {"text": fact["value"], "source": cut}}
        for key in ("unit", "currency", "note"):
            if key in fact.get("qualifier_sources", {}) and key in fact.get("qualifiers", {}):
                token = {
                    "text": fact["qualifiers"][key],
                    "source": fact["qualifier_sources"][key],
                }
                if printed(token):
                    child[key] = token
        if "unit" in child and "currency" not in child:
            unit = child["unit"]
            currency = read_unit_token(unit["text"])
            if currency["matched"] and currency["currency"]:
                child["currency"] = _token(unit["text"], unit["source"], *currency["currency_span"])
        if "source" not in period or "text" not in period or not printed(period):
            return None
        children.append(
            {
                "kind": "period",
                "label": {"text": period["text"], "source": period["source"]},
                "children": [child],
            }
        )
    if len({c["label"]["text"] for c in children}) != len(children):
        return None
    record = {
        "kind": "record",
        "row_path": [label],
        "source": source,
        "children": children,
        "comparison": "existing_typed_owners",
    }
    note = re.search(r"[（(](?:附[注註]|Notes?)\s*([0-9]+)[)）]$", label["text"], re.I)
    if note:
        record["note"] = _token(label["text"], label["source"], *note.span(1))
    return record


def attach_records(blocks, units, facts):
    from .source_spans import _identity
    from .native_grid_fields import table_source_owns

    tables = [b for b in blocks if b["role"] == "table"]
    explicit_tables = {}
    by_table = defaultdict(list)
    ancestors = []
    dated = defaultdict(list)
    literals = defaultdict(list)
    for block, unit in zip(blocks, units, strict=True):
        if block.get("content"):
            source = block["content"]["source"]
            literals[_identity(source)].append((source["text_span"][0], unit["text"]))
    for fact in facts:
        basis = fact.get("role_basis")
        if isinstance(basis, dict) and isinstance(basis.get("period_selector"), dict):
            dated[_identity(fact.get("value_source", fact["source"]))].append(fact)
    for i, (block, unit) in enumerate(zip(blocks, units, strict=True)):
        if block["role"] == "table_cell":
            if unit.get("table_source"):
                table = unit["table_source"]
                identity = _identity(table)
                if identity not in explicit_tables:
                    explicit_tables[identity] = len(tables)
                    tables.append({"source": table, "scope": block["scope"]})
                owners = [explicit_tables[identity]]
            else:
                owners = [
                    n
                    for n, t in enumerate(tables)
                    if table_source_owns(t["source"], block["source"])
                ]
            if len(owners) == 1:
                by_table[owners[0]].append(
                    {
                        "index": i,
                        "text": unit["text"],
                        "source": block["source"],
                        "row": unit.get("row", block["source"].get("row")),
                        "col": unit.get(
                            "col", block["source"].get("col", block["source"].get("column"))
                        ),
                        **block["cell_structure"],
                    }
                )
        if block["role"] not in {"item", "list_item", "parent_label"}:
            ancestors.clear()
            continue
        parents = block.get("parents", [])
        ancestors = ancestors[: len(parents)]
        path = [p["token"] for p in ancestors]
        scope = block["scope"]
        local = all(p["scope"] == scope for p in ancestors) and [p["text"] for p in path] == parents
        raw = unit['text']
        row = _dated_fields(block, raw, dated.get(_identity(block["source"]), ()), literals) if local else None
        if local and not row:
            row = read_list_record(raw, block["content"]["source"])
        if local and not row:
            row = _note_record(_token(raw, block["content"]["source"], 0, len(raw)))
        if local and not row and unit.get('printed_record_scope'):
            record = read_scoped_year_fields(raw, block["content"]["source"])
            if (record and record['scope']['text'] == unit['printed_record_scope']['title']['text'] and record['note']
                    and all(not f['value']['text'] for f in record['fields'])):
                field = {'kind': 'field', 'label': record['note_label'], 'value': record['note'], 'note_identifier': True}
                row = _note_record(record['metric'], field)
                if row:
                    path, scope = record['groups'], [record['scope']['text']]
        if local and not row and path:
            period = _period(raw)
            tail = raw[period.end():] if period else ''
            column = _COLUMN_CURRENCY.match(tail)
            declared = re.match(r'\s*[,，]\s*([^:：,，]+?)\s*[:：]\s*', tail)
            origin = block['content']['source']
            measure = None
            if declared:
                token = _token(raw, origin, period.end() + declared.start(1), period.end() + declared.end(1))
                measure = read_unit_token(token['text'], token['source'])
            separator = column or (declared if measure and measure['matched'] else None) or re.match(r'\s*[:：]\s*', tail)
            if separator:
                value = _token(raw, origin, period.end() + separator.end(), len(raw.rstrip('。')))
                field = _field(path[-1], value)
                if field and separator is declared:
                    for role in ('unit', 'currency', 'currency_symbol'):
                        if measure[role]:
                            if role in field and field[role]['text'] != measure[role]:
                                field = None
                                break
                            field[role] = {'text': measure[role], 'source': measure['sources'][role]}
                if field:
                    if column:
                        field['column_currency'] = _token(raw, origin, period.end() + column.start(1),
                                                          period.end() + column.end(1))
                    row = {'kind': 'record', 'period_item': True, 'source': origin, 'row_path': [field['label']],
                           'children': [{'kind': 'period', 'label': _token(raw, origin, *period.span()),
                                         'children': [field]}]}
                    path = path[:-1]
        if row:
            row["row_path"] = path + row["row_path"]
            row["scope"] = scope
            block["record"] = row
        if local:
            ancestors.append(
                {
                    "scope": scope,
                    "token": _token(unit["text"], block["source"], 0, len(unit["text"])),
                }
            )
    for n, cells in by_table.items():
        for i, record in _grid_records(tables[n]["source"], cells):
            fields = [
                f
                for c in record["children"]
                for f in (c["children"] if c["kind"] == "period" else [c])
            ]
            if len(_paths(record)) != len(fields) or not any(
                "number" in f or "status" in f or f.get("note_identifier") for f in fields
            ):
                continue
            record["scope"] = tables[n]["scope"]
            blocks[i]["record"] = record
    _attach_unit_declarations(blocks, units)


def read_record_unit_declaration(text, source):
    """Read a complete printed declaration, optionally followed by its explicit column list."""
    match = re.fullmatch(
        r"\s*([（(])?\s*(?:金额单位|金額單位|货币单位|貨幣單位|单位|單位|Units?)\s*[:：]\s*"
        r"([^()（）.。;；:\n：]+?)\s*([）)])?\s*(?:[.。]\s*"
        r"(?:(?:各|每)(?:年|期)(?:分别|分別)?列(?:示|出)?([^。.;；]+)[。.]?)?)?\s*",
        text,
        re.I,
    )
    if not match or {"（": "）", "(": ")", None: None}[match[1]] != match[3]:
        return None
    token = _token(text, source, *match.span(2))
    reading = read_unit_token(token["text"], token["source"])
    if not reading["matched"]:
        return None
    labels = [v.strip() for v in re.split(r"[、,，]", match[4])] if match[4] else []
    if labels and (len(set(labels)) < 2 or len(set(labels)) != len(labels)):
        return None
    return {
        "roles": {
            k: {"text": reading[k], "source": reading["sources"][k]}
            for k in ("unit", "currency", "currency_symbol")
            if reading[k]
        },
        "source": source,
        "labels": labels,
    }


def _attach_unit_declarations(blocks, units):
    from .source_spans import _identity

    table_records = defaultdict(list)
    ancestors = set()
    for block in blocks:
        record = block.get("record")
        if record and not record.get("comparison"):
            ancestors.update(_identity(t["source"]) for t in record["row_path"][:-1])
            if record.get("table_source"):
                table_records[_identity(record["table_source"])].append(record)

    def apply(record, declaration):
        for field in _paths(record).values():
            if "number" in field and not any(
                k in field for k in ("unit", "currency", "currency_symbol")
            ):
                field.update(declaration["roles"])
                field["unit_declaration_source"] = declaration["source"]

    active, scope, schema, page = None, None, None, None
    for block, unit in zip(blocks, units, strict=True):
        role, source = block["role"], block["source"]
        if header := unit.get('physical_header_unit'):
            declaration = read_record_unit_declaration(header['text'], header['source'])
            for record in table_records[_identity(source)]:
                if declaration and not declaration['labels']:
                    apply(record, declaration)
            active = None
            continue
        if unit.get('bound_header_unit'):
            active = None
            continue
        declaration = (
            read_record_unit_declaration(unit["text"], block["content"]["source"])
            if role in {"text", "item", "table_caption"} and block.get("content")
            else None
        )
        if declaration:
            active, scope, schema, page = declaration, block["scope"], None, source.get("page")
            continue
        if not active:
            continue
        if block["scope"] != scope or page is not None and source.get("page", page) != page:
            active = None
            continue
        table = source if role == "table" else unit.get("table_source")
        if table is not None:
            # A declaration belongs to just the immediately following physical table.
            if schema is None:
                for record in table_records.get(_identity(table), []):
                    if not active["labels"] or all(
                        [f["label"]["text"] for f in period["children"]] == active["labels"]
                        for period in record["children"]
                        if period["kind"] == "period"
                    ):
                        apply(record, active)
            active = None
            continue
        record = block.get("record")
        if (
            role in {"item", "list_item", "parent_label"}
            and _identity(source) in ancestors
            and not record
        ):
            continue
        if not record or record.get("comparison"):
            active = None
            continue
        periods = [
            (p["label"]["text"], tuple(f["label"]["text"] for f in p["children"]))
            for p in record["children"]
            if p["kind"] == "period"
        ]
        if (
            not periods
            or schema is not None
            and periods != schema
            or active["labels"]
            and any(list(labels) != active["labels"] for _, labels in periods)
        ):
            active = None
            continue
        schema = periods
        apply(record, active)


def _paths(record):
    from .source_spans import identity_text

    fields = {}
    for child in record["children"]:
        if child["kind"] == "field":
            fields[("", identity_text(child["label"]["text"]))] = child
        else:
            period = child["label"]["text"]
            for field in child["children"]:
                fields[
                    (
                        calendar_date(period) or identity_text(period),
                        identity_text(field["label"]["text"]),
                    )
                ] = field
    return fields
