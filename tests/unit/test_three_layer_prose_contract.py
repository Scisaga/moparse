"""Independent public-entry prose identities, fragments, and SDK-reference oracles."""


import pytest

from moparse_eval.saved_native import read_saved_native
from moparse_eval.three_layer import compile_markdown, read_candidate_markdown

PAY = "The board shall pay 17 credits only if approved by 4 directors."
NOTICE = "The clerk must publish the notice only if certified by 3 auditors."


def typed(*paragraphs, parent=None):
    blocks = [{"id": "north", "native_path": "#/north", "kind": "section_header", "heading_level": 1,
               "text": "North", "text_format": "plain"},
              {"id": "south", "native_path": "#/south", "kind": "section_header", "heading_level": 1,
               "text": "South", "text_format": "plain"}]
    blocks.extend({"id": f"prose-{i}", "native_path": f"#/prose/{i}", "kind": "text", "text": text,
                   "text_format": "plain"} for i, text in enumerate(paragraphs))
    relations = [{"type": "heading_of", "source": parent, "target": block["id"],
                  "evidence": "typed_native_reference"} for block in blocks[2:]] if parent else []
    return {"sample_id": "synthetic", "pipeline": "invented", "status": "completed",
            "pages": [{"page": 1, "blocks": blocks}], "relations": relations}


def docling(parent):
    # Body order and every printed byte stay fixed. Only the SDK parent changes.
    texts = [{"self_ref": "#/texts/0", "label": "section_header", "text": "North", "level": 1,
              "parent": {"$ref": "#/body"}, "prov": [{"page_no": 1}]},
             {"self_ref": "#/texts/1", "label": "section_header", "text": "South", "level": 1,
              "parent": {"$ref": "#/body"}, "prov": [{"page_no": 1}]},
             {"self_ref": "#/texts/2", "label": "text", "text": PAY,
              "parent": {"$ref": "#/texts/0" if parent == "north" else "#/texts/1"}, "prov": [{"page_no": 1}]}]
    document = {"body": {"self_ref": "#/body", "children": [{"$ref": item["self_ref"]} for item in texts]},
                "texts": texts, "tables": [], "pages": {"1": {"size": {"width": 100, "height": 100}}}}
    native = {"documents": [{"document": document}],
              "pages": [{"page": 1, "branch": "docling", "raw": {"native_document": "#/documents/0"}}]}
    base = {"sample_id": "synthetic", "pipeline": "invented", "status": "completed",
            "pages": [{"page": 1, "blocks": []}], "relations": []}
    return read_saved_native(native, base)


def b_rows(score):
    return [row for row in score["outcomes"] if row["layer"] == "B"]


































@pytest.mark.parametrize(('statement', 'expected'), [
    ('The series is published at 15:00 (local time) every day.', []),
    ('会议于15:00召开。', []),
    ('Read https://example.invalid/item for details.', []),
    ('Date and time: 15:00 (local time)', [('Date and time', '15:00 (local time)')]),
    ('Table 2:10', [('Table 2', '10')]),
])
def test_clock_and_url_delimiters_in_prose_and_real_fields(statement, expected):
    for view in (compile_markdown(statement), read_candidate_markdown(statement)):
        assert [(f['attribute'], f['value']) for f in view['business']] == expected




FIELDS = "# Meeting\n\nAdmission: You will need Control.\n\nRefund: You will need Account."
FIELD_HEADINGS = "# Meeting\n\n## Admission\n\nYou will need Control.\n\n## Refund\n\nYou will need Account."
NAMED_ACTIONS = "# Contracts\n\n- Name: Delta\n  - He shall pay 17 credits.\n- Name: Kappa\n  - He shall pay 5 credits."










def _docling_context_texts(texts, roots):
    document = {"body": {"self_ref": "#/body", "children": [{"$ref": f"#/texts/{i}"} for i in roots]},
                "texts": texts, "tables": [], "pages": {"1": {"size": {"width": 100, "height": 100}}}}
    native = {"documents": [{"document": document}],
              "pages": [{"page": 1, "branch": "docling", "raw": {"native_document": "#/documents/0"}}]}
    original = {"sample_id": "synthetic", "pipeline": "invented", "status": "completed",
                "pages": [{"page": 1, "blocks": []}], "relations": []}
    return read_saved_native(native, original)








def _one_docling_field(text):
    return _docling_context_texts([
        {"self_ref": "#/texts/0", "label": "section_header", "level": 1, "text": "Meeting",
         "parent": {"$ref": "#/body"}, "prov": [{"page_no": 1}]},
        {"self_ref": "#/texts/1", "label": "text", "text": text,
         "parent": {"$ref": "#/body"}, "prov": [{"page_no": 1}]},
    ], [0, 1])
