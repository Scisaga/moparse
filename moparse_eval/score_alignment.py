"""Align the source document structure to independent printed candidate spans."""

import re
import unicodedata
from bisect import bisect_left
from collections import Counter, defaultdict
from dataclasses import replace
from functools import cached_property

from rapidfuzz.distance import Levenshtein

from .score_document import (
    PAGE_BANDS,
    View,
    business_text,
    contains_label,
    grams,
    label_key,
    label_match,
    shape,
)
from .score_evidence import DEFAULT_PARAMETERS
from .score_patterns import labelled_rank, rank_history
from .score_records import _box

_BADGE = re.compile(r"(?P<sign>[+−-])?\s*(?P<number>\d+(?:\.\d+)?)\s*%")


_NOTICE = re.compile(r"公司|銀行|银行|集团|集團|limited|corporation|\bltd\b", re.I)
_NUMBERED = re.compile(r"^([一二三四五六七八九十]+[、.]|(?:\d+\.)+\d*)")
_REPORTED = re.compile(r"\b(?:actual|reali[sz]ed|reported|historical)\b|(?:实际|實際)[数數金业業]", re.I)
_PROJECTED = re.compile(r"\b(?:projected|forecast(?:ed)?|budget(?:ed)?|pro forma)\b|[预預](?:测|測|算)", re.I)
_NAMED_SCOPE = re.compile(r"^(opinion|audit report|financial statements|results)\s+(?:on|of|for|concerning)\s+(.+)$", re.I)
_QUOTES = str.maketrans("‘’“”", "''\"\"")
_RANK_GAP = re.compile(r"\bno\.\s*(?=\d)", re.I)
_LETTER_HEADING = re.compile(r"^\(([A-Z])\)\s+")
_CLAUSE_LINES = re.compile(r"(?m)^[^\S\n]*\(([A-Z])\)[^\S\n]+")
_ROMAN_CLAUSE = re.compile(r"^\([ivxlcdm]+\)\s+")
_QUOTED_DEFINITION = re.compile(r'^\$?\s*"([^"]+)"\s*\$?\s+(.+:)$', re.S)
_TEX_QUOTE = re.compile(r'\\text\s*\{\s*"\s*\}')
_MATH_FONT = re.compile(r"\\math(?:bf|rm|it)\s*\{\s*([A-Za-z])\s*\}")
_MATH_INDEX = re.compile(r"\b([A-Za-z])\s*_\s*\{\s*([A-Za-z0-9])\s*\}")
_WRAPPED_MATH_VAR = re.compile(
    r"(?P<left>\\\(|\(|\$)\s*(?P<symbol>[A-Za-z]_[A-Za-z0-9])\s*(?P<punctuation>[,;:]?)\s*(?P<right>\\\)|\)|\$)"
)
_MATH_CLOSE = {r"\(": r"\)", "(": ")", "$": "$"}
_SUBSCRIPT = str.maketrans({"ₒ": "_o", "ᵢ": "_i", "ₙ": "_n", "ₐ": "_a", "ₜ": "_t", "ₓ": "_x",
                            "ₑ": "_e", "ₕ": "_h", "ⱼ": "_j", "ₖ": "_k", "ₗ": "_l", "ₘ": "_m",
                            "ₚ": "_p", "ᵣ": "_r", "ₛ": "_s", "ᵤ": "_u", "ᵥ": "_v"})
_PAGE_HEADERS = {"header", "page_header"}
_LABEL_MARKS = re.compile(
    r"\d+|非流[动動]|流[动動]|[长長短]期|[当當本上前下]期|[上下]半年|[应應][收付]|存入|取出|流[入出]|"
    r"境[内內外]|[内內外][地部]|[调調]整[前后後]|同比|[环環]比|"
    r"[净淨总總]|[无無不未非]|[增降减減]|[预預][计計测測算]|"
    r"\b(?:non|not|net|gross|prior|current|forecast|actual|increase|decrease|receivables?|payables?|realized|unrealized)\b",
    re.I,
)


