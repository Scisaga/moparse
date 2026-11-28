"""Independent oracles from the second three-layer implementation audit.

These are invented text and native blocks. They require no source material,
inference, images, PDFs, or reference writes. Unsupported text restatement
may explicitly block publication; a known representation artifact may not
publish as a lower candidate grade.
"""

from __future__ import annotations

from moparse_eval.three_layer import compile_markdown


def _requirements(text):
    return compile_markdown(text, sample_id="audit")




def _require_equal_text(score):
    assert score["publishable"] is True, score["blockers"]
    assert score["layers"]["T"]["complete"] is True
    assert score["layers"]["T"]["score"] == 100












def test_monetary_unit_qualifies_the_metric_and_does_not_leak_to_another_record():
    requirements = _requirements("Name: Delta; Revenue: 17; Unit: 万元\n\nName: Echo; Headcount: 5")
    facts = requirements["business"]
    assert len(facts) == 4
    assert {(f["subject"], f["attribute"], f["value"]) for f in facts} == {
        ("", "Name", "Delta"), ("Delta", "Revenue", "17"),
        ("", "Name", "Echo"), ("Echo", "Headcount", "5"),
    }
    assert {f["value"]: f["qualifiers"] for f in facts if f["attribute"] == "Name"} == {"Delta": {}, "Echo": {}}
    assert next(f for f in facts if f["attribute"] == "Revenue")["qualifiers"] == {"unit": "万元"}
    assert next(f for f in facts if f["attribute"] == "Headcount")["qualifiers"] == {}


def test_monetary_record_unit_does_not_turn_headcount_into_an_amount():
    requirements = _requirements("Name: Delta; Revenue: 17; Headcount: 5; Unit: 万元")
    facts = requirements["business"]
    assert len(facts) == 3
    assert {(f["subject"], f["attribute"], f["value"]) for f in facts} == {
        ("", "Name", "Delta"), ("Delta", "Revenue", "17"), ("Delta", "Headcount", "5")}
    assert next(f for f in facts if f["attribute"] == "Name")["qualifiers"] == {}
    assert next(f for f in facts if f["attribute"] == "Revenue")["qualifiers"] == {"unit": "万元"}
    assert next(f for f in facts if f["attribute"] == "Headcount")["qualifiers"] == {}
