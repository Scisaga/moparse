"""Handwritten semantic and source oracles for explicit field sequences."""

from copy import deepcopy

import pytest

from moparse_eval.field_sequence_requirements import read_field_sequence_requirements
from moparse_eval.scalar_evidence import validate_scalar_sources

SOURCE = {"path": "<own-printed-fields>", "lines": [7, 7]}


def test_price_symbol_and_header_scale_have_distinct_source_spans(tmp_path):
    from moparse_eval.requirement_graph import compile_requirement_graph, validate_requirement_graph
    from tests.unit.test_cjk_circumstance_contract import authored

    row = 'Period: May 1, 2025 - May 31, 2025; Shares purchased (In millions): 8; Remaining value (In billions): $2.4.'
    source = authored(tmp_path, '# Purchases\n\n- ' + row)
    graph = compile_requirement_graph(source, comparison_contract='document_ast')
    validate_requirement_graph(graph, expected=source)
    fact, = [n for n in graph['nodes'] if n.get('value') == '2.4']
    for role, printed in [('unit', '$'), ('scale', 'billions'), ('period', 'May 1, 2025 - May 31, 2025')]:
        assert fact['qualifiers'][role] == printed
        assert row[slice(*fact['qualifier_sources'][role]['text_span'])] == printed
    assert fact['header_evidence'][0]['text'] == 'Remaining value (In billions)'


def test_bilingual_column_rejects_conflicting_year_and_separates_a_restatement():
    from moparse_eval.period_evidence import read_period_label

    raw = '2024 / 二零二四年（Restated / 經重述）'
    period = read_period_label(raw, SOURCE)
    assert period['qualifiers'] == {'period': '2024', 'restatement': 'Restated / 經重述'}
    assert all(raw[slice(*source['text_span'])] == period['qualifiers'][role]
               for role, source in period['qualifier_sources'].items())
    assert not read_period_label(raw.replace('二零二四', '二零二三'), SOURCE)['matched']
    assert not read_period_label('第二季度（1-3月份）', SOURCE)['matched']
    assert read_period_label('第二季度（4-6月份）', SOURCE)['qualifiers'] == {'period': '第二季度', 'period_basis': '4-6月份'}



FINANCIAL_RECORDS = ('# 資產數據\n\n與計量相關的項目單位：單位：人民幣百萬元。\n\n'
    '- 金融資產：期初金額17；期末金額19；本期公允價值變動損益3；資金來源–。\n'
    '  - 票據：期初金額5；期末金額6；本期公允價值變動損益1；資金來源–。')
TRAINING_RECORDS = ('# 培訓\n\n'
    '- 陳文；職位：董事長、非執行董事；法規之更新：閱讀材料√，培訓、講座√；財務/經營情況：閱讀材料√，調研√。\n'
    '- 林月；職位：副董事長、執行董事、總裁；法規之更新：閱讀材料√，培訓、講座√；財務/經營情況：閱讀材料√，調研√。')








def literal(text, source):
    a, b = source["text_span"]
    return text[a:b]








def test_ratio_and_printed_not_applicable_fields_are_not_money_or_zero(tmp_path):
    from tests.unit.test_cjk_circumstance_contract import compiled

    text = ('某業務：營業收入73人民幣百萬元；營業成本51人民幣百萬元；毛利率（註）21.7%；'
            '營業收入比上年同期增減(0.8)%；營業成本比上年同期增減不適用。')
    _, required = compiled(tmp_path, text)
    assert [(f['attribute'], f['value']) for f in required['business']] == [
        ('營業收入', '73'), ('營業成本', '51'), ('毛利率（註）', '21.7'),
        ('營業收入比上年同期增減', '(0.8)'), ('營業成本比上年同期增減', '不適用')]
    assert required['business'][2]['qualifiers'] == {'unit': '%'}
    assert required['business'][3]['qualifiers'] == {'unit': '%', 'comparison_basis': '比上年同期'}
    assert required['business'][4]['semantic_type'] == 'printed_not_applicable'
    assert required['business'][4]['qualifiers'] == {'comparison_basis': '比上年同期'}


