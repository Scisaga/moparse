"""Actual amount assertions and local YoY binding, with independent oracles."""


import pytest

from moparse_eval.cjk_measurement_requirements import read_cjk_measurements
from moparse_eval.cjk_narrative_requirements import read_cjk_narrative

TEXT = "2029年实现销售收入人民币281,346百万元，同比增长8.7%。净利润为人民币19,482百万元。\n"


def test_an_unrelated_numeric_tail_cannot_take_over_a_supported_neighbor():
    text = "甲公司提供服务，本项预算为人民币70万元。"
    source = {"path": "<invented-measurement-dispatch>", "lines": [1, 1]}
    assert not read_cjk_measurements(text, source)["matched"]
    parsed = read_cjk_narrative(text, source)
    assert not parsed["complete"]
    assert [(f["subject"], f["attribute"], f["value"]) for f in parsed["facts"]] == [("甲公司", "提供", "服务")]


@pytest.mark.parametrize("period", ["2029年末", "2029年初", "2029年度", "2029年6月30日"])
def test_a_bare_year_reader_does_not_swallow_an_uninterpreted_period_suffix(period):
    parsed = read_cjk_measurements(period + "净利润为人民币42万元。", {"path": "<invented-period-boundary>", "lines": [1, 1]})
    if period in {"2029年末", "2029年6月30日"}:
        assert parsed["complete"]
        assert parsed["facts"][0]["qualifiers"]["period"] == period
    else:
        assert not parsed["complete"] and not parsed["facts"]
