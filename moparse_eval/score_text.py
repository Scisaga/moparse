"""Character edits over physical candidate occurrences."""

import re
from collections import Counter, defaultdict

from rapidfuzz.distance import Levenshtein
from rapidfuzz.fuzz import partial_ratio_alignment

from .score_alignment import position_context
from .score_business import _META
from .score_document import HEADINGS, label_key
from .score_records import _ROW_ROLE, matched_record_fields, reference_record
from .three_layer import canonical

_METADATA_FIELD = re.compile(rf"(?<![^\s;；])({_META.pattern})\s*[:：]")
_COMPACT_PERIOD = re.compile(
    r"^[^：:\n]{1,120}[:：]\s*(?P<period>\d{4}年(?:\d{1,2}[-–至])?\d{1,2}月(?:\d{1,2}日)?)"
    r"\s*(?=[+−\-\d(（])"
)
_DISPLAY_MATH = re.compile(r"(?:\$\$?.+\$\$?|\\\[.+\\\])", re.S)
_MATH_OPERATORS = re.compile(r"\\(?:frac|dfrac|tfrac|sum|prod|sqrt|int|lim|exp|log)\b")
_SUPERSCRIPTS = "⁰¹²³⁴⁵⁶⁷⁸⁹"
_LEADING_NOTE = re.compile(rf"^[{_SUPERSCRIPTS}]+\s+\S")
_TEX_NOTE = re.compile(r"\$\s*\^\{\s*(\d+)\s*\}\s*\$|\\\(\s*\^\{\s*(\d+)\s*\}\s*\\\)")
_NOTE_DIGITS = str.maketrans("0123456789", _SUPERSCRIPTS)


def _formula_shape(text):
    """Use operator structure to locate a formula while preserving its literal edits."""
    return tuple("frac" if match[1:] in {"frac", "dfrac", "tfrac"} else match[1:]
                 for match in _MATH_OPERATORS.findall(text))


def edits(previous, actual):
    operations = Counter(op.tag for op in Levenshtein.editops(previous, actual))
    return {"S": operations["replace"], "D": operations["delete"], "I": operations["insert"]}


def _candidate_span(view, left, stop):
    """Map a canonical view interval to its physical parts."""
    offset = 0
    spans = []
    for part in view.parts:
        end = offset + len(canonical(part.text))
        a, b = max(left, offset), min(stop, end)
        if a < b:
            spans.append((part, a - offset, b - offset))
        offset = end + len(view.separator)
    return spans


def _nonoverlapping(spans, used):
    return spans and all(all(end <= a or b <= start for a, b in used[part.position])
                         for part, start, end in spans)


def _hit_ranges(left, actual, *, one_cell=False):
    matches = list(re.finditer(re.escape(left), actual)) if left else []
    if matches:
        # A serialized grid can omit the separator between consecutive
        # statements. Keep exact long runs at a printed case transition.
        collapsed_prose = one_cell and len(re.findall(r"[A-Za-z]{2,}", left)) >= 6
        for match in matches:
            start, end = match.span()
            # A bare digit or Latin word is an independent token. Keep the
            # source form of codes, years and page numbers intact.
            if (left[0].isascii() and left[0].isalnum() and start and actual[start - 1].isascii()
                    and actual[start - 1].isalnum()
                    and not (collapsed_prose and actual[start - 1].islower() and left[0].isupper())):
                continue
            if (left[-1].isascii() and left[-1].isalnum() and end < len(actual)
                    and actual[end].isascii() and actual[end].isalnum()
                    and not (collapsed_prose and left[-1].islower() and actual[end].isupper())):
                continue
            yield start, end
        return
    if len(left) >= 10 and len(actual) > 1.12 * len(left):
        if hit := partial_ratio_alignment(left, actual, score_cutoff=55):
            if hit.dest_start < hit.dest_end:
                yield hit.dest_start, hit.dest_end
    yield 0, len(actual)


