"""Score individual printed relationships using the shared correspondence."""

from collections import defaultdict

from rapidfuzz.distance import Levenshtein

from .score_alignment import (
    _CHOICE,
    _CHOICE_ORDINAL,
    LabelIndex,
    compatible_labels,
    numbered_heading_identity,
    numbered_section,
    owned_choice,
    text_hit_trace,
)
from .score_business import _BLANK_PAGE, _POSITION_AXES, _brief, qualifier_equal
from .score_document import PAGE_BANDS, View, contains_label, label_key, label_match
from .score_evidence import assessed, calculation, common_evidence, component, settle
from .score_evidence import result as _result
from .score_interpretations import compare_note
from .score_records import matched_record_fields, record_field_options
from .score_requirements import source_location


def _heading_hits(text, answers):
    document = answers.document
    for view in document.label_views(text):
        if view.first.role not in PAGE_BANDS:
            yield view, []
    for view, _ in document.candidates(text, maximum=40):
        if view.first.role == "heading" and not label_match(text, view.text) and contains_label(view.text, text):
            yield view, []
    for title, opening in answers.alignment.structural_headings(text):
        yield View((title,)), View((opening,)).sources


def _structural_label_similarity(expected, actual, known, parameters):
    left, right = label_key(expected), label_key(actual)
    if left == right:
        return float(bool(left))
    expected_position, actual_position = map(numbered_heading_identity, (expected, actual))
    if expected_position and actual_position and expected_position != actual_position:
        return 0.0
    if right in known or len(left) < 5 or not compatible_labels(expected, actual):
        return 0.0
    return Levenshtein.normalized_similarity(left, right, score_cutoff=parameters.label_similarity)


def _heading_relationship(edge, view, part, evidence, parents, answers, *, explicit_child):
    child, parent = edge["right"], edge["left"]
    actual = view.sources + evidence
    printed = label_key(part.text)
    parent_start, child_start = printed.find(label_key(parent)), printed.find(label_key(child))
    if part.role == "heading" and 0 <= parent_start < child_start:
        return _result(1, actual, "parent_and_child_printed_together")
    if part.role == "heading" and 0 <= child_start < parent_start:
        return _result(0, actual, "heading_parent_after_child", "conflict")

    alignment = answers.alignment
    scope = alignment.scope_sources({"scope": [parent]}, part, structural=True)
    if scope:
        return _result(1, actual + View(scope).sources, "printed_heading_ancestry")

    ancestry = part.headings[:-1] if part.role == "heading" else part.headings
    if ancestry:
        owner = ancestry[-1]
        origins = alignment.scope_sources({"scope": [owner]}, part)
        if origins:
            similarity = _structural_label_similarity(parent, owner, alignment.heading_labels, answers.parameters)
            parent_sources = View(origins).sources
            if contains_label(owner, parent):
                return _result(1, actual + parent_sources, "printed_heading_ancestry")
            if similarity and (part.role == "heading" or evidence):
                return _result(similarity, actual + parent_sources, "heading_parent_similarity")
            required = {label_key(label) for label in edge.get("required_scope", ())}
            if label_key(owner) in alignment.heading_labels - required:
                return _result(0, actual + parent_sources, "heading_parent_conflict", "conflict")

    for outer, parent_proof in parents:
        if explicit_child and len(outer.parts) > 1 and any(piece.role != "heading" for piece in outer.parts):
            continue
        last = outer.parts[-1]
        if last.position in (part.position, part.position - 1) and last.source.get("page") == part.source.get("page"):
            return _result(1, outer.sources + parent_proof + actual, "adjacent_parent_and_child_headings")
    return _result(0, actual, "parent_heading_unproven")


