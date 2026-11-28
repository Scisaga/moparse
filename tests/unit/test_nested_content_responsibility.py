"""Invented legal list contracts through the full expected/candidate chain."""



from moparse_eval.field_sequence_requirements import read_field_sequence_requirements
from moparse_eval.requirement_graph import (
    compile_requirement_graph,
    evaluation_projection,
    validate_requirement_graph,
)
from tests.unit.test_cjk_circumstance_contract import authored

TERMS = '''# Contract

- If the bonds remain outstanding, the Borrower shall supply reports; provided that if trading ceases, the Borrower shall furnish:
  - (A) audited statements within 140 calendar days after the fiscal year ends; and
  - (B) interim statements within 80 calendar days, except when the Authority grants an exemption.
- If the Pricing Notice specifies the Overnight Option:
  - (i) if Averaging is applicable:
    - (A) use the earlier rate; or
    - (B) use the later rate.
  - (ii) replace “End Date” with “Maturity Date”.'''


def compiled(tmp_path, text=TERMS):
    original = authored(tmp_path, text)
    graph = compile_requirement_graph(original, comparison_contract='document_ast')
    validate_requirement_graph(graph, expected=original)
    assert graph['source_obligation_inventory']['source_complete']
    return original, graph, evaluation_projection(graph)






def test_terminal_empty_clause_label_is_not_a_field_sequence():
    parsed = read_field_sequence_requirements(
        'If listed, the borrower shall report; provided that if delisted, it shall furnish:',
        {'path': '<invented>', 'lines': [1, 1]})
    assert not parsed['matched'] and not parsed['facts']










def test_numeric_parent_and_series_bindings_are_never_replaced_by_content(tmp_path):
    text = '# Metrics\n\n单位：万元\n\n- 收入：2024年310；2023年270。\n  - 子项：2024年110；2023年90。'
    _, graph, required = compiled(tmp_path, text)
    facts = [f for f in required['business'] if f['id'] in graph['comparison_coverage']['retained_semantic_requirements']['B']]
    assert any(f['value'] == '310' for f in facts)
    assert any(f['value'] == '110' and f['qualifiers'].get('parent_metric') == '收入' for f in facts)
    assert all(b['source']['lines'][0] not in {5, 6} for b in graph['source_form_requirements'])


def test_nested_measured_change_stays_typed_when_outer_clause_is_unread(tmp_path):
    text = '# 技术\n\n- 系统采用以下技术：\n  - 产品提供独立的隔离防护技术，支持实时检测，相比传统方案误报率降低84%，满足业务需求。'
    _, graph, required = compiled(tmp_path, text)
    assert any(f['value'] == '84' and f['qualifiers'].get('unit') == '%'
               and f.get('logic', {}).get('kind') == 'year_on_year_change'
               and f['id'] in graph['comparison_coverage']['retained_semantic_requirements']['B'] for f in required['business'])
