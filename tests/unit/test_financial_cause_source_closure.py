"""Independent invented financial source oracles, fixed before compilation."""

from copy import deepcopy

import pytest

from moparse_eval.requirement_graph import validate_requirement_graph
from tests.unit.test_cjk_circumstance_contract import compiled

OPERATING = ('2029年本集團運輸現金淨額為人民幣15億元，相較2028年同期增長12%，'
             '主要由於本集團盈利增長，以及優化經營性現金流管理綜合影響所致。')
INVESTING = ('2029年本集團投資現金淨額流出為人民幣12億元，相較2028年同期下降7%，'
             '主要由於本集團購買物業廠房設備淨現金流出減少、取得子公司及其他投資的淨現金流出減少，'
             '以及購買結構性存款淨現金流出增加等綜合影響。')
FINANCING = ('2029年本集團融資現金淨額流出為人民幣19億元，相較2028年同期增長16%，'
             '主要由於本集團借款淨流出增加，分配股利淨流出增加，以及發行H股股份募集資金流入等綜合影響。')
ASSET = '於2029年12月31日，本集團合同資產為人民幣8億元，較2028年末增長15%，主要由於本集團業務增長所致。'
FINANCIAL = ('於2029年12月31日，本集團以公允價值計量且變動計入當期損益的金融資產為人民幣17億元，'
             '較2028年末增長16%，主要是結構性存款增加導致。')
LOANS = ('於2029年12月31日，本集團非流動負債中的借款為人民幣17億元，較2028年末下降9%，'
         '流動負債中的借款為人民幣11億元，較2028年末下降6%，兩項變化均主要是償還借款導致。')
IMPLICIT_LOANS = LOANS.replace('兩項變化均', '')
AMBIGUOUS_LOANS = IMPLICIT_LOANS.replace('償還借款', '優化資金管理')
SHARES = '於2029年12月31日，本集團庫存股為人民幣6億元，較2028年末下降15%，主要是註銷本公司購回股份導致。'
REFERENCE = '本集團2029年運輸現金淨額與淨利潤之間的差異說明請詳見合併財務報表附註8(b)。'

# These tuples are hand-authored expectations, not generated reader output.
ORACLES = [
    (OPERATING, ['15', '12'], [('盈利', '增長', ''), ('', '優化', '經營性現金流管理')], [1]),
    (INVESTING, ['12', '7'], [('購買物業廠房設備淨現金流出', '減少', ''),
                            ('取得子公司及其他投資的淨現金流出', '減少', ''),
                            ('購買結構性存款淨現金流出', '增加', '')], [1]),
    (FINANCING, ['19', '16'], [('借款淨流出', '增加', ''), ('分配股利淨流出', '增加', ''),
                             ('發行H股股份募集資金', '流入', '')], [1]),
    (ASSET, ['8', '15'], [('業務', '增長', '')], [1]),
    (FINANCIAL, ['17', '16'], [('結構性存款', '增加', '')], [1]),
    (LOANS, ['17', '9', '11', '6'], [('', '償還', '借款')], [1, 3]),
    (SHARES, ['6', '15'], [('', '註銷', '本公司購回股份')], [1]),
]