def _heading_parent(edge, answers, child_view=None):
    child, parent = edge["right"], edge["left"]
    document = answers.document
    parents = list(_heading_hits(parent, answers))
    children = [(child_view, [])] if child_view is not None else list(_heading_hits(child, answers))
    found = {}
    for view, evidence in children:
        child_part = next((part for part in reversed(view.parts) if contains_label(part.text, child)), view.first)
        result = _heading_relationship(edge, view, child_part, evidence, parents, answers, explicit_child=child_view is not None)
        priority = (bool(evidence) or child_part.role == "heading",
                    answers.alignment.on_expected_page(edge, child_part))
        existing = found.get(child_part.position)
        if existing is None or priority > existing[0]:
            found[child_part.position] = priority, result
    if not found:
        for view, _ in document.candidates(child, maximum=40):
            part = view.first
            if len(view.parts) != 1 or part.role != "heading":
                continue
            similarity = _structural_label_similarity(child, part.text, answers.alignment.heading_labels, answers.parameters)
            scope = answers.alignment.scope_sources({"scope": [parent]}, part)
            if similarity and scope:
                priority = (True, answers.alignment.on_expected_page(edge, part))
                found[part.position] = priority, _result(similarity, view.sources + View(scope).sources,
                                                         "heading_child_similarity")
    retrieval = answers.alignment.heading_retrieval(child) + answers.alignment.heading_retrieval(parent)
    context = {"retrieval": retrieval} if retrieval else {}
    if not found:
        return _result(0, [], "parent_heading_unproven") | context
    best = max(priority for priority, _ in found.values())
    alternatives = [result for priority, result in found.values() if priority == best]
    return common_evidence(alternatives, agreement="same_heading_relation_at_equally_aligned_positions",
                           ambiguity="ambiguous_printed_heading") | context


def _layout_positions(wanted, answers, *, for_order=False):
    if wanted.get("requirement_id") in answers.alignment.clause_slots:
        endpoint = answers.alignment.clause_endpoint(wanted)
        return [endpoint] if endpoint else []
    if (choices := owned_choice(wanted, answers.alignment)) is not None:
        return choices
    if record := answers.locate_record(wanted):
        left, right = record
        if right.orientation == "indexed_row":
            parts = [right.part, *(answers.document.part_at(field.source) for field in right.fields[1:])]
            by_origin = {part.position: part for part in parts if part}
            view = View(tuple(by_origin[key] for key in sorted(by_origin)))
            return [(view, [0, len(view.text)], [])]
        if wanted.get("parents") and len(left.fields) == 1 and left.fields[0].period:
            _, field = next(matched_record_fields(left, right))
            if field and (part := answers.document.part_at(field.source)):
                return [(View((part,)), field.source.get("text_span") or [0, len(part.text)], [])]
    check_numbered_owner = for_order and _CHOICE_ORDINAL.match(wanted["text"]) and any(
        item.get("block_index") == wanted.get("block_index", -2) + 1 and _CHOICE.fullmatch(item["text"])
        for item in answers.reference["content"].values()
    )
    hits = answers.alignment.locate(wanted, structural=True)
    parameters = answers.parameters
    minimum = (parameters.short_text_similarity if len(label_key(wanted["text"])) <= parameters.short_label_length
               else parameters.structural_text_similarity)
    eligible = [hit for hit in hits if hit[1] >= minimum and not hit[3]]
    if not check_numbered_owner:
        choices = answers.alignment.competing_text_hits(wanted, eligible)
        if choices:
            return [(view, span, []) for view, _, _, _, _, span in choices]
    supported = []
    for hit in eligible if check_numbered_owner else ():
        view, _, _, _, _, span = hit
        part, _, _ = next(view.covered_parts(*span))
        section, wrong_section = numbered_section(wanted, part, answers.document)
        if section:
            return [(view, span, View((section,)).sources)]
        if not wrong_section:
            supported.append((view, span, []))
    if supported:
        return supported[:1]
    if for_order and (endpoint := answers.notice_endpoint(wanted)):
        return [endpoint]
    return []