class LabelIndex:
    """Retrieve nearby label spellings. Callers prove their printed identity."""

    def __init__(self, labels, parameters=DEFAULT_PARAMETERS):
        self._postings = defaultdict(set)
        self._matches = {}
        self._parameters = parameters
        for key in sorted(set(labels)):
            for token in self._tokens(key, labels[key]):
                self._postings[token].add(key)

    @staticmethod
    def _tokens(key, printed):
        return grams(printed) | {key[index:index + 2] for index in range(len(key) - 1)}

    def nearby(self, key, printed):
        if len(key) < 5:
            return ()
        if key not in self._matches:
            counts = Counter()
            for token in self._tokens(key, printed):
                counts.update(self._postings.get(token, ()))
            shortlist = sorted(counts, key=lambda label: (-counts[label], label))[:120]
            scored = [(label, Levenshtein.normalized_similarity(key, label, score_cutoff=self._parameters.label_similarity))
                      for label in shortlist if label != key]
            self._matches[key] = tuple(sorted(
                ((label, score) for label, score in scored if score),
                key=lambda hit: (-hit[1], hit[0]),
            )[:40])
        return self._matches[key]


def compatible_labels(expected, printed):
    """Presentation edits cannot change an explicit label discriminator."""
    return (Levenshtein.distance(label_key(expected), label_key(printed), score_cutoff=2) <= 2
            and _LABEL_MARKS.findall(business_text(expected)) == _LABEL_MARKS.findall(business_text(printed))
            and not _contradicts_scope(expected, printed))


def _math_spelling(text):
    text = _MATH_FONT.sub(r"\1", text.translate(_SUBSCRIPT))
    text = _MATH_INDEX.sub(r"\1_\2", text)
    return _WRAPPED_MATH_VAR.sub(
        lambda mark: mark["symbol"] + mark["punctuation"]
        if _MATH_CLOSE[mark["left"]] == mark["right"] else mark[0], text
    )


def _definition_key(text):
    """Read a printed variable and the rest of its colon-ended definition."""
    match = _QUOTED_DEFINITION.fullmatch(_TEX_QUOTE.sub('"', text.strip().translate(_QUOTES)))
    if not match:
        return None
    variable = _math_spelling(match[1]).strip()
    if re.fullmatch(r"[A-Za-z](?:_[A-Za-z0-9])?", variable):
        body = _math_spelling(match[2])
        body = re.sub(r"\s+([,;:])", r"\1", body)
        variables = tuple(re.findall(r"\b[A-Za-z]_[A-Za-z0-9]\b", body))
        return variable, variables, " ".join(business_text(body).split())


def _required_clause_slots(content):
    slots = {}
    definition = None
    previous = None
    for item in sorted(content.values(), key=lambda row: row["block_index"]):
        parents = item.get("parents", ())
        parent = parents[-1] if parents and _ROMAN_CLAUSE.match(parents[-1]) else None
        letter = _LETTER_HEADING.match(item["text"])
        if (letter and definition and parent and parents == previous.get("parents")
                and item["block_index"] == previous["block_index"] + 1):
            slots[item["requirement_id"]] = (business_text(parent), definition, letter[1])
        else:
            definition = _definition_key(item["text"])
        previous = item
    return slots


def _clause_cuts(text):
    matches = list(_CLAUSE_LINES.finditer(text))
    if matches and not text[:matches[0].start()].strip():
        stops = [mark.start() for mark in matches[1:]] + [len(text)]
        for mark, end in zip(matches, stops, strict=True):
            start = mark.start()
            yield mark[1], [start, start + len(text[start:end].rstrip())]


def _printed_clause_slots(parts):
    slots = defaultdict(list)
    parent, opener = None, None
    for part in parts:
        if part.role in PAGE_BANDS:
            continue
        if _ROMAN_CLAUSE.match(part.text):
            parent, opener = part, None
        elif part.table or part.role == "heading":
            parent, opener = None, None
        elif parent and opener and _LETTER_HEADING.match(part.text):
            origin, definition = opener
            page, start = part.source.get("page"), origin.source.get("page")
            if page == start or (isinstance(page, int) and isinstance(start, int) and page == start + 1):
                for letter, span in _clause_cuts(part.text):
                    slots[business_text(parent.text), definition, letter].append((part, span, origin, parent))
            else:
                parent, opener = None, None
        elif parent and (definition := _definition_key(part.text)):
            opener = part, definition
        else:
            opener = None
    return slots


