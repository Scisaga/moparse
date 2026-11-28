"""Independent invented answers through native-format readers to final credits.

Only literal text, invented JSON and tmp_path reference text are used. Expected
edit counts below are hand authored, never computed by the implementation.
"""


import pytest

from moparse_eval.requirement_graph import compile_requirement_graph
from moparse_eval.saved_native import read_saved_native
from moparse_eval.three_layer import read_candidate, read_candidate_markdown
from tests.unit.test_cjk_circumstance_contract import authored
from tests.unit.test_three_layer_native_formats import (
    _observation,
    _paddle,
)


def t_edits(score):
    return {key: sum(row['edits'][key] for row in score['outcomes'] if row['layer'] == 'T')
            for key in ('S', 'D', 'I')}






















@pytest.mark.parametrize('damage', ['earlier_parent', 'displaced_value', 'unrelated_label', 'missing_field'])
def test_list_field_receipt_rejects_borrowed_sources(tmp_path, damage):
    from moparse_eval.document_requirements import comparison_requirement_coverage

    text = '# Inventory\n\n- Coastal\n  - Balance: 11\n- Inland\n  - Balance: 27\n- Coastal\n  - Balance: 13'
    graph = compile_requirement_graph(authored(tmp_path, text), comparison_contract='document_ast')
    fact = next(n for n in graph['nodes'] if n.get('value') == '13')
    earlier = next(n for n in graph['nodes'] if n.get('value') == '11')
    if damage == 'earlier_parent':
        fact['row_evidence'] = earlier['row_evidence']
    elif damage == 'displaced_value':
        fact['value_source']['text_span'][0] += 1
    elif damage == 'unrelated_label':
        fact['attribute_source'] = earlier['attribute_source']
    else:
        child = next(r for r in graph['context']['syntax'] if r.get('list_field_ids') == [fact['id']])
        child['list_field_ids'] *= 2
    with pytest.raises(ValueError, match='List (item|field)'):
        comparison_requirement_coverage(graph)








def test_record_axis_cannot_borrow_another_items_category(tmp_path):
    from moparse_eval.document_requirements import comparison_requirement_coverage

    expected = '# Summary\n\n- Category: Northern; Returns: 7\n- Category: Eastern; Returns: 7'
    graph = compile_requirement_graph(authored(tmp_path, expected), comparison_contract='document_ast')
    a, b = [f for f in graph['nodes'] if f.get('record_axis')]
    b['record_axis'] = a['record_axis']
    with pytest.raises(ValueError, match='Record axis'):
        comparison_requirement_coverage(graph)
    neutral = read_candidate_markdown('- Unit: USD; year on year: 7%\n- Statement: 7\n- Category: 9万元; Returns: 7')
    assert all(not f.get('record_axis') for f in neutral['business'])








@pytest.mark.parametrize("caption,unit", [("USD million", "USD million"), ("单位：人民币万元", "人民币万元")])
@pytest.mark.parametrize("second_caption", ["", "单位：港元百万元"])
def test_a_shared_unit_is_consumed_by_its_own_physical_table(caption, unit, second_caption):
    from moparse_eval.native_grid_fields import syntax_grid_fields

    first = "| 项目 | 2029年 |\n| --- | --- |\n| 钢 | 7 |"
    second = "| 项目 | 2030年 |\n| --- | --- |\n| 铜 | 7 |"
    text = "\n\n".join(s for s in [caption, first, second_caption, second] if s)
    evidence = read_candidate_markdown(text)
    fields = syntax_grid_fields(evidence)
    assert len(fields) == 2
    assert [f["qualifiers"].get("unit") for f in fields] == [unit, "港元百万元" if second_caption else None]
    for f in evidence["business"]:
        if f["attribute"] == "铜":
            assert f["qualifiers"].get("unit") == ("港元百万元" if second_caption else None)
    if second_caption:
        assert fields[1]["unit_evidence"][1]["lines"] == [7, 7]
    else:
        assert fields[1]["unit_evidence"] is None




