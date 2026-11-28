"""Printed Description is a field scope, not one opaque metric answer."""

from copy import deepcopy

import pytest

from moparse_eval.requirement_graph import compile_requirement_graph, validate_requirement_graph


def _expected(text):
    return {"sample_id": "invented-description-body", "document_id": "invented-document", "source_pages": [1],
            "standard": "expected_only", "scope": [{"lines": [1, 1], "pages": [1],
                "declared_source_pages": [1], "outside_source_pages": []}],
            "targets": [{"id": "printed:1", "kind": "text", "text": text, "raw_text": text, "raw": text,
                         "reference": {"path": "<invented-description-body>", "lines": [1, 1]}, "cells": [],
                         "parents": [], "has_children": False, "context": [], "selected_heading_context": [],
                         "outside_selection_context": [], "pages": [1], "heading_level": None}]}


def _business(graph):
    nodes = {node["id"]: node for node in graph["nodes"]}
    return [nodes[ident] for ident in graph["projections"]["B"]]




@pytest.mark.parametrize("text,attribute,value,role", [
    ("Location: https://example.test/A2028?time=9:00", "Location", "https://example.test/A2028?time=9:00", "metric"),
    ("Date and time: 2028-05-07 9:00", "Date and time", "2028-05-07 9:00", "metric"),
    ("Name: Delta A. Kappa; Holdings Ltd.", "Name", "Delta A. Kappa; Holdings Ltd.", "identity"),
])
def test_metadata_value_punctuation_remains_inside_its_legal_field(text, attribute, value, role):
    graph = compile_requirement_graph(_expected(text))
    [fact] = _business(graph)
    assert (fact["attribute"], fact["value"], fact["role"]) == (attribute, value, role)
    assert fact["qualifiers"] == {}
    source = fact["value_source"]["text_span"]
    assert text[slice(*source)] == value
    assert graph["semantic_complete"] is True and not graph["unresolved"]


@pytest.mark.parametrize("layer", ["B", "L"])
def test_source_completeness_detects_a_synchronized_omission_while_all_text_stays(layer):
    text = "Description: Lumen owns Kappa. Lumen acquires Sigma."
    expected = _expected(text)
    graph = compile_requirement_graph(expected)
    assert len(_business(graph)) == 2 and graph["semantic_complete"] is True
    by_id = {node["id"]: node for node in graph["nodes"]}
    original_text = deepcopy([by_id[ident] for ident in graph["projections"]["T"]])
    if layer == "B":
        [removed] = [fact for fact in _business(graph) if fact["attribute"] == "acquire"]
        # Preserve the stored node and every relation: the attack removes its
        # required vote, not a node that would leave a trivial dangling edge.
    else:
        [removed] = [edge for edge in graph["relations"] if edge["type"] == "field_binding"
                     and edge["right"]["attribute"] == "acquire"]
        graph["relations"].remove(removed)
    graph["projections"][layer].remove(removed["id"])
    remaining = graph["projections"][layer][0]
    for row in graph["dispositions"]:
        disposition = row["layers"][layer]
        if removed["id"] in disposition["requirements"]:
            disposition["requirements"].remove(removed["id"])
            if not disposition["requirements"]:
                # Even a nonempty synchronized declaration must not borrow a
                # first-statement requirement to cover the second statement.
                disposition["requirements"] = [remaining]
    assert [by_id[ident] for ident in graph["projections"]["T"]] == original_text
    with pytest.raises(ValueError):
        validate_requirement_graph(graph)
    with pytest.raises(ValueError):
        validate_requirement_graph(graph, expected=expected)