def _scope_hits(expected, view, document):
    actual = {label_key(item) for item in document.local_labels(view.first)}
    return sum(label_key(label) in actual for label in expected.get("scope", ()) if label)


def _record_location(part):
    return (part.table, part.row) if part.table else part.position


def _record_locations(expected, answers):
    if len(_METADATA_FIELD.findall(expected["text"])) > 1:
        # Notice metadata can be printed in separate adjacent blocks. Its
        # first label need not share a list-record object with the other fields.
        return None
    record = reference_record(expected)
    if record is None:
        return None
    candidates = answers.records.get(label_key(record.name), ())
    if not candidates:
        return None
    has_columns = len(record.fields) > 1 or any(field.period or field.axis[0] == "change" for field in record.fields)
    if not has_columns and not any(not item.part.table and any(
            field.source.get("block") != item.part.source.get("block") for field in item.fields) for item in candidates):
        return None
    ranked = []
    for candidate in candidates:
        if not answers.serialized_scope_matches(expected, candidate):
            continue
        rank, conflict = answers.alignment.position(expected, candidate.part, own=candidate.scopes)
        if not conflict:
            ranked.append(((answers.alignment.on_expected_page(expected, candidate.part), rank), candidate))
    if not ranked:
        return set()
    best = max(rank for rank, _ in ranked)
    locations = set()
    for rank, candidate in ranked:
        if rank == best:
            locations.add(_record_location(candidate.part))
            for field in candidate.fields:
                if part := answers.document.part_at(field.source):
                    locations.add(_record_location(part))
    return locations


def _fragments(expected, left):
    """Keep field boundaries from the printed line before canonical spaces collapse."""
    raw = expected["text"]
    pieces = expected.get("source_fragment_texts") or ()
    if len(pieces) < 2:
        labels = list(_METADATA_FIELD.finditer(raw))
        if len(labels) > 1:
            starts = [m.start() for m in labels]
        else:
            starts = [match.start() for match in re.finditer(r"(?<!\S)[\u3400-\u9fff]{2,16}[:：]", raw)]
        if len(starts) > 1 and not raw[:starts[0]].strip():
            pieces = [raw[start:end] for start, end in zip(starts, starts[1:] + [len(raw)], strict=True)]
    if len(pieces) < 2:
        return [(left, "")]
    aligned = []
    cursor = 0
    for piece in pieces:
        word = canonical(piece)
        if not word:
            continue
        start = left.find(word, cursor)
        if start < 0 or left[cursor:start].strip():
            return [(left, "")]
        aligned.append((word, left[cursor:start]))
        cursor = start + len(word)
    return aligned if cursor == len(left) else [(left, "")]


def _strict_slice(raw, start, stop):
    if start == 0 and stop == len(canonical(raw)):
        return raw
    # Canonical offsets are kept with the source fragment in the trace.
    # Locate the corresponding raw slice by aligning the two spellings.
    cleaned = canonical(raw)
    mapping = Levenshtein.opcodes(cleaned, raw)
    spans = []
    for tag, lo, hi, a, b in mapping:
        if hi <= start or lo >= stop:
            continue
        if tag == "equal":
            spans.append((a + max(0, start - lo), b - max(0, hi - stop)))
        elif tag in {"replace", "insert"}:
            spans.append((a, b))
    return raw[spans[0][0]:spans[-1][1]] if spans else ""


def _canonical_span(part, start, end):
    canonical_text = canonical(part.text)
    intervals = []
    for _, lo, hi, a, b in Levenshtein.opcodes(part.text, canonical_text):
        if hi <= start or lo >= end or hi == lo:
            continue
        first = a + (max(start, lo) - lo) * (b - a) // (hi - lo)
        last = a + (min(end, hi) - lo) * (b - a) // (hi - lo)
        if first < last:
            intervals.append((first, last))
    if not intervals:
        return None
    return intervals[0][0], intervals[-1][-1]