def _heading_body_pairs(syntax, *, kinds=("text",), body_key=label_key, include_root=False):
    pairs = defaultdict(set)
    for title, body in zip(syntax, syntax[1:], strict=False):
        scope = title.get("scope", ())
        if (title["kind"] == "heading" and len(scope) >= (1 if include_root else 2) and body["kind"] in kinds
                and body.get("scope") == scope and len(label_key(body["text"])) >= 15
                and title["source"]["lines"][-1] + 3 >= body["source"]["lines"][0]):
            parent = label_key(scope[-2]) if len(scope) >= 2 else None
            pairs[label_key(title["text"])].add((parent, body_key(body["text"])))
    return pairs


def _printed_heading_before_body(part, following, pairs, *, body_roles=("text",), body_key=label_key):
    title, body = part.rectangle, following.rectangle
    if not title or not body or following.role not in body_roles or following.table:
        return False
    page = part.source.get("page")
    if not page or page != following.source.get("page") or title[3] > body[1]:
        return False
    if max(title[0], body[0]) >= min(title[2], body[2]) or body[1] - title[3] > 2 * (title[3] - title[1]):
        return False
    outer = label_key(part.headings[-1]) if part.headings else None
    return (outer, body_key(following.text)) in pairs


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


_MARK = r"[□☐☑√✓✔]"
_CHOICE = re.compile(rf"\s*({_MARK})\s*适用\s*({_MARK})\s*不适用\s*$")
_FIRST_CHOICE = re.compile(rf"\s*{_MARK}\s*适用\s*")
_CHOICE_ORDINAL = re.compile(r"^\s*(?:\d+[、.．]|[一二三四五六七八九十]+[、.．])")
_CHOICE_SECTION_ORDINAL = re.compile(r"^\s*[(（]\s*[一二三四五六七八九十]+\s*[)）]")
_ORDINAL_HEADING = re.compile(r"^\s*(part|chapter|item)\s+([0-9]{1,3}[a-z]?|[ivxlcdm]+)(?=$|[\s.、:：)–—-])", re.I)


def choice_selection(text):
    """Identify the selected printed choice when exactly one mark is checked."""
    if choice := _CHOICE.fullmatch(text):
        applied, excluded = (mark in "☑√✓✔" for mark in choice.groups())
        if applied != excluded:
            return applied
    return None


def numbered_heading_identity(text):
    if match := _ORDINAL_HEADING.match(text):
        return match[1].lower(), match[2].upper()
    return None


def numbered_section(wanted, part, document):
    """Find the preceding printed subsection even when native headings are flat."""
    section = next((label for label in reversed(wanted.get("scope", ()))
                    if _CHOICE_SECTION_ORDINAL.match(label) and not label_match(label, wanted["text"])), "")
    if not section:
        return None, False
    for index in range(part.position - 1, -1, -1):
        prior = document.parts[index]
        if prior.table or not _CHOICE_SECTION_ORDINAL.match(prior.text):
            continue
        if label_match(section, prior.text):
            return prior, False
        if prior.role == "heading" or label_key(prior.text) in document.other_scopes:
            return None, True
    return None, False


def _geometrically_following_choice(document, part):
    """A saved block order can invert the title and the physically lower choice."""
    if part.position == 0:
        return None
    peer = document.parts[part.position - 1]
    if (peer.table or peer.source.get("page") != part.source.get("page") or not _CHOICE.fullmatch(peer.text)):
        return None
    title, choice = part.rectangle or _box(part), peer.rectangle or _box(peer)
    if title and choice:
        gap = choice[1] - title[3]
        line_height = max(title[3] - title[1], choice[3] - choice[1])
        if 0 <= gap <= 1.5 * line_height and abs(title[0] - choice[0]) <= line_height:
            return peer
    return None