def walk(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from walk(child)






def test_classifications_and_shared_actor_do_not_create_repayment_amount_or_balance(tmp_path):
    _, required = compiled(tmp_path, LOANS)
    for f, parent in zip(required['business'], ['非流動負債'] * 2 + ['流動負債'] * 2, strict=True):
        assert f['qualifiers']['parent_metric'] == parent
        assert f['qualifiers']['membership_operator'] == '中的'
        assert f['qualifiers']['actor'] == '本集團'
    assert len(required['business']) == 4
    assert [f['qualifiers']['unit'] for f in required['business']] == ['億元', '%', '億元', '%']


def test_financial_designation_and_repurchase_have_internal_source_bound_roles(tmp_path):
    graph, required = compiled(tmp_path, FINANCIAL + '\n\n' + SHARES)
    for f in required['business'][:2]:
        phrase = f['subject_phrase']
        assert phrase['head'] == '金融資產'
        assert [(d['role'], d['marker'], d['child']['head']) for d in phrase['parts']] == [
            ('measurement_basis', '計量', '公允價值'), ('valuation_change_recognition', '變動計入', '當期損益')]
    repurchase = [n for n in walk(graph['nodes']) if n.get('kind') == 'proposition' and n.get('attribute') == '購回']
    assert repurchase and all((p['subject'], p['object']) == ('本公司', '股份') for p in repurchase)


def test_net_outflow_has_its_actual_metric_and_direction_not_a_truncated_actor(tmp_path):
    graph, required = compiled(tmp_path, FINANCING)
    assert all(f['qualifiers']['flow_direction'] == 'outflow' for f in required['business'])
    operand = next(n for n in graph['nodes'] if n['kind'] == 'semantic_operand' and n['subject'] == '借款淨流出')
    phrase = operand['subject_phrase']
    assert phrase['head'] == '淨流出'
    assert [(d['role'], d['child']['head']) for d in phrase['parts']] == [('flow_item', '借款')]
    assert not any(n.get('subject') == '借款淨' for n in walk(phrase))












@pytest.mark.parametrize('mutation', ['cause_target', 'cause_edge', 'operand', 'financial_dependency', 'reference_edge'])
def test_requirement_source_audit_rejects_deleted_or_borrowed_relationships(tmp_path, mutation):
    graph, _ = compiled(tmp_path, LOANS + '\n\n' + FINANCIAL + '\n\n' + REFERENCE)
    changed = deepcopy(graph)
    if mutation == 'cause_target':
        changed['logic'][0]['target_sources'].pop(0)
    elif mutation in {'cause_edge', 'reference_edge'}:
        target = 'narrative_circumstance_scope' if mutation == 'cause_edge' else 'reference_directive_scope'
        changed['relations'] = [r for r in changed['relations'] if r['type'] != target]
    elif mutation == 'operand':
        changed['nodes'] = [n for n in changed['nodes'] if n['kind'] != 'semantic_operand']
    else:
        changed['relations'] = [r for r in changed['relations'] if r['type'] != 'narrative_cjk_nominal_scope']
    with pytest.raises(ValueError):
        validate_requirement_graph(changed)






@pytest.mark.parametrize('text', [
    ASSET.replace('本集團業務增長', '本集團業務增長人民幣9億元'),
    LOANS.replace('非流動負債中的', '未知分類中的'),
    OPERATING.replace('主要由於', '如果'),
])
def test_unsupported_source_is_retained_as_local_unresolved_not_new_amount_or_ambiguity(tmp_path, text):
    from moparse_eval.requirement_graph import compile_requirement_graph
    from tests.unit.test_cjk_circumstance_contract import authored

    source = authored(tmp_path, text)
    graph = compile_requirement_graph(source)
    validate_requirement_graph(graph, expected=source)
    assert not graph['semantic_complete'] and graph['unresolved']
    assert all(n.get('value') != '9' for n in graph['nodes'] if n['id'] in graph['projections']['B'])


# Scope answers are written independently of causal_targets and production AST.
# Every case owns repayment as a cause operand; balances 0/2 are never targets.


@pytest.mark.parametrize('text', [
    AMBIGUOUS_LOANS,
    AMBIGUOUS_LOANS.replace('主要是優化資金管理導致', '主要受本集團優化資金管理的影响'),
    AMBIGUOUS_LOANS.replace('流動負債中的借款為人民幣11', '本公司流動負債中的借款為人民幣11'),
    AMBIGUOUS_LOANS.replace('流動負債中的借款為人民幣11', '非流動負債中的借款為人民幣11'),
])
def test_no_scope_word_equal_names_or_equal_classifications_cannot_prove_shared_cause(tmp_path, text):
    from moparse_eval.requirement_graph import compile_requirement_graph, evaluation_projection
    from tests.unit.test_cjk_circumstance_contract import authored

    expected = authored(tmp_path, text)
    graph = compile_requirement_graph(expected)
    validate_requirement_graph(graph, expected=expected)
    assert not graph['semantic_complete']
    ambiguity, = [p for p in graph['unresolved'] if p['reason'] == 'cjk_causal_scope_evidence_unresolved']
    assert ambiguity['category'] == 'software_unsupported'
    assert [h['scope'] for h in ambiguity['attachment_hypotheses']] == ['latter_change', 'joint_changes']
    assert [len(h['target_sources']) for h in ambiguity['attachment_hypotheses']] == [1, 2]
    facts = evaluation_projection(graph)['business']
    assert [f['value'] for f in facts] == ['17', '9', '11', '6']
    assert all('circumstances' not in f['qualifiers'] for f in facts)
    assert not any(e['type'] == 'narrative_circumstance_scope' for e in graph['relations'])




@pytest.mark.parametrize('mutation', ['balance_target', 'omit_first', 'duplicate', 'drop_scope_source', 'raw_scope'])
def test_scope_audit_independently_rejects_target_and_original_scope_mutations(tmp_path, mutation):
    text = LOANS if mutation != 'raw_scope' else LOANS.replace('兩項變化均', '前者的變化')
    graph, _ = compiled(tmp_path, text)
    changed = deepcopy(graph)
    wrapper = changed['logic'][0]
    if mutation == 'balance_target':
        wrapper['target_sources'][0] = deepcopy(wrapper['child']['clauses'][0]['source'])
    elif mutation == 'omit_first':
        wrapper['target_sources'].pop(0)
    elif mutation == 'duplicate':
        wrapper['target_sources'][1] = deepcopy(wrapper['target_sources'][0])
    elif mutation == 'drop_scope_source':
        del wrapper['attachment_source']
    else:
        # Same-length source edit leaves positions intact, but changes which
        # result the original words require. No parser-produced oracle here.
        def replace_source(value):
            if isinstance(value, dict):
                for key, item in list(value.items()):
                    if isinstance(item, str):
                        value[key] = item.replace('前者的變化', '後者的變化')
                    else:
                        replace_source(item)
            elif isinstance(value, list):
                for item in value:
                    replace_source(item)
        replace_source(changed['sources'])
        replace_source(changed['source_obligation_inventory'])
        from moparse_eval.cjk_circumstances import validate_circumstance_graph
        from moparse_eval.requirement_graph import _semantic_literal
        with pytest.raises(ValueError, match='attachment differs'):
            validate_circumstance_graph(changed, lambda source, label: _semantic_literal(changed['sources'], source))
    with pytest.raises(ValueError):
        validate_requirement_graph(changed)






def test_explicit_leading_cause_owns_its_whole_printed_result_without_trailing_scope_inference(tmp_path):
    text = '由于业务增长，2029年运输收入为人民币15亿元，同比增长12%。'
    _, required = compiled(tmp_path, text)
    assert [f['value'] for f in required['business']] == ['15', '12']
    assert all(f['qualifiers']['circumstances'][0]['operand']['subject'] == '业务' for f in required['business'])






def test_declared_but_unspecified_one_or_two_targets_remains_unknown(tmp_path):
    from moparse_eval.requirement_graph import compile_requirement_graph, evaluation_projection
    from tests.unit.test_cjk_circumstance_contract import authored

    expected = authored(tmp_path, LOANS.replace('兩項變化均', '其中一項或兩項變化'))
    graph = compile_requirement_graph(expected)
    validate_requirement_graph(graph, expected=expected)
    unresolved, = [p for p in graph['unresolved'] if p['reason'] == 'cjk_causal_attachment_declared_uncertain']
    assert unresolved['category'] == 'source_attachment_ambiguity'
    assert [h['scope'] for h in unresolved['attachment_hypotheses']] == ['former_change', 'latter_change', 'joint_changes']
    assert not graph['semantic_complete']
    assert [f['value'] for f in evaluation_projection(graph)['business']] == ['17', '9', '11', '6']