def _scope_row(wanted, answers):
    if (wanted.get("readings") or {}).get("kind") == "note_owner" and (note := compare_note(wanted, answers)):
        branch, evidence = note
        return _result(branch["L"], branch["actual"], "printed_note_at_authorized_owner",
                       "supported" if branch["L"] else "conflict") | {"interpretations": evidence}
    if wanted.get("requirement_id") in answers.alignment.clause_slots:
        if endpoint := answers.alignment.clause_endpoint(wanted):
            view, span, evidence = endpoint
            return _result(1, view.printed_span(span) + evidence, "printed_definition_and_own_lettered_clause")
        hits = [source for view, similarity, _, _, _, span in answers.alignment.locate(wanted)
                if similarity >= 0.75 for source in view.printed_span(span)]
        return _result(0, hits, "lettered_clause_owner_unproven")
    if (choices := owned_choice(wanted, answers.alignment)) is not None:
        sources = [source for view, span, proof in choices for source in view.printed_span(span) + proof]
        if len(choices) == 1:
            return _result(1, sources, "own_numbered_item_choice")
        return _result(0, sources, "ambiguous_item_choice" if choices else "item_choice_unlocated",
                       "ambiguous" if choices else "missing")
    if match := answers.record_options(wanted, structural=True):
        if result := _record_scope(wanted, answers, *match):
            return result
    if conflicts := answers.conflicting_category(wanted):
        return _result(0, conflicts, "record_category_conflict", "conflict")
    positions = _layout_positions(wanted, answers)
    if not positions:
        hits = answers.alignment.locate(wanted, structural=True)
        conflicts = [source for view, similarity, _, conflict, _, span in hits
                     if conflict and similarity >= 0.75 for source in view.printed_span(span)]
        if conflicts:
            return _result(0, conflicts, "conflicting_printed_parent", "conflict") | {"retrieval": text_hit_trace(hits)}
        return _result(0, [], "position_not_read") | {"retrieval": text_hit_trace(hits)}
    return common_evidence(
        [_scope_at(wanted, endpoint, answers) for endpoint in positions],
        agreement="same_scope_at_equally_aligned_positions", ambiguity="ambiguous_printed_statement",
    )


def _record_scope(wanted, answers, reference, options):
    if wanted.get("scope") and not all(
        answers.alignment.position(wanted, record.part, own=(*record.scopes, record.name), structural=True)[0]
        for record in options
    ):
        return None
    actual = []
    for record in options:
        parts = (record.part, record.translated_label, record.section,
                 *answers.alignment.scope_sources(wanted, record.part, structural=True))
        actual.extend(View(tuple(part for part in parts if part)).sources)
    by_record = [list(record_field_options(reference, record)) for record in options]
    checks = []
    components = []
    for column in zip(*by_record, strict=True):
        required = column[0][0]
        positions = [[{"label": field.label, "label_source": source_location(field.label_source),
                       "source": source_location(field.source)} for field in fields] for _, fields in column]
        supported = all(positions)
        checks.append({"label": required.label, "state": "supported" if supported else "missing",
                       "alternatives": positions})
        components.append(component("column", required.label, positions, supported))
        if supported:
            actual.extend(location["label_source"] for record_positions in positions for location in record_positions)
    evidence = calculation(answers.parameters, "record_scope", components)
    return assessed(evidence, actual, "named_record_and_column_positions") | {"column_checks": checks}