def owned_choice(wanted, alignment):
    if not _CHOICE.fullmatch(wanted["text"]):
        return None
    anchors, other_subjects = alignment.choice_anchors
    anchor = anchors.get(wanted.get("block_index"))
    if anchor is None:
        return None
    # The subject and its own choice are independent endpoints.
    choices = []
    document = alignment.document
    for part in document.parts:
        if part.table:
            continue
        inline = _CHOICE.search(part.text)
        label = part.text[:inline.start()] if inline else part.text
        if not label_match(anchor["text"], label):
            continue
        rank, conflict = alignment.position(anchor, part)
        subsection, wrong_section = numbered_section(anchor, part, document)
        if conflict or wrong_section:
            continue
        priority = (subsection is not None, alignment.on_expected_page(anchor, part), rank)
        scope_proof = View((subsection,)).sources if subsection else []
        if inline:
            view = View((part,))
            proof = view.printed_span((0, inline.start())) + scope_proof
            choices.append(((*priority, 0), view, list(inline.span()), proof))
            continue
        owned = None
        for peer in document.parts[part.position + 1:part.position + 7]:
            if peer.source.get("page") != part.source.get("page") or peer.table:
                break
            view = None
            if _CHOICE.fullmatch(peer.text):
                view = View((peer,))
            elif _FIRST_CHOICE.fullmatch(peer.text) and peer.position + 1 < len(document.parts):
                following = document.parts[peer.position + 1]
                if (following.source.get("page") == peer.source.get("page") and not following.table
                        and _CHOICE.fullmatch(peer.text + " " + following.text)):
                    view = View((peer, following))
            if view:
                owned = view
                break
            if peer.role == "heading" or _CHOICE_ORDINAL.match(peer.text) or label_key(peer.text) in other_subjects:
                break
        if owned is None and (peer := _geometrically_following_choice(document, part)):
            owned = View((peer,))
        if owned:
            distance = abs(part.position - owned.first.position)
            choices.append(((*priority, -distance), owned, [0, len(owned.text)], View((part,)).sources + scope_proof))
    best = max((rank for rank, *_ in choices), default=None)
    return [(view, span, proof) for rank, view, span, proof in choices if rank == best]