def test_a_generic_explicit_attribute_and_printed_subject_columns_keep_independent_non_numeric_facts():
    text = "Primary purpose; Engine Alpha: Scientific discovery, national security; Engine Beta: AI model training"
    result = read_field_sequence_requirements(text, SOURCE, scope=["Comparison"])
    assert result["matched"] is True and result["blockers"] == []
    assert [(f["subject"], f["attribute"], f["value"], f["role"]) for f in result["facts"]] == [
        ("Engine Alpha", "Primary purpose", "Scientific discovery, national security", "metric"),
        ("Engine Beta", "Primary purpose", "AI model training", "metric")]
    assert result["text_projection_complete"] is True
    for fact in result["facts"]:
        assert literal(text, fact["subject_source"]) == fact["subject"]
        assert literal(text, fact["attribute_source"]) == fact["attribute"]
        assert literal(text, fact["value_source"]) == fact["value"]
        assert fact["scope"] == ["Comparison"]
    assert len([edge for edge in result["relations"] if edge["type"] == "field_binding"]) == 2


@pytest.mark.parametrize("offset", [0, 40])
def test_a_printed_metric_declaration_gives_numeric_fields_precise_own_sources_without_scaling(offset):
    text = "Metric: Throughput; Engine Alpha: 20万元; Engine Beta: 20万元."
    source = {**SOURCE, "text_span": [offset, offset + len(text)]}
    before = deepcopy(source)
    result = read_field_sequence_requirements(text, source)
    assert source == before and result["blockers"] == []
    assert [(f["subject"], f["attribute"], f["value"], f["qualifiers"]) for f in result["facts"]] == [
        ("Engine Alpha", "Throughput", "20", {"unit": "万元"}),
        ("Engine Beta", "Throughput", "20", {"unit": "万元"})]
    for fact, label in zip(result["facts"], ("Engine Alpha", "Engine Beta"), strict=True):
        start = text.index(label + ":") + len(label + ": ")
        assert fact["value_source"]["text_span"] == [offset + start, offset + start + 2]
        assert fact["raw_value"] == "20万元"
        assert fact["attribute_source"]["text_span"] == [offset + 8, offset + 18]
    validate_scalar_sources(result["facts"], {"source_fragments": [{"text": text, "source": source}]}, canonicalize=str.strip)


def test_complete_period_selectors_and_basis_are_not_reduced_to_their_calendar_year():
    text = "Gross margin; Year Ended March 31, 2028: 61%; Year Ended March 30, 2027: 56%; Change: Up 5 pts."
    result = read_field_sequence_requirements(text, SOURCE)
    annual, prior, change = result['facts']
    assert result["matched"] is True and not result['blockers']
    assert [(f["attribute"], f["value"], f["qualifiers"]) for f in (annual, prior)] == [
        ("Gross margin", "61", {"period": "March 31, 2028", "period_basis": "Year Ended", "unit": "%"}),
        ("Gross margin", "56", {"period": "March 30, 2027", "period_basis": "Year Ended", "unit": "%"})]
    for fact in (annual, prior):
        for key in ("period", "period_basis", "unit"):
            assert literal(text, fact["qualifier_sources"][key]) == fact["qualifiers"][key]
    assert (change['subject'], change['attribute'], change['value']) == ('Gross margin', 'Change', '5')
    assert change['qualifiers'] == {'from_period': 'March 30, 2027', 'to_period': 'March 31, 2028',
                                    'change_direction': 'increase', 'unit': 'pts'}
    assert [literal(text, change['qualifier_sources'][role]) for role in ('from_period', 'to_period', 'change_direction', 'unit')] == [
        'March 30, 2027', 'March 31, 2028', 'Up', 'pts']


def test_an_unknown_prefix_cannot_turn_a_record_name_into_a_metric_or_become_one_opaque_fact():
    text = "Container; Type A: Ready; Type B: Blocked"
    result = read_field_sequence_requirements(text, SOURCE)
    assert result["matched"] is True and result["facts"] == []
    [pending] = result["pending_requirements"]
    assert pending["text"] == text and pending["prefix"]["text"] == "Container"
    assert [(x["label"], x["value"]) for x in pending["segments"]] == [("Type A", "Ready"), ("Type B", "Blocked")]
    assert result["blockers"] and result["text_projection_complete"] is True


