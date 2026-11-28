"""Re-read saved SDK objects from their declared branches without answer input."""

from __future__ import annotations

import copy
import re
from typing import Any

from .adapters import READERS, NativeReadError
from .native_readback import _native_object


def _read_printed_list_markers(blocks, native):
    """Read a hierarchical number only when the SDK printed it on this exact list item."""
    for block in blocks:
        if block.get("kind") != "list_item":
            continue
        pointer = block.get("native_path")
        item = _native_object(native, pointer)
        if not item or item.get("label") != "list_item" or item.get("enumerated") is not True:
            continue
        marker, body, original = (item.get(k) for k in ("marker", "text", "orig"))
        if (not isinstance(marker, str) or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)+[.)]?", marker)
                or not isinstance(original, str) or not isinstance(body, str) or not body
                or block.get("text") != body or not original.startswith(marker) or not original.endswith(body)):
            continue
        offset = len(original) - len(body)
        if not original[len(marker):offset].isspace():
            continue
        block["text"] = original
        block["printed_list_marker"] = {
            "marker": marker, "marker_path": pointer + "/marker", "text_path": pointer + "/orig",
            "body_path": pointer + "/text", "marker_span": [0, len(marker)], "body_span": [offset, len(original)],
        }


def read_saved_native(native: dict[str, Any], observation: dict[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(observation)
    result["pages"], result["native_containers"] = [], []
    original_pages = {page.get("page"): page for page in observation.get("pages", [])}
    emitted: set[str] = set()
    for index, page in enumerate(native.get("pages", [])):
        number, branch, raw = page["page"], page["branch"], page["raw"]
        if branch not in READERS:
            raise ValueError(f"saved branch has no faithful reader: {branch}")
        pointer = f"#/pages/{index}/raw"
        if branch == "docling":
            pointer = raw["native_document"]
            raw = _native_object(native, pointer)
            if raw is None:
                raise ValueError("declared Docling document is missing from saved native object")
        prior = original_pages.get(number, {})
        dimensions = {"width": prior.get("width"), "height": prior.get("height"), "unit": "pixel"}
        try:
            blocks = READERS[branch](raw, number, pointer, emitted=emitted,
                containers=result["native_containers"], page_dimensions=dimensions)
        except NativeReadError as error:
            # Producer-malformed objects retain their original failure and
            # denominator; software exceptions must stop publication.
            blocks = [{"id": pointer, "native_path": pointer, "kind": "unknown", "text": "",
                       "read_error": str(error), "read_error_category": "candidate_native_structure"}]
        if branch == "docling":
            _read_printed_list_markers(blocks, native)
        if branch == "paddle":
            for block in blocks:
                if block.get("kind") == "content":
                    region_path = block["native_path"]
                    region = _native_object(native, region_path)
                    if region and region.get("block_label") == "content" and region.get("block_content") == block.get("text"):
                        block["native_directory_region"] = {"kind": "document_index", "label": "content",
                                                            "source": region_path + "/block_label",
                                                            "text_source": region_path + "/block_content"}
        if any(block.get("read_error_category") == "engineering_failure" for block in blocks):
            raise ValueError("native SDK reader failed; repair before scoring")
        result["pages"].append({**{k: v for k, v in prior.items() if k != "blocks"},
                                "page": number, "branch": branch, "blocks": blocks})
    returned = {page["page"] for page in result["pages"]}
    result["pages"].extend({**page, "blocks": []} for number, page in original_pages.items() if number not in returned)
    result["pages"].sort(key=lambda page: page.get("page") or 0)
    result["native_reading"] = {"source": "saved_native_json", "audit_views_used_as_answers": False,
                                "declared_branches": sorted({p["branch"] for p in native.get("pages", [])})}
    return result
