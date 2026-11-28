"""Read a continuation across independently identified native page furniture."""

from collections import defaultdict
from math import isfinite
import re

from .context_evidence import native_rectangle
from .native_relations import native_visible_text

_BANDS = {"header", "page_header", "footer", "page_footer", "aside_text", "number", "page_number"}
_PAGE_NUMBER = re.compile(r"(?:[-–—]\s*)?\d{1,5}(?:\s*[-–—])?")
_LICENSE = re.compile(r"(?:[A-Z][A-Z .-]{1,30}\. )?CC (?:BY|BY-SA|BY-NC|BY-ND|BY-NC-SA|BY-NC-ND) \d\.\d\.?")
_TITLE = re.compile(r"(?:Chapter \d{1,3}|[A-Z][A-Za-z &'’–-]{1,70}) \| [A-Z][A-Za-z &'’–-]{1,70}")
_CHAPTER = re.compile(r"Chapter ([1-9]\d{0,2}) \| ")
_QUALIFIED_TEXT = re.compile(
    r"\b(?:is|are|was|were|if|when|unless|before|after|not|only|no|without|may|must|shall|will|can|cannot|due)\b",
    re.I,
)
_CLOSED = re.compile(r'''[.!?。！？;；:：]["”’）)\]]*$''')


def _relative_box(block, page):
    box = native_rectangle(block, page)
    if box and block.get("coordinate_system") == "normalized" and block.get("coordinate_origin") == "TOPLEFT":
        left, top, right, bottom = box
        if 0 <= left < right <= 1 and 0 <= top < bottom <= 1:
            return box
    dimensions = block.get("page_dimensions", {})
    width, height = dimensions.get("width"), dimensions.get("height")
    if (not box or any(type(size) not in (int, float) or not isfinite(size) or size <= 0 for size in (width, height))
            or block.get("coordinate_system") != dimensions.get("unit")):
        return None
    left, top, right, bottom = box
    if block["coordinate_origin"] == "BOTTOMLEFT":
        top, bottom = top + height, bottom + height
    if 0 <= left < right <= width and 0 <= top < bottom <= height:
        return left / width, top / height, right / width, bottom / height
    return None


def _band_role(kind, text, box):
    left, top, right, bottom = box
    if kind in {"page_number", "number"} and _PAGE_NUMBER.fullmatch(text):
        return "page_number" if top >= .85 or bottom <= .15 else None
    if kind == "aside_text" and _LICENSE.fullmatch(text):
        return "margin_license" if right <= .15 or left >= .85 else None
    if _TITLE.fullmatch(text) and not _QUALIFIED_TEXT.search(text):
        if kind in {"footer", "page_footer"} and top >= .85:
            return "running_footer"
        if kind in {"header", "page_header"} and bottom <= .15:
            return "running_header"
    return None


def _outside_body(role, box, body):
    left, top, right, bottom = box
    above = bottom <= body[1]
    below = top >= body[3]
    if role == "margin_license":
        return right <= body[0] or left >= body[2]
    if role == "running_header":
        return above
    if role == "page_number":
        return above or below
    return below


def read_page_bands(blocks, records):
    """Identify page numbers and running bands using only the native document."""
    if not any(block.get("kind") in _BANDS and block.get("bbox") for block, _ in blocks):
        return {}
    repeated = defaultdict(list)
    bands = {}
    for i, (block, page) in enumerate(blocks):
        if block.get("kind") in _BANDS and (box := _relative_box(block, page)):
            text = native_visible_text(block).strip()
            if (role := _band_role(block["kind"], text, box)) and not block.get("read_error"):
                record = records[block["id"]]
                bands[i] = (record["segment"], role, text)
                repeated[bands[i]].append(record["source"])
    eligible = {}
    for i, key in bands.items():
        _, role, text = key
        copies = repeated[key]
        row = records[blocks[i][0]["id"]]
        repeated_source = next((source for source in copies if source["page"] != row["source"]["page"]), None)
        if role == "page_number" or repeated_source:
            eligible[i] = {"role": role, "text": text, "source": row["source"],
                           "geometry": row["geometry"], "repeated_source": repeated_source}
    return eligible