def test_an_actual_printed_schema_can_prove_an_otherwise_unknown_attribute_role():
    text = "Custom property; Alpha: ready; Beta: waiting"
    declaration = {"text": "Attribute: Custom property", "source": {"path": "<own-column-description>", "lines": [2, 2]}}
    result = read_field_sequence_requirements(text, SOURCE, schema=declaration)
    assert result["blockers"] == [] and len(result["facts"]) == 2
    assert result["scope"]["attribute_declaration"] == declaration
    assert {f["attribute"] for f in result["facts"]} == {"Custom property"}


@pytest.mark.parametrize("text", ["Revenue:17; Profit:5", "Narrative: Alpha; Beta",
                                  "Date and time:9:00; Location:https://example.invalid/notice"])
def test_ordinary_key_value_fields_time_and_urls_are_left_to_their_own_reader(text):
    result = read_field_sequence_requirements(text, SOURCE)
    assert result["matched"] is False and result["facts"] == []


def test_unread_chinese_complete_dates_are_kept_whole_instead_of_becoming_year_only_fields():
    text = "Revenue; 截至二〇二八年三月三十一日止六个月:17; 截至二〇二七年三月三十一日止六个月:11"
    result = read_field_sequence_requirements(text, SOURCE)
    assert result["matched"] is True
    assert all(f["qualifiers"].get("period") not in {"2028", "2028年", "2027", "2027年"} for f in result["facts"])
    assert len(result["facts"]) == 2 or result["pending_requirements"] and result["blockers"]
    if len(result["facts"]) == 2:
        for fact in result["facts"]:
            assert "三十一日" in fact["qualifiers"]["period"]
            assert literal(text, fact["qualifier_sources"]["period"]) == fact["qualifiers"]["period"]
            assert fact["qualifiers"].get("period_basis")
    assert result["text_projection_complete"] is True


def test_a_change_label_own_unit_does_not_turn_it_into_another_record_subject():
    text = "Gross margin; Year Ended March 31, 2028:61%; Year Ended March 30, 2027:56%; Change (%):5"
    result = read_field_sequence_requirements(text, SOURCE)
    assert len(result["facts"]) == 3 and not result['blockers']
    change = result['facts'][-1]
    assert change['subject'] == 'Gross margin' and change['attribute'] == 'Change'
    assert change['value'] == '5' and change['qualifiers']['unit'] == '%'
    assert literal(text, change['qualifier_sources']['unit']) == '%'
    assert result["text_projection_complete"] is True


def test_change_with_three_date_columns_keeps_its_periods_unassigned():
    text = ('Gross margin; Year Ended March 31, 2028:61%; Year Ended March 30, 2027:56%; '
            'Year Ended March 29, 2026:54%; Change (%):5')
    result = read_field_sequence_requirements(text, SOURCE)
    assert len(result['facts']) == 3
    pending, = [p for p in result['pending_requirements'] if p['kind'] == 'comparison_period_binding']
    assert literal(text, pending['value_source']) == '5' and pending['label'] == 'Change (%)'


@pytest.mark.parametrize("text", ["Metric:; Alpha:17; Beta:11", "Revenue; 2028年3月:17; 2027年3月:11"])
def test_empty_attributes_and_incomplete_dates_never_create_complete_business_facts(text):
    result = read_field_sequence_requirements(text, SOURCE)
    assert result["matched"] is True and result["facts"] == []
    assert result["pending_requirements"] and result["blockers"]


def test_caller_qualifiers_without_their_actual_sources_remain_partial_instead_of_borrowing_the_value_source():
    result = read_field_sequence_requirements("Revenue; 2028年:17; 2027年:11", SOURCE, qualifiers={"unit": "万元"})
    assert len(result["facts"]) == 2
    assert any(item["reason"] == "field_sequence_qualifier_source_unresolved" for item in result["pending_requirements"])
