"""Align the source document structure to independent printed candidate spans."""

import re
import unicodedata
from bisect import bisect_left
from collections import defaultdict
from dataclasses import replace

from .score_document import View, business_text, contains_label, label_key, label_match
from .score_patterns import labelled_rank, rank_history

_BADGE = re.compile(r"(?P<sign>[+−-])?\s*(?P<number>\d+(?:\.\d+)?)\s*%")


_NOTICE = re.compile(r"公司|銀行|银行|集团|集團|limited|corporation|\bltd\b", re.I)
_NUMBERED = re.compile(r"^([一二三四五六七八九十]+[、.]|(?:\d+\.)+\d*)")
_REPORTED = re.compile(r"\b(?:actual|reali[sz]ed|reported|historical)\b|(?:实际|實際)[数數金业業]", re.I)
_PROJECTED = re.compile(r"\b(?:projected|forecast(?:ed)?|budget(?:ed)?|pro forma)\b|[预預](?:测|測|算)", re.I)
_NAMED_SCOPE = re.compile(r"^(opinion|audit report|financial statements|results)\s+(?:on|of|for|concerning)\s+(.+)$", re.I)
_QUOTES = str.maketrans("‘’“”", "''\"\"")
_RANK_GAP = re.compile(r"\bno\.\s*(?=\d)", re.I)
_LETTER_HEADING = re.compile(r"^\([A-Z]\)\s+")


def _contradicts_scope(expected, actual):
    left, right = business_text(expected), business_text(actual)
    bases = [(bool(_REPORTED.search(label)), bool(_PROJECTED.search(label))) for label in (left, right)]
    if all(reported != projected for reported, projected in bases) and bases[0] != bases[1]:
        return True
    a, b = _NAMED_SCOPE.fullmatch(left), _NAMED_SCOPE.fullmatch(right)
    return bool(a and b and a[1] == b[1] and not (contains_label(a[2], b[2]) or contains_label(b[2], a[2])))


def position_context(wanted, document, part, *, own=()):
    scope = [item for item in wanted.get("scope", ()) if isinstance(item, str) and item]
    expected = list(scope)
    expected.extend(wanted.get("parents", ()))
    observed = list(dict.fromkeys([*document.local_labels(part), *own]))
    if not expected:
        return 0, False
    matches = [key for key in expected if any(contains_label(label, key) for label in observed)]
    # The innermost label gives the strongest position. A different explicit
    # local scope excludes a hit even if its words or value happen to match.
    local, = expected[-1:]
    local_matched = local in matches
    hard = []
    if wanted.get("parents") and scope and part.headings and _contradicts_scope(scope[-1], part.headings[-1]):
        hard.append(part.headings[-1])
    if local_ordinal := _NUMBERED.match(local):
        hard = [label for label in part.headings[-1:] if _NUMBERED.match(label)
                and not contains_label(label, local) and label not in matches
                and _NUMBERED.match(label)[1] != local_ordinal[1]]
    if len(expected) > 1 and _NOTICE.search(expected[0]) and expected[0] not in matches:
        issuer = [label for label in observed if _NOTICE.search(label)
                  and part.position < 20 and len(label) <= 70]
        if issuer and local_matched and not any(contains_label(expected[0], label) for label in issuer):
            hard.extend(issuer)
    if not local_matched and observed:
        alternate = {label_key(x) for x in observed if len(x) <= 120}
        known = getattr(document, "other_scopes", set())
        foreign = alternate & (known - {label_key(x) for x in expected})
        if wanted.get("role") != "heading":
            card = document.cards.get(part.position)
            explicit = [card.text] if card else [*(part.parents[-1:] or part.headings[-1:]), *own[-1:]]
            hard.extend(label for label in explicit if label_key(label) in foreign or _contradicts_scope(local, label))
    return 4 * int(local_matched) + len(matches), bool(hard)


