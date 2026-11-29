"""Fix the comparison responsibilities using the selected Expected text alone."""

from collections import Counter
from pathlib import Path

from .document_requirements import (
    _resolve,
    document_order_requirements,
    navigation_order_requirements,
)
from .record_ast import read_record_unit_declaration
from .requirement_graph import (
    compile_requirement_graph,
    evaluation_projection,
    is_deferred_input_scope,
)
from .score_interpretations import source_readings
from .three_layer import canonical


def source_location(source):
    """Keep the original coordinates without copying derived evidence trees."""
    keys = (
        "path", "page", "lines", "block", "cell", "row", "column", "text_span",
        "native_path", "bbox", "heading_level", "row_span", "col_span", "block_lines", "printed_line",
    )
    return {key: source[key] for key in keys if source.get(key) is not None}


def source_cuts(row):
    if isinstance(row, list):
        return [source_location(source) for source in row]
    return [source_location(source) for source in row.get("sources", [row.get("source", {})])]


def responsibility_row(layer, ident, role, expected, weight=1):
    cuts = source_cuts(expected)
    if not cuts or not all(cut.get("lines") and cut.get("path") for cut in cuts):
        raise ValueError(f"{ident} has no selected Expected lines")
    return {
        "layer": layer, "id": ident, "role": role, "weight": weight,
        "source": cuts[0], "sources": cuts, "expected": expected,
    }


def _printed_unit_context(graph, block):
    line = block["source"]["lines"][0]
    scope = block["scope"]
    for item in reversed(graph["syntax"]):
        end = (item["source"].get("lines") or [0])[-1]
        if not 0 < line - end <= 12 or item.get("scope") != scope:
            continue
        if item["kind"] == "table":
            break
        declaration = read_record_unit_declaration(item["text"], item["source"])
        if declaration and declaration["roles"].get("unit"):
            return {"text": item["text"], "source": source_location(item["source"])}
    return None


def fix_responsibilities(expected):
    """Build each vote before opening any candidate. Keep source-owned splits."""
    model = compile_requirement_graph(expected, comparison_contract="document_ast")
    graph = evaluation_projection(model)
    coverage = graph["comparison_coverage"]
    retained = {layer: set(ids) for layer, ids in coverage["retained_semantic_requirements"].items()}
    rows = [
        responsibility_row("T", atom["id"], "literal", atom, len(canonical(atom["text"])))
        for atom in graph["text"]
    ]
    rows.extend(
        responsibility_row("L", edge["id"], edge["type"], edge)
        for edge in graph["relations"] if edge["id"] in retained["L"]
    )
    rows.extend(
        responsibility_row("B", fact["id"], fact["role"], fact)
        for fact in graph["business"] if fact["id"] in retained["B"]
    )
    content = {}
    units = graph["source_form_requirements"]
    figure_notes = {(following["source"]["path"], tuple(following["source"]["lines"])): previous
                    for previous, following in zip(graph["syntax"], graph["syntax"][1:], strict=False)
                    if previous["kind"] == "image_caption" and previous["scope"] == following["scope"]}
    for index, unit in enumerate(units):
        key = unit["requirement_id"]
        literal = _resolve(graph, unit["source"])
        if not isinstance(literal, str) or not literal:
            raise ValueError(f"{key} cannot be traced to original text")
        block = {name: unit[name] for name in ("source", "scope", "parents", "role", "block_index")}
        block.update(text=literal, requirement_id=key)
        if readings := source_readings(block):
            block["readings"] = readings
        if caption := figure_notes.get((block["source"]["path"], tuple(block["source"]["lines"]))):
            block["preceding_caption"] = {"text": caption["text"], "source": source_location(caption["source"])}
        if ":" in canonical(literal) and (context := _printed_unit_context(graph, block)):
            block["unit_context"] = context
        content[key] = block
        rows.append(responsibility_row("L", f"L:content:{index}", "document_scope", block))
        if block["role"] != "heading":
            rows.append(responsibility_row("B", f"B:content:{index}", "source_form_assertion", block))
    endpoints = {unit["requirement_id"]: unit["source"]
                 for unit in units + graph["source_form_order_anchors"]}
    for item in graph["source_form_order_anchors"]:
        literal = _resolve(graph, item["source"])
        if not literal:
            raise ValueError(f"{item['requirement_id']} has no Expected order endpoint")
        content[item["requirement_id"]] = {
            **{name: item[name] for name in ("source", "scope", "parents", "role", "block_index")},
            "text": literal, "requirement_id": item["requirement_id"],
        }
    for edge in document_order_requirements(graph):
        sources = [endpoints[edge["left"]], endpoints[edge["right"]]]
        rows.append(responsibility_row("L", edge["id"], "reading_order", sources) | {"order": edge})
    for edge in navigation_order_requirements(graph):
        rows.append(responsibility_row("L", edge["id"], "navigation_order", edge))
    ids = [row["id"] for row in rows]
    if len(set(ids)) != len(ids):
        raise ValueError("Expected responsibility identities are duplicated")
    totals = Counter(dict.fromkeys("TLB", 0))
    for row in rows:
        totals[row["layer"]] += row["weight"]
    return {
        "sample_id": expected["sample_id"], "document_id": expected["document_id"],
        "family_id": expected.get("family_id"), "source_pages": expected["source_pages"],
        "scope": expected["scope"], "denominators": dict(totals), "rows": rows, "content": content,
        "syntax": graph["syntax"],
        "input_edges": [issue for issue in model["unresolved"] if is_deferred_input_scope(expected["sample_id"], issue)],
        "source_readback": [
            {"id": issue["obligation_id"], "source": source_location(issue["source"])}
            for issue in coverage["obligations"] if issue["status"] == "blocking"
        ],
    }


def audit_responsibilities(reference, checklist):
    """Detect omitted/rebound old responsibilities. The checklist supplies no answers."""
    current = {}
    for row in reference["rows"]:
        locations = [
            {key: ("/".join(Path(value).parts[-2:]) if key == "path" else value)
             for key, value in source.items()
             if key in {"path", "lines", "text_span", "cell", "row", "column", "native_path"}}
            for source in row["sources"]
        ]
        current[row["id"]] = [row["layer"], row["id"], row["role"], row["weight"], locations]
    before = {item[1]: item for item in checklist["items"]}
    return {
        "missing": sorted(before.keys() - current.keys()),
        "new": sorted(current.keys() - before.keys()),
        "rebound": sorted(key for key in before.keys() & current.keys() if before[key] != current[key]),
        "denominators_match": reference["denominators"] == checklist["denominator"],
    }
