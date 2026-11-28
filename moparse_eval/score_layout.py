"""Score individual printed relationships using the shared correspondence."""

from collections import defaultdict

from .score_business import _brief, qualifier_equal
from .score_document import View, contains_label, label_key, label_match
from .score_records import matched_record_fields
from .score_requirements import source_location


def _result(credit, actual, reason, state=None):
    return {"credit": float(credit), "actual": actual, "reason": reason,
            "state": state or ("supported" if credit else "unresolved"),
            "outcome": "correct" if credit == 1 else "partial" if credit else "incorrect"}


def _heading_hits(text, document):
    for view, similarity in document.candidates(text, maximum=72):
        exact = label_match(text, view.text)
        combined = contains_label(view.text, text) and view.first.role == "heading"
        if exact or combined:
            yield view, similarity


def _heading_parent(edge, document, child_view=None):
    child, parent = edge["right"], edge["left"]
    parents = list(_heading_hits(parent, document))
    children = [(child_view, 1)] if child_view is not None else list(_heading_hits(child, document))
    for view, _ in children:
        if contains_label(view.text, parent):
            position = label_key(view.text)
            if position.find(label_key(parent)) < position.find(label_key(child)):
                return _result(1, view.sources, "parent_and_child_printed_together")
        if any(contains_label(label, parent) for label in document.local_labels(view.first)):
            return _result(1, view.sources, "printed_heading_ancestry")
        for outer, _ in parents:
            if child_view is not None and len(outer.parts) > 1 and any(part.role != "heading" for part in outer.parts):
                continue
            a, b = outer.parts[-1], view.first
            if a.position in (b.position, b.position - 1) and a.source.get("page") == b.source.get("page"):
                return _result(1, outer.sources + view.sources, "adjacent_parent_and_child_headings")
    return _result(0, [source for view, _ in children for source in view.sources], "parent_heading_unproven")


def _layout_endpoint(wanted, answers, *, for_order=False):
    if record := answers.locate_record(wanted):
        left, right = record
        if right.orientation == "indexed_row":
            parts = [right.part, *(answers.document.part_at(field.source) for field in right.fields[1:])]
            by_origin = {part.position: part for part in parts if part}
            view = View(tuple(by_origin[key] for key in sorted(by_origin)))
            return view, [0, len(view.text)], []
        if wanted.get("parents") and len(left.fields) == 1 and left.fields[0].period:
            _, field = next(matched_record_fields(left, right))
            if field and (part := answers.document.part_at(field.source)):
                return View((part,)), field.source.get("text_span") or [0, len(part.text)], []
    for hit in answers.alignment.locate(wanted):
        view, similar, _, conflict, _, span = hit
        minimum = 0.75 if len(label_key(wanted["text"])) <= 12 else 0.48
        if similar >= minimum and not conflict:
            return view, span, []
    if for_order:
        return answers.notice_endpoint(wanted)
    return None


