"""Independent saved-format contracts using five distinct native schemas.

These fixtures are invented content in the saved SDK field shapes. They test
readback only: no inference, PDFs, reference contents, or image inspection.
Pipeline-label fairness is deliberately a different test from format coverage.
"""

from __future__ import annotations

import copy
import inspect

import pytest

from moparse_eval.native_readback import read_native_relations
from moparse_eval.saved_native import read_saved_native
from moparse_eval.three_layer import read_candidate


def _observation(pipeline):
    return {
        "sample_id": "invented-format", "pipeline": pipeline, "status": "completed",
        "pages": [{"page": 1, "blocks": [], "width": 100, "height": 100}],
        "relations": [], "timing": {"processing_seconds": 4.125},
        "resources": {"preserved_original": True},
    }


def _docling():
    names = [("Name", 0, 0), ("Revenue", 0, 1), ("Profit", 0, 2),
             ("Delta", 1, 0), ("17", 1, 1), ("5", 1, 2)]
    table = {
        "self_ref": "#/tables/0", "label": "table", "parent": {"$ref": "#/body"},
        "prov": [{"page_no": 1}],
        "data": {"num_rows": 2, "num_cols": 3, "table_cells": [
            {"text": text, "start_row_offset_idx": row, "end_row_offset_idx": row + 1,
             "start_col_offset_idx": col, "end_col_offset_idx": col + 1,
             "row_span": 1, "col_span": 1, "column_header": row == 0,
             "row_header": False}
            for text, row, col in names
        ]},
    }
    document = {"body": {"self_ref": "#/body", "children": [{"$ref": "#/tables/0"}]},
                "tables": [table], "texts": [], "pages": {"1": {"size": {"width": 100, "height": 100}}}}
    return {"documents": [{"document": document}], "pages": [
        {"page": 1, "branch": "docling", "raw": {"native_document": "#/documents/0"}}
    ]}


def _paddle():
    return {"pages": [{"page": 1, "branch": "paddle", "raw": {"res": {
        "parsing_res_list": [{
            "block_label": "table", "block_id": 3, "block_order": 7,
            "block_content": '<table><thead><tr><th scope="col" id="n">Name</th>'
                '<th scope="col" id="r">Revenue</th><th scope="col" id="p">Profit</th>'
                '</tr></thead><tbody><tr><td headers="n">Delta</td>'
                '<td headers="r">17</td><td headers="p">5</td></tr></tbody></table>',
        }],
    }}}]}


def _glm():
    return {"pages": [{"page": 1, "branch": "glm", "raw": {
        "json_result": [[{"index": 9, "label": "table", "content":
            "| Name | Revenue | Profit |\n| --- | --- | --- |\n| Delta | 17 | 5 |\n"}]],
        "raw_json_result": [[{"index": 9, "label": "table", "content":
            "| Name | Revenue | Profit |\n| --- | --- | --- |\n| Delta | 999 | 999 |\n"}]],
    }}]}


def _mineru():
    return {"pages": [{"page": 1, "branch": "mineru", "raw": {"page_idx": 0, "blocks": [
        {"type": "table", "index": 8, "content": [
            {"type": "table_caption", "content": [{"type": "text", "content": "Results"}]},
            {"type": "table_body", "content": '<table><tr><th scope="col">Name</th>'
                '<th scope="col">Revenue</th><th scope="col">Profit</th></tr>'
                '<tr><td>Delta</td><td>17</td><td>5</td></tr></table>'},
        ], "markdown": "DO NOT READ THIS DISPLAY VIEW AS THE SOURCE TABLE"},
    ]}}]}


def _visual():
    return {"pages": [{"page": 1, "branch": "visual", "raw": [
        {"type": "title", "content": "Results", "bbox": [0, 0, 1, .1], "angle": 0},
        {"type": "table", "content":
            "| Name | Revenue | Profit |\n| --- | --- | --- |\n| Delta | 17 | 5 |\n",
         "bbox": [0, .1, 1, .9], "angle": 0},
        {"type": "image", "content": None, "bbox": [0, .9, 1, 1], "angle": 0},
    ]}]}