def running_chapters(bands, blocks, records):
    """Retain the printed chapter number and title and its repeat witness."""
    chapters = [{**row, "number": match[1]} for row in bands.values()
                if row["role"] in {"running_footer", "running_header"} and (match := _CHAPTER.match(row["text"]))]
    if not chapters:
        return []
    covers = defaultdict(list)
    for block, page in blocks:
        if block.get("kind") not in {"header", "page_header"} or block.get("read_error"):
            continue
        box = _relative_box(block, page)
        record = records[block["id"]]
        if box and box[3] <= .3 and not record["conflicts"] and record["source"]["native_sequence"]:
            covers[page].append({"text": native_visible_text(block).strip(), "source": record["source"],
                                 "geometry": record["geometry"], "segment": record["segment"]})
    for chapter in chapters:
        first, last = chapter["text"].split(" | ", 1)
        segment = records[chapter["source"]["block"]]["segment"]
        parts = [entry for entry in covers[chapter["source"]["page"]] if entry["segment"] == segment
                 and entry["source"]["position"] < chapter["source"]["position"] and entry["text"] in {first, last}]
        if len(parts) == 2 and [part["text"] for part in parts] == [first, last]:
            chapter["cover_fragments"] = parts
    return chapters


def read_page_continuations(blocks, records, bands):
    """Keep the endpoints, intervening strings and their native positions."""
    def endpoint(i):
        block, page = blocks[i]
        if block.get("kind") not in {"text", "paragraph"} or block.get("read_error"):
            return None
        return _relative_box(block, page)

    result = []
    for boundary, ((_, page), (_, following)) in enumerate(zip(blocks, blocks[1:]), 1):
        if type(page) is not int or type(following) is not int or following != page + 1:
            continue
        left, right = boundary - 1, boundary
        while left in bands and blocks[left][1] == page:
            left -= 1
        while right in bands and blocks[right][1] == following:
            right += 1
        if (right == left + 1 or left < 0 or right == len(blocks)
                or blocks[left][1] != page or blocks[right][1] != following):
            continue
        a, b = endpoint(left), endpoint(right)
        if (not a or not b or a[3] < .65 or b[1] > .35
                or min(a[2], b[2]) - max(a[0], b[0]) < min(a[2] - a[0], b[2] - b[0]) / 2):
            continue
        first, last = (native_visible_text(blocks[i][0]).strip() for i in (left, right))
        if not first or _CLOSED.search(first) or not re.match(r"[a-z\u3400-\u9fff]", last):
            continue
        chain = [records[blocks[i][0]["id"]] for i in range(left, right + 1)]
        if (any(not row["source"].get("native_sequence") or row.get("conflicts")
                or row.get("table_note_owner") or row.get("header_unit_table") for row in chain)
                or any(row["segment"] != chain[0]["segment"]
                       or row["heading_history_range"] != chain[0]["heading_history_range"] for row in chain)):
            continue
        between = []
        for i in range(left + 1, right):
            row = bands[i]
            body = (chain[0] if i < boundary else chain[-1])["geometry"]
            if (row["geometry"]["system"] != body["system"]
                    or not _outside_body(row["role"], row["geometry"]["box"], body["box"])):
                break
            between.append(row)
        if len(between) == len(chain) - 2:
            result.append({"before": chain[0]["source"], "after": chain[-1]["source"],
                           "before_geometry": chain[0]["geometry"], "after_geometry": chain[-1]["geometry"],
                           "between": between})
    return result


def document_page_joins(blocks, contexts):
    """Accept a pair only if the AST retains the same intervening sequence."""
    links = (contexts or {}).get("page_continuations", ())
    if not links:
        return {}
    first, last = {}, {}
    for i, block in enumerate(blocks):
        ident = block["source"].get("block")
        first.setdefault(ident, i)
        last[ident] = i
    result = {}
    for link in links:
        left, right = last.get(link["before"]["block"]), first.get(link["after"]["block"])
        if left is None or right is None or left >= right:
            continue
        a, b = blocks[left], blocks[right]
        if (not all(part["role"] == "text" and part.get("content") and part.get("source_order_known", True)
                    and not part.get("native_list_source") for part in (a, b))
                or any(a.get(k) != b.get(k) for k in ("scope", "parents", "flat_paragraph_lead"))):
            continue
        actual = [part["source"].get("block") for part in blocks[left + 1:right]]
        if actual == [part["source"]["block"] for part in link["between"]]:
            result[left, right] = link
    return result