def _scope_at(wanted, endpoint, answers):
    view, span, _ = endpoint
    document = answers.document
    part, _, _ = next(view.covered_parts(*span))
    scope, conflict = answers.alignment.position(wanted, part, structural=True)
    if conflict:
        return _result(0, view.sources, "conflicting_printed_parent", "conflict")
    if wanted.get("scope") and scope < 4:
        # An explicit parent can also share the same physical cell/block
        # or be one of the independent fragments forming the title.
        local = wanted.get("scope", ())[-1]
        if not contains_label(view.text, local):
            if wanted.get("role") == part.role == "heading":
                child = View(tuple(piece for piece, _, _ in view.covered_parts(*span)), view.separator)
                edge = {"left": local, "right": wanted["text"], "required_scope": wanted["scope"], "source": wanted["source"]}
                parent = _heading_parent(edge, answers, child)
                if parent["credit"]:
                    return parent
            return _scope_similarity(wanted, view, span, part, answers, "required_parent_unproven") | {
                "retrieval": answers.alignment.heading_retrieval(local),
            }
    grid = answers.alignment.grid_parent(part) if wanted.get("parents") else None
    local_labels = (*document.local_labels(part), grid[0]) if grid else document.local_labels(part)
    if wanted.get("parents") and not all(
            any(contains_label(label, p) for label in local_labels) for p in wanted["parents"]):
        return _scope_similarity(wanted, view, span, part, answers, "list_parent_unproven")
    if len(wanted.get("scope", ())) > 1 and part.headings and not wanted.get("parents"):
        return _scope_similarity(wanted, view, span, part, answers, "structural_scope_similarity")
    positions = view.printed_span(span)
    positions.extend({**peer.source, "text": peer.text}
                     for peer in answers.alignment.scope_sources(wanted, part, structural=True))
    if grid:
        positions.extend(View(grid[1]).sources)
    for label in wanted.get("scope", ()):
        if label in document.document_labels:
            positions.extend({**part.source, "text": part.text} for part in document.document_labels[label])
    return _result(1, positions, "printed_statement_position")


def _scope_similarity(wanted, view, span, part, answers, reason):
    """Compare the ordered ancestor paths at the located printed passage."""
    document = answers.document
    labels = tuple(dict.fromkeys((*wanted.get("scope", ()), *wanted.get("parents", ()))))
    ancestors = defaultdict(dict)
    local = document.local_labels(part)
    titles = {title: parts for title, parts in document.document_labels.items()
              if any(label_match(title, item) for item in local)}
    for label in dict.fromkeys((*part.headings, *labels)):
        sources = answers.alignment.scope_sources({"scope": [label]}, part, structural=True)
        if not sources and part.role == "heading" and label_match(part.text, label):
            sources = (part,)
        if not sources:
            sources = next((parts for title, parts in titles.items() if label_match(label, title)), ())
        if sources:
            ancestors[sources[0].position, 0][label] = View(sources).sources
    for title in (*answers.alignment.adjacent_native_titles(part), *answers.alignment.numbered_native_titles(part)):
        ancestors[title.position, 0][title.text] = View((title,)).sources
    for title, sources in titles.items():
        # One printed title can contain several ordered, disjoint title parts.
        if any(label_match(label, title) for label in labels):
            continue
        canonical = label_key(title)
        end = 0
        for label in labels:
            key = label_key(label)
            start = canonical.find(key, end)
            if start < 0 or not contains_label(title, label):
                continue
            ancestors[sources[0].position, start][label] = View(sources).sources
            end = start + len(key)
    nodes = [ancestors[key] for key in sorted(ancestors)]
    actual = view.printed_span(span)
    if not labels:
        return _result(1, actual, "printed_statement_position")
    aligned = _ordered_scope_matches(labels, nodes, answers.alignment.heading_labels, answers.parameters)
    # A source Markdown heading path can establish that an intermediate level
    # was omitted. Check the entire interval as well, including untagged titles.
    bounds = sorted({piece["lines"][0] for _, _, sources in aligned.values() for piece in sources if piece.get("lines")})
    complete_path = bool(bounds and part.source.get("lines") and not wanted.get("parents") and
                         all(any(label_match(name, title) for name, _, _ in aligned.values())
                             for title in part.headings))
    interval = [piece for piece in document.parts if piece.source.get("lines") and
                bounds[0] <= piece.source["lines"][0] < part.source["lines"][0]] if complete_path else []
    between = all(piece.role == "heading" and any(label_match(piece.text, name) for name, _, _ in aligned.values())
                  for piece in interval)
    checks = []
    for index, label in enumerate(labels):
        if index in aligned:
            match, credit, sources = aligned[index]
            checks.append({"label": label, "matched_label": match, "credit": credit,
                           "state": "supported" if credit == 1 else "partial", "actual": sources})
            actual.extend(sources)
        else:
            misplaced = [source for node in nodes for name, sources in node.items() if label_match(label, name)
                         for source in sources]
            if (required_position := numbered_heading_identity(label)) and not misplaced:
                for title in answers.alignment.numbered_native_titles(part):
                    actual_position = numbered_heading_identity(title.text)
                    if actual_position and actual_position[0] == required_position[0] and actual_position != required_position:
                        misplaced.extend(View((title,)).sources)
            omitted = not misplaced and bool(interval) and between and min(aligned) < index
            checks.append({"label": label, "credit": 0.0,
                           "state": "conflict" if misplaced else "missing",
                           "actual": misplaced, **({"checked_interval": View(tuple(interval)).sources} if omitted else {})})
            actual.extend(misplaced)
    evidence = calculation(answers.parameters, "document_scope", [
        component("ancestor", item["label"], item.get("matched_label"), item["credit"], sources=item["actual"])
        for item in checks
    ])
    return assessed(evidence, actual, reason) | {"scope_checks": checks}


