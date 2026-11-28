"""Source-backed column bindings across independently read table fragments."""

from collections import Counter, defaultdict
import copy
import re

from .matrix_evidence import IDENTITY, MEASUREMENT, PROPERTY, VALUE, participant_header
from .measurement_evidence import read_unit_token
from .native_relations import native_visible_text
from .record_ast import read_record_unit_declaration

_RUNNING_TITLE = re.compile(r".{2,130}(?:年度报告|年度報告|Annual Report)", re.I)
_PAGE = re.compile(r"\d{1,5}(?:\s*/\s*\d{1,5})?")
_NUMBER = re.compile(r"[（(]?[+−-]?\d[\d,]*(?:\.\d+)?[)）]?(?:\s*[%％‰])?")
_TOTAL = re.compile(r"(?:合[计計]|总[计計]|總計|小[计計]|Total|Subtotal)", re.I)
_UNIT_AND_CURRENCY = re.compile(
    r"(?:金额单位|金額單位|单位|單位|Units?)\s*[:：]\s*(\S+)\s+"
    r"(?:币种|幣種|Currency)\s*[:：]\s*(\S+)", re.I)
_ORDINALS = tuple(re.compile(p) for p in (
    r"第[一二三四五六七八九十百零〇0-9]+[章节節]\s*\S",
    r"[一二三四五六七八九十百]+[、．.]\s*\S",
    r"[（(][一二三四五六七八九十百]+[)）]\s*\S",
    r"\d+[、．.]\s*[^\d\s]",
))


def _source(block, page):
    return {"path": block.get("native_path", block["id"]), "page": page,
            "lines": block.get("public_lines", []), "block": block["id"]}


def _rows(cells):
    rows = defaultdict(list)
    for cell in cells:
        if not isinstance(cell, dict) or type(cell.get("row")) is not int or type(cell.get("col")) is not int:
            return []
        rows[cell["row"]].append(cell)
    return [sorted(row, key=lambda cell: cell["col"]) for _, row in sorted(rows.items())]


def _cell_text(cell):
    value = cell.get("text")
    return value.strip() if isinstance(value, str) else ""


def _grid_width(row):
    end = 0
    for cell in row:
        span = cell.get("col_span", 1)
        if cell["col"] != end or type(span) is not int or span < 1 or cell.get("row_span", 1) != 1:
            return None
        end += span
    return end


def _named_header(rows, *, explicit):
    populated = [row for row in rows if any(map(_cell_text, row))]
    if not populated:
        return None
    row = populated[0]
    labels = [_cell_text(cell) for cell in row]
    if (len(populated) > 1 and (not explicit or not all(
            cell.get("is_column_header") or cell.get("native_header_tag") for cell in row))):
        return None
    if _grid_width(row) != len(row) or len(set(labels)) != len(labels) or not all(labels):
        return None
    records = [i for i, label in enumerate(labels)
               if IDENTITY.fullmatch(label) or PROPERTY.fullmatch(label) or participant_header(label)]
    amounts = [i for i, label in enumerate(labels)
               if i not in records and (MEASUREMENT.search(label) or VALUE.fullmatch(label))]
    if len(records) != 1 or not amounts:
        return None
    return row, records[0], amounts


def _body_rows(rows, header, identity, amounts, *, explicit):
    present = [row for row in rows if any(map(_cell_text, row))]
    if not present:
        return None
    if [_cell_text(c) for c in present[0]] == [_cell_text(c) for c in header]:
        if not explicit:
            return None
        present = present[1:]
    witnesses = []
    for row in present:
        if _grid_width(row) != len(header):
            return None
        if (any(cell.get("is_column_header") or cell.get("native_header_tag") for cell in row if _cell_text(cell))
                or _named_header([row], explicit=False)
                or (_cell_text(row[0]) == _cell_text(header[0])
                    and sum(_cell_text(cell) == _cell_text(header[cell["col"]]) for cell in row) >= 2)):
            return None
        by_col = {cell["col"]: cell for cell in row}
        key = by_col.get(identity)
        if not key or not _cell_text(key) or _NUMBER.fullmatch(_cell_text(key)) or _TOTAL.fullmatch(_cell_text(key)):
            continue
        numeric = next((by_col[col] for col in amounts
                        if col in by_col and _NUMBER.fullmatch(_cell_text(by_col[col]))), None)
        if numeric:
            witnesses.append((key, numeric))
    if len(witnesses) < (1 if explicit else 2):
        return None
    return present, witnesses[:2]


