"""The single scorer for saved outputs and controlled comparisons."""

from collections import Counter
from math import fsum, isfinite

from .score_business import Answerability
from .score_document import Document
from .score_evidence import DEFAULT_PARAMETERS, calculate, calculation, component
from .score_layout import score_layout
from .score_requirements import fix_responsibilities, source_location
from .score_text import score_text

LAYERS = ("T", "L", "B")
LITE_DENOMINATORS = {"T": 1_551_149, "L": 31_585, "B": 12_861}
PROTOCOL = {
    "id": "moparse-lite-continuous-evidence/1",
    "layer_weights": {"T": 1 / 3, "L": 1 / 3, "B": 1 / 3},
    "reference": "selected_expected_only",
    "literal": "source_capacity_character_edit_distance",
    "relations": "weighted_expected_relationship_features",
    "business": "record_identity_then_atomic_facts_and_located_prose",
    "interpretations": "highest_supported_coherent_reference_reading",
}


def _input_edge(rows, declarations):
    for row in rows:
        if not row.get("source"):
            continue
        for issue in declarations:
            line = issue["source"]["lines"][0]
            if any(source.get("path") == issue["source"]["path"]
                   and source["lines"][0] <= line <= source["lines"][-1] for source in row["sources"]):
                context = issue["outside_selection"][0]
                row["input_scope"] = {
                    "source": source_location(issue["source"]),
                    "outside_source_pages": context["outside_source_pages"],
                    "status": "compared_visible_fragment_with_open_input_boundary",
                }
                if row["layer"] == "T":
                    side = 0 if context["outside_source_pages"][0] == context["declared_source_pages"][0] else 1
                    spans = [edit["expected_span"] for edit in row["edit_details"] if edit["op"] == "delete"]
                    row["input_scope"]["unassessed_boundary_characters"] = sum(
                        end - start for start, end in spans if (start == 0 if side == 0 else end == row["weight"]))


def _layer(rows, layer, denominator):
    weights = sum(row["weight"] for row in rows)
    if weights != denominator:
        raise ValueError(f"{layer} lost a fixed responsibility")
    if len({row["id"] for row in rows}) != len(rows):
        raise ValueError(f"{layer} has duplicate responsibilities")
    counts = Counter(row.get("state", row["outcome"]) for row in rows)
    if layer == "T":
        changes = Counter()
        strict = Counter()
        for row in rows:
            changes.update(row["edits"])
            strict.update(row["strict_edits"])
        errors = sum(changes.values())
        return {"numerator": max(0, denominator - errors), "denominator": denominator,
                "score": 100 * max(0, 1 - errors / denominator) if denominator else None,
                "edits": dict(changes), "strict_edits": dict(strict), "evidence_counts": dict(counts)}
    for row in rows:
        credit = row["credit"]
        if (type(credit) not in (int, float) or not isfinite(credit) or not 0 <= credit <= 1
                or abs(credit - calculate(row["calculation"])) > 1e-12):
            raise ValueError(f"invalid {layer} credit for {row['id']}")
        outcome = "correct" if credit == 1 else "partial" if credit else "incorrect"
        if row["outcome"] != outcome:
            raise ValueError(f"{layer} outcome and credit differ for {row['id']}")
    numerator = fsum(row["weight"] * row["credit"] for row in rows)
    return {"numerator": numerator, "denominator": denominator,
            "score": 100 * numerator / denominator if denominator else None,
            "credit_counts": dict(Counter(row["outcome"] for row in rows)), "evidence_counts": dict(counts)}


class ScoreReadbackError(ValueError):
    """Reading a required saved source failed before a score could be computed."""


def grade_expected(expected, observation, *, reference=None, parameters=DEFAULT_PARAMETERS):
    """The candidate observation is already an independent saved-source read."""
    reference = fix_responsibilities(expected) if reference is None else reference
    if reference["sample_id"] != observation["sample_id"]:
        raise ValueError("expected and candidate sample identities differ")
    document = Document(observation)
    software = [
        issue for issue in document.problems
        if issue.get("reason") in {"native_readback_error", "saved_observation_unreadable"}
    ]
    if software:
        raise ScoreReadbackError(f"{reference['sample_id']}: {software}")
    answers = Answerability(reference, document, parameters)
    expected_by_layer = {name: [row for row in reference["rows"] if row["layer"] == name] for name in LAYERS}
    business = expected_by_layer["B"]
    fields = {row["id"]: row for row in business if row["role"] != "source_form_assertion"}
    rows = {
        "T": score_text(expected_by_layer["T"], answers),
        "B": answers.score(business),
        "L": score_layout(expected_by_layer["L"], fields, answers),
    }
    candidate_failed = document.status in {"failed", "error"} and not document.parts
    if candidate_failed or observation.get("empty_delivered_text") and not document.parts:
        reason = "declared_candidate_failed" if candidate_failed else "empty_delivered_markdown"
        absence = {"input": observation.get("candidate_source"), "status": document.status,
                   "pages": [page.get("page") for page in observation.get("pages", ())],
                   "printed_parts": len(document.parts), "empty_delivered_text": observation.get("empty_delivered_text", False)}
        for name in ("L", "B"):
            for row in rows[name]:
                if not row["actual"] and not row["credit"]:
                    evidence = calculation(parameters, row["role"], [
                        component("delivered_expression", row["source"], None, 0),
                    ])
                    row.update(state="missing", outcome="incorrect", reason=reason, absence_check=absence,
                               calculation=evidence)
    _input_edge([row for values in rows.values() for row in values], reference["input_edges"])
    layers = {name: _layer(rows[name], name, reference["denominators"][name]) for name in LAYERS}
    complete = all(layer["score"] is not None for layer in layers.values())
    return {
        "protocol": PROTOCOL["id"], "sample_id": reference["sample_id"], "pipeline": observation.get("pipeline"),
        "document_id": reference["document_id"], "family_id": reference["family_id"], "status": document.status,
        "layers": layers, "score": fsum(layer["score"] for layer in layers.values()) / 3 if complete else None,
        "outcomes": [row for name in LAYERS for row in rows[name]],
        "input_scopes": reference["input_edges"], "software_readback": [],
        "source_diagnostics": reference["source_readback"],
        "candidate_problems": document.problems,
    }
