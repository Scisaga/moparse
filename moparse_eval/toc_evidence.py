"""Read explicit candidate navigation entries without reference answers.

Contents headings, printed Title/Page schemas and native document-index roles
provide navigation evidence. A number at an arbitrary line boundary does not.
Page values are asserted content; stable entry and page-slot identities depend
only on their own source objects and actual parent declarations.
"""

from __future__ import annotations

import copy
import re
from collections import Counter
from statistics import median
from typing import Any

from .adapters import html_cells, markdown_cells
from .native_relations import heading_evidence
from .period_evidence import _MONTH_PATTERN
from .representations import visible_text

_PAGE = r"(?:[A-Za-z]+[-–])?\d+(?:[-–]\d+)?|[ivxlcdmIVXLCDM]+"
_OUTLINE_DIGITS = r'[一二三四五六七八九十百千零〇两兩0-9]+'
_OUTLINE_CHAPTER = re.compile(rf'第{_OUTLINE_DIGITS}(篇|章|节|節)')
_OUTLINE_ITEM = re.compile(rf'{_OUTLINE_DIGITS}、')

_FRAMED_PAGE = re.compile(r"^\s*(?P<title>.+?)\s*[.．·…]{2,}\s*(?P<open>[-–—])\s*(?P<page>[0-9]{1,4})\s*(?P<close>(?P=open))\s*$")
_CELL_PAGE_FRAME = re.compile(r"^\s*(?P<title>.+?)\s*[.．·…]{2,}\s*(?P<open>[-–—])\s*(?P<page>[0-9]{1,4})\s*(?P=open)?\s*$")
_SECTION_PAGE_CELL = re.compile(rf"\s*(?P<title>.+?)\s*[.．·…]{{2,}}\s*(?P<page>{_PAGE})?\s*")
_SECTION_COMPACT_CELL = re.compile(r"\s*(?P<title>[\u3400-\u9fff][\u3400-\u9fff \t]{1,140}?)(?P<page>[0-9]{1,3})?\s*")
_PAGE_VALUE = re.compile(rf"(?:{_PAGE})$")
_PAGE_LABEL = re.compile(r"Pages?|页码|頁碼|页|頁", re.I)
_TITLE_LABEL = re.compile(r"Title|Entry|Section|Chapter|Contents?|条目|條目|标题|標題|章节|章節|目[录錄]項?", re.I)
_PARENT_LABEL = re.compile(r"Parent(?:\s+chapter)?|Group|Chapter|父章节|父章節|上[级級]章[节節]|父目[录錄]", re.I)
_TOC_TITLE = re.compile(r"(?:.*?\bTable of Contents|Contents|.*?[目][录錄])(?:\s*[（(](?:continued|续|續)[）)])?$", re.I | re.S)
_DAY_MONTH_PREFIX = re.compile(rf"^\s*(?:[1-9]|[12]\d|3[01])\s+{_MONTH_PATTERN}\b", re.I)
_HEADING = re.compile(r"^\s{0,3}(#{1,6})[ \t]+(.+?)\s*#*\s*$")
_BULLET = re.compile(r"^(\s*)([-+*]|\d+[.)])[ \t]+(.*)$")
_FURNITURE = {"footer", "header", "page_footer", "page_header", "page_number", "number"}
_MEDIA = {"image", "picture", "chart", "image_body", "chart_body"}


def _native_anchor(evidence: dict[str, Any]) -> str | int | None:
    value = evidence.get("native_id", evidence.get("native_attributes", {}).get("id"))
    return value if isinstance(value, (str, int)) and not isinstance(value, bool) else None


def _origin(source: dict[str, Any], start: int = 0, end: int | None = None, **extra: Any) -> dict[str, Any]:
    result = {**copy.deepcopy(source), **extra}
    if end is not None:
        base = source.get("text_span", [0])[0]
        result["text_span"] = [base + start, base + end]
    return result


def _directory(item: dict[str, Any]) -> bool:
    text = item.get("text", "").strip()
    kind = item.get("kind", item.get("role", ""))
    return bool(item.get("source") and (kind in {"document_index", "toc", "toc_schema"}
                or kind in {"heading", "title", "section_header", "paragraph_title", "table_caption"}
                and _TOC_TITLE.fullmatch(text)))