def _table_units(text, source):
    if declaration := read_record_unit_declaration(text, source):
        if not declaration["labels"]:
            return [{"qualifier": key, **piece, "level": "caption_shared"}
                    for key, piece in declaration["roles"].items() if key in {"unit", "currency"}]
    if match := _UNIT_AND_CURRENCY.fullmatch(text):
        result = []
        for group, key in enumerate(("unit", "currency"), 1):
            literal = match[group]
            origin = {**source, "text_span": list(match.span(group))}
            read = read_unit_token(literal, origin)
            if not read["matched"] or read.get(key) != literal:
                return []
            result.append({"qualifier": key, "text": literal, "source": origin, "level": "caption_shared"})
        return result
    return []


def numbered_table_outline(contexts, source):
    """Read a Chinese heading chain from the printed ordinals, not display levels."""
    owner = contexts["by_block"].get(source["block"])
    if not owner:
        return []
    path = []
    for event in contexts["heading_events"]:
        origin = event["source"]
        if origin["position"] >= owner["position"]:
            break
        info = contexts["by_block"].get(origin.get("block"), {})
        if info.get("segment") != owner["segment"]:
            continue
        depth = next((n for n, form in enumerate(_ORDINALS) if form.match(event["text"].strip())), None)
        if depth is None or info.get("conflicts") or info.get("scope_disagreements"):
            path = path[:1]
            continue
        path = path[:depth]
        if len(path) == depth:
            path.append({"text": event["text"], "source": origin, "role": "printed_numbered_heading"})
    return path if len(path) == len(_ORDINALS) else []


def plan_table_readback(observation, contexts, native_links):
    """Select header/body links using only candidate declarations and physical cells."""
    stream = [(page["page"], block) for page in observation["pages"] for block in page.get("blocks", ())]
    tables = [index for index, (_, block) in enumerate(stream) if block.get("cells")]
    if len(tables) < 2:
        return {}
    statuses = contexts["by_block"]
    explicit = {(edge["tables"][0]["block"], edge["tables"][1]["block"]): edge for edge in native_links}
    titles = Counter((statuses[block["id"]]["segment"], native_visible_text(block).strip()) for _, block in stream
                     if block.get("kind") in {"text", "header", "page_header", "footer", "page_footer"})
    if not explicit and not any(count >= 2 and _RUNNING_TITLE.fullmatch(title) for (_, title), count in titles.items()):
        return {}
    previous = None
    found = {}
    roots = {}
    for index in tables:
        if previous is None:
            previous = index
            continue
        p, previous_block = stream[previous]
        page, body = stream[index]
        left, right = previous_block["id"], body["id"]
        declaration = explicit.get((left, right))
        prior = found.get(left)
        root_index = roots[left] if prior else previous
        rp, root = stream[root_index]
        positions = [statuses.get(block["id"], {}) for block in (root, previous_block, body)]
        figure = (_named_header(_rows(root["cells"]), explicit=bool(declaration))
                  if declaration or rp is None or root.get("public_lines") else None)
        witnesses = []
        for gap_page, gap in stream[previous + 1:index]:
            text = native_visible_text(gap).strip()
            kind = gap.get("kind")
            if not text and kind == "text":
                continue
            if (kind in {"text", "header", "page_header", "footer", "page_footer"}
                    and titles[statuses[gap["id"]]["segment"], text] >= 2 and _RUNNING_TITLE.fullmatch(text)):
                witnesses.append({"kind": "running_title", "source": _source(gap, gap_page), "text": text})
            elif declaration and kind in {"number", "page_number"} and _PAGE.fullmatch(text):
                witnesses.append({"kind": "page_number", "source": _source(gap, gap_page), "text": text})
            else:
                break
        else:
            same_scope = (all(positions) and not any(s.get("conflicts") or s.get("scope_disagreements") for s in positions)
                          and len({(s["segment"], tuple(s["heading_path"])) for s in positions}) == 1)
            markdown = (root.get("public_syntax_kind") == body.get("public_syntax_kind") == "table"
                        and any(w["kind"] == "running_title" for w in witnesses))
            if figure and same_scope and (declaration or markdown):
                header, identity, amounts = figure
                if layout := _body_rows(_rows(body["cells"]), header, identity, amounts, explicit=bool(declaration)):
                    rows, anchors = layout
                    header_source = _source(root, rp)
                    body_source = _source(body, page)
                    context = prior["context"] if prior else []
                    if not prior and root_index > 0:
                        unit_page, unit = stream[root_index - 1]
                        if (unit.get("kind") in {"text", "table_caption", "caption"}
                                and unit_page == rp
                                and (not root.get("parent_id") or root.get("parent_id") == unit.get("parent_id"))):
                            origin = _source(unit, unit_page)
                            text = native_visible_text(unit).strip()
                            context = _table_units(text, origin)
                    roots[right] = root_index
                    found[right] = {
                        "header": header, "rows": rows, "context": context,
                        "proof": {"header": header_source, "body": body_source, "previous": _source(previous_block, p),
                                  "header_only": sum(any(map(_cell_text, row)) for row in _rows(root["cells"])) == 1,
                                  "columns": [{"id": cell["id"], "row": cell["row"], "col": cell["col"],
                                               "text": cell["text"]} for cell in header],
                                  "anchors": [[cell["id"] for cell in pair] for pair in anchors],
                                  "units": context, "between": witnesses,
                                  "outline": numbered_table_outline(contexts, body_source),
                                  "explicit_relation": declaration},
                    }
        previous = index
    return found