@pytest.fixture(params=[("P01", _docling), ("P03", _paddle), ("P05", _glm),
                         ("P07", _mineru), ("P08", _visual)],
                ids=["docling-reference-graph", "paddle-res-regions", "glm-primary-region-pages",
                     "docvortex-typed-container-spans", "visual-content-block-list"])
def native_case(request):
    pipeline, builder = request.param
    return _observation(pipeline), builder()


def test_five_distinct_saved_schemas_keep_text_roles_and_actual_source_paths(native_case):
    original, native = native_case
    before = copy.deepcopy((original, native))
    read = read_saved_native(native, original)
    assert (original, native) == before
    tables = [block for page in read["pages"] for block in page["blocks"] if block.get("cells")]
    assert len(tables) == 1
    table = tables[0]
    assert [cell["text"] for cell in table["cells"]] == ["Name", "Revenue", "Profit", "Delta", "17", "5"]
    assert [(cell["row"], cell["col"]) for cell in table["cells"]] == [
        (0, 0), (0, 1), (0, 2), (1, 0), (1, 1), (1, 2)]
    assert [cell.get("is_column_header", False) for cell in table["cells"]] == [True] * 3 + [False] * 3
    assert len({cell["id"] for cell in table["cells"]}) == 6
    assert all(cell["native_path"].startswith("#/") for cell in table["cells"])
    assert all(cell["parent_id"] == table["id"] for cell in table["cells"])
    assert read["timing"] == {"processing_seconds": 4.125}
    assert read["resources"] == {"preserved_original": True}
    assert read["native_reading"]["audit_views_used_as_answers"] is False






def test_format_entry_never_accepts_expected_or_selects_a_better_audit_value():
    assert tuple(inspect.signature(read_saved_native).parameters) == ("native", "observation")
    observation = _observation("P05")
    result = read_saved_native(_glm(), observation)
    block = result["pages"][0]["blocks"][0]
    assert block["source_view"] == "json_result"
    assert block["native_path"] == "#/pages/0/raw/json_result/0/0"
    assert [c["text"] for c in block["cells"]][-2:] == ["17", "5"]
    assert "999" not in block["text"]


def test_typed_container_does_not_replace_native_table_with_display_export():
    result = read_saved_native(_mineru(), _observation("P07"))
    blocks = result["pages"][0]["blocks"]
    assert [block["kind"] for block in blocks] == ["table_caption", "table_body"]
    assert blocks[0]["text"] == "Results"
    assert blocks[1]["native_path"] == "#/pages/0/raw/blocks/0/content/1"
    assert blocks[1]["native_table_container"] == "#/pages/0/raw/blocks/0"
    assert result["native_containers"][0]["native_children"] == [
        "#/pages/0/raw/blocks/0/content/0", "#/pages/0/raw/blocks/0/content/1"]


def test_visual_title_role_has_no_invented_level_and_null_image_keeps_neighbors():
    original, native = _observation("P08"), _visual()
    result = read_saved_native(native, original)
    result, _ = read_native_relations(result, native)
    blocks = result["pages"][0]["blocks"]
    assert [block["kind"] for block in blocks] == ["title", "table", "image"]
    assert blocks[0]["text"] == "Results" and "level" not in blocks[0]
    assert blocks[2]["text"] == "" and blocks[2]["native_path"] == "#/pages/0/raw/2"
    assert not any(edge["type"] == "heading_of" for edge in result["relations"])




def test_paddle_aria_roles_are_retained_as_source_metadata():
    native = _paddle()
    native["pages"][0]["raw"]["res"]["parsing_res_list"][0]["block_content"] = (
        '<table><tr><td role="columnheader" id="r">Revenue</td></tr>'
        '<tr><td role="cell" headers="r">17</td></tr></table>')
    cells = read_saved_native(native, _observation("P03"))["pages"][0]["blocks"][0]["cells"]
    assert len(cells) == 2
    assert cells[0]["native_attributes"] == {"role": "columnheader", "id": "r"}
    assert cells[1]["native_attributes"] == {"role": "cell", "headers": "r"}
    assert cells[0]["is_column_header"] is True
    assert cells[0]["native_header_declarations"] == ["role:columnheader"]
    evidence = read_candidate(read_saved_native(native, _observation("P03")))
    assert evidence["blockers"] == []
    assert len(evidence["business"]) == 1
    assert (evidence["business"][0]["attribute"], evidence["business"][0]["value"]) == ("Revenue", "17")