class _Reader:
    def __init__(self, source: dict[str, Any], context: tuple | list):
        self.source = copy.deepcopy(source)
        self.context = [copy.deepcopy(item) for item in context if _directory(item)]
        self.active = bool(self.context)
        self.root_level = None
        self.directory_groups = {}
        self.repeated_directory_labels = {}
        self.groups: list[dict[str, Any]] = []
        self.alias_requests: list[dict[str, Any]] = []
        self.input_block_ids = {source["block"]} if source.get("block") is not None else set()
        self.directory_evidence = copy.deepcopy(self.context[-1:])
        self.directory_instances = copy.deepcopy(self.context)
        self.parent_resolution = {"unknown": False, "root_evidence": []}
        self.page_declaration = next((copy.deepcopy(item) for item in context if self.active and item.get("source")
            and item.get("kind", item.get("role")) in {"table_caption", "column_header"}
            and _PAGE_LABEL.fullmatch(item.get("text", "").strip())), None)
        self.result: dict[str, Any] = {"matched": False, "recognized": False, "complete": False,
            "entries": [], "title_only_entries": [], "facts": [], "relations": [], "text_atoms": [], "controls": [],
            "issues": [], "blockers": [], "unresolved": [], "consumed_spans": [],
            "source_cells": [], "source_fragments": [], "handled_block_ids": [],
            "text_projection_complete": True, "reader": "candidate_toc_evidence"}

    def handled(self, source: dict[str, Any]) -> None:
        ident = source.get("block")
        if ident in self.input_block_ids and ident not in self.result["handled_block_ids"]:
            self.result["handled_block_ids"].append(ident)

    def directory(self, text: str, source: dict[str, Any]) -> None:
        entry = {"text": text, "source": copy.deepcopy(source), "role": "actual_directory_heading"}
        same = [item for item in self.directory_instances if item["text"] == text and all(
            item["source"].get(key) == source.get(key) for key in ("path", "block", "lines", "block_lines"))
            and (item["source"].get("text_span") is None or source.get("text_span") is None
                 or item["source"]["text_span"] == source["text_span"])]
        if not same:
            self.directory_instances.append(entry)
        elif same[0]["source"].get("text_span") is None and source.get("text_span") is not None:
            self.directory_instances[self.directory_instances.index(same[0])] = entry
        self.directory_evidence = [entry]
        self.handled(source)

    def atom(self, text: str, source: dict[str, Any], role: str) -> dict[str, Any]:
        atom = {"text": text, "source": copy.deepcopy(source), "span": list(source.get("text_span", [0, len(text)])), "role": role}
        if text and atom not in self.result["text_atoms"]:
            for request in self.alias_requests:
                if request["origin"] == source:
                    atom.setdefault("aliases", []).extend(copy.deepcopy(request["aliases"]))
            self.result["text_atoms"].append(atom)
        if role in {"toc_heading", "toc_parent_label"}:
            self.handled(source)
        return atom

    def aliases(self, literal: str, origin: dict[str, Any], entries: list[dict[str, Any]]) -> None:
        existing = {alias["entry_id"] for request in self.alias_requests if request["origin"] == origin for alias in request["aliases"]}
        aliases = [{"text": literal, "origin": copy.deepcopy(origin),
                    "data_source": copy.deepcopy(entry["page_evidence"]["source"]), "entry_id": entry["id"],
                    "role": "finite_printed_header_alias"} for entry in entries if entry["id"] not in existing]
        if not aliases:
            return
        self.alias_requests.append({"origin": copy.deepcopy(origin), "aliases": aliases})
        for atom in self.result["text_atoms"]:
            if atom["source"] == origin:
                atom["role"] = "attribute"
                atom.setdefault("aliases", []).extend(copy.deepcopy(aliases))

    def control(self, text: str, source: dict[str, Any], reason: str) -> None:
        if text:
            self.result["controls"].append({"text": text, "source": copy.deepcopy(source),
                "span": list(source.get("text_span", [0, len(text)])), "reason": reason})

    def unresolved(self, text: str, source: dict[str, Any], reason: str) -> None:
        self.result["unresolved"].append({"text": text, "source": copy.deepcopy(source), "reason": reason})
        self.atom(visible_text(text, "markdown"), source, "unresolved_literal")

    def issue(self, reason: str, source: dict[str, Any], *, category: str = "candidate_ambiguity", **detail: Any) -> None:
        item = {"id": f"toc-issue:{len(self.result['issues'])}", "category": category, "reason": reason,
                "source": copy.deepcopy(source), "affected_data_sources": [copy.deepcopy(source)], "header_ids": [], **detail}
        self.result["issues"].append(item)
        if category == "software_unsupported":
            self.result["blockers"].append(item)

    def entry(self, title: str, page: str, title_evidence: dict[str, Any], page_evidence: dict[str, Any], *,
              parents: list[dict[str, Any]], explicit_root: bool, attribute_source: dict[str, Any] | None = None,
              attribute_text: str | None = None, root_evidence: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        ident = f"{page_evidence['source'].get('block', self.source.get('path', 'toc'))}/toc/entry[{len(self.result['entries'])}]"
        parent_path = [item["title"] for item in parents]
        roots = copy.deepcopy(self.parent_resolution["root_evidence"] or root_evidence or [])
        if explicit_root and not roots:
            roots = [{"kind": "top_level_navigation_list", "source": copy.deepcopy(title_evidence["source"])}]
        proven = not self.parent_resolution["unknown"] and bool(parents or roots)
        entry = {"id": ident, "title": title, "parent_path": parent_path, "page": page,
            "record_id": ident, "source": copy.deepcopy(page_evidence["source"]),
            "title_evidence": copy.deepcopy(title_evidence), "page_evidence": copy.deepcopy(page_evidence),
            "parent_evidence": copy.deepcopy(parents), "parentage": "explicit" if proven else "unknown",
            "root_evidence": roots if proven and not parents else [],
            "directory_evidence": copy.deepcopy(self.directory_evidence)}
        if not proven and not self.parent_resolution["unknown"]:
            self.issue("toc_parentage_unproven", page_evidence["source"], parent_path=copy.deepcopy(parent_path))
        self.handled(page_evidence["source"])
        for parent in parents:
            self.handled(parent["source"])
        self.result["entries"].append(entry)
        fact_source = {**copy.deepcopy(entry["source"]), "attribute_source": copy.deepcopy(attribute_source),
                       "subject_source": copy.deepcopy(title_evidence["source"]), "qualifier_sources": {},
                       "parentage": entry["parentage"], "root_evidence": copy.deepcopy(entry["root_evidence"])}
        fact = {"id": ident + ":page", "subject": title, "attribute": "Page", "value": page,
                "raw_value": page, "qualifiers": {}, "identity_facets": {"toc_parent": parent_path if proven else None},
                "record_id": ident, "role": "metric", "semantic_type": "toc_page", "source": fact_source, "scope": [],
                "directory_evidence": copy.deepcopy(self.directory_evidence),
                "header_evidence": [{"text": attribute_text, "source": copy.deepcopy(attribute_source), "role": "column_header"}] if attribute_source else [],
                "row_evidence": [copy.deepcopy(title_evidence), *copy.deepcopy(parents)], "data_evidence": copy.deepcopy(page_evidence)}
        self.result["facts"].append(fact)
        endpoint = {"type": "toc_entry", "title": title, "parent_path": list(parent_path) if proven else None}
        binding = {"entry_id": ident, "entry_source": copy.deepcopy(title_evidence["source"]),
                   "page_source": copy.deepcopy(page_evidence["source"]),
                   "parent_sources": [copy.deepcopy(parent["source"]) for parent in parents],
                   "attribute_source": copy.deepcopy(attribute_source)}
        anchor = {"entry": {"id": ident, "source": copy.deepcopy(title_evidence["source"])},
                  "page": {"id": ident + ":page-slot", "source": copy.deepcopy(page_evidence["source"])}}
        binding["objects"] = copy.deepcopy(anchor)
        self.result["relations"].append({"type": "toc_entry_page", "left": endpoint,
            "right": {"type": "toc_page_slot", "title": title, "parent_path": list(parent_path) if proven else None},
            "source": copy.deepcopy(page_evidence["source"]), "role_basis": "own_navigation_entry_and_page_slot",
            "binding_evidence": copy.deepcopy(binding), "data_object_id": ident,
            "object_anchor": _native_anchor(page_evidence)})
        if parents:
            parent = parents[-1]
            self.result["relations"].append({"type": "toc_parent", "left": {"type": "toc_entry_parent", "title": parent["title"],
                "parent_path": list(parent_path[:-1]) if proven else None}, "right": copy.deepcopy(endpoint),
                "source": copy.deepcopy(title_evidence["source"]), "role_basis": parent.get("role", "explicit_navigation_parent"),
                "binding_evidence": copy.deepcopy(binding), "data_object_id": ident,
                "object_anchor": _native_anchor(title_evidence)})
        return entry

    @staticmethod
    def _parts(text: str, *, numbered_title: bool = False) -> dict[str, Any] | None:
        patterns = [
            (rf"^\s*(?P<title>.+?)\s*[:：]?\s+(?P<label>Pages?|页码|頁碼|页|頁)\s*[:：]?\s*(?P<page>{_PAGE})\s*$", "explicit_page_label"),
            (rf"^\s*(?P<title>[^:：]+?)\s*[:：]\s*(?P<page>{_PAGE})[。.]?\s*$", "colon_page_slot_under_own_directory_role"),
            (rf"^\s*(?P<title>.+?)(?P<separator>\s*[.．·…]{{2,}}\s*|\t+| {{2,}})(?P<page>{_PAGE})\s*$", "printed_toc_alignment_separator"),
            (rf"^\s*(?P<page>{_PAGE})(?P<separator>\s+|、)(?P<title>\S.*?)\s*$", "page_first_under_own_directory_role"),
        ]
        if numbered_title:
            numbered = r'(?:第[〇零一二三四五六七八九十百千兩两0-9]+[章节節篇部]|[〇零一二三四五六七八九十百千]+、|[\u3400-\u9fff]{2,8}?[一二三四五六七八九十百千]+[ \t\u3000]+|(?:Chapter|Section|Part)\s+(?:[IVXLCDM]+|\d+)\b)'
            patterns.append((rf'^\s*(?P<title>{numbered}.+?)[ \t]+(?P<page>\d+(?:[-–]\d+)?)\s*$', 'numbered_title_page'))
        for pattern, basis in patterns:
            match = re.fullmatch(pattern, text, re.I | re.S)
            if match and match["title"].strip() and not re.search(r"[。!?！？]$", match["title"].strip()):
                title_span = list(match.span("title"))
                while title_span[1] > title_span[0] and text[title_span[1] - 1] in ":： ":
                    title_span[1] -= 1
                return {"title": visible_text(text[title_span[0]:title_span[1]], "markdown"), "page": match["page"],
                        "title_span": title_span, "page_span": list(match.span("page")),
                        "label_span": list(match.span("label")) if "label" in match.groupdict() else None, "basis": basis}
        return None

    @classmethod
    def _entry_lines(cls, text, *, numbered):
        lines = text.splitlines(keepends=True)
        if numbered and len(lines) > 1:
            parts = cls._parts(text.strip(), numbered_title=True)
            if (parts and parts['basis'] == 'numbered_title_page'
                    and not any(cls._parts(line.strip(), numbered_title=True) for line in lines[:-1])
                    and not any(re.match(r'\s*(?:第[〇零一二三四五六七八九十百千\d]+[章节節篇部]|[〇零一二三四五六七八九十百千]+、|[\u3400-\u9fff]{2,8}?[一二三四五六七八九十百千]+\s)', line)
                                for line in lines[1:])):
                return [text]
        return lines

    def text(self, text: str, source: dict[str, Any], *, kind: str = "text", representation: str = "markdown", level: Any = None,
             native_cells_present: bool = False, numbered_child: bool = False, native_directory: bool = False) -> None:
        if kind == "toc_group" and self.active and self._parts(text) is None:
            literal = visible_text(text, representation).strip()
            if literal:
                self.atom(literal, _origin(source, len(text) - len(text.lstrip()), len(text.rstrip())), "toc_parent_label")
            return
        if "<table" in text.lower():
            if len(re.findall(r"<table\b", text, re.I)) != 1:
                self.issue("multiple_embedded_toc_tables_not_separated", source, category="software_unsupported")
                self.unresolved(text, source, "embedded_table_boundaries_unread")
                return
            parts = re.split(r"(<table\b.*?</table\s*>)", text, maxsplit=1, flags=re.I | re.S)
            if len(parts) != 3:
                if native_cells_present:
                    self.result["unresolved"].append({"text": text, "source": copy.deepcopy(source),
                        "reason": "embedded_table_boundaries_unread"})
                else:
                    self.unresolved(text, source, "embedded_table_boundaries_unread")
                if self.active or kind in {"document_index", "toc"}:
                    self.result["matched"] = True
                    self.handled(source)
                    self.result["text_projection_complete"] = False
                    self.issue("toc_embedded_table_boundary_unavailable", source, category="software_unsupported", layers=["T", "L", "B"])
                return
            before, body, after = parts
            for outside in [before, after]:
                literal = visible_text(outside, "html").strip()
                if literal:
                    self.atom(literal, source, "literal")
                    if _TOC_TITLE.fullmatch(literal):
                        self.active = True
                        self.directory(literal, source)
            from html.parser import HTMLParser

            class OutsideCells(HTMLParser):
                def __init__(self):
                    super().__init__(convert_charrefs=True)
                    self.depth = 0
                    self.fragments = []

                def handle_starttag(self, tag, attrs):
                    if tag in {"td", "th"}:
                        self.depth += 1

                def handle_endtag(self, tag):
                    if tag in {"td", "th"}:
                        self.depth = max(0, self.depth - 1)

                def handle_data(self, data):
                    if not self.depth and data.strip():
                        line, column = self.getpos()
                        start = sum(len(value) for value in body.splitlines(keepends=True)[:line - 1]) + column
                        self.fragments.append((data, start))

            outside_cells = OutsideCells()
            outside_cells.feed(body)
            for literal, start in outside_cells.fragments:
                leading = len(literal) - len(literal.lstrip())
                origin = _origin(source, len(before) + start + leading, len(before) + start + len(literal.rstrip()),
                                 text_span_basis="decoded_html_character_data")
                self.atom(literal.strip(), origin, "toc_heading" if _TOC_TITLE.fullmatch(literal.strip()) else "literal")
                if _TOC_TITLE.fullmatch(literal.strip()):
                    self.active = True
                    if not self.directory_evidence or self.directory_evidence[0]["text"] != literal.strip():
                        self.directory(literal.strip(), origin)
                    else:
                        self.directory_evidence[0].setdefault("repeated_sources", []).append(copy.deepcopy(origin))
                elif self.active and _PAGE_LABEL.fullmatch(literal.strip()):
                    self.page_declaration = {"text": literal.strip(), "source": origin}
            if not native_cells_present:
                self.cells(html_cells(body, str(source.get("path", source.get("block", "toc"))) + "/html"), source)
            return
        if "|" in text and "---" in text:
            from markdown_it import MarkdownIt

            ranges = [token.map for token in MarkdownIt("commonmark").enable("table").parse(text) if token.type == "table_open"]
            if ranges:
                lines = text.splitlines(keepends=True)
                offsets = [0]
                for line in lines:
                    offsets.append(offsets[-1] + len(line))
                cursor = 0
                for begin, end in ranges:
                    if begin > cursor:
                        self.text("".join(lines[cursor:begin]), _origin(source, offsets[cursor], offsets[begin]), representation=representation)
                    table_source = _origin(source, offsets[begin], offsets[end], local_lines=[begin + 1, end])
                    self.cells(markdown_cells("".join(lines[begin:end]), str(source.get("path", source.get("block", "toc"))) + f"/gfm/L{begin + 1}"), table_source)
                    cursor = end
                if cursor < len(lines):
                    self.text("".join(lines[cursor:]), _origin(source, offsets[cursor], len(text)), representation=representation)
                return
        key = source.get('block'), source['path'], source.get('text_span', [0])[0]
        group = self.directory_groups.get(key)
        if self.active and group and self.directory_evidence and not numbered_child:
            literal = visible_text(text, representation).strip()
            if group['group_heading'] == literal and literal in text:
                self.groups = []
                found = text.index(literal)
                own = _origin(source, found, found + len(literal))
                parts = self._parts(literal, numbered_title=True)
                title_source = own
                if parts:
                    # The chapter has an original page and also owns its child rows.
                    self.text(literal, own, representation='plain', numbered_child=True)
                    entry = self.result['entries'][-1]
                    literal, title_source = entry['title'], entry['title_evidence']['source']
                else:
                    self.atom(literal, own, 'toc_parent_label')
                self.groups = [{'title': literal, 'source': copy.deepcopy(title_source), 'level': level or self.root_level,
                                'role': 'printed_directory_peer_group', 'local_directory_evidence': copy.deepcopy(group)}]
                return
        whole_heading = heading_evidence({"kind": kind, "text": text, "text_format": representation, "level": level})
        if (whole_heading["role"] == "heading" or whole_heading["markdown_status"] == "single_heading"
                or kind in {'document_index', 'toc'} and type(level) is int):
            literal = visible_text(text, representation).strip()
            if _TOC_TITLE.fullmatch(literal) or kind in {'document_index', 'toc'}:
                self.active, self.root_level, self.groups, self.page_declaration = True, whole_heading.get("resolved_level"), [], None
                self.result["matched"] = True
                raw_heading = re.search(r"(?m)^\s{0,3}#{1,6}[ \t]+(.+?)\s*#*\s*$", text) if representation == "markdown" else None
                begin, end = raw_heading.span(1) if raw_heading else (len(text) - len(text.lstrip()), len(text.rstrip()))
                self.atom(literal, _origin(source, begin, end), "toc_heading")
                self.directory(literal, _origin(source, begin, end))
                if raw_heading:
                    self.control(text[:begin], _origin(source, 0, begin), "markdown_heading_syntax")
                    self.control(text[end:], _origin(source, end, len(text)), "markdown_heading_syntax")
                return
            if self.active and type(level) is int and type(self.root_level) is int and level > self.root_level:
                self.groups = [item for item in self.groups if item.get("level", 0) < level]
                self.groups.append({"title": literal, "source": copy.deepcopy(source), "role": "declared_heading_group", "level": level})
                self.atom(literal, source, "toc_parent_label")
                return
            self.active, self.groups, self.page_declaration = False, [], None
            self.unresolved(text, source, "toc_context_unproven")
            return
        numbered = numbered_child or native_directory or bool(self.groups and self.groups[-1].get('role') == 'printed_directory_peer_group')
        lines = self._entry_lines(text, numbered=numbered)
        frames = {}
        if self.active and self.directory_evidence:
            offset = 0
            for physical in lines:
                framed = _FRAMED_PAGE.fullmatch(physical.rstrip('\r\n'))
                if framed:
                    frames.setdefault(framed["open"], {}).setdefault(framed["title"], _origin(source,
                        offset + framed.start("open"), offset + framed.end("close")))
                offset += len(physical)
        chapter_path = []
        offset = 0
        stack = []
        for index, raw in enumerate(lines):
            literal = raw.rstrip("\r\n")
            start = offset
            offset += len(raw)
            if not literal.strip():
                continue
            line_key = source.get('block'), source['path'], source.get('text_span', [0])[0] + start
            if self.active and self.repeated_directory_labels.get(line_key) == literal.strip():
                self.atom(literal.strip(), _origin(source, start, start + len(literal)), 'literal')
                continue
            heading = _HEADING.fullmatch(literal)
            if heading:
                self.text(literal, _origin(source, start, start + len(literal), local_lines=[index + 1, index + 1]),
                          kind="heading", representation="markdown", level=len(heading[1]))
                stack = []
                continue
            bullet = _BULLET.fullmatch(literal)
            content_start = bullet.start(3) if bullet else len(literal) - len(literal.lstrip())
            content = literal[content_start:]
            own = _origin(source, start + content_start, start + len(literal), local_lines=[index + 1, index + 1])
            if not self.active:
                self.unresolved(text if len(lines) > 1 and index == 0 else content, source if len(lines) > 1 and index == 0 else own, "toc_context_unproven")
                if index == 0:
                    return
                continue
            if _PAGE_LABEL.fullmatch(content.strip()):
                self.atom(content.strip(), own, "attribute")
                self.page_declaration = {"text": content.strip(), "source": own}
                self.handled(source)
                continue
            parents = list(self.groups)
            if bullet:
                indent = len(bullet[1].expandtabs(4))
                while stack and stack[-1][0] >= indent:
                    stack.pop()
                parents.extend(item[1] for item in stack)
                self.control(literal[:content_start], _origin(source, start, start + content_start), "markdown_list_syntax")
            parts = self._parts(content, numbered_title=native_directory or numbered_child or bool(
                self.groups and self.groups[-1].get("role") == "printed_directory_peer_group"))
            frame_proof = None
            if parts is None and frames and (frame := _FRAMED_PAGE.fullmatch(content)):
                peers = frames.get(frame["open"], {})
                peer = next((origin for title, origin in peers.items() if title != frame["title"]), None)
                if peer:
                    parts = {"title": frame["title"], "page": frame["page"], "title_span": frame.span("title"),
                             "page_span": frame.span("page"), "label_span": None, "basis": "repeated_framed_page_slots"}
                    frame_proof = {"open": _origin(source, start + content_start + frame.start("open"), start + content_start + frame.end("open")),
                                   "close": _origin(source, start + content_start + frame.start("close"), start + content_start + frame.end("close")),
                                   "glyph": frame["open"], "other_printed_slot": peer}
            if parts is None:
                chapter_path.clear()
                next_line = next((item.rstrip("\r\n") for item in lines[index + 1:] if item.strip()), "")
                following = _BULLET.fullmatch(next_line)
                if bullet and following and len(following[1].expandtabs(4)) > indent:
                    group = {"title": visible_text(content, representation), "source": own, "role": "explicit_list_parent"}
                    stack.append((indent, group))
                    self.atom(group["title"], own, "toc_parent_label")
                    continue
                self.unresolved(content, own, "native_directory_line_unread" if native_directory else "nonentry_content_ends_directory_range")
                self.active, self.groups, self.page_declaration = native_directory, [], None
                continue
            if native_directory and self.groups and self.groups[-1].get("role") == "printed_group_with_numbered_members":
                if not re.match(re.escape(self.groups[-1]["title"]) + _OUTLINE_DIGITS + r'[ \t\u3000]', parts["title"]):
                    self.groups, parents = [], []
            chapter_level = None
            if native_directory and not bullet:
                if chapter := _OUTLINE_CHAPTER.match(parts["title"]):
                    chapter_level = {'篇': 0, '章': 1, '节': 2, '節': 2}[chapter[1]]
                    chapter_path = [(depth, owner) for depth, owner in chapter_path if depth < chapter_level]
                elif not _OUTLINE_ITEM.match(parts["title"]):
                    chapter_path.clear()
                parents.extend(owner for _, owner in chapter_path)
            self.result["matched"] = True
            occupied = []
            evidence = {}
            for field, role in [("title", "toc_title"), ("page", "page_reference")]:
                begin, end = parts[field + "_span"]
                origin = _origin(source, start + content_start + begin, start + content_start + end, local_lines=[index + 1, index + 1])
                evidence[field] = {"text": parts[field], "source": origin, "role": role, "raw_text": content[begin:end]}
                self.atom(parts[field], origin, role)
                occupied.append((begin, end))
            if frame_proof:
                evidence["page"]["frame"] = frame_proof
            attribute_source = None
            if parts["label_span"]:
                begin, end = parts["label_span"]
                attribute_source = _origin(source, start + content_start + begin, start + content_start + end)
                self.atom(content[begin:end], attribute_source, "attribute")
                occupied.append((begin, end))
            cursor = 0
            for begin, end in sorted(occupied):
                self.control(content[cursor:begin], _origin(source, start + content_start + cursor, start + content_start + begin), "toc_entry_separator")
                cursor = end
            self.control(content[cursor:], _origin(source, start + content_start + cursor, start + len(literal)), "toc_entry_separator")
            entry = self.entry(parts["title"], parts["page"], evidence["title"], evidence["page"], parents=parents,
                               explicit_root=bool(bullet), attribute_source=attribute_source or
                                copy.deepcopy(self.page_declaration["source"]) if attribute_source or self.page_declaration else None,
                               attribute_text=content[slice(*parts["label_span"])] if parts["label_span"] else
                                self.page_declaration["text"] if self.page_declaration else None,
                               root_evidence=[{"kind": "flat_text_entry_schema", "source": copy.deepcopy(self.directory_evidence[0]["source"]),
                                               "entry_source": copy.deepcopy(evidence["title"]["source"]), "syntax": parts["basis"]}]
                                   if not parents and self.directory_evidence and self.active else [])
            if chapter_level is not None:
                chapter_path.append((chapter_level, {"title": entry["title"], "source": evidence["title"]["source"],
                                             "entry_id": entry["id"], "role": "printed_chapter_ordinal"}))
            if not parts["label_span"] and self.page_declaration:
                self.aliases(self.page_declaration["text"], self.page_declaration["source"], [entry])
            if bullet:
                stack.append((indent, {"title": entry["title"], "source": entry["title_evidence"]["source"], "entry_id": entry["id"], "role": "explicit_list_parent"}))

    def outlined_cells(self, cells, page_col, source, evidence):
        """Read a printed chapter, title and page split over cells of one navigation grid."""
        digits, chapter, numbered = _OUTLINE_DIGITS, _OUTLINE_CHAPTER, _OUTLINE_ITEM
        rows = {}
        for cell in sorted(cells, key=lambda c: (c['row'], c['col'])):
            if cell.get('row_span', 1) != 1 or cell.get('native_attributes', {}).get('headers'):
                return False
            rows.setdefault(cell['row'], []).append(cell)
        def text(cell):
            return cell['text'].strip()
        def parts(band):
            return [c for c in band if c['col'] < page_col and text(c)]
        def page(band):
            return next((c for c in band if c['col'] == page_col and _PAGE_VALUE.fullmatch(text(c))), None)
        explicit = [parts(band) for band in rows.values() if page(band)]
        named = {text(cols[0]) for band in rows.values() if page(band) is None and len(cols := parts(band)) == 1}
        def named_prefix(value):
            return next((name for name in named if re.fullmatch(re.escape(name) + digits, value)), None)
        witnessed = [cols for cols in explicit if len(cols) == 2 and
                     (chapter.fullmatch(text(cols[0])) or numbered.fullmatch(text(cols[0])) or named_prefix(text(cols[0])))]
        if len(witnessed) < 2:
            return False
        active = []
        for band in rows.values():
            cols, slot = parts(band), page(band)
            if slot is None and len(cols) == 1 and text(cols[0]) in named and any(
                    named_prefix(text(printed[0])) == text(cols[0]) for printed in witnessed):
                group = evidence(cols[0], 'printed_group')
                active = [(-1, {'title': text(cols[0]), 'source': group['source'], 'role': 'printed_group'})]
                continue
            if slot is None or not 1 <= len(cols) <= 2:
                self.unresolved(' '.join(text(c) for c in band), {**source, 'row': band[0]['row']}, 'toc_row_binding_unproven')
                active = []
                continue
            tokens = [evidence(c, 'toc_title_part') for c in cols]
            prefix = text(cols[0])
            match = chapter.fullmatch(prefix) if len(cols) > 1 else chapter.match(prefix)
            level = {'篇': 0, '章': 1, '节': 2, '節': 2}[match[1]] if match else None
            if level is not None:
                active = [(depth, group) for depth, group in active if 0 <= depth < level]
            elif not numbered.match(prefix) and not (active and active[-1][0] == -1 and prefix.startswith(active[-1][1]['title'])):
                active = []
            # A chapter title uses a space between the ordinal and the name.
            # The punctuation of a numbered section already delimits its name.
            title = (' ' if not numbered.fullmatch(prefix) else '').join(text(c) for c in cols)
            if len(tokens) == 1:
                title_evidence = evidence(cols[0], 'toc_title')
            else:
                title_evidence = {'text': title, 'role': 'toc_title', 'parts': tokens,
                    'source': {**source, 'row': band[0]['row'], 'title_cell_sources': [t['source'] for t in tokens]}}
            roots = [{'kind': 'printed_chapter_ordinal', 'source': tokens[0]['source']}] if match else []
            parents = [*self.groups, *(g for _, g in active)]
            entry = self.entry(title, text(slot), title_evidence, evidence(slot, 'page_reference'),
                               parents=parents, explicit_root=False, root_evidence=roots)
            if level is not None:
                active.append((level, {'title': title, 'source': title_evidence['source'],
                                       'entry_id': entry['id'], 'role': 'printed_chapter_ordinal'}))
        return True

    @staticmethod
    def indented_cells(titles, page, evidence):
        from .context_evidence import native_rectangle

        boxes = [native_rectangle({**cell, 'bbox_page': page}, page)
                 if cell.get('bbox_page') in {None, page} and cell.get('provenance_pages') == [page]
                 else None for cell in titles]
        if (len(boxes) < 4 or not all(boxes) or len({cell.get('coordinate_system') for cell in titles}) != 1
                or not titles[0].get('coordinate_system')
                or any(a[1]+a[3] >= b[1]+b[3] for a, b in zip(boxes, boxes[1:]))):
            return {}
        indent = .7 * median(box[3] - box[1] for box in boxes)
        path, active, children = {}, [], Counter()
        for index, box in enumerate(boxes):
            while active and box[0] - boxes[active[-1]][0] < indent:
                active.pop()
            path[index] = list(active)
            if active:
                children[active[-1]] += 1
            active.append(index)
        return {titles[i]['row']: [
            {'title': key['text'], 'source': key['source'], 'role': 'repeated_native_title_indent',
             'geometry': {'title': boxes[i], 'parent': boxes[parent], 'minimum_indent': indent}}
            for parent in lineage if children[parent] >= 2
            for key in [evidence(titles[parent], 'toc_parent_label')]]
            for i, lineage in path.items()}

    def _framed_cells(self, cells, evidence):
        """One printed directory entry per cell, with the same page framing."""
        if not self.active or not self.directory_evidence:
            return False
        visible = [cell for cell in cells if cell.get("text", "").strip()]
        if (len(visible) < 2 or len({cell["col"] for cell in visible}) != 1
                or any(cell.get("row_span", 1) != 1 for cell in visible)):
            return False
        frames = [_CELL_PAGE_FRAME.fullmatch(cell["text"]) for cell in visible]
        if (not all(frames) or len({frame["open"] for frame in frames}) != 1
                or len({frame["title"] for frame in frames}) != len(frames)):
            return False
        for cell, frame in zip(visible, frames, strict=True):
            cuts = []
            for key, role in (("title", "toc_title"), ("page", "page_reference")):
                item = evidence(cell, role)
                item.update(text=frame[key], raw_text=frame[key])
                item["source"]["text_span"] = list(frame.span(key))
                cuts.append(item)
            title, page = cuts
            self.entry(title["text"], page["text"], title, page, parents=list(self.groups), explicit_root=False,
                       root_evidence=[{"kind": "repeated_framed_page_cells", "source": self.directory_evidence[0]["source"]}])
        return True

    def _section_leader_cells(self, cells, evidence):
        """Read a contents grid with section ordinals beside title and page cells."""
        if not self.active or not self.directory_evidence:
            return False
        rows = {}
        for cell in cells:
            rows.setdefault(cell["row"], {})[cell["col"]] = cell
        pairs = []
        unpaired = []
        led = []
        for _, row in sorted(rows.items()):
            if set(row) != {0, 1} or any(c.get("row_span", 1) != 1 or c.get("col_span", 1) != 1 for c in row.values()):
                unpaired.extend(row.values())
                continue
            prefix = _OUTLINE_CHAPTER.fullmatch(row[0]["text"].strip())
            tail = _SECTION_PAGE_CELL.fullmatch(row[1]["text"])
            if prefix and tail and tail["page"]:
                led.append(prefix)
            tail = tail or _SECTION_COMPACT_CELL.fullmatch(row[1]["text"])
            if not prefix or not tail or not tail["title"].strip():
                unpaired.extend(row.values())
                continue
            pairs.append((row, prefix, tail))
        if len({prefix[0] for prefix in led}) < 2 or len({prefix[1] for _, prefix, _ in pairs}) != 1:
            return False
        for cell in unpaired:
            item = evidence(cell, "unresolved")
            self.result["unresolved"].append({**item, "reason": "section_title_and_page_cuts_unproven"})
        for row, prefix, tail in pairs:
            number = evidence(row[0], "section_ordinal")
            title = evidence(row[1], "toc_title")
            title["text"], title["source"]["text_span"] = tail["title"], list(tail.span("title"))
            name = f"{prefix[0]} {title['text']}"
            roots = [{"kind": "own_section_number_column", "source": number["source"]}]
            if tail["page"]:
                page = evidence(row[1], "page_reference")
                page["text"], page["source"]["text_span"] = tail["page"], list(tail.span("page"))
                self.entry(name, page["text"], title, page, parents=[], explicit_root=False, root_evidence=roots)
                self.result["facts"][-1]["row_evidence"].insert(0, number)
            else:
                self.result["title_only_entries"].append({
                    "id": f"{title['source']['block']}/toc/title[{row[1]['row']}]", "title": name,
                    "page": None, "source": title["source"], "title_evidence": title, "page_evidence": None,
                    "parentage": "explicit", "parent_path": [], "parent_evidence": [], "root_evidence": roots,
                    "directory_evidence": copy.deepcopy(self.directory_evidence),
                })
        return True

    def cells(self, cells: list[dict[str, Any]], source: dict[str, Any], *, native_index: bool = False,
              candidate: bool = False) -> None:
        def literal(cell):
            value = cell.get("text", "")
            return value.strip() if isinstance(value, str) else ""

        if not isinstance(cells, list):
            self.result["unresolved"].append({"text": "", "source": copy.deepcopy(source),
                "reason": "toc_cell_collection_unsupported", "raw_cells": copy.deepcopy(cells)})
            if self.active or native_index:
                self.result["matched"] = True
                self.handled(source)
                self.issue("toc_cell_collection_unsupported", source, category="software_unsupported")
            return
        indexed = [(index, copy.deepcopy(cell)) for index, cell in enumerate(cells)]
        positions = {id(cell): index for index, cell in indexed if isinstance(cell, dict)}

        def located(cell):
            return (all(type(cell.get(key)) is int and cell[key] >= 0 for key in ("row", "col"))
                    and all(type(cell.get(key, 1)) is int and cell.get(key, 1) > 0 for key in ("row_span", "col_span")))

        def evidence(cell, role):
            origin = {**copy.deepcopy(source), "cell": cell.get("id", cell.get("native_path"))}
            origin.update({key: cell[key] for key in ("row", "col") if type(cell.get(key)) is int and cell[key] >= 0})
            if not located(cell) or origin["cell"] is None:
                origin["cell_position"] = positions[id(cell)]
            if "text_span" in origin:
                origin["container_text_span"] = origin.pop("text_span")
            raw = cell.get("text", "") if isinstance(cell.get("text", ""), str) else ""
            origin.update(text_span=[len(raw) - len(raw.lstrip()), len(raw.rstrip())], text_span_basis="native_cell_text")
            return {"text": literal(cell), "source": origin, "role": role, "native_id": cell.get("native_id"),
                    "native_attributes": copy.deepcopy(cell.get("native_attributes")) if isinstance(cell.get("native_attributes"), dict) else {}}

        def lines(cell, role):
            base = evidence(cell, role)
            result = []
            for fragment in re.finditer(r'[^\r\n]+', cell['text']):
                line = fragment[0]
                if line.strip():
                    start = fragment.start() + len(line) - len(line.lstrip())
                    end = fragment.start() + len(line.rstrip())
                    result.append({**base, 'text': line.strip(), 'source': {**base['source'], 'text_span': [start, end]}})
            return result

        if not cells:
            return
        valid, unknown = [], []
        counts = {}
        for _index, cell in indexed:
            if isinstance(cell, dict) and located(cell):
                counts[cell["row"], cell["col"]] = counts.get((cell["row"], cell["col"]), 0) + 1
        for index, cell in indexed:
            if not isinstance(cell, dict):
                origin = {**copy.deepcopy(source), "cell_position": index}
                unknown.append(origin)
                self.result["source_cells"].append({"source": origin, "text": "", "raw_cell": copy.deepcopy(cell)})
                self.result["unresolved"].append({"text": "", "source": origin,
                    "reason": "toc_cell_object_unsupported", "raw_cell": copy.deepcopy(cell)})
                continue
            origin = evidence(cell, "literal")["source"]
            snapshot_source = {key: copy.deepcopy(value) for key, value in origin.items() if key not in {"text_span", "cell_text_span"}}
            self.result["source_cells"].append({"source": snapshot_source, "text": cell.get("text", "") if isinstance(cell.get("text", ""), str) else "",
                "row_span": cell.get("row_span", 1), "col_span": cell.get("col_span", 1),
                "native_declarations": copy.deepcopy(cell.get("native_attributes", {}))})
            self.atom(literal(cell), origin, "literal")
            if (not located(cell) or counts.get((cell.get("row"), cell.get("col")), 0) != 1
                    or cell.get("service_grid_scope_state") in {"unknown", "geometry_only_unclassified"}
                    or not isinstance(cell.get("native_attributes", {}), dict)
                    or not isinstance(cell.get("text", ""), str)):
                unknown.append(origin)
                self.result["unresolved"].append({"text": literal(cell), "source": origin,
                    "reason": "toc_cell_position_or_scope_unavailable", "raw_cell": copy.deepcopy(cell)})
                continue
            valid.append(cell)
        cells = valid
        if not cells:
            if unknown and (self.active or native_index):
                self.result["matched"] = True
                self.handled(source)
                self.issue("toc_cell_position_or_scope_unavailable", source, category="software_unsupported",
                           affected_data_sources=unknown)
            return
        rows = sorted({cell["row"] for cell in cells})
        headers = [cell for cell in cells if cell.get("is_column_header") or cell.get("column_header")
                   or cell.get("native_attributes", {}).get("role") == "columnheader"
                   or cell.get("native_attributes", {}).get("scope") in {"col", "colgroup"}]
        first = [cell for cell in cells if cell["row"] == rows[0]]
        split_header = {}
        if native_index and self.active and len(first) == 2 and sum(not literal(cell) for cell in first) == 1:
            header = next(cell for cell in first if literal(cell))
            pieces = lines(header, 'column_header')
            if len(pieces) > 1 and _PAGE_LABEL.fullmatch(pieces[0]['text']) and all(
                    _PAGE_VALUE.fullmatch(piece['text']) for piece in pieces[1:]):
                split_header = pieces[0]
                headers = list({id(cell): cell for cell in [*headers, *first]}.values())
        if any(_PAGE_LABEL.fullmatch(literal(cell)) for cell in first) and any(_TITLE_LABEL.fullmatch(literal(cell)) for cell in first):
            headers = list({id(cell): cell for cell in [*headers, *first]}.values())
        elif (self.active or native_index) and sum(bool(_PAGE_LABEL.fullmatch(literal(cell))) for cell in first) == 1 and all(
                not literal(cell) or _PAGE_LABEL.fullmatch(literal(cell)) for cell in first):
            headers = list({id(cell): cell for cell in [*headers, *first]}.values())
        page_headers = [cell for cell in headers if _PAGE_LABEL.fullmatch(literal(cell))
                        or split_header and evidence(cell, 'column_header')['source'].get('cell') == split_header['source']['cell']]
        title_headers = [cell for cell in headers if _TITLE_LABEL.fullmatch(literal(cell)) and not _PARENT_LABEL.fullmatch(literal(cell))]
        if not title_headers:
            title_headers = [cell for cell in headers if _TITLE_LABEL.fullmatch(literal(cell))]
        declared = len(page_headers) == len(title_headers) == 1
        if not declared and not self.active and not native_index:
            self.result["unresolved"].append({"text": "\n".join(literal(cell) for cell in cells),
                "source": copy.deepcopy(source), "reason": "toc_context_unproven",
                "literal_sources": [evidence(cell, "unresolved")["source"] for cell in cells]})
            return
        self.result["matched"] = True
        self.handled(source)
        if unknown:
            self.issue("toc_cell_position_or_scope_unavailable", source, category="software_unsupported",
                       affected_data_sources=unknown)
        if not declared and not unknown and self._framed_cells(cells, evidence):
            return
        if candidate and not declared and not unknown and self._section_leader_cells(cells, evidence):
            return
        page_header = page_headers[0] if len(page_headers) == 1 else None
        if page_header:
            page_col = page_header["col"]
        else:
            columns = {cell["col"] for cell in cells}
            possible = [col for col in columns if any(literal(cell) for cell in cells if cell["col"] == col)
                        and all(not literal(cell) or _PAGE_VALUE.fullmatch(literal(cell)) for cell in cells if cell["col"] == col)]
            if len(possible) != 1:
                self.issue("toc_page_and_title_axes_unproven", source, affected_data_sources=[evidence(cell, "unresolved")["source"] for cell in cells])
                return
            page_col = possible[0]
        if (not declared and not unknown and (native_index or self.directory_evidence)
                and self.outlined_cells(cells, page_col, source, evidence)):
            return
        if len(title_headers) == 1:
            title_col = title_headers[0]["col"]
        else:
            other = {cell["col"] for cell in cells} - {page_col}
            if len(other) != 1:
                self.issue("toc_title_axis_unproven", source)
                return
            title_col = next(iter(other))
        parent_headers = [cell for cell in headers if cell["col"] not in {title_col, page_col} and _PARENT_LABEL.fullmatch(literal(cell))]
        schema_headers = [cell for cell in [*title_headers, *parent_headers] if literal(cell) not in {"Contents", "目录", "目錄"}]
        for header in schema_headers:
            origin = evidence(header, "schema")["source"]
            self.result["text_atoms"] = [atom for atom in self.result["text_atoms"] if atom["source"] != origin]
            self.control(literal(header), origin, "explicit_toc_title_parent_schema")
        header_rows = {cell["row"] for cell in headers}
        references_by_row = {}
        for cell in cells:
            declaration = cell.get("native_attributes", {}).get("headers", "")
            references = declaration.split() if isinstance(declaration, str) else declaration
            if not references:
                continue
            references_by_row.setdefault(cell["row"], []).append((cell, list(references)))
        referenced_rows = set(references_by_row)
        for row, declared in references_by_row.items():
            affected = [item for item in cells if item["row"] == row or row in header_rows and item["row"] not in header_rows]
            self.issue("toc_explicit_header_reference_interpretation_unsupported", evidence(declared[0][0], "unresolved")["source"],
                       category="software_unsupported", affected_data_sources=[evidence(item, "unresolved")["source"] for item in affected],
                       header_ids=list(dict.fromkeys(reference for _, targets in declared for reference in targets)),
                       raw_references=[{"source": evidence(cell, "unresolved")["source"], "declarations": copy.deepcopy(cell.get("native_attributes", {}))}
                                       for cell, _ in declared])
        if referenced_rows & header_rows:
            referenced_rows.update(rows)
        indentation = {}
        if native_index and not split_header and not parent_headers and not unknown and not referenced_rows and not any(
                c.get('row_section') or c.get('native_attributes', {}).get('scope') == 'rowgroup' for c in cells):
            titles = sorted((c for c in cells if c['col'] == title_col and c['row'] not in header_rows
                             and c.get('row_span', 1) == c.get('col_span', 1) == 1 and literal(c)),
                            key=lambda c: c['row'])
            indentation = self.indented_cells(titles, source.get('page'), evidence)
        groups = []
        added = []
        page_label = split_header or (evidence(page_header, "column_header") if page_header else self.page_declaration)
        for row in rows:
            if row in header_rows or row in referenced_rows:
                continue
            band = [cell for cell in cells if cell["row"] == row]
            explicit_group = [cell for cell in band if cell.get("row_section") or cell.get("native_attributes", {}).get("scope") == "rowgroup"]
            if explicit_group:
                groups = [{"title": literal(cell), "source": evidence(cell, "row_group")["source"], "role": "explicit_rowgroup"}
                          for cell in explicit_group if literal(cell)]
                continue
            title = [cell for cell in band if cell["col"] == title_col]
            page = [cell for cell in band if cell["col"] == page_col]
            if len(title) != 1 or len(page) != 1 or title[0].get("col_span", 1) != 1 or not literal(title[0]):
                for cell in band:
                    self.result["unresolved"].append({"text": literal(cell), "source": evidence(cell, "unresolved")["source"], "reason": "toc_row_binding_unproven"})
                continue
            parents = [*copy.deepcopy(self.groups), *groups, *indentation.get(row, ())]
            for header in parent_headers:
                values = [cell for cell in band if cell["col"] == header["col"]]
                if len(values) == 1 and literal(values[0]):
                    parents.append({"title": literal(values[0]), "source": evidence(values[0], "parent_value")["source"], "role": "explicit_parent_column"})
            pair = [(evidence(title[0], "toc_title"), evidence(page[0], "page_reference"))]
            if split_header and native_index:
                labels, pages = lines(title[0], 'toc_title'), lines(page[0], 'page_reference')
                # A line-for-line label and page band is local to this grid row.
                # An uneven band provides no new pairing.
                pair = list(zip(labels, pages, strict=True)) if len(labels) == len(pages) and all(
                    _PAGE_VALUE.fullmatch(p['text']) for p in pages) else []
                if not pair:
                    self.issue('toc_overlapping_cell_lines_unpaired', evidence(title[0], 'toc_title')['source'],
                               affected_data_sources=[evidence(page[0], 'page_reference')['source']])
            for title_token, page_token in pair:
                entry = self.entry(title_token['text'], page_token['text'], title_token, page_token,
                               parents=parents, explicit_root=False,
                               attribute_source=page_label['source'] if page_label else None,
                               attribute_text=page_label['text'] if page_label else None,
                               root_evidence=[{"kind": "flat_title_page_schema", "source": copy.deepcopy(source),
                                   "title_header": evidence(title_headers[0], "title_header") if title_headers else None,
                                   "page_header": ({**split_header, 'role': 'page_header'} if split_header else
                                                   evidence(page_header, "page_header") if page_header else copy.deepcopy(self.page_declaration)),
                                   "directory_evidence": copy.deepcopy(self.directory_evidence), "native_document_index": native_index}]
                                   if not parents and not parent_headers and (declared or native_index or self.directory_evidence) else [])
                added.append(entry)
        if page_label:
            self.aliases(page_label["text"], page_label["source"], added)

    def index_directory_groups(self, blocks):
        """Prove equal-level group headings from their own directory and adjacent numbered rows."""
        # A saved Markdown stream and separately typed native blocks expose
        # the same physical headings and lines. Table/media boundaries stop it.
        events = []
        for block, source in blocks:
            kind = block.get('kind', 'text')
            text = block.get('text') or ''
            if kind in _FURNITURE:
                continue
            if kind in _MEDIA | {'table', 'document_boundary', 'new_document'} or block.get('document_start') or block.get('cells'):
                events.append(('barrier', '', None, source))
                continue
            offset = 0
            for raw in self._entry_lines(text, numbered=True):
                line = raw.rstrip('\r\n')
                start = offset
                offset += len(raw)
                if not line.strip():
                    continue
                heading = _HEADING.fullmatch(line) if block.get('text_format') == 'markdown' else None
                native = kind in {'heading','section_header','title','paragraph_title','document_index','toc'} and '\n' not in text.strip()
                level = len(heading[1]) if heading else block.get('heading_level') or block.get('level')
                origin = _origin(source, start, start + len(line))
                events.append(('heading' if heading or native else 'line',
                               heading[2] if heading else line.strip(), level, origin))
        for root, (kind, title, level, directory) in enumerate(events):
            if kind != 'heading' or not isinstance(level, int) or not _TOC_TITLE.fullmatch(title):
                continue
            pos = root + 1
            candidates = []
            repeated = {}
            while pos < len(events):
                tag, text, depth, origin = events[pos]
                plain_label = (tag == 'line' and candidates and text[:1].isupper()
                    and re.fullmatch(r"[A-Za-z][A-Za-z &’'-]{0,80}", text) and len(text.split()) <= 8)
                if (tag != 'heading' or depth != level) and not plain_label or _TOC_TITLE.fullmatch(text):
                    break
                pos += 1
                hits = []
                while pos < len(events) and events[pos][0] == 'line':
                    if hits and events[pos][1] == title:
                        following = pos
                        while (following < len(events) and events[following][0] == 'line'
                               and (events[following][1] == title or re.fullmatch(r'\d{1,4}', events[following][1]))):
                            following += 1
                        next_parts = self._parts(events[following][1], numbered_title=True) if following < len(events) and events[following][0] == 'line' else None
                        if next_parts and next_parts['basis'] == hits[-1][0]['basis'] == 'numbered_title_page':
                            for _, label, _, original in events[pos:following]:
                                repeated[original.get('block'), original['path'], original['text_span'][0]] = label
                            pos = following
                    parts = self._parts(events[pos][1], numbered_title=True)
                    if not parts or parts['basis'] not in {'page_first_under_own_directory_role','numbered_title_page',
                                                          'printed_toc_alignment_separator'}:
                        break
                    if (re.match(r'(?:million|billion|units?|USD|RMB|percent|people|years?)\b|[%％]|(?:万元|亿元|百万元|年度)', parts['title'], re.I)
                            and not re.fullmatch(r'Units?(?: [A-Z][a-zA-Z-]+)+', parts['title'])):
                        break
                    hits.append((parts, events[pos][3]))
                    pos += 1
                if not hits or len(hits) < 2 and (plain_label or not self._parts(text, numbered_title=True)):
                    break
                if len({r[0]['title'] for r in hits}) != len(hits):
                    break
                candidates.append((text, origin, hits))
            if len(candidates) < 2:
                continue
            # A printed chapter/item sequence or a padded page column distinguishes
            # these directories from lines of arbitrary integers under peer headings.
            if not any(p['basis'] == 'numbered_title_page' or re.fullmatch(r'0\d+', p['page'])
                       for _, _, children in candidates for p, _ in children):
                continue
            self.repeated_directory_labels.update(repeated)
            for text, origin, children in candidates:
                self.directory_groups[origin.get('block'), origin['path'], origin['text_span'][0]] = {
                    'directory_source': directory, 'group_heading': text,
                    'child_sources': [source for _, source in children]}

    def blocks(self, blocks: list[dict[str, Any]], *, infer_index=False, native_containers=()) -> None:
        blocks = copy.deepcopy(blocks)
        list_stack = []
        list_span = None
        for block in blocks:
            if block.get("public_syntax_kind") != "item":
                list_stack, list_span = [], None
                continue
            span = block.get("public_list_span")
            if span != list_span:
                list_stack = []
            list_span = span
            declared_parents = block.get("public_list_parents", [])
            depth = len(declared_parents)
            list_stack = list_stack[:depth]
            if block.get("public_has_children"):
                block["kind"] = "toc_group"
            if depth and len(list_stack) == depth and not block.get("parent_id"):
                parent = list_stack[-1]
                printed = str(parent.get("text", ""))
                declared = str(declared_parents[-1])
                parent_parts, declared_parts = self._parts(printed), self._parts(declared)
                # Actual AST position supplies the object; compare labels only,
                # never use a parent entry's asserted page value for identity.
                if (parent_parts["title"] if parent_parts else printed) == (declared_parts["title"] if declared_parts else declared):
                    block["parent_id"] = parent["id"]
                    block["_toc_parent_role"] = "public_markdown_list_parent"
            list_stack.append(block)

        def block_source(block, index):
            return {**copy.deepcopy(self.source), "path": block.get("native_path", block.get("id", self.source.get("path"))),
                    "position": index, "native_sequence": copy.deepcopy(block.get("native_sequence")),
                    **copy.deepcopy(block.get("source", {})), "block": block.get("id")}

        by_id = {block.get("id"): block for block in blocks}
        sources = {block.get("id"): block_source(block, index) for index, block in enumerate(blocks)}
        title_streams = {}
        for container in native_containers:
            if container.get('label') != 'index':
                continue
            members = [by_id.get(ident) for ident in container.get('native_children', ())]
            if len(members) < 2 or any(not member or member.get('parent_id') != container.get('id')
                    or member.get('kind') not in {'text', 'item', 'list_item'} or member.get('cells')
                    or not member.get('text', '').strip() or '\n' in member['text'] or self._parts(member['text'])
                    for member in members):
                continue
            origins = [sources[member['id']] for member in members]
            if (len({origin.get('page') for origin in origins}) == 1 and
                    [origin['position'] for origin in origins] == list(range(origins[0]['position'], origins[0]['position']+len(origins)))):
                title_streams[origins[0]['position']] = (container, members)
        inferred, indentation = self._printed_indexes(blocks, sources) if infer_index else ({}, {})
        self.input_block_ids = set(by_id)
        self.index_directory_groups((b, sources[b.get('id')]) for b in blocks)
        for block in blocks:
            if isinstance(block.get("text"), str):
                self.result["source_fragments"].append({"source": copy.deepcopy(sources[block.get("id")]), "text": block["text"]})
        parents: dict[str, set[str]] = {}
        for block in blocks:
            if block.get("parent_id"):
                parents.setdefault(block["id"], set()).add(block["parent_id"])
            for child in block.get("native_children", []):
                parents.setdefault(child, set()).add(block["id"])
        own_captions = {}
        for block in blocks:
            if block.get("cells") is None:
                continue
            container = block.get("native_table_container", block.get("parent_id"))
            refs = block.get("native_references", {}).get("captions", [])
            matching = [caption for caption in blocks if caption.get("kind") == "table_caption"
                        and _PAGE_LABEL.fullmatch(caption.get("text", "").strip())
                        and (caption.get("id") in refs or container and caption.get("parent_id") == container)]
            if len(matching) == 1:
                caption = matching[0]
                own_captions[block["id"]] = {"text": caption["text"].strip(), "source": sources[caption["id"]]}
        owned_caption_ids = {item["source"]["block"] for item in own_captions.values()}
        parsed_blocks = {}

        def native_parents(ident, seen):
            if ident in seen:
                self.issue("toc_native_parent_cycle", sources[ident])
                self.parent_resolution["unknown"] = True
                return [], True
            paths = []
            for parent_id in parents.get(ident, set()):
                parent = by_id.get(parent_id)
                if parent is None:
                    # Adapter-declared structural containers are not TOC
                    # entry parents. Explicit navigation parent references are.
                    node = by_id.get(ident, {})
                    body_reference = isinstance(parent_id, str) and re.fullmatch(r"#/(?:documents/\d+/document/)?body", parent_id)
                    structural_role = node.get("native_parent_role", node.get("native_parent_kind")) in {
                        "body", "document_body", "document_root", "page_header", "page_footer", "page_furniture"}
                    if node.get("native_parent") == parent_id and (body_reference or structural_role):
                        continue
                    self.parent_resolution["unknown"] = True
                    self.issue("toc_parent_reference_target_unavailable", sources[ident], target=parent_id)
                    continue
                literal = visible_text(parent.get("text", ""), parent.get("text_format", "plain")).strip()
                if _directory({**parent, "text": literal, "source": sources[parent_id]}):
                    self.parent_resolution["root_evidence"].append({"kind": "explicit_directory_parent_reference",
                        "source": copy.deepcopy(sources[parent_id]), "child_source": copy.deepcopy(sources[ident])})
                    paths.append([])
                    continue
                prefix, _ = native_parents(parent_id, seen | {ident})
                evidence = None
                parent_role = by_id.get(ident, {}).get("_toc_parent_role", "explicit_native_parent_reference")
                if parent_id in parsed_blocks and len(parsed_blocks[parent_id]) == 1:
                    entry = parsed_blocks[parent_id][0]
                    evidence = {"title": entry["title"], "source": entry["title_evidence"]["source"],
                                "role": parent_role, "native_parent": parent_id}
                elif parent.get("kind") in {"toc_entry", "toc_group"}:
                    parts = self._parts(parent.get("text", ""))
                    if parts:
                        evidence = {"title": parts["title"], "source": _origin(sources[parent_id], *parts["title_span"]),
                                    "role": parent_role, "native_parent": parent_id}
                    elif parent.get("kind") == "toc_group" and literal:
                        evidence = {"title": literal, "source": sources[parent_id], "role": parent_role, "native_parent": parent_id}
                    else:
                        self.issue("declared_toc_parent_entry_unread", sources[parent_id], category="software_unsupported")
                elif literal and (parent.get("kind") == "toc_group" or heading_evidence(parent)["role"] == "heading"):
                    evidence = {"title": literal, "source": sources[parent_id], "role": "explicit_native_parent_reference", "native_parent": parent_id}
                elif not prefix:
                    self.parent_resolution["unknown"] = True
                    self.issue("toc_parent_role_interpretation_unsupported", sources[parent_id], category="software_unsupported", layers=["L", "B"])
                paths.append([*prefix, evidence] if evidence else prefix)
            distinct = []
            for path in paths:
                if path not in distinct:
                    distinct.append(path)
            if len(distinct) > 1:
                self.issue("toc_conflicting_native_parent_paths", sources[ident], paths=copy.deepcopy(distinct))
                self.parent_resolution["unknown"] = True
                return [], True
            return (distinct[0], True) if distinct else ([], False)

        title_only = set()
        for position, block in enumerate(blocks):
            source = sources[block.get("id")]
            kind = block.get("kind", "text")
            if position in title_streams:
                container, members = title_streams[position]
                self.index_members(container, members, sources, blocks[position - 1] if position else None)
                title_only.update(member['id'] for member in members)
            if block.get('id') in title_only:
                continue
            if position in inferred and not self.active:
                declaration = inferred[position]
                self.active, self.groups, self.page_declaration = True, [], None
                self.root_level = block.get("heading_level", block.get("level"))
                self.directory(declaration["text"], declaration["source"])
                self.directory_evidence[0]["printed_page_slots"] = declaration["printed_page_slots"]
                self.atom(declaration["text"], declaration["source"], "toc_heading")
                continue
            if kind in _MEDIA or kind in {"document_boundary", "new_document"} or block.get("document_start"):
                if block.get("text"):
                    self.atom(visible_text(block["text"], block.get("text_format", "plain")), source, "boundary_literal")
                self.active, self.groups, self.page_declaration = False, [], None
                continue
            if kind in _FURNITURE:
                self.atom(block.get("text", ""), source, "page_furniture")
                continue
            region = block.get("native_directory_region")
            if (kind == "content" and isinstance(region, dict) and region.get("kind") == "document_index"
                    and region.get("label") == kind and isinstance(block.get("native_path"), str)
                    and region.get("source") == block["native_path"] + "/block_label"
                    and region.get("text_source") == block["native_path"] + "/block_content"):
                # A native directory label scopes this one physical region. It is
                # not a printed heading and cannot authorize a following list.
                state = self.active, self.root_level, self.groups, self.page_declaration, self.directory_evidence, self.parent_resolution
                declaration = {"kind": "document_index", "text": kind, "role": "native_directory_region",
                               "source": {**copy.deepcopy(source), "native_path": region["source"]}}
                self.directory_evidence = [*self.directory_evidence, declaration] if self.active else [declaration]
                if not self.active:
                    self.root_level, self.groups, self.page_declaration = None, [], None
                if not self.groups and position:
                    prior = blocks[position - 1]
                    label = (prior.get("text") or "").strip()
                    if (prior.get("kind") in {"heading", "title", "paragraph_title", "section_header"}
                            and prior.get("page") == block.get("page") and re.fullmatch(r'[\u3400-\u9fff]{2,12}', label)):
                        entries = [self._parts(line.strip(), numbered_title=True) for line in block["text"].splitlines() if line.strip()]
                        prefix = re.compile(re.escape(label) + _OUTLINE_DIGITS + r'[ \t\u3000]')
                        if len(entries) >= 2 and all(item and prefix.match(item["title"]) for item in entries[:2]):
                            self.groups = [{"title": label, "source": copy.deepcopy(sources[prior["id"]]),
                                            "role": "printed_group_with_numbered_members"}]
                self.active = True
                self.parent_resolution = {"unknown": False, "root_evidence": []}
                self.result["matched"] = True
                self.text(block["text"], source, representation=block.get("text_format", "plain"), native_directory=True)
                self.active, self.root_level, self.groups, self.page_declaration, self.directory_evidence, self.parent_resolution = state
                continue
            if block.get("cells") is not None:
                declarations = []
                if block.get("id") in own_captions:
                    self.page_declaration = own_captions[block["id"]]
                    declarations.append(copy.deepcopy(self.page_declaration))
                if block["cells"] and "<table" in block.get("text", "").lower():
                    prior_active = self.active
                    if kind in {"document_index", "toc"}:
                        self.active = True
                    self.text(block["text"], source, representation=block.get("text_format", "html"), native_cells_present=True)
                    if kind in {"document_index", "toc"} and not prior_active and not self.directory_evidence:
                        self.active = prior_active
                    if self.page_declaration:
                        declarations.append(copy.deepcopy(self.page_declaration))
                first = len(self.result["entries"])
                if block["cells"]:
                    self.cells(block["cells"], source, native_index=kind in {"document_index", "toc"}, candidate=infer_index)
                elif block.get("text"):
                    self.text(block["text"], source, representation=block.get("text_format", "plain"))
                if block.get("id") in self.result["handled_block_ids"] and block.get("id") in own_captions:
                    self.handled(own_captions[block["id"]]["source"])
                for declaration in declarations:
                    self.aliases(declaration["text"], declaration["source"], self.result["entries"][first:])
                self.page_declaration = None
            elif block.get("id") in owned_caption_ids:
                self.atom(block.get("text", ""), source, "attribute")
            else:
                previous_groups = self.groups
                previous_active = self.active
                previous_resolution = self.parent_resolution
                self.parent_resolution = {"unknown": False, "root_evidence": []}
                navigation = kind == "toc_entry" or self.active and (kind == "toc_group" or self._parts(block.get("text", "")) is not None)
                actual_parents, has_explicit = native_parents(block.get("id"), frozenset()) if navigation else ([], False)
                if self.active and not self.groups and not has_explicit and (owner := indentation.get(block["id"])):
                    if len(entries := parsed_blocks.get(owner, [])) == 1:
                        parent, = entries
                        actual_parents = [{"title": parent["title"], "source": parent["title_evidence"]["source"],
                                           "role": "same_page_indented_directory_group"}]
                        has_explicit = True
                if has_explicit:
                    self.groups = actual_parents
                if kind == "toc_entry":
                    self.active = True
                first = len(self.result["entries"])
                self.text(block.get("text", ""), source, kind=kind, representation=block.get("text_format", "plain"),
                          level=block.get("heading_level", block.get("level")))
                if has_explicit:
                    self.groups = previous_groups
                if kind == "toc_entry" and not previous_active:
                    self.active = False
                if len(self.result["entries"]) > first:
                    parsed_blocks[block.get("id")] = self.result["entries"][first:]
                self.parent_resolution = previous_resolution

    def index_members(self, container, members, sources, preceding):
        """Read title and page separately in the provider's own index leaves."""
        active, chapters = [], []
        index_origin = {'path': container['native_path'], 'block': container['id']}
        declarations = [self._parts(member['text'], numbered_title=True) for member in members]
        # Multiple numbered entries establish the terminal page convention.
        # Four-digit years can be part of a title even in an actual index.
        slots = [part if part and part['basis'] == 'numbered_title_page'
                 and not re.fullmatch(r'(?:19|20)\d{2}', part['page']) else None for part in declarations]
        paginated = sum(part is not None for part in slots) >= 2
        if not paginated:
            slots = [None] * len(slots)
        saved_directory = self.directory_evidence
        declared_group = None
        if paginated:
            self.directory_evidence = [*(saved_directory if self.active else []),
                {'kind': 'document_index', 'text': 'index', 'source': index_origin}]
            if preceding and preceding.get('kind') in {'heading', 'title', 'paragraph_title', 'section_header'}:
                source = sources[preceding['id']]
                label = preceding.get('text', '').strip()
                prefix = re.compile(re.escape(label) + _OUTLINE_DIGITS + r'[ \t\u3000]')
                if (source.get('page') == sources[members[0]['id']].get('page')
                        and re.fullmatch(r'[\u3400-\u9fff]{2,12}', label)
                        and sum(bool(part and prefix.match(part['title'])) for part in slots) >= 2):
                    declared_group = {'title': label, 'source': source, 'role': 'printed_group_with_numbered_members'}
        for member, part in zip(members, slots, strict=True):
            raw = member['text']
            start = len(raw) - len(raw.lstrip())
            depth = len(raw[:start].expandtabs(4))
            while active and active[-1][0] >= depth:
                active.pop()
            source = sources[member['id']]
            title = part['title'] if part else raw.strip()
            origin = _origin(source, *(part['title_span'] if part else [start, len(raw.rstrip())]))
            self.atom(title, origin, 'toc_title')
            self.handled(origin)
            chapter_level = None
            if chapter := _OUTLINE_CHAPTER.match(title) if paginated else None:
                chapter_level = {'篇': 0, '章': 1, '节': 2, '節': 2}[chapter[1]]
                chapters = [(level, parent) for level, parent in chapters if level < chapter_level]
            elif not _OUTLINE_ITEM.match(title):
                chapters.clear()
            parents = [parent for _, parent in (active or chapters)]
            if declared_group and prefix.match(title):
                parents.insert(0, declared_group)
            title_evidence = {'text': title, 'source': origin, 'role': 'toc_title'}
            if part:
                page = part['page']
                page_source = _origin(source, *part['page_span'])
                self.atom(page, page_source, 'page_reference')
                entry = self.entry(title, page, title_evidence, {'text': page, 'source': page_source, 'role': 'page_reference'},
                                   parents=parents, explicit_root=False,
                                   root_evidence=[{'kind': 'native_index_printed_page_slots', 'source': index_origin}])
                entry['index_source'] = index_origin
            else:
                entry = {'id': member['id'] + ':printed_title', 'title': title, 'page': None, 'source': origin,
                    'title_evidence': title_evidence, 'page_evidence': None,
                    'parentage': 'explicit', 'parent_evidence': parents, 'parent_path': [p['title'] for p in parents],
                    'root_evidence': [{'kind': 'native_index_titles_without_page', 'source': index_origin}] if not parents else [],
                    'directory_evidence': copy.deepcopy(self.directory_evidence) if self.active or paginated else [],
                    'index_source': index_origin}
                self.result['title_only_entries'].append(entry)
            owner = {'title': title, 'source': origin, 'role': 'native_index_printed_indent', 'indent': depth}
            active.append((depth, owner))
            if chapter_level is not None:
                chapters.append((chapter_level, {**owner, 'role': 'printed_chapter_ordinal'}))
        self.directory_evidence = saved_directory
        self.result['matched'] = True

    def _printed_indexes(self, blocks, sources):
        """A titled series of page slots can itself establish a navigation range."""
        from .context_evidence import native_rectangle

        headings, parents = {}, {}
        for index, block in enumerate(blocks[:-1]):
            text = block.get("text", "")
            role = heading_evidence(block)
            heading = visible_text(text, block.get("text_format", "plain")).strip()
            if not heading or _TOC_TITLE.fullmatch(heading) or role["role"] != "heading" or len(heading) > 100:
                continue
            source = sources[block["id"]]
            page, slots, regions = source.get("page"), [], []
            for candidate in blocks[index + 1:]:
                own = sources[candidate["id"]]
                if (own.get("page") == page and candidate.get("kind") in {"list", "list_container"}
                        and not candidate.get("text") and candidate.get("cells") is None and slots):
                    continue
                if (own.get("page") != page or candidate.get("cells") is not None
                        or candidate.get("kind") not in {"text", "item", "list_item"}):
                    break
                local = []
                offset = 0
                for line in candidate.get("text", "").splitlines(keepends=True):
                    raw = line.rstrip("\r\n")
                    parts = self._parts(raw) if raw.strip() else None
                    if (parts and parts["basis"] == "page_first_under_own_directory_role"
                            and re.fullmatch(r"\d{1,4}", parts["page"])
                            and not _DAY_MONTH_PREFIX.match(raw)
                            and 3 <= len(parts["title"]) <= 90 and not re.search(r"[。.!?！？;；]", parts["title"])):
                        local.append(_origin(own, offset, offset + len(raw)))
                    elif raw.strip():
                        local.clear()
                        break
                    offset += len(line)
                if not local:
                    break
                slots.extend(local)
                if len(local) == 1:
                    regions.append(candidate)
            if len(slots) < 5:
                continue
            # Keep the title's original character span, including when the
            # primary region itself carries printed Markdown syntax.
            begin = text.find(heading)
            if begin < 0:
                continue
            headings[index] = {"text": heading, "source": _origin(source, begin, begin + len(heading)),
                               "printed_page_slots": slots}
            if len(regions) != len(slots):
                continue
            boxes = [native_rectangle(region, page) for region in regions]
            systems = {(region.get("coordinate_system"), region.get("parent_id")) for region in regions}
            if len(systems) != 1 or not all(boxes):
                continue
            if any(previous[3] > current[1] for previous, current in zip(boxes, boxes[1:])):
                continue
            base = min(box[0] for box in boxes)
            tolerance = min(box[3] - box[1] for box in boxes) / 2
            root, children = None, []
            for region, box in zip(regions, boxes, strict=True):
                if box[0] - base <= tolerance:
                    if root and len(children) >= 2:
                        parents.update({child: root for child in children})
                    root, children = region["id"], []
                else:
                    children.append(region["id"])
            if root and len(children) >= 2:
                parents.update({child: root for child in children})
        return headings, parents


def navigation_title_key(title, parents):
    """Typographic identity for a printed entry, independent of its page value."""
    from .source_spans import identity_text

    def printed(text):
        text = identity_text(text)
        if text.count('"') and not text.count('"') % 2:
            text = re.sub(r'(?<=[\u3400-\u9fff])\s+(?="[\u3400-\u9fff])|(?<=[\u3400-\u9fff]")\s+(?=[\u3400-\u9fff])', '', text)
        return text

    return printed(title), tuple(printed(p) for p in parents) if parents is not None else None


def project_toc_text(result: dict[str, Any]) -> dict[str, Any]:
    """Project only consumed sources, with finite aliases of printed labels.

    Logical ``fact.attribute`` is never a text source. Every alias must use
    the exact printed origin and an independently present candidate page slot.
    """
    from .text_projection import _alias, _key, _literal, _projection
    from .text_projection import _origin as text_origin

    projection = _projection()
    projection["complete"] = bool(result.get("text_projection_complete"))
    handled = set(result.get("handled_block_ids", []))

    def consumed(source):
        return source.get("block") is None or source.get("block") in handled

    def base_key(source):
        return _key({key: value for key, value in source.items() if key not in {"text_span", "cell_text_span"}})

    snapshots = {}
    for field in ("source_cells", "source_fragments"):
        projection[field] = [copy.deepcopy(item) for item in result.get(field, []) if consumed(item["source"])]
        for item in projection[field]:
            snapshots.setdefault(base_key(item["source"]), []).append(item)
    projection["controls"] = [copy.deepcopy(item) for item in result.get("controls", []) if consumed(item["source"])]
    entries = {entry["id"]: entry for entry in result.get("entries", [])}

    def block(reason, source):
        projection["complete"] = False
        projection["blockers"].append({"reason": reason, "source": copy.deepcopy(source)})

    for atom in result.get("text_atoms", []):
        source = atom["source"]
        if not consumed(source):
            continue
        origin = None
        for snapshot in snapshots.get(base_key(source), []):
            raw = snapshot["text"]
            span = source.get("cell_text_span", source.get("text_span"))
            offset = (snapshot["source"].get("text_span") or [0])[0]
            begin, end = (span[0] - offset, span[1] - offset) if span is not None else (0, len(raw))
            if not 0 <= begin <= end <= len(raw):
                continue
            if raw[begin:end] == atom["text"]:
                origin = text_origin(atom["text"], atom["role"], source)
                break
            relative = raw[begin:end].find(atom["text"])
            if relative >= 0:
                lo, hi = begin + relative, begin + relative + len(atom["text"])
                prefix, suffix = raw[begin:lo], raw[hi:end]
                if re.fullmatch(r"[\s*_`~]*", prefix + suffix):
                    adjusted = copy.deepcopy(source)
                    adjusted["cell_text_span" if "cell_text_span" in source else "text_span"] = [offset + lo, offset + hi]
                    origin = text_origin(atom["text"], atom["role"], adjusted)
                    for a, b in ((begin, lo), (hi, end)):
                        if a < b:
                            syntax_source = copy.deepcopy(source)
                            syntax_source["cell_text_span" if "cell_text_span" in source else "text_span"] = [offset + a, offset + b]
                            projection["controls"].append({"text": raw[a:b], "source": syntax_source,
                                                           "reason": "explicit_markdown_inline_syntax"})
                    break
        if origin is None:
            block("toc_text_origin_not_proven_by_original_snapshot", source)
            continue
        aliases = atom.get("aliases", [])
        if not aliases:
            _literal(projection, origin)
            continue
        seen = set()
        for alias in aliases:
            entry = entries.get(alias.get("entry_id"))
            if (alias.get("text") != atom["text"] or alias.get("origin") != source or entry is None
                    or alias.get("data_source") != entry["page_evidence"]["source"] or alias["entry_id"] in seen):
                block("toc_header_alias_not_proven_by_own_origin_and_page_object", source)
                continue
            seen.add(alias["entry_id"])
            obj = {"id": "data:" + _key(alias["data_source"]), "source": copy.deepcopy(alias["data_source"])}
            _alias(projection, origin, obj)
    return projection


def read_toc(*, text: str | None = None, blocks: list[dict[str, Any]] | None = None,
             cells: list[dict[str, Any]] | None = None, source: dict[str, Any], context: tuple | list = (),
             text_format: str = "markdown", infer_index: bool = False, native_containers=()) -> dict[str, Any]:
    """Read exactly one saved representation; no expected/filename role hints."""
    if sum(value is not None for value in (text, blocks, cells)) != 1:
        raise ValueError("provide exactly one of text, blocks or cells")
    reader = _Reader(source, context)
    if text is not None:
        reader.result["source_fragments"].append({"source": copy.deepcopy(source), "text": text})
        reader.text(text, source, representation=text_format)
    elif cells is not None:
        reader.cells(cells, source)
    else:
        reader.blocks(blocks, infer_index=infer_index, native_containers=native_containers)
    result = reader.result
    result["recognized"] = result["matched"]
    result["complete"] = bool(result["matched"] and not result["blockers"])
    result["consumed_spans"] = [{**copy.deepcopy(atom), "role": atom.get("role", "control")} for atom in [*result["text_atoms"], *result["controls"]]]
    return result