def logical_cells(reading):
    """Expose the header for the matrix reader with every physical origin intact."""
    cells = []
    for virtual_row, row in enumerate([reading["header"], *reading["rows"]]):
        for cell in row:
            c = copy.deepcopy(cell)
            c["_original_position"] = {key: c[key] for key in ("row", "col", "row_span", "col_span") if key in c}
            c["row"] = virtual_row
            if not virtual_row:
                c["_column_origin"] = reading["proof"]["header"]
                c["_original_declarations"] = {key: copy.deepcopy(value) for key, value in c.items()
                                               if key in {"is_column_header", "column_header", "native_attributes",
                                                          "native_header_tag", "native_header_section"}}
                c["is_column_header"] = True
            cells.append(c)
    return cells


def validate_table_readback(evidence):
    """Replay connected columns, units and scope against the physical source bank."""
    bindings = evidence.get("table_readback", ())
    contexts = evidence.get("native_context", {})
    positions = contexts.get("by_block", {})
    if not bindings and not any("table_outline" in position for position in positions.values()):
        return
    cells, events = defaultdict(list), {}
    for entry in evidence["text_projection"]["source_cells"]:
        source = entry["source"]
        cells[source.get("block")].append({
            "id": source["cell"], "row": source["row"], "col": source["col"], "text": entry["text"],
            "row_span": entry["row_span"], "col_span": entry["col_span"], **entry["native_declarations"],
        })
    for event in contexts["events"]:
        if event["type"] != "document_boundary":
            events[event["source"]["position"]] = event
    plain_types = {"ordinary_content", "page_furniture"}
    repeated = Counter((event["segment"], event["text"]) for event in events.values() if event["type"] in plain_types)
    proven = {}
    for proof in bindings:
        endpoints = [proof[key] for key in ("header", "previous", "body")]
        head, prior, body = (origin["block"] for origin in endpoints)
        locations = [positions.get(origin["block"], {}) for origin in endpoints]
        if any(not location or any(location["source"].get(key) != origin[key] for key in ("path", "page"))
               or events.get(location["position"], {}).get("type") != "table"
               for origin, location in zip(endpoints, locations, strict=True)):
            raise ValueError("table continuation endpoints differ from their physical sources")
        root_pos, left_pos, right_pos = locations
        if body in proven or (head != prior and proven.get(prior) != head):
            raise ValueError("table continuation has inconsistent physical endpoints")
        if not root_pos["position"] <= left_pos["position"] < right_pos["position"]:
            raise ValueError("table continuation differs from the candidate order")
        if any(position.get("conflicts") or position.get("scope_disagreements")
               or position["heading_path"] != root_pos["heading_path"] or position["segment"] != root_pos["segment"]
               for position in (root_pos, left_pos, right_pos)):
            raise ValueError("table continuation crossed a candidate scope boundary")
        native = proof["explicit_relation"]
        if native and (native not in evidence.get("physical_table_continuations", ())
                       or [row["block"] for row in native["tables"]] != [prior, body]):
            raise ValueError("table continuation differs from the saved Native declaration")
        supplied = {item["source"]["block"]: item for item in proof["between"]}
        checked = set()
        for index in range(left_pos["position"] + 1, right_pos["position"]):
            event = events[index]
            if event["type"] == "ordinary_content" and not event["text"]:
                continue
            source, text = event["source"], event["text"]
            item = supplied.get(source["block"], {})
            if (not item or item.get("text") != text or item["source"]["path"] != source["path"]
                    or item["source"]["page"] != source["page"]):
                raise ValueError("table continuation skipped a substantive candidate block")
            if item["kind"] == "running_title" and event["type"] in plain_types:
                valid = _RUNNING_TITLE.fullmatch(text) and repeated[event["segment"], text] >= 2
            else:
                valid = native and item["kind"] == "page_number" and event["type"] == "page_furniture" and _PAGE.fullmatch(text)
            if not valid:
                raise ValueError("table continuation omitted an actual boundary")
            checked.add(source["block"])
        if supplied.keys() != checked or (not native and not any(item["kind"] == "running_title" for item in supplied.values())):
            raise ValueError("table continuation lacks its actual intervening evidence")
        header_rows = _rows(cells[head])
        named = _named_header(header_rows, explicit=bool(native))
        if not named:
            raise ValueError("table continuation lost its printed columns")
        header, identity, amount = named
        accepted = _body_rows(_rows(cells[body]), header, identity, amount, explicit=bool(native))
        columns = [{k: cell[k] for k in ("id", "row", "col", "text")} for cell in header]
        is_header_only = sum(any(map(_cell_text, row)) for row in header_rows) == 1
        if (not accepted or columns != proof["columns"] or proof["header_only"] != is_header_only
                or [[c["id"] for c in row] for row in accepted[1]] != proof["anchors"]):
            raise ValueError("table continuation columns differ from their printed cells")
        if proof["units"]:
            own_unit = events.get(root_pos["position"] - 1, {})
            source = {k: v for k, v in proof["units"][0]["source"].items() if k != "text_span"}
            recorded = own_unit.get("source", {})
            if (any(recorded.get(k) != source[k] for k in ("path", "block", "page"))
                    or _table_units(own_unit.get("text", ""), source) != proof["units"]):
                raise ValueError("table unit differs from the candidate's own printed declaration")
        if (numbered_table_outline(contexts, proof["body"]) != proof["outline"]
                or right_pos.get("table_outline", []) != proof["outline"]):
            raise ValueError("table scope differs from the candidate's numbered headings")
        proven[body] = head
    outlines = {key for key, position in positions.items() if position.get("table_outline")}
    if outlines - proven.keys():
        raise ValueError("a numbered table scope has no physical table continuation")
    by_block = {item["body"]["block"]: item for item in bindings}
    for fact in evidence["business"]:
        origin = fact.get("data_evidence", {}).get("source", {})
        if origin.get("block") not in by_block:
            continue
        proof = by_block[origin["block"]]
        allowed = {entry["id"]: entry for entry in proof["columns"] if entry["col"] == origin["col"]}
        for header in fact.get("header_evidence", ()):
            if header["role"] != "column_header":
                continue
            source = header["source"]
            column = allowed.get(source.get("cell"))
            if (not column or source.get("block") != proof["header"]["block"]
                    or source.get("path") != proof["header"]["path"] or source["row"] != column["row"]
                    or header["text"] != column["text"]):
                raise ValueError("a continued table field has a column header from a different source")
