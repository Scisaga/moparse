"""One unknown prefixed sequence cannot masquerade as an opaque field."""

import pytest

from moparse_eval.expected_readback import markdown_observation
from moparse_eval.three_layer import compile_markdown, read_candidate


def graphs(body):
    markdown = "Name:Anchor\n\n" + body
    required = compile_markdown(markdown, sample_id="invented-prefixed-sequence")
    actual = read_candidate(markdown_observation(markdown, sample_id="invented-prefixed-sequence",
                                               pipeline="P07", pages=[1]))
    return required, actual




@pytest.mark.parametrize("body,wanted", [
    ("Date and time: 9:00\n\nLocation: https://example.invalid/notice?id=2028",
     [("Date and time", "9:00"), ("Location", "https://example.invalid/notice?id=2028")]),
])
def test_a_semicolon_inside_one_legitimate_value_and_metadata_are_not_prefixed_sequences(body, wanted):
    for graph in graphs(body):
        assert graph["blockers"] == [] and graph.get("pending_requirements", []) == []
        assert [(fact["attribute"], fact["value"]) for fact in graph["business"]] == [("Name", "Anchor"), *wanted]


def test_narrative_enumeration_does_not_gain_an_uninterpreted_opaque_business_vote():
    for graph in graphs("Narrative: Alpha; Beta"):
        assert [(fact["attribute"], fact["value"]) for fact in graph["business"]] == [("Name", "Anchor")]
        assert any("B" in item.get("layers", []) for item in graph["blockers"])
        assert "Alpha; Beta" in " ".join(item["text"] for item in graph["text"])
        assert not any(item.get("reason", "").startswith("field_sequence_") for item in graph["blockers"])
