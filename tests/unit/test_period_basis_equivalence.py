"""Exact instant and explicitly bounded interval roles, without fiscal inference."""

import pytest

from moparse_eval.equivalence import decide_equivalence


@pytest.mark.parametrize("required,actual", [("At", "截至"), ("As of", "As at"),
    ("Year Ended", "止年度"), ("For the year ended", "Year Ended"),
    ("For the six months ended", "止六个月"), ("Six months ended", "止六個月"),
    ("Quarter ended", "For the three months ended")])
def test_only_the_same_explicit_period_role_and_duration_are_equivalent(required, actual):
    decision = decide_equivalence(required, actual, "period_basis")
    assert decision["equivalent"] is True
    assert decision["rule_id"] == "declared_period_basis_equivalence"
    assert decision["proof"]["start_inferred"] is False and decision["proof"]["fiscal_year_inferred"] is False


@pytest.mark.parametrize("required,actual", [("At", "Year ended"), ("Year ended", "Six months ended"),
    ("For the six months ended", "Quarter ended"), ("Period ended", "Year ended"),
    ("截至", "止年度"), ("止六个月", "止年度")])
def test_wrong_duration_or_unknown_period_length_is_not_filled_from_the_other_side(required, actual):
    assert decide_equivalence(required, actual, "period_basis")["equivalent"] is False