def _ordered_scope_matches(required, nodes, known_titles, parameters):
    """Find the best ordered one-to-one node alignment by structural role and label."""
    empty = (0.0, ())
    previous = [(empty, empty)] * (len(nodes) + 1)
    for index, label in enumerate(required):
        current = [previous[0]]
        for column, forms in enumerate(nodes):
            best_open, best_anchored = (max(options, key=lambda item: item[0])
                                        for options in zip(previous[column + 1], current[-1], strict=True))
            unanchored, anchored = previous[column]
            for name, sources in forms.items():
                similarity = _structural_label_similarity(label, name, known_titles, parameters)
                if similarity == 1:
                    total, path = max((unanchored, anchored), key=lambda item: item[0])
                    option = total + 1, (*path, (index, name, 1.0, sources))
                    best_anchored = max(best_anchored, option, key=lambda item: item[0])
                elif similarity:
                    node = (index, name, similarity, sources)
                    best_open = max(best_open, (unanchored[0] + similarity, (*unanchored[1], node)),
                                    key=lambda item: item[0])
                    if anchored[1]:
                        best_anchored = max(best_anchored, (anchored[0] + similarity, (*anchored[1], node)),
                                            key=lambda item: item[0])
            current.append((best_open, best_anchored))
        previous = current
    return {index: (label, credit, sources) for index, label, credit, sources in previous[-1][1][1]}


def _reading_order(edge, answers):
    keys = edge["left"], edge["right"]
    left, right = [_layout_positions(answers.reference["content"][key], answers, for_order=True) for key in keys]
    actual = [source for endpoints in (left, right) for view, span, context in endpoints
              for source in view.printed_span(span) + context]
    if not left or not right:
        return _result(0, actual, "order_endpoint_unlocated")

    def position(view, offset):
        for part in view.parts:
            if offset < len(part.text):
                return part.position, offset
            offset -= len(part.text) + len(view.separator)
        return view.parts[-1].position, len(view.parts[-1].text)
    ends = [position(view, span[1] - 1) for view, span, _ in left]
    starts = [position(view, span[0]) for view, span, _ in right]
    return _order_result(ends, starts, actual, "separate_positions_in_reference_order", "order_conflict")


def _order_result(ends, starts, actual, agreement, conflict, credit=1.0):
    if max(ends) < min(starts):
        return _result(credit, actual, agreement)
    if min(ends) >= max(starts):
        return _result(0, actual, conflict, "conflict")
    return _result(0, actual, "ambiguous_reading_order", "ambiguous")


