"""Common L/B parameters, component arithmetic and evidence settlement."""

from dataclasses import asdict, dataclass
from math import fsum, isfinite


@dataclass(frozen=True)
class ScoringParameters:
    """Weights address a responsibility's features, never a pipeline or document."""

    weights: tuple[tuple[str, str, float], ...] = (
        ("field_binding", "row_label", 1.0),
        ("field_binding", "subject", 1.0),
        ("field_binding", "column", 1.0),
        ("document_scope", "ancestor", 1.0),
        ("record_scope", "column", 1.0),
        ("compound_fact", "fact", 1.0),
        ("located_prose", "character_similarity", 1.0),
        ("located_prose", "term_f1", 1.0),
    )
    label_similarity: float = 0.80
    structural_text_similarity: float = 0.48
    short_text_similarity: float = 0.75
    short_label_length: int = 12
    nominal_anchor_length: int = 35
    measured_statement_similarity: float = 0.93
    conflicting_statement_similarity: float = 0.90
    interpretation_sentence_similarity: float = 0.45

    def __post_init__(self):
        keys = [(rule, feature) for rule, feature, _ in self.weights]
        if len(set(keys)) != len(keys) or any(not isfinite(w) or w <= 0 for _, _, w in self.weights):
            raise ValueError("scoring weights must be unique, finite and positive")
        if any(not 0 < value <= 1 for name, value in asdict(self).items() if name.endswith("similarity")):
            raise ValueError("similarity thresholds must be in (0, 1]")
        if min(self.short_label_length, self.nominal_anchor_length) < 1:
            raise ValueError("scoring label lengths must be positive")

    def weight(self, rule, feature):
        return next((weight for kind, name, weight in self.weights if (kind, name) == (rule, feature)), 1.0)

    def manifest(self):
        return {**asdict(self), "weights": [{"rule": r, "feature": f, "weight": w} for r, f, w in self.weights]}


DEFAULT_PARAMETERS = ScoringParameters()


def component(feature, expected, actual, credit, *, sources=None):
    result = {"feature": feature, "expected": expected, "actual": actual, "credit": float(credit)}
    if sources:
        result["sources"] = sources
    return result


def calculation(parameters, rule, checks, *, reducer="weighted_mean"):
    parts = [dict(check, weight=parameters.weight(rule, check["feature"])) for check in checks]
    if not parts:
        raise ValueError(f"{rule} has no applicable scoring features")
    return {"rule": rule, "reducer": reducer, "components": parts}


def compound_calculation(parameters, facts, *, sources=None):
    return calculation(parameters, "compound_fact", [
        component("fact", item["expected"], item.get("actual"), item["credit"],
                  sources=item.get("source", sources)) for item in facts
    ])


def calculate(evidence):
    parts = evidence["components"]
    if not parts or any(not 0 <= item["credit"] <= 1 or
                        not isfinite(item["weight"]) or item["weight"] <= 0 for item in parts):
        raise ValueError("invalid scoring feature")
    reducer = evidence["reducer"]
    if reducer == "all":
        return float(all(item["credit"] == 1 for item in parts))
    if reducer == "common_support":
        return min(item["credit"] for item in parts)
    if reducer != "weighted_mean":
        raise ValueError(f"unknown reducer: {reducer}")
    denominator = fsum(item["weight"] for item in parts)
    return fsum(item["weight"] * item["credit"] for item in parts) / denominator


def result(credit, actual, reason, state=None, *, evidence=None):
    return {"credit": float(credit), "actual": actual, "reason": reason,
            "state": state or ("supported" if credit == 1 else "partial" if credit else "missing"),
            "outcome": "correct" if credit == 1 else "partial" if credit else "incorrect",
            **({"calculation": evidence} if evidence is not None else {})}


def assessed(evidence, actual, reason, state=None):
    return result(calculate(evidence), actual, reason, state, evidence=evidence)


def common_evidence(alternatives, *, agreement, ambiguity, contradictory_values=False):
    """Evaluate common support at candidate positions chosen independently of the answer."""
    if len(alternatives) == 1:
        return alternatives[0]
    actual = [entry for option in alternatives for entry in option["actual"]]
    contributions = [component("position", "same required fact or relation", i, option["credit"])
                     for i, option in enumerate(alternatives)]
    evidence = calculation(DEFAULT_PARAMETERS, "candidate_positions", contributions, reducer="common_support")
    if contradictory_values:
        evidence["components"].append(component("consistent_value", "one consistent value", "conflict", 0) | {"weight": 1.0})
        return assessed(evidence, actual, "incompatible_values_of_same_fact", "conflict") | {"alternatives": alternatives}
    credits = {option["credit"] for option in alternatives}
    reasons = {option["reason"] for option in alternatives}
    reason = ambiguity if len(credits) > 1 else next(iter(reasons)) if not max(credits) and len(reasons) == 1 else agreement
    state = ("ambiguous" if len(credits) > 1 else
             "conflict" if all(option["state"] == "conflict" for option in alternatives) else None)
    return assessed(evidence, actual, reason, state) | {"alternatives": alternatives}


def settle(row, comparison, parameters):
    """Store one reproducible score for the whole fixed Expected responsibility."""
    if "calculation" not in comparison:
        facts = comparison.get("facts")
        if facts and all("expected" in fact and "credit" in fact for fact in facts):
            evidence = compound_calculation(parameters, facts, sources=comparison["actual"])
        else:
            required = row["expected"]
            if isinstance(required, dict):
                required = required.get("text", required.get("value", required.get("type", row["role"])))
            evidence = calculation(parameters, row["role"], [
                component(comparison["reason"], required, comparison["actual"], comparison["credit"]),
            ])
        comparison = {**comparison, "calculation": evidence}
    credit = calculate(comparison["calculation"])
    if abs(credit - comparison["credit"]) > 1e-12:
        raise ValueError(f"inconsistent score calculation for {row['id']}")
    return {**row, **comparison, "outcome": "correct" if credit == 1 else "partial" if credit else "incorrect"}