def _found_text(wanted, view):
    text = view.text
    normalized = business_text(wanted)
    if "\n" in text:
        for line in re.finditer(r"[^\n]+", text):
            if business_text(line[0]) == normalized:
                return line[0], list(line.span())
    if len(wanted) > 10 and (normalized in business_text(text) or _RANK_GAP.search(normalized)):
        # Take an auditable literal subspan. Headings, semicolon-delimited
        # fields and adjacent sentences can occupy one native output block.
        exact = re.search(re.escape(wanted), text, re.I)
        if exact:
            return text[exact.start():exact.end()], list(exact.span())
        width_normalized = unicodedata.normalize("NFKC", text).translate(_QUOTES)
        if len(width_normalized) == len(text):
            pieces = _RANK_GAP.split(unicodedata.normalize("NFKC", wanted).translate(_QUOTES))
            pattern = r"\bno\.\s*".join(map(re.escape, pieces))
            matches = list(re.finditer(pattern, width_normalized, re.I))
            if len(matches) == 1:
                lo, hi = matches[0].span()
                return text[lo:hi], [lo, hi]
    if len(view.parts) > 1:
        offset = 0
        for part in view.parts:
            if label_match(wanted, part.text):
                return part.text, [offset, offset + len(part.text)]
            offset += len(part.text) + len(view.separator)
    return text, [0, len(text)]


def _language(text):
    latin = bool(re.search(r"[A-Za-z]", text))
    han = bool(re.search(r"[\u3400-\u9fff]", text))
    return (latin, han)


def _paired_reference_headings(syntax):
    """Read adjacent parallel labels at the same Expected outline level."""
    pairs = set()
    for left, right in zip(syntax, syntax[1:], strict=False):
        if left["kind"] != "heading" or right["kind"] != "heading":
            continue
        languages = {_language(left["text"]), _language(right["text"])}
        if languages == {(True, False), (False, True)} and left["scope"][:-1] == right["scope"][:-1]:
            pairs.add(frozenset((label_key(left["text"]), label_key(right["text"]))))
    return pairs


def _paired_candidate_headings(parts):
    """Locate parallel printed headings under a common bilingual parent."""
    regions = defaultdict(list)
    for part in parts:
        if (part.role == "heading" and part.rectangle
                and any(_language(label) == (True, True) for label in part.headings[:-1])):
            regions[part.source["page"], part.headings[:-1]].append(part)
    candidates = defaultdict(list)
    for region in regions.values():
        east = [part for part in region if _language(part.text) == (False, True)]
        west = [part for part in region if _language(part.text) == (True, False)]
        for first in west:
            a = first.rectangle
            for second in east:
                b = second.rectangle
                overlap = min(a[3], b[3]) - max(a[1], b[1])
                if (a[2] <= b[0] or b[2] <= a[0]) and overlap >= .65 * min(a[3] - a[1], b[3] - b[1]):
                    candidates[first.position].append(second)
                    candidates[second.position].append(first)
    return {part: peers[0] for part, peers in candidates.items()
            if len(peers) == 1 and len(candidates[peers[0].position]) == 1}


def _rank_shape(text):
    return re.sub(r"\s*([（()）.,，。])\s*", r"\1", business_text(text))


