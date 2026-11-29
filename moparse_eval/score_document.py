"""Candidate-only document structure and retrieval over printed source spans."""

import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from functools import cached_property

from markdown_it.rules_block.table import escapedSplit
from rapidfuzz.distance import Levenshtein

from .context_evidence import native_rectangle
from .expected_readback import elements
from .native_relations import native_visible_text
from .score_patterns import rank_history_literal, rank_literal
from .score_requirements import source_location
from .three_layer import canonical, read_candidate

HEADINGS = {"heading", "title", "doc_title", "paragraph_title", "section_header", "table_caption"}
PAGE_BANDS = {"page_number", "number", "header", "footer", "page_header", "page_footer"}
NUMBERED = re.compile(r"^(?:[一二三四五六七八九十]+[、.．]|(?:\d+\.)+\d*[\s、]+)")
PAGE_BREAKS = {"footnote", "page_footnote", "footer", "page_footer", "page_number", "number"}
_FOOTNOTE = re.compile(r"(?:<sup>\s*\d+\s*</sup>|\$\s*\^\{\d+\}\s*\$|\\?\(\s*\^\{\d+\}\s*\\?\)|[¹²³⁴⁵⁶⁷⁸⁹⁰]+)")
_PERCENT = re.compile(r"\s*[+−-]?\d+(?:\.\d+)?%\s*")
_NOTICE_SUBTITLE = re.compile(r"^(?:关于|關於)[^。！？:：\n]{2,100}(?:公告|报告|報告|通知|意见书|意見書|说明|說明)$")
_CJK = r"\u3400-\u9fff"
_WORD = re.compile(r"[a-z]+|\d+|[" + _CJK + r"]", re.I)
_GRAM = re.compile(r"\d+(?:[.,]\d+)*")
_FIGURE_ANNOTATIONS = {"caption", "image_caption", "image_footnote", "footnote", "page_footnote"}


def business_text(text):
    text = unicodedata.normalize("NFKC", _FOOTNOTE.sub("", text)).casefold()
    text = text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    text = re.sub(r"(?<=\d)\s+(?=[年月日股元])|(?<=[年月日])\s+(?=\d)", "", text)
    return re.sub(r"(?<=[" + _CJK + r"])\s+(?=[" + _CJK + r"a-z0-9])|(?<=[a-z0-9])\s+(?=[" + _CJK + r"])",
                  "", text).strip()


def label_key(text):
    """Ignore only presentation separators in identities."""
    return "".join(c for c in business_text(text) if c.isalnum())


def shape(text):
    return _GRAM.sub("0", label_key(re.sub(r"[$%‰￥€£]", "", business_text(text))))


def contains_label(container, label):
    wanted = label_key(label)
    actual = label_key(container)
    if not wanted:
        return False
    if wanted == actual:
        return True
    if len(wanted) < 5 or wanted not in actual:
        return False
    if wanted.isascii():
        spelling = r"\s*".join(re.escape(word) for word in business_text(label).split())
        return bool(re.search(r"(?<![\w-])" + spelling + r"(?![\w-])", business_text(container)))
    return any(match.start() == 0 or actual[match.start() - 1] not in "非不未无無"
               for match in re.finditer(re.escape(wanted), actual))


def label_match(left, right):
    a, b = label_key(str(left or "")), label_key(str(right or ""))
    if not a or not b:
        return False
    return a == b


def terms(text):
    return tuple(_WORD.findall(business_text(text)))


def grams(text):
    """Use adjacent terms as well as words to find perturbed long statements."""
    tokens = terms(text)
    if len(tokens) <= 2:
        return set(tokens)
    return {a + "|" + b for a, b in zip(tokens, tokens[1:], strict=False)} | {t for t in tokens if len(t) > 2}


def heading_like(text):
    return bool(len(text) < 115 and not re.search(r"[。！？?!]\s*$", text) and NUMBERED.match(text))


@dataclass(frozen=True)
class Part:
    text: str
    source: dict
    position: int
    role: str
    headings: tuple
    parents: tuple
    table: str | None = None
    row: int | None = None
    rectangle: tuple[float, ...] = ()