def _allocate_spans(spans, used):
    positions = []
    for part, start, end in spans:
        cut = _canonical_span(part, start, end)
        if cut is None:
            return None
        positions.append((part, *cut))
    if not _nonoverlapping(positions, used):
        return "", "", []
    actual, raw, pieces = [], [], []
    for (part, start, end), (_, lo, hi) in zip(spans, positions, strict=True):
        cut = part.text[start:end]
        used[part.position].append((lo, hi))
        actual.append(canonical(part.text)[lo:hi])
        raw.append(cut)
        pieces.append({**part.source, "text": part.text, "canonical_span": [lo, hi], "matched_text": cut})
    combined = actual[0] if len(actual) == 1 else canonical(" ".join(actual))
    return combined, "\n".join(raw), pieces


def _literal_column(wanted, answers, used):
    """Use the source cut of a printed column in a serialized list record."""
    if not wanted.get("parents") or not (match := answers.locate_record(wanted)):
        return None
    left, right = match
    if len(left.fields) != 1 or not left.fields[0].period:
        return None
    _, field = next(matched_record_fields(left, right))
    if field is None:
        return "", "", []
    if not field.literal_span or not (part := answers.document.part_at(field.source)):
        return None
    return _allocate_spans([(part, *field.literal_span)], used)


def _navigation_cut(document, source, literal):
    if not literal or not (part := document.part_at(source)):
        return None
    start, end = source.get("text_span", (-1, -1))
    if start >= 0 and part.text[start:end] == literal:
        return part, start, end
    token = re.escape(literal)
    matches = list(re.finditer(r"\b" + token + r"\b" if literal.isdigit() else token, part.text))
    if len(matches) == 1:
        return part, *matches[0].span()
    return None


def _literal_navigation(wanted, navigation, answers, used):
    if len(navigation) != 1:
        return None
    reference = navigation[0]
    if label_key(reference["subject"]) not in label_key(wanted["text"]):
        return None
    # Identity and source order select the entry. Page values are compared
    # after the owning title has been found, even when the number is wrong.
    options = [field for field, proof in answers.locate_field({"expected": reference}) if not proof[2]]
    if len(options) != 1:
        return None
    field = options[0]
    source = field.get("value_source") or field["source"]
    title_source = field.get("subject_source") or field["source"].get("subject_source") or {}
    title = _navigation_cut(answers.document, title_source, field["subject"])
    page = _navigation_cut(answers.document, source, field["value"])
    if not title or not page:
        return None
    if title[0] is page[0]:
        return _allocate_spans([(title[0], min(title[1], page[1]), max(title[2], page[2]))], used)
    return _allocate_spans(sorted((title, page), key=lambda hit: hit[0].position), used)


def _literal_metadata(wanted, answers, used):
    labels = _METADATA_FIELD.findall(wanted["text"])
    if len(labels) < 2 or len(set(labels)) != len(labels):
        return None
    cuts = []
    for label in labels:
        candidates = []
        for field in answers.notice_metadata:
            if label_key(field["attribute"]) != label_key(label):
                continue
            part = answers.document.part_at(field["source"])
            if part and not position_context(wanted, answers.document, part)[1]:
                spans = [(part, field["attribute_source"]["text_span"][0], field["source"]["text_span"][1])]
                for origin in field.get("value_sources", ())[1:]:
                    if label_part := answers.document.part_at(origin):
                        spans.append((label_part, *origin["text_span"]))
                candidates.append(spans)
        if len(candidates) != 1:
            return None
        cuts.extend(candidates[0])
    if len({part.source.get("page") for part, _, _ in cuts}) != 1:
        return None
    spans = []
    for part, start, end in sorted(cuts, key=lambda hit: (hit[0].position, hit[1])):
        if spans and spans[-1][0] is part and re.fullmatch(r"[\s;；,，]*", part.text[spans[-1][2]:start]):
            spans[-1] = (part, spans[-1][1], end)
        else:
            spans.append((part, start, end))
    return _allocate_spans(spans, used)


