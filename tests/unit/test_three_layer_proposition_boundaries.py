"""Fixed public-core quantities, subject boundaries and quoted membership."""


from moparse_eval.requirement_graph import compile_requirement_graph


def _source_graph(text):
    return compile_requirement_graph({"sample_id": "invented-proposition-boundaries", "document_id": "invented-document",
        "source_pages": [1], "standard": "expected_only",
        "scope": [{"lines": [1, 1], "pages": [1], "declared_source_pages": [1], "outside_source_pages": []}],
        "targets": [{"id": "printed:1", "kind": "text", "text": text, "raw_text": text, "raw": text,
                     "reference": {"path": "<invented-proposition-boundaries>", "lines": [1, 1]}, "cells": [],
                     "parents": [], "has_children": False, "context": [], "selected_heading_context": [],
                     "outside_selection_context": [], "pages": [1], "heading_level": None}]})


def _facts(graph):
    by_id = {node["id"]: node for node in graph["nodes"]}
    return [by_id[ident] for ident in graph["projections"]["B"]]


def _unresolved(graph, text):
    assert graph["semantic_complete"] is False
    assert any(item.get("text", "").rstrip(".") == text.rstrip(".")
               and {"B", "L"} <= set(item["layers"]) for item in graph["unresolved"])
    by_id = {node["id"]: node for node in graph["nodes"]}
    assert "".join(by_id[ident]["text"] for ident in graph["projections"]["T"]) == text


def _quantity_source(graph, text, value, unit, value_span, unit_span):
    [fact] = graph["business"]
    assert (fact["subject"], fact["attribute"], fact["value"]) == ("Lumen", "hold", value)
    assert fact["qualifiers"]["unit"] == unit
    assert fact["value_source"]["text_span"] == value_span
    assert text[slice(*value_span)] == value
    sources = []
    if fact.get("qualifier_sources", {}).get("unit"):
        sources.append(fact["qualifier_sources"]["unit"])
    provenance = fact.get("qualifier_provenance", {}).get("unit", {})
    if provenance.get("source"):
        sources.append(provenance["source"])
    sources.extend(item["source"] for item in provenance.get("sources", []))
    assert sources, "the amount's unit needs actual printed provenance"
    for source in sources:
        assert source["text_span"] == unit_span
        assert text[slice(*source["text_span"])] == unit
    edges = [edge for edge in graph["relations"] if edge["type"] == "qualifier_scope"
             and edge["left"].get("type") == "unit"]
    assert len(edges) == 1, "a measurement unit has its own logical binding"
    assert edges[0]["source"]["text_span"] == unit_span
    assert (edges[0]["right"]["subject"], edges[0]["right"]["attribute"]) == ("Lumen", "hold")




def test_fronted_calendar_year_is_not_part_of_the_ownership_actor():
    text = "In 2028, Lumen owns Kappa."
    graph = _source_graph(text)
    assert not any("2028" in fact["subject"] or fact["subject"].startswith("In ") for fact in _facts(graph))
    if graph["semantic_complete"]:
        [fact] = _facts(graph)
        assert (fact["subject"], fact["attribute"], fact["value"]) == ("Lumen", "own", "Kappa")
        assert fact["qualifiers"]["period"] == "2028"
        assert fact["qualifier_sources"]["period"]["text_span"] == [3, 7]
        assert fact["subject_source"]["text_span"] == [9, 14]
    else:
        _unresolved(graph, text)


def test_infinitive_how_to_phrase_is_not_an_asserted_actor():
    text = "How to acquire Kappa."
    graph = _source_graph(text)
    assert not any(fact["subject"] == "How to" for fact in _facts(graph))
    _unresolved(graph, text)
