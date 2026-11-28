"""Independent bounded counterexamples for mixed-source and logical scope."""

from moparse_eval.requirement_graph import compile_requirement_graph


def _expected(text):
    target = {"id": "printed:1", "kind": "text", "text": text, "raw_text": text, "raw": text,
              "reference": {"path": "<invented-logical-scope>", "lines": [1, 1]}, "cells": [],
              "parents": [], "has_children": False, "context": [], "selected_heading_context": [],
              "outside_selection_context": [], "pages": [1], "heading_level": None}
    return {"sample_id": "invented-logical-scope", "document_id": "invented-document",
        "source_pages": [1], "standard": "expected_only", "targets": [target],
        "scope": [{"lines": [1, 1], "pages": [1], "declared_source_pages": [1], "outside_source_pages": []}]}


def _graph(text):
    return compile_requirement_graph(_expected(text))


def _facts(graph):
    nodes = {node["id"]: node for node in graph["nodes"]}
    return [nodes[ident] for ident in graph["projections"]["B"]]


def _text(graph):
    nodes = {node["id"]: node for node in graph["nodes"]}
    return "".join(nodes[ident]["text"] for ident in graph["projections"]["T"])


def test_failure_closed_contract_unresolved_negation_group_is_not_distributed_into_independent_claims():
    text = "Board shall not review and approve Report."
    # Negating a conjunction does not assert that each member is prohibited;
    # a disjunction likewise does not assert that both actors act. The current
    # finite graph grammar needs a whole-group pending requirement here.
    graph = _graph(text)
    assert graph["semantic_complete"] is False
    assert _facts(graph) == []
    assert any(item.get("text", "").rstrip(".") == text.rstrip(".")
               and {"B", "L"} <= set(item["layers"]) for item in graph["unresolved"])
    assert _text(graph) == text




def test_failure_closed_contract_one_identity_field_cannot_swallow_a_separate_known_relation():
    text = "Name: Delta; Board approves Dividend."
    graph = _graph(text)
    facts = _facts(graph)
    assert not any(fact["role"] == "identity" and "approves" in fact["value"] for fact in facts)
    if graph["semantic_complete"]:
        assert [(f["subject"], f["attribute"], f["value"], f["role"]) for f in facts] == [
            ("", "Name", "Delta", "identity"), ("Board", "approve", "Dividend", "description")]
    else:
        assert any("approves Dividend" in item.get("text", "") and {"B", "L"} <= set(item["layers"])
                   for item in graph["unresolved"])
    assert all(fragment in _text(graph) for fragment in ("Name", "Delta", "Board approves Dividend"))