@pytest.mark.parametrize("when", ["2028年2月29日", "2028-02-29", "February 29, 2028"])
def test_dated_list_field_preserves_the_whole_calendar_selector_and_local_sources(when):
    from moparse_eval.expected_readback import markdown_observation
    md = f"- 短期负债 / 借款\n  - 附注：9\n  - {when}：17\n    - 单位：USD million\n  - 2027年12月31日：17\n    - 单位：人民币万元"
    for g in (read_candidate_markdown(md), read_candidate(markdown_observation(md, sample_id="loans", pipeline="test", pages=[1]))):
        facts = [f for f in g["business"] if f["role"] == "metric"]
        assert [(f["attribute"], f["value"]) for f in facts] == [("短期负债 / 借款", "17")] * 2
        for i, (f, period, unit, currency) in enumerate(zip(facts, (when, "2027年12月31日"), ("USD million", "人民币万元"), ("USD", "人民币"), strict=True)):
            assert f["qualifiers"] == {"period": period, "note": "9", "unit": unit, "currency": currency}
            loc = f["qualifier_provenance"]["period"]["source"]
            assert loc["lines"] == [3 + 2*i] * 2 and loc["text_span"] == [0, len(period)]


@pytest.mark.parametrize("label", ["2027年2月29日", "2028-02-30", "December 40, 2029", "2028年12月31日以后可能"])
def test_invalid_dates_and_prose_cannot_supply_a_dated_financial_field(label):
    g = read_candidate_markdown(f"- 借款\n  - {label}：7\n    - 单位：人民币万元")
    assert not any(f["attribute"] == "借款" and f["qualifiers"].get("period") for f in g["business"])


@pytest.mark.parametrize("unit", ["（人民币万元", "人民币万元）"])
def test_invalid_printed_day_keeps_amount_and_complete_unit_with_separate_evidence(unit):
    text = f"- 保证金\n  - 2027年 2月31日：83\n    - 单位：{unit}\n  - 2028年 2月29日：91\n    - 单位：（人民币百万"
    graph = read_candidate_markdown(text)
    first, second = [f for f in graph['business'] if f['attribute'] == '保证金']
    assert (first['value'], first['qualifiers']) == ('83', {'unit': '人民币万元', 'currency': '人民币'})
    printed = first['role_basis']['unresolved_period']
    assert printed['text'] == '2027年 2月31日' and printed['source']['lines'] == [2, 2]
    assert any(b['reason'] == 'invalid_printed_calendar_period' and b['source'] == printed['source'] for b in graph['blockers'])
    proof = first['qualifier_provenance']['unit']['source']
    assert proof['lines'] == [3, 3] and ('单位：' + unit)[slice(*proof['text_span'])] == '人民币万元'
    assert second['value'] == '91' and second['qualifiers'] == {'period': '2028年 2月29日'}


















































































































def test_lexical_grid_reader_keeps_prose_and_mixed_rows_separate():
    from moparse_eval.native_grid_fields import syntax_grid_fields

    native = _paddle()
    table = native['pages'][0]['raw']['res']['parsing_res_list'][0]
    table['block_content'] = '<table><tr><th>Item</th><th>Value</th></tr><tr><td>Our mission</td><td>Support all customers.</td></tr></table>'
    candidate = read_candidate(read_saved_native(native, _observation('neutral')))
    candidate['business'] = []  # Independently examine the lexical syntax reader.
    assert syntax_grid_fields(candidate) == []
    table['block_content'] = table['block_content'].replace('</table>', '<tr><td>Revenue</td><td>17</td></tr></table>')
    candidate = read_candidate(read_saved_native(native, _observation('neutral')))
    candidate['business'] = []
    fields = syntax_grid_fields(candidate)
    assert [(f['subject'], f['attribute'], f['value']) for f in fields] == [('Revenue', 'Value', '17')]