def _target_parts(target, answers):
    if isinstance(target, str):
        candidates = [view for view, _ in _heading_hits(target, answers)]
        if candidates:
            return candidates[0].sources
    return []


def _relation_field(edge, field_rows, answers):
    row = field_rows.get(edge.get("fact_id"))
    right = edge.get("right")
    if row is None:
        if not isinstance(right, dict) or not right.get("attribute"):
            return None
        row = {"expected": {**right, "source": edge["source"]}}
    hits = answers.field_hits(row)
    wanted = row["expected"]
    best = answers.best_field_hits(wanted, hits)
    if not best and edge["type"] == "qualifier_scope":
        best = answers.local_dated_column(row["expected"], hits, edge["left"]["type"])
        hits = [*hits, *best]
    if not best and edge["type"] in {"qualifier_scope", "field_binding"}:
        if local := answers.local_numbered_column(wanted, hits):
            retrieval = answers.field_trace([*hits, local], local)
            return {**_field_relation_result(edge, wanted, local, answers), "retrieval": retrieval}
    if not best:
        if different_year := answers.other_quarter_year(wanted, hits):
            return {**different_year, "outcome": "incorrect"}
        retrieval = answers.field_trace(hits)
        if edge["type"] == "field_binding" and (sources := answers.unbound_grid_row(wanted)):
            evidence = calculation(answers.parameters, "field_binding", [
                component("subject", wanted["subject"], sources[0]["text"], 1, sources=sources[:1]),
                component("column", wanted["attribute"], None, 0),
            ])
            return assessed(evidence, sources, "printed_row_without_column_binding") | {"retrieval": retrieval}
        return _result(0, [], "field_relation_not_located",
                       "conflict" if any(hit.proof and hit.proof[2] for hit in hits) else "missing") | {
            "retrieval": retrieval,
        }
    result = common_evidence(
        [_field_relation_result(edge, row["expected"], hit, answers) for hit in best],
        agreement="relation_supported_at_equally_aligned_positions", ambiguity="ambiguous_printed_record",
    )
    return {**result, "retrieval": answers.field_trace(hits, best[0] if len(best) == 1 else None)}


def _field_binding(wanted, hit, actual, parameters):
    field = hit.field
    _, _, _, checks, required, printed = hit.proof
    proof = actual[0]
    path = wanted["attribute"].split(" / ")
    if len(path) > 1:
        row_sources = proof.get("row_path_sources", ())
        observed = [node["text"] for node in row_sources] or field["attribute"].split(" / ")
        offset = len(path) - len(observed)
        features = []
        for i, label in enumerate(path):
            j = i - offset
            match = observed[j] if 0 <= j < len(observed) else None
            sources = row_sources[j:j + 1] if match else []
            features.append(component("row_label", label, match, label_match(label, match), sources=sources))
    else:
        observed = [field["attribute"]]
        features = [component("row_label", path[0], observed[0], hit.similarity,
                              sources=[proof.get("attribute_source") or proof["source"]])]
    if wanted.get("subject"):
        subject = field.get("subject") or field.get("row_label") or proof.get("printed")
        features.append(component("subject", wanted["subject"], subject, 1,
                                  sources=[proof.get("subject_source") or proof["source"]]))
    axes = {key: required[key] for key in _POSITION_AXES if key in required and key in checks}
    if axes:
        columns = {key: printed.get(key) for key in axes}
        sources = [proof["qualifier_sources"][key] for key in axes if proof["qualifier_sources"].get(key)]
        features.append(component("column", axes, columns, all(checks[key] for key in axes), sources=sources))
    evidence = calculation(parameters, "field_binding", features)
    credit = assessed(evidence, actual, "printed_field_relation")
    if credit["credit"] < 1:
        credit["reason"] = "partial_row_path_and_column" if len(path) > 1 else "partial_field_binding"
    if len(path) > 1:
        credit["row_path"] = {"expected": path, "matched": observed, "column": required.get("period")}
    return credit