def _scope_row(wanted, answers):
    if match := answers.locate_record(wanted):
        left, right = match
        position, _ = answers.alignment.position(wanted, right.part, own=(*right.scopes, right.name))
        fields = [field for _, field in matched_record_fields(left, right) if field is not None]
        if position or not wanted.get("scope"):
            actual = [{**right.part.source, "text": right.part.text}]
            if right.translated_label:
                actual.append({**right.translated_label.source, "text": right.translated_label.text})
            if right.section:
                actual.append({**right.section.source, "text": right.section.text})
            actual.extend({**part.source, "text": part.text} for part in answers.alignment.scope_sources(wanted, right.part))
            actual.extend(source_location(field.label_source) for field in fields)
            return _result(len(fields) / len(left.fields), actual, "named_record_and_column_positions")
    if conflicts := answers.conflicting_category(wanted):
        return _result(0, conflicts, "record_category_conflict", "conflict")
    endpoint = _layout_endpoint(wanted, answers)
    if endpoint is None:
        conflicts = [source for view, similarity, _, conflict, _, span in answers.alignment.locate(wanted)
                     if conflict and similarity >= 0.75 for source in view.printed_span(span)]
        if conflicts:
            return _result(0, conflicts, "conflicting_printed_parent", "conflict")
        return _result(0, [], "position_not_read")
    view, span, _ = endpoint
    document = answers.document
    part, _, _ = next(view.covered_parts(*span))
    scope, conflict = answers.alignment.position(wanted, part)
    if conflict:
        return _result(0, view.sources, "conflicting_printed_parent", "conflict")
    if wanted.get("scope") and scope < 4:
        # An explicit parent can also share the same physical cell/block
        # or be one of the independent fragments forming the title.
        local = wanted.get("scope", ())[-1]
        if not contains_label(view.text, local):
            if wanted.get("role") == part.role == "heading":
                child = View(tuple(piece for piece, _, _ in view.covered_parts(*span)), view.separator)
                parent = _heading_parent({"left": local, "right": wanted["text"]}, document, child)
                if parent["credit"]:
                    return parent
            return _result(0, view.sources, "required_parent_unproven")
    if wanted.get("parents") and not all(
            any(contains_label(label, p) for label in document.local_labels(part))
            for p in wanted["parents"]):
        return _result(0, view.sources, "list_parent_unproven")
    positions = view.printed_span(span)
    positions.extend({**peer.source, "text": peer.text} for peer in answers.alignment.scope_sources(wanted, part))
    for label in wanted.get("scope", ()):
        if label in document.document_labels:
            positions.extend({**part.source, "text": part.text} for part in document.document_labels[label])
    return _result(1, positions, "printed_statement_position")


def _reading_order(edge, answers):
    keys = edge["left"], edge["right"]
    left, right = [_layout_endpoint(answers.reference["content"][key], answers, for_order=True) for key in keys]
    if not left or not right:
        return _result(0, [source for hit in (left, right) if hit for source in hit[0].sources],
                       "order_endpoint_unlocated")
    a, ra, a_context = left
    b, rb, b_context = right
    def position(view, offset):
        for part in view.parts:
            if offset < len(part.text):
                return part.position, offset
            offset -= len(part.text) + len(view.separator)
        return view.parts[-1].position, len(view.parts[-1].text)
    actual = a.printed_span(ra) + b.printed_span(rb) + a_context + b_context
    if position(a, ra[1] - 1) < position(b, rb[0]):
        return _result(1, actual, "separate_positions_in_reference_order")
    return _result(0, actual, "order_conflict", "conflict")


def _target_parts(target, document):
    if isinstance(target, str):
        candidates = [view for view, _ in _heading_hits(target, document)]
        if candidates:
            return candidates[0].sources
    return []


def _key_candidates(edge, field_rows, answers):
    if edge.get("fact_id") in field_rows:
        return answers.locate_field(field_rows[edge["fact_id"]])
    right = edge.get("right")
    if not isinstance(right, dict) or not right.get("attribute"):
        return []
    return answers.locate_field({"expected": {**right, "source": edge["source"]}})


def _relation_field(edge, field_rows, answers):
    options = _key_candidates(edge, field_rows, answers)
    best = [(field, proof) for field, proof in options if not proof[2]]
    if not best:
        return None
    field, proof = best[0]
    origin, rank, _, checks, wq, aq = proof
    actual = [_brief(field, answers.document)]
    role = edge["type"]
    if role == "qualifier_scope":
        key = edge["left"]["type"]
        matched = qualifier_equal(key, edge["left"]["text"], aq.get(key), wq, aq)
        reason = "qualifier_binds_to_record" if matched else "qualifier_scope_conflict_or_unprinted"
        state = "supported" if matched else "conflict" if aq.get(key) else "unresolved"
        return _result(matched, actual, reason, state)
    if role in {"list_membership", "record_label_scope", "enumeration_membership",
                "prose_heading_membership", "record_position_member"}:
        wanted = edge.get("left")
        if isinstance(wanted, str) and not any(contains_label(label, wanted)
                                               for label in answers.document.local_labels(origin)):
            if not any(contains_label(field.get(key) or "", wanted) for key in ("subject", "row_label")):
                return _result(0, actual, "record_parent_unproven")
        if isinstance(wanted, list) and not rank:
            return _result(0, actual, "record_parent_unproven")
    if role == "field_binding":
        periods = ("period", "period_basis", "reporting_period", "comparison_period")
        if any(key in wq and key in aq and not checks.get(key) for key in periods):
            return _result(0, actual, "record_column_differs", "conflict")
    # For the assertion's internal structural relations use its typed
    # qualifiers. A wrong operand remains a business error.
    if role.startswith("narrative_") and any(
            key in checks and not checks[key] for key in ("condition", "exception", "operator", "polarity")):
        return _result(0, actual, "clause_relation_differs", "conflict")
    return _result(1, actual, "printed_field_relation")