def _grouped_spans(wanted, answers):
    if (";" in wanted["text"] or "；" in wanted["text"]) and (span := answers.serialized_record_span(wanted)):
        return span
    if (match := answers.locate_record(wanted)) and match[1].orientation == "column":
        record = match[1]
        parts = [record.part, *(answers.document.part_at(field.source) for field in record.fields)]
        if all(parts):
            return [(part, 0, len(part.text)) for part in parts]
    if match := _COMPACT_PERIOD.match(wanted["text"]):
        record = reference_record(wanted)
        if record:
            choices = []
            for candidate in answers.records.get(label_key(record.name), ()):
                part = candidate.part
                # A delivered row can add a scope wrapper and an explicit
                # field label before the separately printed period and value.
                if part.table or len(candidate.fields) != 1:
                    continue
                field = candidate.fields[0]
                axis = field.label_source.get("text_span")
                if not axis or not label_key(match["period"]) == label_key(field.label):
                    continue
                rank, conflict = answers.alignment.position(wanted, part, own=candidate.scopes)
                if conflict:
                    continue
                for wrapper in re.finditer(r"(?<![^；;])\s*([^:：；;]+)[:：]\s*([^；;]+)(?=[；;])", part.text[:axis[0]]):
                    if (_ROW_ROLE.fullmatch(wrapper[1].strip()) and not part.text[wrapper.end() + 1:axis[0]].strip()
                            and label_key(record.name) in label_key(wrapper[2])):
                        end = field.literal_span[1] if field.literal_span else len(part.text)
                        choices.append(((answers.alignment.on_expected_page(wanted, part), rank),
                                        (part, wrapper.start(2), end)))
            choices.sort(key=lambda item: item[0], reverse=True)
            if choices and (len(choices) == 1 or choices[0][0] > choices[1][0]):
                return [choices[0][1]]
    if hit := answers.alignment.grouped_span(wanted):
        view, span = hit
        return list(view.covered_parts(*span))
    return None


def _edit_row(row, left, text, strict, actual, reason):
    expected = row["expected"]
    strict_left = (expected.get("strict_text", expected["text"]) if expected else "")
    return {
        **row, "expected": left, "actual": actual, "edits": edits(left, text),
        "strict_edits": edits(strict_left, strict), "reason": reason,
        "edit_details": [
            {"op": tag, "expected_span": [a, b], "candidate_span": [c, d], "expected": left[a:b], "candidate": text[c:d]}
            for tag, a, b, c, d in Levenshtein.opcodes(left, text) if tag != "equal"
        ],
        "outcome": "correct" if left == text else "incorrect",
    }


def _formula_literal(wanted, signature, answers, used):
    matches = []
    for part in answers.document.parts:
        if not (part.role == "equation" or _DISPLAY_MATH.fullmatch(part.text.strip())):
            continue
        if _formula_shape(part.text) != signature:
            continue
        rank, conflict = answers.alignment.position(wanted, part)
        on_page = answers.alignment.on_expected_page(wanted, part)
        if not conflict and (on_page or part.source.get("page") is None and rank >= 4):
            matches.append(part)
    if len(matches) == 1:
        part = matches[0]
        return _allocate_spans([(part, 0, len(part.text))], used)


def _note_literal(left, wanted, answers, used):
    matches = []
    for part in answers.document.parts:
        if not _TEX_NOTE.match(part.text.strip()):
            continue
        rendered = canonical(_TEX_NOTE.sub(lambda match: (match[1] or match[2]).translate(_NOTE_DIGITS), part.text))
        if not _LEADING_NOTE.match(rendered):
            continue
        distance = Levenshtein.distance(left, rendered)
        rank, conflict = answers.alignment.position(wanted, part)
        if distance <= 0.30 * len(left) and not conflict:
            matches.append(((distance, -answers.alignment.on_expected_page(wanted, part), -rank), part, rendered))
    matches.sort(key=lambda item: item[0])
    if matches and (len(matches) == 1 or matches[0][0] < matches[1][0]):
        _, part, rendered = matches[0]
        if allocation := _allocate_spans([(part, 0, len(part.text))], used):
            _, raw, pieces = allocation
            if pieces:
                return rendered, raw, pieces