@dataclass(frozen=True)
class View:
    parts: tuple[Part, ...]
    separator: str = " "
    relation: str = ""
    text: str = field(init=False)

    def __post_init__(self):
        object.__setattr__(self, "text", self.separator.join(part.text for part in self.parts))

    @property
    def first(self):
        return self.parts[0]

    @property
    def sources(self):
        return [{**part.source, "text": part.text} for part in self.parts]

    def covered_parts(self, start, end):
        offset = 0
        for part in self.parts:
            stop = offset + len(part.text)
            lo, hi = max(start, offset), min(end, stop)
            if lo < hi:
                yield part, lo - offset, hi - offset
            offset = stop + len(self.separator)

    def printed_span(self, span):
        return [{**part.source, "text": part.text, "text_span": [start, end]}
                for part, start, end in self.covered_parts(*span)]


@dataclass(frozen=True)
class PrintedTable:
    rows: dict[int, tuple[Part, ...]]

    @property
    def columns(self):
        columns = defaultdict(list)
        for row in self.rows.values():
            for part in row:
                if part.source["col_span"] == 1:
                    columns[part.source["column"]].append(part)
        return columns

def _part_source(block, page, **coordinates):
    return {
        **source_location({
            "path": block.get("native_path", block.get("id")), "page": page,
            "block": block.get("id"), "lines": block.get("public_lines") or None,
            "bbox": block.get("bbox"), "heading_level": block.get("heading_level", block.get("level")),
        }),
        **coordinates,
    }


def _block_texts(block):
    raw = block.get("text", "")
    if block.get("text_format") == "markdown":
        parsed = elements(raw)
        if len(parsed) != 1 or parsed[0].kind == "heading":
            for item in parsed:
                if item.cells:
                    yield "", "table", item.native_heading_level, item.parents, item.cells, list(item.lines)
                else:
                    yield item.text, item.kind, item.native_heading_level, item.parents, [], list(item.lines)
            return
    kind = block.get("public_syntax_kind", block.get("kind", "text"))
    yield native_visible_text(block), kind, block.get("heading_level", block.get("level")), \
        block.get("public_list_parents", ()), [], None


def printed_parts(observation):
    """Keep each physical cell or printed block exactly once."""
    parts = []
    headings = []
    for page in observation.get("pages", []):
        number = page.get("page")
        for block in page.get("blocks", []):
            rectangle = tuple(native_rectangle(block, number) or ())
            if block.get("cells"):
                pieces = [("", "table", None, (), block["cells"], None)]
            else:
                pieces = _block_texts(block)
            for text, role, level, parents, cells, embedded_lines in pieces:
                source = _part_source(block, number)
                if embedded_lines:
                    source["block_lines"] = embedded_lines
                if cells:
                    table = block["id"]
                    if embedded_lines:
                        table = f"{table}:{embedded_lines[0]}-{embedded_lines[-1]}"
                    for cell in sorted(cells, key=lambda c: (c["row"], c["col"])):
                        literal = cell.get("text", "")
                        if literal:
                            origin = {**source, "cell": cell.get("id"), "native_path": cell.get("native_path"),
                                      "row": cell["row"], "column": cell["col"],
                                      "row_span": cell.get("row_span", 1), "col_span": cell.get("col_span", 1)}
                            if cell.get("source_lines"):
                                origin["lines"] = cell["source_lines"]
                            parts.append(Part(literal, origin, len(parts), "cell", tuple(t for _, t in headings),
                                              (), table, cell["row"], rectangle))
                    continue
                if not text.strip():
                    continue
                wrapped = text.splitlines()
                if (len(wrapped) > 1 and role == "text"
                        and all(line.rstrip().endswith(("。", ".", "！", "？", "”", '"')) for line in wrapped[:-1])):
                    for offset, line in enumerate(wrapped):
                        position = dict(source)
                        if source.get("lines") and source["lines"][-1] - source["lines"][0] + 1 == len(wrapped):
                            line_number = source["lines"][0] + offset
                            position["lines"] = [line_number, line_number]
                        else:
                            position["printed_line"] = offset + 1
                        if line.strip():
                            parts.append(Part(line, position, len(parts), role, tuple(t for _, t in headings),
                                              tuple(parents), rectangle=rectangle))
                    continue
                if (role in HEADINGS or heading_like(text)) and not _PERCENT.fullmatch(text):
                    numbered = NUMBERED.match(text)
                    level = level or (2 + max(0, numbered[0].count(".") - 1) if numbered else
                                      1 if role == "doc_title" or not headings else
                                      3 if role in {"paragraph_title", "table_caption"} else 2)
                    headings = [(n, t) for n, t in headings if n < level]
                    role = "heading"
                    headings.append((level, text))
                parts.append(Part(text, source, len(parts), role, tuple(t for _, t in headings), tuple(parents),
                                  rectangle=rectangle))
    return parts


