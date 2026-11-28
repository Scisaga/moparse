"""Independently authored semantic oracles for the three-layer measurement.

The literal answers, roles and required counts below were fixed before the
compiler implementation. No expected result is obtained from its own output.
These are software probes over invented text, not corpus review or grades.
"""


import pytest

from moparse_eval.three_layer import (
    compile_expected,
    compile_markdown,
    read_candidate,
    read_candidate_markdown,
)

SERIALIZATIONS = {
    "flat": "- Name: Delta\n- Revenue: 17\n- Profit: 5\n",
    "nested": "- Name: Delta\n  - Revenue: 17\n  - Profit: 5\n",
    "paragraph": "Name: Delta; Revenue: 17; Profit: 5\n",
    "horizontal": "| Name | Revenue | Profit |\n|---|---|---|\n| Delta | 17 | 5 |\n",
    "vertical": "| Attribute | Value |\n|---|---|\n| Name | Delta |\n| Revenue | 17 |\n| Profit | 5 |\n",
}




def layer_outcomes(result, layer):
    return [row for row in result["outcomes"] if row["layer"] == layer]


def business_projection(requirements):
    # The projection is deliberately small: a representation must not change
    # which information is independently required, or its business role.
    return sorted((item["attribute"], item["value"], item["role"])
                  for item in requirements["business"])


@pytest.mark.parametrize("reference", SERIALIZATIONS.values(), ids=SERIALIZATIONS)
def test_business_target_roles_counts_and_sources_are_representation_invariant(reference):
    compiled = compile_markdown(reference)
    assert business_projection(compiled) == [
        ("Name", "Delta", "identity"),
        ("Profit", "5", "metric"),
        ("Revenue", "17", "metric"),
    ]
    assert len(compiled["business"]) == 3
    for item in compiled["business"]:
        assert item["source"], item
        assert item["qualifiers"] == {}, item








UNITS = [
    "Unit: 万元\n\n- Revenue: 17\n",
    "| Revenue (万元) |\n|---|\n| 17 |\n",
    "Revenue: 17; Unit: 万元\n",
    "- Revenue: 17万元\n",
]


@pytest.mark.parametrize("reference", UNITS)
def test_unit_placement_is_a_qualifier_and_never_a_second_business_requirement(reference):
    compiled = compile_markdown(reference)
    assert len(compiled["business"]) == 1
    item = compiled["business"][0]
    assert item["attribute"] == "Revenue"
    assert item["value"] == "17"
    assert item["role"] == "metric"
    assert item["qualifiers"]["unit"] == "万元"
    assert item["source"]
























def test_candidate_reader_cannot_receive_a_reference_answer_argument():
    with pytest.raises(TypeError):
        read_candidate_markdown("Revenue: 18\n", expected="Revenue: 17\n")
    with pytest.raises(TypeError):
        read_candidate({"sample_id": "synthetic", "pages": []}, expected={"business": []})






def test_existing_selected_expected_entry_point_keeps_the_same_input_boundary(tmp_path):
    from moparse_eval.expected_readback import read_expected
    from moparse_eval.packaging import write_json

    doc = tmp_path / "expected" / "invented"
    doc.mkdir(parents=True)
    (doc / "expected.md").write_text("# Results 2027\n\nUnit: 万元\n\n- Revenue: 17\n")
    write_json(doc / "manifest.json", {
        "markdown": {"path": "expected.md"},
        "source_map": {"entries": [
            {"source_pages": [1], "markdown_lines": [1, 3]},
            {"source_pages": [2], "markdown_lines": [5, 5]},
        ]},
    })
    expected = read_expected({"id": "synthetic", "document_id": "invented", "source_pages": [2]}, doc.parent)
    compiled = compile_expected(expected)
    assert len(compiled["business"]) == 1
    assert "unit" not in compiled["business"][0]["qualifiers"]
    assert "period" not in compiled["business"][0]["qualifiers"]
    assert compiled["blockers"]




















DIRECTORY = "## Contents\n\n- North\n  - Summary: 3\n- South\n  - Summary: 8\n"




GROUPED_MATRIX = ("- North\n  - Name: Delta\n    - Revenue: 17\n"
                  "- South\n  - Name: Delta\n    - Revenue: 29\n")