class Alignment:
    def __init__(self, reference, document, records, parameters=DEFAULT_PARAMETERS):
        self.reference = reference
        self.document = document
        self.records = records
        self.parameters = parameters
        self._pages = {}
        self._located = {}
        self.clause_slots = _required_clause_slots(reference["content"])
        self._printed_clauses = _printed_clause_slots(document.parts) if self.clause_slots else {}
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
        self.heading_labels = frozenset(self._outline)
        self._heading_pairs = _paired_candidate_headings(document.parts)
        self._paired_reference = _paired_reference_headings(reference["syntax"])
        self._has_grouped_spans = any(view.relation for view in document.views)
        self._rank_cards = defaultdict(list)
        for view in document.views:
            if view.relation == "ranking_card":
                description, _ = rank_history(view.parts[-1].text)
                self._rank_cards[_rank_shape(description)].append(view)
        self._inline_titles = {}
        self._titles_with_body = set()
        self._literal_numbered_headings = set()
        self._explicit_titles = defaultdict(list)
        body_pairs = _heading_body_pairs(reference["syntax"])
        prefix = re.compile(r"(?:" + "|".join(map(re.escape, sorted(inline_labels, key=lambda s: (-len(s), s)))) + r")\s+") if inline_labels else None
        retitled = set()
        for part in document.parts:
            if part.role == "heading":
                self._explicit_titles[label_key(part.text)].append(part.position)
            if (part.role == "text" and part.source.get("lines") and _LETTER_HEADING.match(part.text)
                    and label_key(part.text) in self._outline and not part.table):
                retitled.add(part.position)
                self._literal_numbered_headings.add(part.position)
            if not part.rectangle:
                continue
            if part.table:
                table = document.tables[part.table]
                pairs = body_pairs.get(label_key(part.text))
                if (pairs and len(table.rows) == 1 and len(table.rows[part.row]) == 1
                        and part.position + 1 < len(document.parts)
                        and _printed_heading_before_body(part, document.parts[part.position + 1], pairs)):
                    retitled.add(part.position)
                    self._titles_with_body.add(part.position)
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
            elif (pairs := body_pairs.get(label_key(part.text))) and part.position + 1 < len(document.parts):
                if _printed_heading_before_body(part, document.parts[part.position + 1], pairs):
                    retitled.add(part.position)
                    self._titles_with_body.add(part.position)
        self._candidate_headings = [part for part in document.parts if part.role == "heading" or part.position in retitled] if retitled else []
        self._heading_positions = [part.position for part in self._candidate_headings]
        self._local_titles = {}
        self._adjacent_titles = {}

    @cached_property
    def choice_anchors(self):
        content = self.reference["content"].values()
        by_block = {}
        for item in content:
            by_block.setdefault(item["block_index"], item)
        anchors = {}
        for item in content:
            if not _CHOICE.fullmatch(item["text"]):
                continue
            index = item["block_index"]
            if anchor := by_block.get(index - 1):
                text = anchor["text"]
                if (_CHOICE_ORDINAL.match(text) or anchor["role"] == "heading"
                        or 4 <= len(text) <= 42 and not re.search(r"[。！？.!?；;：:\n]", text)):
                    anchors[index] = anchor
        return anchors, {label_key(anchor["text"]) for anchor in anchors.values()}

    @cached_property
    def _structural_sections(self):
        """Confirm a local title from its own parent and first printed child."""
        parts = self.document.parts
        opening_roles = ("text", "paragraph", "item")
        pairs = _heading_body_pairs(self.reference["syntax"], kinds=opening_roles, body_key=shape, include_root=True)
        labels = {label_key(item["text"]): item["text"] for item in self.reference["syntax"]
                  if item["kind"] == "heading"}
        headings = defaultdict(list)
        repeated = Counter(label_key(part.text) for part in parts if part.role in _PAGE_HEADERS)
        for part in parts:
            key = label_key(part.text)
            if part.role == "heading" or part.role in _PAGE_HEADERS:
                headings[key].append(part)
        index = LabelIndex({key: printed[0].text for key, printed in headings.items()})
        proofs = defaultdict(dict)
        retrieval = defaultdict(list)
        for key, expected_pairs in pairs.items():
            for hit, similarity in ((key, 1.0), *index.nearby(key, labels[key])):
                for title in headings.get(hit, ()):
                    if hit == key and title.role == "heading":
                        continue
                    trace = {"source": title.source, "text": title.text, "label_similarity": similarity}
                    retrieval[key].append(trace)
                    if title.role in _PAGE_HEADERS and repeated[hit] > 1:
                        trace["decision"] = "repeated_page_header"
                        continue
                    if hit != key and hit in labels:
                        trace["decision"] = "different_printed_heading"
                        continue
                    if not compatible_labels(labels[key], title.text):
                        trace["decision"] = "heading_label_not_equivalent"
                        continue
                    trace["decision"] = "opening_section_not_proven"
                    opening = next((part for part in parts[title.position + 1:title.position + 4]
                                    if part.role not in {"page_number", "number", "footer", "page_footer"}), None)
                    if (opening is None or opening.table or opening.role not in opening_roles
                            or opening.source.get("page") != title.source.get("page")):
                        continue
                    if title.role == "heading":
                        outer = title.headings[:-1]
                        parent = label_key(outer[-1]) if outer else None
                        proven = (opening.headings == title.headings and (parent, shape(opening.text)) in expected_pairs)
                    else:
                        proven = _printed_heading_before_body(title, opening, expected_pairs,
                                                              body_roles=opening_roles, body_key=shape)
                    if proven:
                        trace["decision"] = "parent_and_opening_supported"
                        trace["opening"] = {**opening.source, "text": opening.text}
                        proofs[title.position][key] = (labels[key], title, opening)
        titles, sections = defaultdict(list), {}
        active = None
        for part in parts:
            possible = proofs.get(part.position, {})
            if len(possible) == 1:
                key, active = next(iter(possible.items()))
                titles[key].append(active[1:])
                sections[part.position] = active
                continue
            if (part.role == "heading" or part.role in _PAGE_HEADERS or part.table
                    or active and part.source.get("page") != active[1].source.get("page")):
                active = None
            if not active or part.position < active[2].position or part.headings != active[2].headings:
                continue
            title = active[1]
            if title.role in _PAGE_HEADERS:
                a, b = title.rectangle, part.rectangle
                if not b or b[1] < a[3] or max(a[0], b[0]) >= min(a[2], b[2]):
                    continue
            if part.role in opening_roles:
                sections[part.position] = active
        return titles, sections, retrieval

    def structural_headings(self, text):
        return self._structural_sections[0].get(label_key(text), ())

    def heading_retrieval(self, text):
        return self._structural_sections[2].get(label_key(text), [])

    def clause_endpoint(self, wanted):
        slot = self.clause_slots.get(wanted.get("requirement_id"))
        candidates = [
            (part, span, opener, parent) for part, span, opener, parent in self._printed_clauses.get(slot, ())
            if label_match(wanted["text"], part.text[slice(*span)]) and not self.position(wanted, part)[1]
        ]
        pages = [entry for entry in candidates if self.on_expected_page(wanted, entry[0])]
        if len(pages or candidates) != 1:
            return None
        part, span, opener, parent = (pages or candidates)[0]
        return View((part,)), span, View((opener, parent)).sources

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
        if title.role == "text" and title.position not in self._titles_with_body:
            return None
        a, b = title.rectangle, part.rectangle
        first, second = title.source.get("page"), part.source.get("page")
        context = self.document.graph.get("native_context", {}).get("by_block", {})
        segments = {context.get(piece.source.get("block"), {}).get("segment") for piece in (title, part)}
        aligned = abs(a[0] - b[0]) <= .15 * (a[2] - a[0])
        if title.table and title.position in self._titles_with_body:
            aligned = aligned or a[0] <= b[0] < b[2] <= a[2]
        if (isinstance(first, int) and isinstance(second, int) and second - first in (0, 1)
                and (title.position not in self._titles_with_body or first == second)
                and len(segments) == 1
                and (first != second or a[3] <= b[1]) and aligned):
            return title
        return None

    def _repaired_scope_sources(self, wanted, part):
        title = self._local_title(part)
        peers = self.parallel_sources(wanted, part)
        if title and any(label_match(title.text, label) for label in wanted.get("scope", ())):
            return (*peers, title)
        return peers

    def scope_sources(self, wanted, part, *, structural=False):
        if structural and (section := self._structural_sections[1].get(part.position)):
            label, title, opening = section
            if any(label_match(label, expected) for expected in wanted.get("scope", ())):
                return title, opening
        repaired = self._repaired_scope_sources(wanted, part)
        if repaired:
            return repaired
        accepted = {label_key(label) for label in wanted.get("scope", ())}
        for label in reversed(part.headings):
            key = label_key(label)
            if key in accepted:
                positions = self._explicit_titles.get(key, ())
                index = bisect_left(positions, part.position) - 1
                if index >= 0:
                    return (self.document.parts[positions[index]],)
        if structural:
            for label, pieces in self._split_chapter_titles.get(part.source.get("page"), ()):
                if label in accepted and all(piece.position < part.position for piece in pieces):
                    level = {"part": 0, "chapter": 1, "item": 2}
                    kind = pieces[0].text.split()[0].casefold()
                    intervening = self.document.parts[pieces[-1].position + 1:part.position + 1]
                    if not any((p.role == "heading" or p.role in _PAGE_HEADERS)
                               and (identity := numbered_heading_identity(p.text))
                               and level[identity[0]] <= level[kind] for p in intervening):
                        return pieces
            for title in (*self.adjacent_native_titles(part), *self.numbered_native_titles(part)):
                if label_key(title.text) in accepted:
                    return (title,)
        return ()

    @cached_property
    def _split_chapter_titles(self):
        """Read a split chapter opener in its printed top band, including out-of-order subtitle blocks."""
        result = defaultdict(list)
        for part in self.document.parts:
            if part.role not in _PAGE_HEADERS | {"heading"} or not re.fullmatch(
                    r"(?:part|chapter|item)\s+(?:\d+|[ivxlcdm]+)", part.text.strip(), re.I):
                continue
            recent = self.document.parts[max(0, part.position - 4):part.position]
            if any(p.source.get("page") == part.source.get("page") and p.role == "text" for p in recent):
                continue
            between = []
            for title in self.document.parts[part.position + 1:part.position + 4]:
                if title.source.get("page") != part.source.get("page") or title.role not in _PAGE_HEADERS | {"heading"}:
                    break
                if between and not (part.rectangle and title.rectangle and
                        all(p.rectangle and p.rectangle[1] >= title.rectangle[3] for p in between)):
                    break
                if part.rectangle and title.rectangle and (part.rectangle[3] > title.rectangle[1] or
                        max(part.rectangle[0], title.rectangle[0]) >= min(part.rectangle[2], title.rectangle[2])):
                    break
                result[part.source.get("page")].append((label_key(part.text + " " + title.text), (part, title)))
                between.append(title)
        return result

    def adjacent_native_titles(self, part):
        """Read the uninterrupted title band immediately above the active native heading."""
        if not part.headings or part.source.get("lines"):
            return ()
        positions = self._explicit_titles.get(label_key(part.headings[-1]), ())
        index = bisect_left(positions, part.position + int(part.role == "heading")) - 1
        if index < 0:
            return ()
        position = positions[index]
        if position not in self._adjacent_titles:
            parts = self.document.parts
            opening = parts[position]
            ancestors = []
            for index in range(position - 1, -1, -1):
                title = parts[index]
                if (title.role != "heading" or title.source.get("page") != opening.source.get("page")
                        or title.source.get("lines")):
                    break
                ancestors.append(title)
            self._adjacent_titles[position] = tuple(ancestors)
        return self._adjacent_titles[position]

    @cached_property
    def _numbered_native_scopes(self):
        by_block = self.document.graph.get("native_context", {}).get("by_block", {})
        active, paths, segment = {}, {}, None
        depth = {"part": 0, "chapter": 1, "item": 2}
        for part in self.document.parts:
            if part.source.get("lines"):
                continue
            here = by_block.get(part.source.get("block"), {}).get("segment")
            if here != segment:
                active.clear()
                segment = here
            if part.role == "heading" and (heading := numbered_heading_identity(part.text)):
                level = depth[heading[0]]
                active = {position: title for position, title in active.items() if position < level}
                active[level] = part
            if active:
                paths[part.position] = tuple(active.values())
        return paths

    def numbered_native_titles(self, part):
        return tuple(title for title in self._numbered_native_scopes.get(part.position, ())
                     if title.position < part.position)

    def grid_parent(self, part):
        """Read the ordinal and heading of a prose cell's own grid row."""
        if not part.table or part.source.get("column", 0) < 2:
            return None
        cells = self.document.tables[part.table].rows[part.row]
        if (len(cells) < 3 or [cell.source["column"] for cell in cells[:2]] != [0, 1]
                or any(cell.source["col_span"] != 1 or cell.source["row_span"] != 1 for cell in cells[:2])):
            return None
        ordinal, title = cells[:2]
        if not re.fullmatch(r"[1-9]\d{0,2}[.、]?", ordinal.text.strip()):
            return None
        if not re.fullmatch(r"[\w\s、（）()/，,与及]+", title.text) or not 2 <= len(title.text.strip()) <= 80:
            return None
        return f"{ordinal.text.strip().rstrip('.、')}、{title.text.strip()}", (ordinal, title)

    def position(self, wanted, part, *, own=(), structural=False):
        peers = self._repaired_scope_sources(wanted, part)
        section = self._structural_sections[1].get(part.position) if structural else None
        if section:
            own = (*own, section[0])
        parent = self.grid_parent(part) if structural and wanted.get("parents") else None
        if parent:
            own = (*own, parent[0])
        rank, conflict = position_context(wanted, self.document, part, own=(*own, *(peer.text for peer in peers)))
        if parent:
            required = wanted["parents"][-1]
            if re.match(r"^\s*\d+[.、]", required):
                conflict = conflict or not label_match(required, parent[0])
        title = self._local_title(part)
        local = wanted.get("scope", ())[-1:]
        printed = section[0] if section else title.text if title else None
        if printed and local and not label_match(printed, local[0]):
            conflicts = self._outline[label_key(printed)] & self._outline.get(label_key(local[0]), set())
            conflict = conflict or bool(conflicts)
        return rank, conflict

    def field_position(self, wanted, part, *, own=(), structural=False):
        rank, conflict = self.position(wanted, part, own=own, structural=structural)
        local = wanted.get("scope", ())[-1:]
        local_title = self._local_title(part)
        section = self._structural_sections[1].get(part.position) if structural else None
        headings = (section[0],) if section else (local_title.text,) if local_title else part.headings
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

    def locate(self, wanted, *, structural=False):
        ident = wanted.get("requirement_id", id(wanted)), structural
        if ident in self._located:
            return self._located[ident]
        options = []
        if wanted.get("role") in {"item", "parent_label"}:
            for record in self.records.get(label_key(wanted["text"]), ()):
                if match := re.match(re.escape(record.name) + r"(?=\s|[;；(（]|$)", record.part.text.strip(), re.I):
                    rank, conflict = self.position(wanted, record.part, own=record.scopes, structural=structural)
                    offset = len(record.part.text) - len(record.part.text.lstrip())
                    options.append((View((record.part,)), 1.0, rank, conflict, match[0],
                                    [offset, offset + len(match[0])]))
        primary, _ = rank_history(wanted["text"])
        expected_rank = labelled_rank(primary) if ":" in primary or "：" in primary else None
        cards = self._rank_cards.get(_rank_shape(expected_rank[0]), ()) if expected_rank else ()
        candidates = [(view, 1.0) for view in cards] or self.document.candidates(wanted["text"])
        if structural and not cards:
            retrieved = {id(view) for view, _ in candidates}
            candidates.extend((view, 1.0) for view in self.document.label_views(wanted["text"]) if id(view) not in retrieved)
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
            context = [self.position(wanted, part, structural=structural) for part in parts]
            rank = max(value for value, _ in context)
            conflict = any(conflict for _, conflict in context)
            exact_print = label_match(wanted["text"], text)
            if (structural and exact_print and wanted.get("role") in {"item", "parent_label", "image_caption"}
                    and len(label_key(wanted["text"])) <= self.parameters.nominal_anchor_length
                    and len(parts) == 1 and wanted.get("scope")
                    and rank < 4 and not label_match(wanted["text"], parts[0].text)
                    and not contains_label(parts[0].text, wanted["scope"][-1])):
                # A name mentioned inside another passage does not locate the
                # same name as a member of an independently headed record.
                conflict = True
            if _BADGE.fullmatch(wanted["text"].strip()) and not _BADGE.fullmatch(text.strip()):
                continue
            if wanted.get("role") == "heading" and parts[0].role != "heading" and not exact_print:
                continue
            if structural and wanted.get("role") == "heading" and parts[0].role in PAGE_BANDS:
                continue
            if (wanted.get("role") != "heading" and not exact_print and
                    all(part.role == "heading" and label_key(part.text) in self.document.other_scopes for part in parts)):
                continue
            if parts[0].role in {"footer", "page_footer"} and not exact_print:
                continue
            if exact_print:
                similarity = 1.0
            options.append((view, similarity, rank, conflict, text, span))
        if structural and wanted.get("role") == "heading":
            for title, _ in self.structural_headings(wanted["text"]):
                view = View((title,))
                rank, conflict = self.position(wanted, title, structural=True)
                options.append((view, 1.0, rank, conflict, view.text, [0, len(view.text)]))
        def priority(hit):
            view, similarity, rank, conflict, _, span = hit
            first, *_ = next(view.covered_parts(*span))
            return conflict, -round(similarity, 5), -self.on_expected_page(wanted, first), -rank, len(view.parts), first.position

        options.sort(key=priority)
        self._located[ident] = options
        return options

    def competing_text_hits(self, wanted, hits):
        """Keep distinct raw positions with equal evidence for the same passage."""
        if not hits:
            return []

        def evidence(hit):
            view, similarity, rank, _, _, span = hit
            part, *_ = next(view.covered_parts(*span))
            return round(similarity, 5), self.on_expected_page(wanted, part), rank

        best = evidence(hits[0])
        competing, used = [], defaultdict(list)
        for hit in hits:
            if evidence(hit) != best:
                continue
            view, _, _, _, _, span = hit
            cuts = list(view.covered_parts(*span))
            if any(start < high and low < end for part, start, end in cuts for low, high in used[part.position]):
                continue
            competing.append(hit)
            for part, start, end in cuts:
                used[part.position].append((start, end))
        return competing


def text_hit_trace(hits, selected=None):
    return [{"sources": view.printed_span(span), "context_support": rank, "scope_conflict": conflict,
             "similarity": similarity, "decision": "scope_conflict" if conflict else "used" if hit is selected else "considered"}
            for hit in hits for view, similarity, rank, conflict, _, span in (hit,)]