def _field_relation_result(edge, wanted, hit, answers):
    field = hit.field
    origin, rank, _, checks, wq, aq = hit.proof
    actual = [answers.field_evidence(wanted, hit)]
    role = edge["type"]
    if role == "qualifier_scope":
        key = edge["left"]["type"]
        matched = qualifier_equal(key, edge["left"]["text"], aq.get(key), wq, aq, structural=True)
        reason = "qualifier_binds_to_record" if matched else "qualifier_scope_conflict_or_unprinted"
        state = "supported" if matched else "conflict" if aq.get(key) else "missing"
        sources = actual[0]["qualifier_sources"].get(key)
        evidence = calculation(answers.parameters, role, [
            component(key, edge["left"]["text"], aq.get(key), matched, sources=sources),
        ])
        return assessed(evidence, actual, reason, state)
    if role in {"list_membership", "record_label_scope", "enumeration_membership",
                "prose_heading_membership", "record_position_member"}:
        owner = edge.get("left")
        if isinstance(owner, str) and not any(contains_label(label, owner)
                                              for label in answers.document.local_labels(origin)):
            scopes = answers.alignment.scope_sources({"scope": [owner]}, origin, structural=True)
            if not scopes and not any(contains_label(field.get(key) or "", owner) for key in ("subject", "row_label")):
                return _result(0, actual, "record_parent_unproven")
        if isinstance(owner, list) and not rank:
            return _result(0, actual, "record_parent_unproven")
    if role == "field_binding":
        if field.get("record_group") == "unpaged_index_entry" and not _BLANK_PAGE.fullmatch(wanted["value"].strip()):
            return _result(0, actual, "index_entry_has_no_page", "missing")
        return _field_binding(wanted, hit, actual, answers.parameters)
    # For the assertion's internal structural relations use its typed
    # qualifiers. A wrong operand remains a business error.
    if role.startswith("narrative_") and any(
            key in checks and not checks[key] for key in ("condition", "exception", "operator", "polarity")):
        return _result(0, actual, "clause_relation_differs", "conflict")
    return _result(1, actual, "printed_field_relation")


class _Directory:
    def __init__(self, answers, field_rows):
        self.document = answers.document
        self.parameters = answers.parameters
        self.fields = {title: fields for (kind, title), fields in answers.fields.items() if kind == "toc"}
        self.index = LabelIndex({title: fields[0]["subject"] for title, fields in self.fields.items()}, self.parameters)
        self.titles = {title: list(fields) for title, fields in self.fields.items()}
        for entry in self.document.graph.get("toc_evidence", {}).get("title_only_entries", ()):
            title = entry["title"]
            self.titles.setdefault(label_key(title), []).append({
                "subject": title, "source": entry["title_evidence"]["source"],
                "row_evidence": [entry["title_evidence"], *entry["parent_evidence"]], "semantic_type": "toc_page",
                "identity_facets": {"toc_parent": entry["parent_path"] if entry["parentage"] == "explicit" else None},
            })
        self.title_index = (self.index if self.titles == self.fields else
                            LabelIndex({title: fields[0]["subject"] for title, fields in self.titles.items()}, self.parameters))
        self.required_paths = defaultdict(set)
        self.known_labels = set()
        for row in field_rows.values():
            fact = row["expected"]
            if fact.get("semantic_type") == "toc_page":
                title = label_key(fact["subject"])
                parents = fact.get("identity_facets", {}).get("toc_parent")
                self.known_labels.add(title)
                if parents is not None:
                    path = tuple(map(label_key, parents))
                    self.known_labels.update(path)
                    self.required_paths[title].add(path)

    def parent_similarity(self, endpoint, field):
        expected = endpoint.get("parent_path")
        printed = field.get("identity_facets", {}).get("toc_parent")
        if expected is None or printed is None:
            return None
        if not expected or not printed:
            return float(not expected and not printed)
        similarity = _structural_label_similarity(expected[-1], printed[-1], self.known_labels, self.parameters)
        if not similarity:
            return 0.0
        nodes = [{label: ()} for label in printed[:-1]]
        prefix = _ordered_scope_matches(expected[:-1], nodes, self.known_labels, self.parameters)
        return (similarity + sum(credit for _, credit, _ in prefix.values())) / len(expected)

    def options(self, endpoint, *, include_titles=False):
        title = endpoint["title"]
        key = label_key(title)
        fields = self.titles if include_titles else self.fields
        index = self.title_index if include_titles else self.index
        exact = fields.get(key, ())
        if exact:
            # A repeated title in the reference has a separately printed identity under each group.
            if len(self.required_paths.get(key, ())) > 1:
                scoped = [field for field in exact if self.parent_similarity(endpoint, field) == 1]
                exact = scoped or exact
            return [(field, 1.0, self.parent_similarity(endpoint, field)) for field in exact]
        options = []
        for match, _ in index.nearby(key, title):
            for field in fields[match]:
                similarity = _structural_label_similarity(title, field["subject"], self.known_labels, self.parameters)
                if similarity and self.parent_similarity(endpoint, field) == 1:
                    options.append((field, similarity, 1.0))
        best = max((similarity for _, similarity, _ in options), default=0.0)
        return [option for option in options if option[1] == best]