def _align_fragment(left, expected, answers, used, owned_views):
    document = answers.document
    if expected.get("syntax_kind") == "heading":
        for label, parts in document.document_labels.items():
            if len(parts) != 2 or canonical(label) != left:
                continue
            first = canonical(parts[0].text)
            second = left.removeprefix(first)
            spans = [(parts[0], 0, len(first)), (parts[1], 0, len(second))]
            if first + second == left and canonical(parts[1].text).startswith(second) and _nonoverlapping(spans, used):
                pieces = []
                for part, a, b in spans:
                    printed = _strict_slice(part.text, a, b)
                    pieces.append({**part.source, "text": part.text, "canonical_span": [a, b], "matched_text": printed})
                    used[part.position].append((a, b))
                return left, "\n".join(piece["matched_text"] for piece in pieces), pieces
    found = []
    views = owned_views
    if views is None:
        views = (view for view, similarity in document.candidates(left, literal=True, maximum=48) if similarity >= 0.35)
    for view in views:
        actual = view.separator.join(canonical(part.text) for part in view.parts)
        for start, stop in _hit_ranges(left, actual, one_cell=len(view.parts) == 1 and bool(view.first.table)):
            text = actual[start:stop]
            distance = Levenshtein.distance(left, text)
            if not text:
                continue
            if owned_views is None and text != left and (len(left) < 4 or distance > 0.60 * len(left)):
                spaced_heading = (expected.get("syntax_kind") == "heading" and len(view.parts) == 1
                                  and view.first.role in HEADINGS | {"header", "page_header"}
                                  and start == 0 and stop == len(actual)
                                  and re.fullmatch(r"[\u3400-\u9fff]{2,}", left)
                                  and "".join(text.split()) == left)
                if not spaced_heading:
                    continue
            spans = _candidate_span(view, start, stop)
            if _nonoverlapping(spans, used):
                scope = _scope_hits(expected, view, document)
                found.append(((distance, -scope, -answers.alignment.on_expected_page(expected, view.first),
                               abs(len(text) - len(left)), len(spans),
                               view.first.position, start), text, view.separator, spans))
    if not found:
        return "", "", []
    _, text, separator, spans = min(found, key=lambda item: item[0])
    pieces, raw = [], []
    for part, a, b in spans:
        printed = _strict_slice(part.text, a, b)
        raw.append(printed)
        pieces.append({**part.source, "text": part.text, "canonical_span": [a, b], "matched_text": printed})
        used[part.position].append((a, b))
    return text, separator.join(raw), pieces