def _navigation_binding(edge, document, navigation):
    endpoint = edge["right"]
    parents = endpoint.get("parent_path")
    required = tuple(map(label_key, parents)) if parents is not None else None
    options = navigation.get(label_key(endpoint["title"]), ())
    aligned, unscoped = [], []
    for field in options:
        printed = field.get("identity_facets", {}).get("toc_parent")
        path = tuple(map(label_key, printed)) if printed is not None else None
        if path == required and path is not None:
            aligned.append(field)
        elif required is None or path is None:
            unscoped.append(field)
    is_parent = edge["type"] == "toc_parent"
    viable = aligned or ([] if is_parent else unscoped)
    if len(viable) == 1:
        return _result(1, [_brief(viable[0], document)],
                       "printed_directory_parent" if is_parent else "own_printed_navigation_slot")
    if len(viable) > 1:
        return _result(0, [_brief(field, document) for field in viable],
                       "ambiguous_navigation_entry", "ambiguous")
    if options and not unscoped:
        return _result(0, [_brief(field, document) for field in options],
                       "navigation_parent_conflict", "conflict")
    return _result(0, [_brief(field, document) for field in unscoped], "navigation_binding_unproven")


def _navigation_order(edge, answers, navigation):
    matched = []
    for endpoint in (edge["left"], edge["right"]):
        title = label_key(endpoint["title"])
        options = navigation.get(title, ())
        positions = []
        for field in options:
            if field.get("identity_facets", {}).get("toc_parent", []) != endpoint["parent_path"]:
                continue
            part = answers.document.part_at(field["source"])
            if part is not None:
                positions.append((part.position, field["source"].get("text_span", (0,))[0], field["source"]))
        if len(positions) != 1:
            return _result(0, [source_location(p[2]) for p in positions], "navigation_endpoint_unproven")
        matched.append(positions[0])
    ok = matched[0][:2] < matched[1][:2]
    return _result(ok, [source_location(p[2]) for p in matched], "navigation_order" if ok else "navigation_order_conflict",
                   "supported" if ok else "conflict")


def score_layout(rows, field_rows, answers):
    document = answers.document
    navigation = defaultdict(list)
    for (kind, title), fields in answers.fields.items():
        if kind == "toc":
            navigation[title].extend(fields)
    outcomes = []
    for row in rows:
        role, wanted = row["role"], row["expected"]
        if role == "document_scope":
            result = _scope_row(wanted, answers)
        elif role == "reading_order":
            result = _reading_order(row["order"], answers)
        elif role == "heading_parent":
            result = _heading_parent(wanted, document)
        elif role == "navigation_order":
            result = _navigation_order(wanted, answers, navigation)
        elif role in {"toc_parent", "toc_entry_page"}:
            result = _navigation_binding(wanted, document, navigation)
        else:
            result = _relation_field(wanted, field_rows, answers)
            if result is None:
                parts = _target_parts(wanted.get("left"), document) + _target_parts(wanted.get("right"), document)
                result = _result(0, parts, "relation_readback_unresolved")
        outcomes.append({**row, **result})
    return outcomes