def _continuable(left, right):
    if right.table or left.table:
        return bool(left.table == right.table and left.row == right.row)
    if right.role in PAGE_BANDS or left.role in PAGE_BANDS or right.role in PAGE_BREAKS or left.role in PAGE_BREAKS:
        return False
    if right.parents != left.parents:
        return False
    if left.role == right.role == "heading":
        return not heading_like(right.text)
    return (left.headings == right.headings and right.role != "heading"
            and (right.role != "item" or left.role != "item")
            and (left.source.get("page") == right.source.get("page") or
                 not re.search(r"[。！？.?!]$", left.text.rstrip())))


def _printed_tables(parts):
    tables = defaultdict(lambda: defaultdict(list))
    for part in parts:
        if part.table is not None:
            tables[part.table][part.row].append(part)
    return {ident: PrintedTable({index: tuple(row) for index, row in rows.items()})
            for ident, rows in tables.items()}


def _annotated_continuations(parts):
    """Allow a visible, open paragraph to continue past separate figure furniture."""
    for index, left in enumerate(parts):
        if (left.role not in {"text", "paragraph"} or not left.rectangle
                or re.search(r"[。！？.!?；;：:]$", left.text.rstrip())):
            continue
        middle = []
        for right in parts[index + 1:index + 6]:
            if right.source.get("page") != left.source.get("page") or not right.rectangle:
                break
            if right.role in _FIGURE_ANNOTATIONS:
                middle.append(right.rectangle)
                continue
            if not middle or right.role not in {"text", "paragraph"} or not _continuable(left, right):
                break
            a, b = left.rectangle, right.rectangle
            next_column = a[2] <= b[0] and b[1] < a[1]
            outside = all(rectangle[1] >= a[3] and rectangle[1] >= b[3] for rectangle in middle)
            if next_column and outside:
                yield View((left, right), relation="paragraph_around_annotations")
            break


def _geometry_continuations(parts):
    for index, left in enumerate(parts):
        a = left.source.get("bbox")
        if (left.role != "text" or len(left.text) > 110 or re.search(r"[。！？.?!]$", left.text.rstrip())
                or not isinstance(a, list) or len(a) != 4):
            continue
        for right_index in range(index + 2, min(len(parts), index + 5)):
            right = parts[right_index]
            b = right.source.get("bbox")
            if (right.role != "text" or len(right.text) > 110 or not isinstance(b, list) or len(b) != 4
                    or left.source.get("page") != right.source.get("page") or not _continuable(left, right)):
                continue
            if not all(isinstance(v, (float, int)) for v in (*a, *b)):
                continue
            overlap = min(a[2], b[2]) - max(a[0], b[0])
            height = min(a[3] - a[1], b[3] - b[1])
            if height <= 0 or overlap < 0.75 * min(a[2] - a[0], b[2] - b[0]) or abs(b[1] - a[3]) > 0.2 * height:
                continue
            between = [p.source.get("bbox") for p in parts[index + 1:right_index]]
            if all(isinstance(box, list) and len(box) == 4 and isinstance(box[1], (int, float))
                   and box[1] >= b[3] for box in between):
                yield View((left, right))
                yield View((left, right), "")


def _rank_views(parts):
    """Pair a displayed ordinal with the next description in its own column."""
    for index, (mark, body) in enumerate(zip(parts, parts[1:], strict=False)):
        history = None
        if (rank_literal(mark.text) and rank_history_literal(body.text) is not None
                and index + 2 < len(parts)):
            history, body = body, parts[index + 2]
        if (not rank_literal(mark.text) or body.role not in {"text", "paragraph", "item"}
                or not (mark.rectangle and body.rectangle) or not _continuable(mark, body)
                or mark.source.get("page") != body.source.get("page")):
            continue
        a, b = mark.rectangle, body.rectangle
        overlap = min(a[2], b[2]) - max(a[0], b[0])
        if overlap < .8 * min(a[2] - a[0], b[2] - b[0]) or not 0 <= b[1] - a[3] <= .6 * (a[3] - a[1]):
            continue
        if history:
            if not (history.rectangle and _continuable(mark, history)
                    and mark.source.get("page") == history.source.get("page")):
                continue
            left, top, right, bottom = history.rectangle
            if (not a[2] <= left or min(bottom, a[3]) - max(top, a[1]) < .65 * (bottom - top)
                    or min(right, b[2]) - max(left, b[0]) < .5 * (right - left)):
                continue
        yield View((mark, history, body) if history else (mark, body), relation="ranking_card")


