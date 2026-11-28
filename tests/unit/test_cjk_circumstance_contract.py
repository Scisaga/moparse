"""Invented source oracles for attached means, background and causes."""

import json
from copy import deepcopy

import pytest

from moparse_eval.expected_readback import read_expected
from moparse_eval.requirement_graph import (
    compile_requirement_graph,
    evaluation_projection,
    validate_requirement_graph,
)
from moparse_eval.source_obligations import audit_source_obligations


def authored(tmp_path, text, pages=(1,)):
    directory = tmp_path / 'invented-circumstances'
    directory.mkdir(exist_ok=True)
    (directory / 'expected.md').write_text(text + '\n', encoding='utf-8')
    (directory / 'manifest.json').write_text(json.dumps({
        'markdown': {'path': 'expected.md'},
        'source_map': {'entries': [{'source_pages': list(pages), 'markdown_lines': [1, len(text.splitlines())]}]},
    }), encoding='utf-8')
    return read_expected({'id': 'invented-circumstances', 'document_id': 'invented-circumstances',
                          'source_pages': list(pages)}, tmp_path)


def compiled(tmp_path, text):
    expected = authored(tmp_path, text)
    before = deepcopy(expected)
    graph = compile_requirement_graph(expected)
    assert graph['semantic_complete'], graph['unresolved']
    assert audit_source_obligations(graph['source_obligation_inventory'], graph)['semantic_complete']
    validate_requirement_graph(graph, expected=expected)
    assert expected == before
    return graph, evaluation_projection(graph)








BACKGROUND = '随着产出规模的增长、产品组合的稳健，核心业务盈利能力逐步恢复。'
INVESTMENT = '持续加大对新材料、储能、自动化等领域面向未来的基础研究与创新投入，开发费用同比上升，同时受益于产出规模增长，开发费用率同比下降。'
ADMIN = '坚持对新产品领域发展、供应体系建设等的投入，同时受益于持续变革带来的运营效率提升，销售和管理费用率同比下降。'
CAUSE = '2029年，运输费用为人民币417万元，同比增长6.2%，主要受其他运输损益变动的影响。'
DEBT = '通过优化融资结构，偿还部分债务，2029年底长短期借款余额较年初减少人民币137万元。'














def test_debt_actions_and_change_have_no_inferred_causal_edge_or_unprinted_date(tmp_path):
    _, required = compiled(tmp_path, DEBT)
    repayment, change = required['business']
    assert repayment['subject'] == ''
    assert 'period' not in repayment['qualifiers']
    assert repayment['qualifiers']['circumstances'][0]['operand']['attribute'] == '优化'
    assert change['qualifiers']['from_period'] == '年初'
    assert change['qualifiers']['period'] == '2029年底'
    assert 'circumstances' not in change['qualifiers']
    assert '2028' not in json.dumps(change, ensure_ascii=False)
    assert [edge['right']['attribute'] for edge in required['relations']
            if edge['type'] == 'narrative_circumstance_scope'] == ['偿还']




@pytest.mark.parametrize('mutation', ['scope_edge', 'operand', 'all_semantics', 'direction', 'neighbor', 'metric_binding', 'nominal_child'])
def test_all_text_retained_cannot_replace_deleted_or_misbound_semantic_structure(tmp_path, mutation):
    graph, _ = compiled(tmp_path, INVESTMENT + '\n\n' + BACKGROUND)
    changed = deepcopy(graph)
    if mutation == 'scope_edge':
        changed['relations'] = [e for e in changed['relations'] if e['type'] != 'narrative_circumstance_scope']
    elif mutation == 'operand':
        changed['nodes'] = [n for n in changed['nodes'] if n['kind'] != 'semantic_operand']
    elif mutation == 'all_semantics':
        changed['logic'] = []
    elif mutation == 'direction':
        next(e for e in changed['relations'] if e['type'] == 'narrative_circumstance_scope')['left']['direction'] = 'child_to_operand'
    elif mutation == 'neighbor':
        n = next(n for n in changed['nodes'] if n['kind'] == 'semantic_operand')
        n['predicate_source']['lines'] = [3, 3]
    elif mutation == 'metric_binding':
        next(e for e in changed['relations'] if e['type'] == 'narrative_circumstance_scope')['right']['subject'] = '开发费用'
    else:
        phrase = next(n for n in changed['nodes'] if n['id'] in changed['projections']['B'])['object_phrase']
        phrase['parts'] = []
    with pytest.raises(ValueError):
        validate_requirement_graph(changed)


@pytest.mark.parametrize('label', ['投资余额', 'Report', 'Revenue'])
def test_noncalendar_scalar_native_role_basis_does_not_enter_calendar_label_proof(tmp_path, label):
    expected = authored(tmp_path, f'| 指标 | 数值 |\n| --- | --- |\n| {label} | 17 |')
    graph = compile_requirement_graph(expected)
    validate_requirement_graph(graph, expected=expected)
    facts = [f for f in graph['nodes'] if f['id'] in graph['projections']['B']]
    assert any(f['value'] == '17' and isinstance(f.get('role_basis'), str) for f in facts)




def test_an_enumerated_causative_clause_cannot_be_a_qualitative_subject_string(tmp_path):
    expected = authored(tmp_path, '一是流程升级带动产值、业务利润双增长。')
    graph = compile_requirement_graph(expected)
    validate_requirement_graph(graph, expected=expected)
    assert not graph['semantic_complete']
    assert not any(f.get('subject', '').startswith('一是') for f in graph['nodes'])


@pytest.mark.parametrize('text,subject,predicate,obj', [
    ('加速释放库存', '加速', '释放', '库存'),
    ('让产出快速释放价值', '让产出快速', '释放', '价值'),
    ('通过设备改进来提供服务', '通过设备改进来', '提供', '服务'),
    ('通过拓宽通道增加容量是一个重要方向', '通过拓宽通道增加容量', '是', '一个重要方向'),
])
def test_old_introductory_or_adverbial_role_cannot_certify_semantic_coverage(text, subject, predicate, obj):
    from moparse_eval.source_obligations import proposition_role_conflicts

    source = {'path': '<independent-role-oracle>', 'lines': [1, 1]}
    def origin(a, b):
        return {**source, 'text_span': [a, b]}
    a = text.index(predicate)
    fact = {'subject': subject, 'predicate': predicate, 'object': obj,
            'subject_source': origin(0, len(subject)), 'predicate_source': origin(a, a + len(predicate)),
            'object_source': origin(a + len(predicate), len(text))}
    conflicts = proposition_role_conflicts({'text': text, 'source': source}, fact)
    assert any(c['role'] == 'subject' for c in conflicts)
