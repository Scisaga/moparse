"""Independent source and comparison assertions for a following explanation."""

from copy import deepcopy

import pytest

from moparse_eval.requirement_graph import validate_requirement_graph
from tests.unit.test_cjk_circumstance_contract import compiled

FOLLOWING = ('2029年末本公司總資產為人民幣80億元，比上年末增加人民幣9億元。'
             '主要歸因於公司加大升級投入，以及固定資產及在建工程比上年末增加人民幣7億元。')
UNMARKED = FOLLOWING.replace('，以及', '，')
CHAIN = FOLLOWING.replace('，以及', '導致')
SEMICOLON = ('流動資產為人民幣89億元，比上年末減少人民幣7億元。'
             '主要歸因於存貨增加人民幣3億元；現金及存款比上年末減少人民幣5億元。')
INVESTMENT_EXPLANATION = ('非流動資產為人民幣79億元，比上年末增加人民幣6億元。'
    '主要歸因於公司持續推進轉型升級，新材料基地項目建設投資力度加大，設備及在建工程比上年末增加人民幣8億元；'
    '加強境外合資合作，於合作公司的權益比上年末增加人民幣2億元。')
RECLASSIFICATION = ('流動負債為人民幣67億元，比上年末增加人民幣9億元。'
                    '主要歸因於部分長期借款重分類為一年內到期的非流動負債。')
SHARED_ACTIONS = '本公司建立並持續健全與會計核算、信息披露相關的決策機制、業務流程和內部控制制度。'
BASIS_ACTION = ('2029年，本公司根據董事會批准的金融業務年度計劃，開展了商品類及貨幣類金融業務，'
                '相關業務符合金融業務的監管要求，運行規範，實現了平抑價格波動、穩定經營收益、防範市場風險的目標。')
FORMULA_NOTE = '註：淨利率=（銷售收入－銷售成本、稅金及附加）/銷售收入。'
NOTED_RECORDS = ('# 部門\n\n- 東部：營業收入80元；毛利率（註）25%。\n- 西部：營業收入60元；毛利率（註）20%。\n\n'
                 '註：毛利率=（營業收入－營業成本、稅金及附加）/營業收入。')
DATED_BALANCES = '單位：人民幣百萬元。\n\n- 資產：於2029年12月31日89；於2028年12月31日82；變化額7。'
GOVERNANCE_ACTIONS = ('本報告期內，遠海公司遵守《公司章程》和監管規定，堅持規範運作，依法合規經營，持續提升治理水平。'
                      '完成董事會換屆，調整專門委員會設置，提高多元化水平。')
















@pytest.mark.parametrize('mutation', ['denominator', 'subtrahend', 'relation', 'neighbor_source'])
def test_formula_note_cannot_omit_an_operand_or_borrow_an_adjacent_formula(tmp_path, mutation):
    graph, _ = compiled(tmp_path, '# 第一節\n\n' + FORMULA_NOTE + '\n\n# 第二節\n\n' + FORMULA_NOTE.replace('淨利率', '毛利率'))
    changed = deepcopy(graph)
    expression = changed['logic'][0]['object_phrase']
    if mutation == 'denominator':
        expression['parts'].pop()
    elif mutation == 'subtrahend':
        expression['parts'][0]['child']['parts'][0]['child']['parts'].pop()
    elif mutation == 'relation':
        changed['relations'] = [r for r in changed['relations'] if r['type'] != 'narrative_cjk_nominal_scope']
    else:
        expression['parts'][1]['child']['source'] = deepcopy(changed['logic'][1]['object_phrase']['parts'][1]['child']['source'])
    with pytest.raises(ValueError):
        validate_requirement_graph(changed)




@pytest.mark.parametrize('mutation', ['basis', 'basis_edge', 'approval_actor', 'goal', 'category', 'source'])
def test_basis_categories_and_goals_cannot_be_lost_or_borrowed(tmp_path, mutation):
    graph, _ = compiled(tmp_path, BASIS_ACTION + '\n\n' + BASIS_ACTION.replace('2029', '2030'))
    changed = deepcopy(graph)
    root = changed['logic'][0]
    basis = root['child']
    if mutation == 'basis':
        root['child'] = basis['child']
    elif mutation == 'basis_edge':
        changed['relations'] = [r for r in changed['relations'] if r['type'] != 'narrative_fronted_context_scope']
    elif mutation == 'approval_actor':
        basis['context_phrase']['parts'] = []
    elif mutation == 'goal':
        basis['child']['children'][-1]['object_phrase']['parts'][0]['child']['children'].pop()
    elif mutation == 'category':
        basis['child']['children'][0]['object_phrase']['parts'][0]['child']['parts'][0]['children'].pop()
    else:
        basis['context_phrase']['source'] = deepcopy(changed['logic'][1]['child']['context_phrase']['source'])
    with pytest.raises(ValueError):
        validate_requirement_graph(changed)