class Document:
    def __init__(self, observation):
        self.observation = observation
        self.parts = printed_parts(observation)
        self.tables = _printed_tables(self.parts)
        self.graph = read_candidate(observation)
        self.status = observation.get("status")
        self.problems = list(observation.get("errors", ()))
        self.by_block = defaultdict(list)
        self.by_path = defaultdict(list)
        self.by_lines = defaultdict(list)
        self.headings_by_page = defaultdict(list)
        for part in self.parts:
            self.by_block[part.source.get("block")].append(part)
            self.by_path[part.source.get("path")].append(part)
            if part.source.get("lines"):
                self.by_lines[tuple(part.source["lines"])].append(part)
            if part.role == "heading":
                self.headings_by_page[part.source.get("page")].append(part)
        self.views = self._views()
        self._canonical = [canonical(view.text) for view in self.views]
        self._labels = [label_key(view.text) for view in self.views]
        self._shapes = [shape(view.text) for view in self.views]
        self._term_index = defaultdict(list)
        self._exact = defaultdict(list)
        self._exact_labels = defaultdict(list)
        for index in range(len(self.views)):
            self._exact[self._canonical[index]].append(index)
            self._exact_labels[self._labels[index]].append(index)
            for token in grams(self.views[index].text):
                self._term_index[token].append(index)
        self._scope_traces = {}
        self.cards = self._cards()
        self.document_labels = self._document_labels()

    def _document_labels(self):
        """Read an initial heading across adjacent printed title pieces."""
        from .lexical_content import legal_name_label

        first = next((index for index, part in enumerate(self.parts[:10])
                      if part.role == "heading" and len(label_key(part.text)) >= 3), None)
        if first is None:
            return {}
        start = self.parts[first]
        names = {start.text: (start,)}
        active = [start]
        for part in self.parts[first + 1:first + 4]:
            subtitle = (len(active) == 1 and part.role == "text" and _NOTICE_SUBTITLE.fullmatch(part.text.strip())
                        and legal_name_label(start.text.strip()))
            if (not (part.role == "heading" or subtitle) or heading_like(part.text)
                    or part.source.get("page") != start.source.get("page")
                    or start.source.get("heading_level") and part.source.get("heading_level")
                    and part.source["heading_level"] != start.source["heading_level"]
                    or sum(len(p.text) for p in active) + len(part.text) > 140):
                break
            active.append(part)
            names[" ".join(p.text for p in active)] = tuple(active)
        if not re.search(r"\b(?:19|20)\d{2}\b", start.text):
            for part in self.parts[first + 1:first + 4]:
                if part.source.get("page") != start.source.get("page"):
                    break
                if year := re.match(r"^\s*((?:19|20)\d{2})(?:\s|年|$)", part.text):
                    names[start.text + year[1]] = (start, part)
        return names

    def _cards(self):
        """A printed label, detached percent and its named statement form a card."""
        cards = {}
        for index, badge in enumerate(self.parts[1:-1], 1):
            if not _PERCENT.fullmatch(badge.text):
                continue
            label, sentence = self.parts[index - 1], self.parts[index + 1]
            if (label.table or sentence.table or not 2 <= len(label.text) <= 85
                    or label.source.get("page") != sentence.source.get("page")
                    or not contains_label(sentence.text, label.text)):
                continue
            centers = []
            for part in (label, badge, sentence):
                box = part.source.get("bbox")
                if isinstance(box, list) and len(box) == 4 and all(isinstance(v, (float, int)) for v in box):
                    centers.append((box[0], box[2], box[1]))
            if len(centers) == 3 and (
                    max(x[0] for x in centers) >= min(x[1] for x in centers)
                    or not centers[0][2] < centers[1][2] < centers[2][2]):
                continue
            cards[badge.position] = label
            cards[sentence.position] = label
        return cards

    @cached_property
    def blank_table_cells(self):
        """Only explicitly delivered empty cells have a structural position."""
        blanks = defaultdict(dict)
        for page in self.observation.get("pages", ()):
            for block in page.get("blocks", ()):
                table = self.tables.get(block.get("id"))
                if not table:
                    continue
                raw_rows = (block.get("public_raw") or block.get("text") or "").splitlines()
                for cell in block.get("cells") or ():
                    row, col = cell["row"], cell["col"]
                    if (cell.get("text") != "" or not cell.get("id") or not table.rows.get(row)
                            or cell.get("col_span", 1) != 1 or cell.get("row_span", 1) != 1):
                        continue
                    if (cell.get("native_syntax") or {}).get("format") == "gfm":
                        index = row + int(row > 0)
                        if index >= len(raw_rows):
                            continue
                        columns = escapedSplit(raw_rows[index].strip())
                        if columns and columns[0] == "":
                            columns = columns[1:]
                        if columns and columns[-1] == "":
                            columns = columns[:-1]
                        if col >= len(columns) or columns[col].strip():
                            continue
                    anchor = table.rows[row][0]
                    source = {**_part_source(block, page.get("page")), "row": row, "column": col,
                              "row_span": 1, "col_span": 1, "cell": cell["id"], "native_path": cell.get("native_path")}
                    if cell.get("source_lines"):
                        source["lines"] = cell["source_lines"]
                    blanks[block["id"], row][col] = Part("", source, anchor.position, "cell", anchor.headings,
                                                        (), anchor.table, row, anchor.rectangle)
        return blanks

    @cached_property
    def isolated_latin_letters(self):
        """Certify the physical text inventory when the delivery contains only isolated Latin letters."""
        pages = self.observation.get("pages", [])
        native = self.observation.get("native_reading", {}).get("source") == "saved_native_json"
        markdown = "empty_delivered_text" in self.observation
        if (not self.parts or self.problems or self.status not in {"success", "completed"} or not (native or markdown)
                or native and any(page.get("status") != "completed" for page in pages)):
            return None
        letters = set()
        for page in pages:
            for block in page["blocks"]:
                # Inspect the saved text even for a block that the structure reader did not expose.
                surfaces = [native_visible_text(block), *(c.get("text", "") for c in block.get("cells") or ())]
                for text in surfaces:
                    if not isinstance(text, str):
                        return None
                    for word in re.findall(r"[A-Za-z]+", unicodedata.normalize("NFKC", text)):
                        if len(word) > 1:
                            return None
                        letters.add(word.casefold())
        if len(letters) > 2:
            return None
        return {"input": self.observation.get("candidate_source"), "letters_printed": sorted(letters),
                "pages": [page.get("page") for page in pages], "blocks": sum(len(p["blocks"]) for p in pages),
                "parts": len(self.parts), "from": self.parts[0].source, "to": self.parts[-1].source}

    def _views(self):
        views = [View((part,)) for part in self.parts]
        for index, part in enumerate(self.parts):
            items = [part]
            length = len(part.text)
            for candidate in self.parts[index + 1:index + 8]:
                if not _continuable(items[-1], candidate):
                    break
                items.append(candidate)
                length += len(candidate.text)
                if length > 1800:
                    break
                views.append(View(tuple(items)))
                if candidate.role == "heading" or re.search(r"[" + _CJK + r":：]\s*$", items[-2].text):
                    views.append(View(tuple(items), ""))
        by_block = defaultdict(list)
        for part in self.parts:
            by_block[part.source.get("block")].append(part)
        for link in self.graph.get("native_context", {}).get("page_continuations", ()):
            before = by_block[link["before"]["block"]]
            after = by_block[link["after"]["block"]]
            if before and after:
                left, right = before[-1], after[0]
                surrounding = {part.source.get("block") for part in self.parts[left.position + 1:right.position]}
                approved = {part["source"]["block"] for part in link["between"]}
                if surrounding <= approved and _continuable(left, right):
                    views.extend((View((left, right)), View((left, right), "")))
        views.extend(_geometry_continuations(self.parts))
        views.extend(_annotated_continuations(self.parts))
        views.extend(_rank_views(self.parts))
        return views

    def candidates(self, text, *, maximum=40, literal=False):
        compact, raw = label_key(text), canonical(text)
        token_hits = Counter()
        terms_ = grams(text)
        for token in sorted(terms_, key=lambda key: (len(self._term_index.get(key, ())), key))[:48]:
            token_hits.update(self._term_index.get(token, ()))
        identifiers = set(self._exact.get(raw, ())) | set(self._exact_labels.get(compact, ()))
        query = raw if literal else shape(text)
        representations = self._canonical if literal else self._shapes
        scored = []
        for index in identifiers | {key for key, _ in token_hits.most_common(maximum * 3)}:
            actual = representations[index]
            if not actual:
                continue
            score = 1.0 if query == actual else Levenshtein.normalized_similarity(query, actual)
            if query and query in actual:
                score = max(score, 0.80 + 0.19 * len(query) / len(actual))
            scored.append((score, index))
        scored.sort(key=lambda hit: (-hit[0], len(self.views[hit[1]].parts), hit[1]))
        return [(self.views[index], score) for score, index in scored[:maximum]]

    def label_views(self, text):
        return (self.views[index] for index in self._exact_labels.get(label_key(text), ()))

    def part_at(self, source):
        found = self.by_block.get(source.get("block")) or self.by_path.get(source.get("path"))
        if not found and source.get("lines"):
            found = self.by_lines.get(tuple(source["lines"]))
        if not found:
            return None
        if source.get("row") is not None:
            for part in found:
                if part.row == source["row"] and part.source.get("column") == source.get("column", source.get("col")):
                    return part
            blank = self.blank_table_cells.get((source.get("block"), source["row"]), {}).get(
                source.get("column", source.get("col")))
            if blank and source.get("cell") == blank.source["cell"]:
                return blank
        if source.get("cell"):
            for part in found:
                if part.source.get("cell") == source["cell"] or part.source.get("native_path") == source["cell"]:
                    return part
        local_lines = source.get("block_lines") or source.get("local_lines")
        if local_lines:
            for part in found:
                if (part.source.get("block_lines") == local_lines
                        or [part.source.get("printed_line")]*2 == local_lines):
                    return part
        if source.get("lines"):
            for part in found:
                if part.source.get("lines") == source["lines"]:
                    return part
        return found[0]

    def local_labels(self, part):
        """Candidate-side heading, table, list parent and first-page notice evidence."""
        if part.position in self._scope_traces:
            return self._scope_traces[part.position]
        labels = list(part.headings + part.parents)
        record = self.graph.get("native_context", {}).get("by_block", {}).get(part.source.get("block"), {})
        for key in ("heading_path", "flat_heading_path", "table_outline"):
            values = record.get(key, ())
            if isinstance(values, (list, tuple)):
                labels.extend(value for value in values if isinstance(value, str))
        for evidence in record.get("context_evidence", ()):
            if evidence.get("role") in {"table_caption", "heading", "card_heading"} and isinstance(evidence.get("text"), str):
                labels.append(evidence["text"])
        if label := self.cards.get(part.position):
            labels.append(label.text)
        for alias, origins in self.document_labels.items():
            first = origins[0]
            if (part.position >= first.position and part.source.get("page") == first.source.get("page")
                    or any(contains_label(label, first.text) for label in part.headings)):
                labels.append(alias)
        if part.role != "heading":
            for prior in reversed(self.parts[max(0, part.position - 7):part.position]):
                if prior.source.get("page") != part.source.get("page") or prior.table:
                    break
                if prior.role == "heading":
                    break
                title = prior.text
                if (len(title) < 75 and not re.search(r"[.!?。！？:：]", title)
                        and re.match(r"[A-Z]", title)
                        and contains_label(part.text, title)):
                    labels.append(title)
                    break
        if part.position < 8 and ":" in business_text(part.text):
            # The first named document can own preceding metadata on its own
            # page. A body sentence or a different document ends that region.
            upcoming = []
            for nxt in self.parts[part.position + 1:part.position + 7]:
                if nxt.source.get("page") != part.source.get("page") or nxt.table:
                    break
                if nxt.role == "heading":
                    upcoming.append(nxt.text)
                elif ":" not in business_text(nxt.text):
                    break
            if upcoming:
                labels.extend(upcoming)
                labels.append("".join(upcoming))
        self._scope_traces[part.position] = tuple(dict.fromkeys(label for label in labels if label))
        return self._scope_traces[part.position]
