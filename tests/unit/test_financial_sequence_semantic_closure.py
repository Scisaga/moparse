"""Independent annual-pair, actual-amount and boundary oracles."""

from copy import deepcopy

import pytest

from moparse_eval.cjk_measurement_requirements import read_cjk_measurements
from moparse_eval.series_requirements import read_series_requirements
from moparse_eval.three_layer import compile_markdown

SOURCE = {"path": "<independent-financial-sequence>", "lines": [3, 3]}
SERIES = "现金流：2030年140万元；2029年120万元；同比变动下降3个百分点。\n"


@pytest.mark.parametrize("order", [(2030, 2029), (2029, 2030)])
def test_explicit_yoy_of_a_closed_metric_pair_has_calendar_roles_independent_of_print_order(order):
    text = f"现金流：{order[0]}年140万元；{order[1]}年120万元；同比变动下降3个百分点。"
    result = read_series_requirements(text, SOURCE)
    assert not result["blockers"]
    first, second, change = result["facts"]
    assert (first["attribute"], second["attribute"], change["subject"]) == ("现金流", "现金流", "现金流")
    assert change["qualifiers"] == {"unit": "个百分点", "from_period": "2029年", "to_period": "2030年", "change_direction": "decrease"}
    for key, literal in (("from_period", "2029年"), ("to_period", "2030年")):
        assert text[slice(*change["qualifier_sources"][key]["text_span"])] == literal


@pytest.mark.parametrize("text", [
    "现金流：2030年140万元；2028年120万元；同比变动3%。",
    "现金流：2030年140万元；2029年120万元；2028年80万元；同比变动3%。",
    "现金流：2030年12月31日140万元；2029年6月30日120万元；同比变动3%。",
    "现金流：2030年140万元；同比变动3%。",
    "现金流：2030年140万元；2029年120万元；增减3%。",
])
def test_neighboring_years_do_not_supply_ambiguous_incomplete_or_non_yoy_comparison_roles(text):
    result = read_series_requirements(text, SOURCE)
    assert result["blockers"]
    assert "from_period" not in result["facts"][-1]["qualifiers"]








def test_an_absolute_yoy_amount_is_not_a_percentage_or_a_new_metric():
    text = "工业产值超过137万元，同比增长4.3万元。"
    result = read_cjk_measurements(text, SOURCE)
    assert result["complete"]
    assert [(f["subject"], f["value"], f["qualifiers"]["unit"]) for f in result["facts"]] == [
        ("工业产值", "137", "万元"), ("工业产值", "4.3", "万元")]


def test_a_reason_tail_is_not_an_amount_or_an_actor_and_remains_precisely_unresolved():
    text = "2030年本集团合同资产为人民币20万元，较2029年末增长8%，主要由于业务增长所致。"
    before = deepcopy(SOURCE)
    result = read_cjk_measurements(text, SOURCE)
    assert SOURCE == before
    assert [(f["subject"], f["value"]) for f in result["facts"]] == [("合同资产", "20"), ("合同资产", "8")]
    assert not result["complete"]
    [tail] = result["unresolved"][0]["fragments"]
    assert tail["text"] == "主要由于业务增长所致"
    assert text[slice(*tail["source"]["text_span"])] == tail["text"]


PARENTS = ("# 财务状况\n\n金额单位：人民币百万元。\n\n"
    "- 资产合计：2030年120；2029年100；同比变动20%。\n"
    "  - 其中，现金：2030年40；2029年30；同比变动33%。\n"
    "- 所有者权益：2030年8；2029年7；同比变动14%。\n"
    "  - 权益率：2030年6%；2029年7%；同比变动下降1个百分点。\n")




def test_inline_prose_ends_the_default_and_later_fields_do_not_inherit_it():
    text = PARENTS.split("- 所有者权益")[0] + "\n净利润为美元3万元。\n\n- 所有者权益：2030年8；2029年7；同比变动14%。\n"
    graph = compile_markdown(text, sample_id="invented-unit-termination")
    following = [fact for fact in graph["business"] if fact["attribute"] == "所有者权益"]
    assert len(following) == 2 and all("unit" not in fact["qualifiers"] and "currency" not in fact["qualifiers"] for fact in following)
    assert graph["unit_scope_terminations"]
    assert not any(issue["reason"] == "unit_scope_boundary_unresolved" for issue in graph["blockers"])


def test_a_new_heading_does_not_supply_a_unit_from_an_earlier_section():
    graph = compile_markdown(PARENTS + "\n## 新业务\n\n现金：2030年5；2029年4；同比变动25%。\n", sample_id="invented-unit-termination")
    following = [fact for fact in graph["business"] if fact["scope"] == ["财务状况", "新业务"]]
    assert following and all("currency" not in fact["qualifiers"] for fact in following)
    assert all(fact["qualifiers"].get("unit") in {None, "%"} for fact in following)




RATIO = "截至2030年底，总资产余额达到人民币120百万元，同比增长3%，其中现金余额占总资产余额的25%。\n"








def test_an_unbalanced_marker_is_not_swallowed_as_part_of_a_metric_name():
    parsed = read_cjk_measurements('**2030年本公司总资产为人民币120万元，同比增长3%。', SOURCE)
    assert not parsed['complete'] and not parsed['facts']