@pytest.mark.parametrize('mutation', ['action', 'coordination_edge', 'modifier', 'neighbor_source', 'nominal_dependency'])
def test_shared_action_and_nominal_dependencies_require_their_own_sources(tmp_path, mutation):
    graph, _ = compiled(tmp_path, SHARED_ACTIONS + '\n\n' + SHARED_ACTIONS.replace('本公司', '本集團'))
    changed = deepcopy(graph)
    root = changed['logic'][0]
    if mutation == 'action':
        root['children'].pop(0)
    elif mutation == 'coordination_edge':
        changed['relations'] = [r for r in changed['relations'] if r['type'] != 'narrative_coordination_scope']
    elif mutation == 'modifier':
        root['children'][1]['lexical_qualifiers'] = {}
        root['children'][1]['lexical_qualifier_sources'] = {}
    elif mutation == 'neighbor_source':
        root['children'][1]['object_phrase']['source'] = deepcopy(changed['logic'][1]['children'][1]['object_phrase']['source'])
    else:
        root['children'][1]['object_phrase']['parts'].pop()
    with pytest.raises(ValueError):
        validate_requirement_graph(changed)






@pytest.mark.parametrize('mutation', ['operand', 'cause_edge', 'collective_member', 'borrowed_source', 'balance_target'])
def test_explanation_and_collective_metric_cannot_be_deleted_or_borrowed(tmp_path, mutation):
    graph, _ = compiled(tmp_path, FOLLOWING + '\n\n' + FOLLOWING.replace('2029', '2030').replace('7億元', '6億元'))
    changed = deepcopy(graph)
    wrapper = changed['logic'][0]
    if mutation == 'operand':
        changed['nodes'] = [n for n in changed['nodes'] if n['kind'] != 'semantic_operand']
    elif mutation == 'cause_edge':
        changed['relations'] = [r for r in changed['relations'] if r['type'] != 'narrative_circumstance_scope']
    elif mutation == 'collective_member':
        leaf = wrapper['operand']['children'][1]['clauses'][0]
        leaf['subject_phrase']['parts'][0]['children'].pop()
    elif mutation == 'borrowed_source':
        wrapper['operand']['children'][1]['source']['lines'] = [3, 3]
    else:
        wrapper['target_source'] = deepcopy(wrapper['child']['clauses'][0]['source'])
    with pytest.raises(ValueError):
        validate_requirement_graph(changed)


def test_source_attachment_unknown_keeps_its_independently_observable_prose_position(tmp_path):
    from moparse_eval.requirement_graph import compile_requirement_graph, evaluation_projection
    from tests.unit.test_cjk_circumstance_contract import authored
    from tests.unit.test_financial_cause_source_closure import AMBIGUOUS_LOANS, ASSET, SHARES

    expected = authored(tmp_path, ASSET + '\n\n' + AMBIGUOUS_LOANS + '\n\n' + SHARES)
    graph = compile_requirement_graph(expected)
    validate_requirement_graph(graph, expected=expected)
    assert not graph['semantic_complete']
    projection = evaluation_projection(graph)
    assert [n['source']['lines'] for n in projection['prose_endpoints']] == [[1, 1], [3, 3], [5, 5]]
    ordered = [r for r in graph['relations'] if r['type'] == 'prose_reading_order']
    assert len(ordered) == 2
    assert ordered[1]['left'] == ordered[0]['right']












@pytest.mark.parametrize('statement,value', [('本公司提供服務。', '服務'), ('本公司提供A3服務。', 'A3服務')])
def test_new_following_measurement_frame_does_not_swallow_a_supported_qualitative_neighbor(tmp_path, statement, value):
    from moparse_eval.requirement_graph import compile_requirement_graph, evaluation_projection
    from tests.unit.test_cjk_circumstance_contract import authored

    expected = authored(tmp_path, statement + '主要歸因於業務增長。')
    graph = compile_requirement_graph(expected)
    validate_requirement_graph(graph, expected=expected)
    assert not graph['semantic_complete']
    assert [(f['subject'], f['attribute'], f['value']) for f in evaluation_projection(graph)['business']] == [
        ('本公司', '提供', value)]


def test_company_bond_nominal_does_not_invent_a_company_actor(tmp_path):
    graph, _ = compiled(tmp_path, FOLLOWING[:FOLLOWING.index('主要')] + '主要歸因於公司債券增加。')
    operand, = [n for n in graph['nodes'] if n['kind'] == 'semantic_operand']
    assert (operand['subject'], operand['attribute']) == ('公司債券', '增加')
    assert 'actor' not in operand['qualifiers']