class Alignment:
    def __init__(self, reference, document, records):
        self.reference = reference
        self.document = document
        self.records = records
        self._pages = {}
        self._located = {}
        self._input_edges = {tuple(issue["source"]["lines"]): issue["outside_selection"][0]
                             for issue in reference["input_edges"]}
        self.document.other_scopes = {
            label_key(item["text"]) for item in reference["syntax"] if item["kind"] == "heading"
        }
        self._outline = defaultdict(set)
        inline_labels = set()
        for item in reference["syntax"]:
            if item["kind"] == "heading":
                label = label_key(item["text"])
                lineage = tuple(label_key(parent) for parent in item["scope"] if not label_match(parent, item["text"]))
                self._outline[label].add(lineage)
                if lineage and len(item["text"].split()) >= 3 and re.match(r"[A-Za-z]", item["text"]):
                    inline_labels.add(item["text"].translate(_QUOTES))
        self._heading_pairs = _paired_candidate_headings(document.parts)
        self._paired_reference = _paired_reference_headings(reference["syntax"])
        self._has_grouped_spans = any(view.relation for view in document.views)
        self._rank_cards = defaultdict(list)
        for view in document.views:
            if view.relation == "ranking_card":
                description, _ = rank_history(view.parts[-1].text)
                self._rank_cards[_rank_shape(description)].append(view)
        self._inline_titles = {}
        self._literal_numbered_headings = set()
        prefix = re.compile(r"(?:" + "|".join(map(re.escape, sorted(inline_labels, key=lambda s: (-len(s), s)))) + r")\s+") if inline_labels else None
        retitled = set()
        for part in document.parts:
            if (part.role == "text" and part.source.get("lines") and _LETTER_HEADING.match(part.text)
                    and label_key(part.text) in self._outline and not part.table):
                retitled.add(part.position)
                self._literal_numbered_headings.add(part.position)
            if not part.rectangle or part.table:
                continue
            if part.role in {"figure_title", "vision_footnote"} and label_key(part.text) in self._outline:
                retitled.add(part.position)
            if part.role != "text":
                continue
            end = prefix.match(part.text.translate(_QUOTES)) if prefix else None
            if end and re.match(r"[A-Z0-9]", part.text[end.end():]):
                title = part.text[:end.end()].rstrip()
                self._inline_titles[part.position] = replace(part, text=title,
                                                            source={**part.source, "text_span": [0, len(title)]})
                retitled.add(part.position)
            elif (label_key(part.text) in self._outline and len(part.text.split()) >= 3
                  and part.source.get("block_lines") == [1, 1]
                  and len(document.by_block.get(part.source.get("block"), ())) > 1):
                retitled.add(part.position)
        self._candidate_headings = [part for part in document.parts if part.role == "heading" or part.position in retitled] if retitled else []
        self._heading_positions = [part.position for part in self._candidate_headings]
        self._local_titles = {}

    def parallel_sources(self, wanted, part):
        allowed = {label_key(label) for label in wanted.get("scope", ())}
        if not part.rectangle or not allowed or part.role == "heading":
            return ()
        origin = part.source.get("page")
        for heading in reversed(self.document.headings_by_page.get(origin, ())):
            peer = self._heading_pairs.get(heading.position)
            if (peer and heading.position < part.position and heading.text in part.headings
                    and label_key(peer.text) in allowed and frozenset(map(label_key, (heading.text, peer.text))) in self._paired_reference):
                return (heading, peer)
        return ()

    def _local_title(self, part):
        if not self._heading_positions:
            return None
        if part.position not in self._local_titles:
            self._local_titles[part.position] = self._read_local_title(part)
        return self._local_titles[part.position]

    def _read_local_title(self, part):
        if part.position in self._inline_titles:
            return self._inline_titles[part.position]
        previous = bisect_left(self._heading_positions, part.position) - 1
        if previous < 0 or part.role == "heading":
            return None
        title = self._candidate_headings[previous]
        if title.position in self._literal_numbered_headings and part.source.get("lines"):
            return title
        if title.role == "heading" or not part.rectangle or not title.rectangle:
            return None
        if title.source.get("block") == part.source.get("block"):
            return self._inline_titles.get(title.position, title)
        if title.role == "text":
            return None
        a, b = title.rectangle, part.rectangle
        first, second = title.source.get("page"), part.source.get("page")
        context = self.document.graph.get("native_context", {}).get("by_block", {})
        segments = {context.get(piece.source.get("block"), {}).get("segment") for piece in (title, part)}
        if (isinstance(first, int) and isinstance(second, int) and second - first in (0, 1)
                and len(segments) == 1
                and (first != second or a[3] <= b[1]) and abs(a[0] - b[0]) <= .15 * (a[2] - a[0])):
            return title
        return None

    def scope_sources(self, wanted, part):
        title = self._local_title(part)
        peers = self.parallel_sources(wanted, part)
        if title and any(label_match(title.text, label) for label in wanted.get("scope", ())):
            return (*peers, title)
        return peers

    def position(self, wanted, part, *, own=()):
        peers = self.scope_sources(wanted, part)
        rank, conflict = position_context(wanted, self.document, part, own=(*own, *(peer.text for peer in peers)))
        title = self._local_title(part)
        local = wanted.get("scope", ())[-1:]
        if title and local and not label_match(title.text, local[0]):
            conflicts = self._outline[label_key(title.text)] & self._outline.get(label_key(local[0]), set())
            conflict = conflict or bool(conflicts)
        return rank, conflict

    def field_position(self, wanted, part, *, own=()):
        rank, conflict = self.position(wanted, part, own=own)
        local = wanted.get("scope", ())[-1:]
        local_title = self._local_title(part)
        headings = (local_title.text,) if local_title else part.headings
        if not local or not headings:
            return rank, conflict
        expected, printed = label_key(local[0]), label_key(headings[-1])
        if expected == printed:
            return rank + 2, conflict
        nested = any(label_key(label) == expected for label in (*part.headings, *part.parents, *own))
        siblings = self._outline.get(expected, set()) & self._outline.get(printed, set())
        return rank, conflict or bool(siblings and not nested)

    def grouped_span(self, wanted):
        if not self._has_grouped_spans or len(wanted["text"]) < 15:
            return None
        selected = next((hit for hit in self.locate(wanted) if not hit[3]), None)
        if selected and selected[0].relation and selected[1] >= .88:
            return selected[0], selected[5]
        return None

    def on_expected_page(self, wanted, part):
        """Use a declared physical page to distinguish repeated Native occurrences."""
        page = part.source.get("page")
        lines = tuple(wanted.get("source", {}).get("lines") or ())
        if page is None or not lines:
            return False
        if lines not in self._pages:
            self._pages[lines] = {number for segment in self.reference["scope"]
                                  if segment["lines"][0] <= lines[-1] and lines[0] <= segment["lines"][-1]
                                  for number in segment["pages"]}
        return page in self._pages[lines]

    def boundary_fragment(self, wanted):
        declaration = self._input_edges.get(tuple(wanted.get("source", {}).get("lines", ())))
        if not declaration:
            return None
        left_edge = declaration["outside_source_pages"][0] == declaration["declared_source_pages"][0]
        full = business_text(wanted["text"]).rstrip("。.").strip()
        hits = []
        for part in self.document.parts:
            if part.role not in {"text", "paragraph", "item"} or not self.on_expected_page(wanted, part):
                continue
            literal = business_text(part.text).rstrip("。.").strip()
            if len(label_key(literal)) < 12 or len(literal) >= len(full):
                continue
            if (full.endswith(literal) if left_edge else full.startswith(literal)):
                hits.append(part)
        return hits[0] if len(hits) == 1 else None

    def locate(self, wanted):
        ident = wanted.get("requirement_id", id(wanted))
        if ident in self._located:
            return self._located[ident]
        options = []
        if wanted.get("role") in {"item", "parent_label"}:
            for record in self.records.get(label_key(wanted["text"]), ()):
                if match := re.match(re.escape(record.name) + r"(?=\s|[;；(（]|$)", record.part.text.strip(), re.I):
                    rank, conflict = self.position(wanted, record.part, own=record.scopes)
                    offset = len(record.part.text) - len(record.part.text.lstrip())
                    options.append((View((record.part,)), 1.0, rank, conflict, match[0],
                                    [offset, offset + len(match[0])]))
        primary, _ = rank_history(wanted["text"])
        expected_rank = labelled_rank(primary) if ":" in primary or "：" in primary else None
        cards = self._rank_cards.get(_rank_shape(expected_rank[0]), ()) if expected_rank else ()
        candidates = [(view, 1.0) for view in cards] or self.document.candidates(wanted["text"])
        for view, similarity in candidates:
            if similarity < 0.37:
                continue
            if view.relation == "ranking_card" and expected_rank:
                text, span = view.text, [0, len(view.text)]
            else:
                text, span = _found_text(wanted["text"], view)
            parts = tuple(part for part, _, _ in view.covered_parts(*span))
            if not parts:
                continue
            context = [self.position(wanted, part) for part in parts]
            rank = max(value for value, _ in context)
            conflict = any(conflict for _, conflict in context)
            exact_print = label_match(wanted["text"], text)
            if _BADGE.fullmatch(wanted["text"].strip()) and not _BADGE.fullmatch(text.strip()):
                continue
            if wanted.get("role") == "heading" and parts[0].role != "heading" and not exact_print:
                continue
            if (wanted.get("role") != "heading" and not exact_print and
                    all(part.role == "heading" and label_key(part.text) in self.document.other_scopes for part in parts)):
                continue
            if parts[0].role in {"footer", "page_footer"} and not exact_print:
                continue
            if exact_print:
                similarity = 1.0
            options.append((view, similarity, rank, conflict, text, span))
        def priority(hit):
            view, similarity, rank, conflict, _, span = hit
            first, *_ = next(view.covered_parts(*span))
            return conflict, -round(similarity, 5), -self.on_expected_page(wanted, first), -rank, len(view.parts), first.position

        options.sort(key=priority)
        self._located[ident] = options
        return options