def test_first_td_row_is_not_turned_into_headers_without_a_declaration():
    native = _paddle()
    native["pages"][0]["raw"]["res"]["parsing_res_list"][0]["block_content"] = (
        "<table><tr><td>Status</td><td>Ready</td></tr><tr><td>Blocked</td><td>No</td></tr></table>")
    read = read_saved_native(native, _observation("P03"))
    cells = read["pages"][0]["blocks"][0]["cells"]
    assert len(cells) == 4
    assert all(not c.get("is_column_header") and not c.get("is_row_header") for c in cells)
    evidence = read_candidate(read)
    assert evidence["business"] == []
    assert [b["reason"] for b in evidence["blockers"]] == ["matrix_data_roles_unproven"]


def test_malformed_visual_sibling_does_not_hide_valid_business_text():
    native = {"pages": [{"page": 1, "branch": "visual", "raw": [
        {"type": "text", "content": "Name: Delta; Revenue: 17; Profit: 5"},
        42,
        {"type": "text", "content": "No dividend was approved."},
    ]}]}
    blocks = read_saved_native(native, _observation("P08"))["pages"][0]["blocks"]
    assert len(blocks) == 3
    assert blocks[0]["text"] == "Name: Delta; Revenue: 17; Profit: 5"
    assert blocks[1]["read_error_category"] == "candidate_native_structure"
    assert blocks[2]["text"] == "No dividend was approved."


@pytest.mark.parametrize(("marker", "item_text", "original", "enumerated", "accepted"),
    [("10.2.3", "The supplier must notify the carrier.", "10.2.3 The supplier must notify the carrier.", True, True),
     ("2.04", "签订运输合约。", "2.04\u3000签订运输合约。", True, True),
     ("10.2.3", "The carrier pays 15.", "10.2.4 The carrier pays 15.", True, False),
     ("10.2.3", "The carrier pays 15.", "10.2.3 The carrier pays 17.", True, False),
     ("10.2.3", "The carrier pays 15.", "10.2.3The carrier pays 15.", True, False),
     ("10.2.3", "The carrier pays 15.", "10.2.3 The carrier pays 15.", False, False),
     ("1.", "The carrier pays 15.", "1. The carrier pays 15.", True, False),
     ("10.2", "10.2 The carrier pays 15.", "10.2 The carrier pays 15.", True, False)])
def test_saved_docling_clause_number_resolves_to_one_original_field(marker, item_text, original, enumerated, accepted):
    native = _docling()
    doc = native["documents"][0]["document"]
    complete = {"self_ref": "#/texts/0", "parent": {"$ref": "#/body"}, "label": "list_item",
                "text": item_text, "orig": original, "marker": marker, "enumerated": enumerated,
                "children": [], "prov": [{"page_no": 1}]}
    doc["texts"] = [complete]
    doc["body"]["children"].append({"$ref": "#/texts/0"})
    snapshot = copy.deepcopy(native)
    candidate = read_saved_native(native, _observation("native-shape"))
    assert native == snapshot
    block, = [b for b in candidate["pages"][0]["blocks"] if b["kind"] == "list_item"]
    assert block["text"] == (original if accepted else item_text)
    assert ("printed_list_marker" in block) == accepted
    compiled = read_candidate(candidate)
    syntax, = [s for s in compiled["syntax"] if s["source"].get("block") == block["id"]]
    assert syntax["text"] == block["text"] and syntax["kind"] == "list_item"
    if accepted:
        proof = syntax["source"]["printed_list_marker"]
        assert syntax["source"]["native_text_path"] == proof["text_path"] == block["native_path"] + "/orig"
        assert proof["marker_path"] == block["native_path"] + "/marker" and proof["body_path"] == block["native_path"] + "/text"
        assert original[slice(*proof["marker_span"])] == marker
        assert original[slice(*proof["body_span"])] == item_text