def _navigation_binding(edge, directory):
    is_parent = edge["type"] == "toc_parent"
    options = directory.options(edge["right"], include_titles=is_parent)
    if not options:
        return _result(0, [], "navigation_binding_unproven")
    compared = []
    for field, similarity, parent in options:
        actual = [_brief(field, directory.document)]
        if parent == 0:
            result = _result(0, actual, "navigation_parent_conflict", "conflict")
        elif is_parent and parent is None:
            result = _result(0, actual, "navigation_binding_unproven")
        else:
            credit = min(similarity, parent) if parent is not None else similarity
            result = _result(credit, actual, "printed_directory_parent" if is_parent else "own_printed_navigation_slot")
        compared.append(result)
    return common_evidence(compared, agreement="same_navigation_relation_at_equally_aligned_positions",
                           ambiguity="ambiguous_navigation_entry")


def _navigation_order(edge, directory):
    endpoints = []
    actual = []
    for endpoint in (edge["left"], edge["right"]):
        positions = []
        for field, similarity, parent in directory.options(endpoint, include_titles=True):
            source = field.get("subject_source") or field["source"].get("subject_source") or field["source"]
            part = directory.document.part_at(source)
            if parent and part is not None:
                positions.append(((part.position, source.get("text_span", (0,))[0]), min(similarity, parent)))
                actual.append(source_location(source))
        endpoints.append(positions)
    if not all(endpoints):
        return _result(0, actual, "navigation_endpoint_unproven")
    ends, starts = [[position for position, _ in options] for options in endpoints]
    credit = min(value for options in endpoints for _, value in options)
    return _order_result(ends, starts, actual, "navigation_order", "navigation_order_conflict", credit=credit)


def score_layout(rows, field_rows, answers):
    directory = _Directory(answers, field_rows)
    outcomes = []
    for row in rows:
        role, wanted = row["role"], row["expected"]
        if role == "document_scope":
            result = _scope_row(wanted, answers)
        elif role == "reading_order":
            result = _reading_order(row["order"], answers)
        elif role == "heading_parent":
            result = _heading_parent(wanted, answers)
        elif role == "navigation_order":
            result = _navigation_order(wanted, directory)
        elif role in {"toc_parent", "toc_entry_page"}:
            result = _navigation_binding(wanted, directory)
        else:
            result = _relation_field(wanted, field_rows, answers)
            if result is None:
                parts = _target_parts(wanted.get("left"), answers) + _target_parts(wanted.get("right"), answers)
                result = _result(0, parts, "field_relation_not_located")
        outcomes.append(settle(row, result, answers.parameters))
    return outcomes