def score_text(rows, answers):
    """Allocate one physical occurrence to each character, including extras."""
    document = answers.document
    context = {tuple(block["source"]["lines"]): block for block in answers.reference["syntax"]}
    views = defaultdict(list)
    navigation = defaultdict(list)
    for row in answers.reference["rows"]:
        if row["layer"] == "B" and row["expected"].get("semantic_type") == "toc_page":
            navigation[tuple(row["source"]["lines"])].append(row["expected"])
    for view in document.views:
        views[_record_location(view.first)].append(view)
    used = defaultdict(list)
    results = {}
    prepared = []
    signatures = Counter(_formula_shape(row["expected"]["text"]) for row in rows
                         if _DISPLAY_MATH.fullmatch(row["expected"]["text"].strip()))
    for row in rows:
        expected = row["expected"]
        syntax = context.get(tuple(row["source"]["lines"]), {})
        wanted = {**expected, "role": expected.get("syntax_kind", "text"),
                  "scope": expected.get("scope") or syntax.get("scope", ()), "parents": syntax.get("parents", ())}
        locations = _record_locations(wanted, answers) if wanted["role"] in {"item", "text", "parent_label"} else None
        group = _grouped_spans(wanted, answers)
        prepared.append((row, wanted, locations, group))
    prepared.sort(key=lambda entry: (entry[1]["role"] != "heading", entry[3] is None, entry[2] is None,
                                     -entry[0]["weight"], entry[0]["id"]))
    for row, wanted, locations, group in prepared:
        left = canonical(wanted["text"])
        if _DISPLAY_MATH.fullmatch(left) and (signature := _formula_shape(left)) and signatures[signature] == 1:
            if (formula := _formula_literal(wanted, signature, answers, used)) and formula[2]:
                results[row["id"]] = _edit_row(row, left, *formula, "own_printed_formula_alignment")
                continue
        if _LEADING_NOTE.match(left) and (note := _note_literal(left, wanted, answers, used)):
            results[row["id"]] = _edit_row(row, left, *note, "superscript_note_printed_alignment")
            continue
        if metadata := _literal_metadata(wanted, answers, used):
            literal, raw, pieces = metadata
            reason = "own_notice_metadata_literal" if pieces else "notice_metadata_already_allocated"
            results[row["id"]] = _edit_row(row, left, literal, raw, pieces, reason)
            continue
        if entry := _literal_navigation(wanted, navigation.get(tuple(row["source"]["lines"]), ()), answers, used):
            literal, raw, pieces = entry
            reason = "own_navigation_literal_alignment" if pieces else "navigation_characters_already_allocated"
            results[row["id"]] = _edit_row(row, left, literal, raw, pieces, reason)
            continue
        if group and (aligned := _allocate_spans(group, used)):
            literal, raw, pieces = aligned
            if pieces:
                results[row["id"]] = _edit_row(row, left, literal, raw, pieces, "aligned_printed_group")
                continue
        if column := _literal_column(wanted, answers, used):
            literal, raw, pieces = column
            reason = "printed_column_literal_alignment" if pieces else "printed_column_unlocated"
            results[row["id"]] = _edit_row(row, left, literal, raw, pieces, reason)
            continue
        owned = None if locations is None else [
            view for location in locations for view in views[location]
            if all(_record_location(part) in locations for part in view.parts)
        ]
        pieces, actual, strict = [], [], []
        for fragment, space in _fragments(wanted, left):
            text, raw, sourced = _align_fragment(fragment, wanted, answers, used, owned)
            if text:
                actual.extend((space if actual else "", text))
                strict.append(raw)
                pieces.extend(sourced)
        reason = "printed_character_alignment" if pieces else "expected_characters_unlocated"
        if not pieces and (fragment := answers.alignment.boundary_fragment(wanted)):
            if selected := _allocate_spans([(fragment, 0, len(fragment.text))], used):
                if selected[2]:
                    literal, raw, pieces = selected
                    results[row["id"]] = _edit_row(row, left, literal, raw, pieces, "visible_input_boundary_literal")
                    continue
        results[row["id"]] = _edit_row(row, left, "".join(actual), "\n".join(strict), pieces, reason)
    for part in document.parts:
        text = canonical(part.text)
        cursor = 0
        for a, b in sorted(used[part.position] + [(len(text), len(text))]):
            if a > cursor:
                printed = _strict_slice(part.text, cursor, a)
                ident = f"T:extra:{part.position}:{cursor}"
                row = {"id": ident, "layer": "T", "role": "candidate_insertion", "weight": 0,
                       "source": None, "expected": None}
                results[ident] = _edit_row(row, "", text[cursor:a], printed,
                    [{**part.source, "text": part.text, "canonical_span": [cursor, a], "matched_text": printed}],
                    "unconsumed_printed_characters")
            cursor = max(cursor, b)
    ordered = [results.pop(row["id"]) for row in rows]
    return ordered + list(results.values())