@pytest.mark.parametrize("native_label", ["content", "text"])
def test_native_directory_scope_preserves_source_pages_and_ends_at_its_own_block(native_label):
    rows = ["第一章 采购 11", "一、设备许可 12", "二、登记 13", "第二章 交付 17", "一、设备许可 23"]
    raw = {"pages": [{"page": 1, "branch": "paddle", "raw": {"res": {"parsing_res_list": [
        {"block_label": "paragraph_title", "block_content": "操作手册"},
        {"block_label": native_label, "block_content": "\n".join(rows)},
        {"block_label": "text", "block_content": "31 普通正文"},
    ]}}}]}
    actual = read_saved_native(raw, _observation("independent-name"))
    region = actual["pages"][0]["blocks"][1]
    def entries(observation):
        return read_candidate(observation).get("toc_evidence", {}).get("entries", [])
    found = entries(actual)
    if native_label == "text":
        assert not found and "native_directory_region" not in region
        return
    assert region["native_directory_region"]["source"] == region["native_path"] + "/block_label"
    assert [(r["title"], r["page"], r["parent_path"]) for r in found] == [
        ("第一章 采购", "11", []), ("一、设备许可", "12", ["第一章 采购"]), ("二、登记", "13", ["第一章 采购"]),
        ("第二章 交付", "17", []), ("一、设备许可", "23", ["第二章 交付"])]
    for row in found:
        proof, = [v for v in row["directory_evidence"] if v.get("role") == "native_directory_region"]
        assert proof["source"]["native_path"] == region["native_path"] + "/block_label"
        for key in ("title", "page"):
            src = row[key + "_evidence"]["source"]
            assert src["block"] == region["id"]
            assert region["text"][slice(*src["text_span"])] == row[key]
    wrong = copy.deepcopy(actual)
    wrong["pages"][0]["blocks"][1]["native_directory_region"]["source"] = region["native_path"] + "/block_content"
    assert not entries(wrong)


def test_a_printed_group_only_owns_its_own_numbered_directory_members():
    native = {"pages": [{"page": 1, "branch": "paddle", "raw": {"parsing_res_list": [
        {"block_label": "paragraph_title", "block_content": "指南"},
        {"block_label": "content", "block_content": "指南一 工具 5\n指南二 包装 7\n附表 十年汇总 9\n指南三 型号 11"},
    ]}}]}
    result = read_candidate(read_saved_native(native, _observation("source-grammar")))
    entries = result["toc_evidence"]["entries"]
    assert [r["parent_path"] for r in entries] == [["指南"], ["指南"], []]
    assert [r["page"] for r in entries] == ["5", "7", "11"]
    assert all(r["parent_evidence"][0]["source"]["block"].endswith("/0") for r in entries[:2])


@pytest.mark.parametrize(("body", "pages"), [
    ("库存 .... -03 -\n交付 .... -12 -", ["03", "12"]),
    ("库存 .... -03\n交付 .... -12", []),
    ("库存 .... -03 -\n交付 .... —12 —", []),
    ("库存 .... -03 -", []),
])
def test_directory_page_frames_keep_literal_digits_and_require_two_distinct_slots(body, pages):
    region = {"block_label": "content", "block_content": body}
    raw = {"pages":[{"page":1,"branch":"paddle","raw":{"parsing_res_list":[region]}}]}
    result = read_candidate(read_saved_native(raw, _observation("independent")))
    entries = result.get("toc_evidence", {}).get("entries", [])
    assert [e["page"] for e in entries] == pages
    for entry in entries:
        page = entry["page_evidence"]
        proof = page["frame"]
        assert body[slice(*page["source"]["text_span"])] == entry["page"]
        assert body[slice(*proof["open"]["text_span"])] == body[slice(*proof["close"]["text_span"])] == proof["glyph"]
        assert page["source"]["local_lines"] and proof["other_printed_slot"]["text_span"] != page["source"]["text_span"]
