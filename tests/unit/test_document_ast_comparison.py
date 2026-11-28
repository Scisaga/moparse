"""Independent invented documents for structure/content comparison, not NLP."""

from copy import deepcopy

import pytest

from moparse_eval.requirement_graph import (
    compile_requirement_graph,
    evaluation_projection,
    validate_requirement_graph,
)
from moparse_eval.three_layer import read_candidate_markdown
from tests.unit.test_cjk_circumstance_contract import authored


def test_repeated_field_labels_need_a_peer_in_the_same_list_and_cannot_borrow_its_value(tmp_path):
    from copy import deepcopy

    from moparse_eval.document_requirements import _parallel_field_owners

    one = '- Finish; East hall: red granite; West hall: grey brick.'
    other = '- Base; East hall: blue steel; West hall: green slate.'
    for source in (one, one + '\n\n# Separate table\n\n' + other):
        graph = compile_requirement_graph(authored(tmp_path, source), comparison_contract='document_ast')
        assert any(r['reason'] == 'field_sequence_prefix_role_unresolved' for r in graph['unresolved'])
    graph = compile_requirement_graph(authored(tmp_path, one + '\n' + other), comparison_contract='document_ast')
    view = evaluation_projection(graph)
    fields = deepcopy(view['business'])
    fields[0]['role_basis']['parallel_list_columns']['column_source'] = fields[1]['value_source']
    with pytest.raises(ValueError, match='peer evidence'):
        _parallel_field_owners(view['syntax'], fields, view['relations'])






def test_contact_and_cumulative_periods_keep_literal_axis_sources():
    from moparse_eval.field_sequence_requirements import (
        read_field_sequence_requirements,
        read_labelled_record,
    )
    from moparse_eval.period_evidence import full_period_column

    origin = {'path': '<synthetic-row>', 'lines': [6, 6]}
    row = '周榆；Tel：(010)12345678-003；E-mail：contact@example.invalid'
    fields = read_labelled_record(row, origin)['facts']
    assert [(f['subject'], f['attribute'], f['value']) for f in fields] == [
        ('周榆', 'Tel', '(010)12345678-003'), ('周榆', 'E-mail', 'contact@example.invalid')]
    assert all(row[slice(*f['value_source']['text_span'])] == f['value'] and not f['qualifiers'] for f in fields)
    dated = '设备储备；2024年前三季度：15；2024年第三季度：7。'
    report = read_field_sequence_requirements(dated, origin)
    assert not report['blockers']
    assert [(f['qualifiers']['period'], f['value']) for f in report['facts']] == [('2024年前三季度', '15'), ('2024年第三季度', '7')]
    assert all(dated[slice(*f['qualifier_sources']['period']['text_span'])] == f['qualifiers']['period'] for f in report['facts'])
    assert full_period_column('2024 / December 31, 2024')
    assert not full_period_column('2024 / December 31, 2023')
    assert not full_period_column('2024 / February 30, 2024')






def test_explicit_dated_amounts_stop_at_a_new_table_and_respect_local_count_and_ratio():
    source = ('# Accounts\n\nAmounts in USD millions unless otherwise stated. Columns cover 2026; 2025.\n\n'
              '## Activities\n\n- Total assets; 2026: 17; 2025: 12.\n'
              '- Number of customers (in million); 2026: 3; 2025: 2.\n'
              '- Approval rate (%); 2026: 80; 2025: 70.\n\nAn independent report follows.\n\n'
              '- Total assets; 2026: 67; 2025: 88.')
    actual = read_candidate_markdown(source, sample_id='dated-amounts')
    facts = {f['value']: f for f in actual['business']}
    assert facts['17']['qualifiers']['unit'] == 'USD millions' and facts['17']['qualifiers']['currency'] == 'USD'
    assert facts['17']['qualifier_sources']['unit']['lines'] == [3, 3]
    assert facts['3']['qualifiers']['unit'] == 'million' and 'currency' not in facts['3']['qualifiers']
    assert facts['80']['qualifiers']['unit'] == '%' and 'currency' not in facts['80']['qualifiers']
    assert 'unit' not in facts['67']['qualifiers']

DOCUMENT = ('# 治理\n\n## 委員會\n\n本年度，遠海公司的審計委員會由5名成員組成，每年至少召開3次會議。\n\n'
            '## 培訓\n\n董事會秘書接受專業培訓的時間為18小時以上。')


def required_document(tmp_path, text=DOCUMENT):
    original = authored(tmp_path, text)
    graph = compile_requirement_graph(original, comparison_contract='document_ast')
    validate_requirement_graph(graph, expected=original)
    assert graph['unresolved']  # Kept limitations of sentence interpretation.
    assert graph['content_comparison_ready']
    assert len(graph['source_form_units']) == 2
    return graph, evaluation_projection(graph)










def test_numbered_caption_title_proof_needs_its_own_exact_layout_endpoint(tmp_path):
    from moparse_eval.source_obligations import audit_source_obligations

    markdown = '# 试验\n\n![图6：变更增加成本](unused.png)\n\n![图7：变更增加成本](also-unused.png)'
    graph = compile_requirement_graph(authored(tmp_path, markdown), comparison_contract='document_ast')
    inventory = graph['source_obligation_inventory']
    target, = [o for o in inventory['obligations'] if o.get('binding_role') == 'field_binding'
               and o['source']['lines'] == [3, 3]]
    def check(view):
        return next(r for r in audit_source_obligations(inventory, view)['dispositions']
                    if r['obligation_id'] == target['id'])

    exact = check(graph)
    assert exact['status'] == 'explained'
    proof, = exact['evidence']
    assert (proof['identifier'], proof['title']) == ('图6', '变更增加成本')
    assert proof['identifier_source']['text_span'] == [0, 2] and proof['title_source']['text_span'] == [3, 9]
    for wrong in ('title', 'scope', 'line'):
        changed = deepcopy(graph)
        edge, = [e for e in changed['relations'] if e['id'] in proof['relations']]
        if wrong == 'title':
            edge['right']['identity']['caption'] = '图7：变更增加成本'
        elif wrong == 'scope':
            edge['right']['scope'] = ['其他']
        else:
            edge['source']['lines'] = [5, 5]
        assert check(changed)['status'] == 'pending'




def test_whole_literal_can_own_only_the_exact_printed_fragment(tmp_path):
    from moparse_eval.requirement_graph import _text_contains_fragment

    markdown = ('# Terms\n\n- (a) **Closed periods**: Owners may not require delivery:\n'
                '  - during the five days before payment.\n')
    graph = compile_requirement_graph(authored(tmp_path, markdown), comparison_contract='document_ast')
    fragment, = [s for s in graph['sources'] if s['text'] == 'Owners may not require delivery:']
    literal, = [n for n in graph['nodes'] if n.get('kind') == 'text' and n['text'].startswith('(a) Closed periods')]
    assert _text_contains_fragment(literal, fragment)
    disposition, = [d for d in graph['dispositions'] if d['source_id'] == fragment['id']]
    assert disposition['layers']['T']['requirements'] == [literal['id']]
    for key, value in [('lines', [4, 4]), ('text_span', [0, 31]), ('cell', 'other-cell')]:
        bad = {**fragment, 'source': {**fragment['source'], key: value}}
        assert not _text_contains_fragment(literal, bad)
    assert not _text_contains_fragment(literal, {**fragment, 'text': 'Owners may require delivery:'})




NESTED_LIST = ('# 周转指标\n\n- 口径甲\n'
               '  - 周转率：下限≥8；2025年12月31日期末10.5%、月均不适用；2024年12月31日期末9.1%、月均8%。')
NESTED_GRID = ('# 周转指标\n\n<table><tr><th rowspan="2" colspan="2">指标</th><th rowspan="2">下限</th>'
               '<th colspan="2">2025-12-31</th><th colspan="2">2024-12-31</th></tr>'
               '<tr><th>期末（%）</th><th>月均（%）</th><th>期末（%）</th><th>月均（%）</th></tr>'
               '<tr><td>口径甲</td><td>周转率</td><td>≥8</td><td>10.5</td><td>不适用</td>'
               '<td>9.1</td><td>8</td></tr></table>')
































































def test_units_inside_ordinary_words_and_empty_cells_keep_their_actual_roles():
    from moparse_eval.requirement_ast import (
        build_document_ast,
        read_content_ast,
        validate_content_ast,
    )

    text = '每年參閱年報，培訓18小時。'
    source = {'path': 'invented', 'lines': [1, 1]}
    ast = read_content_ast(text, source)
    assert [(n['text'], n['role']) for n in ast['children'] if n['text'] in {'年', '小時'}] == [
        ('年', 'literal'), ('年', 'literal'), ('小時', 'unit')]
    cell = build_document_ast([{'kind': 'table_cell', 'text': '', 'source': {**source, 'cell': 'c1'}}])
    assert len(cell['children']) == 1
    validate_content_ast(cell['children'][0]['content'], lambda source: '')


TRAINING = '董事會秘書接受專業培訓的時間為18小時以上。'
MEETINGS = '委員會每年至少召開3次會議。'


def compile_content_document(tmp_path, text):
    """The production reader/compiler owns requirements; candidates are independent."""
    from moparse_eval.source_obligations import audit_source_obligations

    original = authored(tmp_path, text)
    graph = compile_requirement_graph(original, comparison_contract='document_ast')
    assert audit_source_obligations(graph['source_obligation_inventory'], graph)['source_complete']
    validate_requirement_graph(graph, expected=original)
    return graph, evaluation_projection(graph)


































WEAK_A = '董事會秘書接受專業培訓。'
WEAK_B = '董事會秘書參加專業教育。'
WEAK_CANDIDATE = '董事會秘書進行職業訓練。'














def test_separate_cover_nominals_cannot_invent_a_reporting_proposition(tmp_path):
    text = '# 城市韧性报告2029\n\nUrban Resilience Report\n\n城市韧性分析小组\n\n远岸出版社'
    graph, required = compile_content_document(tmp_path, text)
    assert len(graph['document_ast']['children']) == 4
    # None of these three printed names asserts a subject reporting an object.
    assert required['comparison_coverage']['retained_semantic_requirements']['B'] == []
    assert len(graph['source_form_requirements']) == 3
    assert not any(n.get('attribute', '').lower() == 'report' for n in graph['nodes'])


@pytest.mark.parametrize('label,body', [
    ('拓展合作，支持产业转型', '携手科研伙伴，在多个领域推进联合研究。'),
    ('积极在研究组织分享思想', '在专业会议中，交流新技术的研究成果。'),
    ('参与竞赛，共同培养人才', '参与公开竞赛，贡献题目，鼓励学生探索。'),
])
def test_unparsed_labelled_sentence_is_complete_content_instead_of_an_opaque_scalar(tmp_path, label, body):
    text = '# 研究进展\n\n- ' + label + '：' + body
    graph, required = compile_content_document(tmp_path, text)
    assert len(graph['source_form_requirements']) == 1
    assert required['comparison_coverage']['retained_semantic_requirements']['B'] == []
    assert graph['source_form_requirements'][0]['content']['source']['text_span'] == [0, len(label + '：' + body)]
    assert not graph['semantic_complete']


@pytest.mark.parametrize('nominal', ['储能', '儲能', '智能', '性能', '功能'])
def test_nominal_final_neng_is_not_a_printed_ability_operator(tmp_path, nominal):
    text = '# 研究\n\n' + nominal + '主要包括甲类、乙类。'
    graph, required = compile_content_document(tmp_path, text)
    facts = [n for n in graph['nodes'] if n['id'] in graph['projections']['B']]
    assert [(f['subject'], f['attribute'], f['value']) for f in facts] == [
        (nominal, '包括', '甲类'), (nominal, '包括', '乙类')]
    assert all('modality' not in f['qualifiers'] for f in facts)
    assert 'ability_operator' not in graph['required_matcher_features']
    # An independently printed ability after the complete nominal stays real.
    _, modal = compile_content_document(tmp_path, '# 研究\n\n' + nominal + '能够支持甲类。')
    assert modal['business'][0]['qualifiers']['modality'] == 'ability'


def test_printed_clause_routing_preserves_closed_financial_records(tmp_path):
    text = '# 财务\n\n基金：期初金額13；期末金額24；本期公允價值變動損益11。'
    graph, required = compile_content_document(tmp_path, text)
    assert not graph['source_form_requirements']
    assert [(f['subject'], f['attribute'], f['value']) for f in required['business']] == [
        ('基金', '期初金額', '13'), ('基金', '期末金額', '24'), ('基金', '本期公允價值變動損益', '11')]
    assert graph['comparison_coverage']['responsibility_complete']


def test_printed_clause_routing_preserves_an_explicit_compact_column_inventory(tmp_path):
    text = ('# 财务\n\n於12月31日，金額單位：人民幣千元。各項分別列示2031年金額、佔總資產比，'
            '2030年金額、佔總資產比，金額同比變動、佔總資產比重同比增減。\n\n'
            '- 存貨：2031年18、9%；2030年12、6%；金額同比變動50%；佔總資產比重同比增減3%。')
    graph, required = compile_content_document(tmp_path, text)
    assert graph['semantic_complete'], graph['unresolved']
    assert len(required['business']) == 6
    assert [f['value'] for f in required['business']] == ['18', '9', '12', '6', '50', '3']
    assert not graph['source_form_requirements']


def test_printed_clause_routing_preserves_existing_financial_reason_fields(tmp_path):
    text = ('# 财务\n\n其他收益：2031年末1,357；2030年末-268；增减606.34%；'
            '报告期内变动的主要原因：市场需求变化，相关业务收入上升。')
    graph, required = compile_content_document(tmp_path, text)
    facts = required['business']
    # The established series reader keeps terminal punctuation in T, outside
    # the typed cause value. Both annual positions and the reason must survive.
    assert [(f['attribute'], f['value']) for f in facts] == [
        ('其他收益', '1,357'), ('其他收益', '-268'), ('增减', '606.34'),
        ('报告期内变动的主要原因', '市场需求变化，相关业务收入上升')]
    assert ''.join(n['text'] for n in graph['document_ast']['children'][1]['content']['children']).endswith('上升。')
    assert not any(i['reason'] == 'series_attribute_unavailable' for i in graph['unresolved'])


@pytest.mark.parametrize('marker', ['²', '²⁰'])
def test_terminal_footnote_markers_do_not_join_independent_paragraphs(tmp_path, marker):
    text = '# 风险\n\nThe board approved the proposal.' + marker + '\n\nThe committee considered another matter.'
    graph, required = compile_content_document(tmp_path, text)
    assert not any(n['source'].get('joined_fragments') for n in graph['nodes'])
    assert not any(n.get('source_fragments') for n in required['text'])
    assert ''.join(n['text'] for n in graph['document_ast']['children'][1]['content']['children']).endswith(marker)














def test_repeated_year_columns_only_share_the_unit_in_their_own_list(tmp_path):
    text = ('# 经费\n\n单位：人民币万元。\n\n- 北区\n  - 2026年：17\n  - 2025年：12\n  - 同比：40%\n'
            '- 南区\n  - 2026年：31\n  - 2025年：19\n  - 同比：63%\n'
            '\n# 人员\n\n- 人数\n  - 2026年：18\n  - 2025年：16')
    graph = compile_requirement_graph(authored(tmp_path, text), comparison_contract='document_ast')
    req = evaluation_projection(graph)
    for bank in (req, read_candidate_markdown(text, sample_id=req['sample_id'])):
        fields = bank['business']
        amounts = [f for f in fields if f['value'] in {'17', '12', '31', '19'}]
        assert len(amounts) == 4
        for field in amounts:
            proof = field['qualifier_provenance']['unit']
            assert proof['text'] == '人民币万元' and proof['source']['lines'] == [3, 3]
            assert '单位：人民币万元。'[slice(*proof['source']['text_span'])] == proof['text']
        assert [f['qualifiers']['unit'] for f in fields if f['value'] in {'40','63'}] == ['%', '%']
        assert all('unit' not in f['qualifiers'] for f in fields if f['value'] in {'18','16'})






def test_explicit_comparison_uses_its_own_two_printed_years(tmp_path):
    from moparse_eval.scalar_evidence import validate_scalar_sources
    from moparse_eval.three_layer import canonical

    text = '- 设备余额：2027年35；2026年30；2027年较2026年同比变动17%。'
    graph = compile_requirement_graph(authored(tmp_path, text), comparison_contract='document_ast')
    bank = evaluation_projection(graph)
    fields = bank['business']
    change = fields[-1]
    assert change['qualifiers']['from_period'] == '2026年' and change['qualifiers']['to_period'] == '2027年'
    validate_scalar_sources(fields, bank['text_projection'], canonicalize=canonical)
    for key, period_field in [('from_period', fields[1]), ('to_period', fields[0])]:
        for origin in [{}, period_field['qualifier_sources']['period']]:
            forged = deepcopy(fields)
            forged[-1]['qualifier_sources'][key] = origin
            with pytest.raises(ValueError, match='both years'):
                validate_scalar_sources(forged, bank['text_projection'], canonicalize=canonical)






def test_plural_possessive_does_not_close_a_quotation():
    from moparse_eval.quoted_nominal import scan_quoted_nominals

    source = {'path': 'printed.md', 'lines': [1, 1]}
    for text in ("CPs’ contributions grew.", "The investors' reports arrived."):
        proof = scan_quoted_nominals(text, source)
        assert proof['complete'] and not proof['scopes'] and not proof['errors']
    text = 'The ‘Bonds’ changed.'
    scope, = scan_quoted_nominals(text, source)['scopes']
    assert text[slice(*scope['source']['text_span'])] == '‘Bonds’'
    assert scan_quoted_nominals('The ‘Bonds changed.', source)['errors']








def test_note_for_all_named_records_requires_one_source_stream_and_excludes_the_total():
    from moparse_eval.enumeration_context import shared_record_note

    def entry(kind, number, text, band=None, path='printed-list.md'):
        return {'kind': kind, 'source': {'path': path, 'lines': [number, number]}, 'text': text,
                'parents': [], 'list_span': band}
    heading = entry('text', 1, '下列各人员记录的年初持股数、年末持股数均为原表留空。')
    band = [3, 5]
    first = entry('item', 3, '姓名：甲宁；年龄：47。', band)
    second = entry('item', 4, '姓名：甲宁；年龄：39。', band)
    total = entry('item', 5, '合计；年龄：/。', band)
    note = shared_record_note([heading, first, second, total], 0)
    assert [member['source']['lines'] for member in note['members']] == [[3, 3], [4, 4]]
    assert note['statements']['value']['text'] == '原表留空'
    assert shared_record_note([heading, first, {**second, 'source': {'path': 'other.md', 'lines': [4, 4]}}], 0) is None
    assert shared_record_note([heading, first, second, entry('item', 5, '归属待定。', band)], 0) is None








@pytest.mark.parametrize('source', ['项目：东库；说明：封存；2024年：7。', '项目：东库；2022年：15；2022年：20。'])
def test_named_item_requires_distinct_dated_amounts(source):
    from moparse_eval.field_sequence_requirements import read_field_sequence_requirements
    from moparse_eval.record_ast import read_list_record

    origin = {'path': 'invented-list', 'lines': [4, 4]}
    assert read_list_record(source, origin) is None
    assert not read_field_sequence_requirements(source, origin)['facts']




























def test_dated_rows_and_nested_groups_share_printed_money_until_the_closing_note(tmp_path):
    text = ('# 统计\n\n合计金额，货币单位：人民币万元。\n\n'
            '- 现金：2027年35；2026年20。\n- 负债：\n  - 流动借款：2027年18；2026年13。\n'
            '  - 资产比率：2027年7%；2026年8%。\n\n注：收益根据《企业规则》的定义计算。\n\n- 本期人数：12。')
    graph = compile_requirement_graph(authored(tmp_path, text), comparison_contract='document_ast')
    assert graph['comparison_coverage']['responsibility_complete']
    projected = evaluation_projection(graph)
    candidate = read_candidate_markdown(text, sample_id=projected['sample_id'])
    for facts in (projected['business'], candidate['business']):
        amounts = [f for f in facts if f['attribute'] in {'现金', '流动借款'}]
        assert [(f['value'], f['qualifiers']['period']) for f in amounts] == [
            ('35', '2027年'), ('20', '2026年'), ('18', '2027年'), ('13', '2026年')]
        assert all(f['qualifiers']['unit'] == '人民币万元' and f['qualifiers']['table_caption'] == '合计金额'
                   for f in amounts)
        ratios = [f['qualifiers'] for f in facts if f['attribute'] == '资产比率']
        assert len(ratios) == 2 and all(q['unit'] == '%' and 'currency' not in q for q in ratios)
        following, = [f for f in facts if f['attribute'] == '本期人数']
        assert not {'unit', 'currency', 'table_caption'}.intersection(following['qualifiers'])




def test_table_currency_applies_to_annual_amounts_and_stops_at_percentage_and_missing_rate(tmp_path):
    text = ('# 指标\n\n单位：万元 币种：人民币\n\n'
            '- 指标：生产收入；2028年度：86；2027年度：47；增减率：—。\n'
            '- 服务收入；2028年：84；2027年：70；本期比上年同期增减（%）：20。')
    graph = compile_requirement_graph(authored(tmp_path, text), comparison_contract='document_ast')
    facts = evaluation_projection(graph)['business']
    profits = [f for f in facts if f['qualifiers'].get('period')]
    assert len(profits) == 4
    assert all(f['qualifiers']['unit'] == '万元' and f['qualifiers']['currency'] == '人民币' for f in profits)
    missing, percent = [f for f in facts if not f['qualifiers'].get('period')]
    assert missing['value'] == '—' and missing['qualifiers'] == {}
    assert percent['value'] == '20' and percent['qualifiers'] == {'unit': '%', 'comparison_basis': '本期比上年同期'}








@pytest.mark.parametrize('next_caption', ['截至3月31日止年度，單位：美元千元。', '2026年，單位：美元千元。'])
def test_an_accounting_sign_convention_ends_at_the_next_table(tmp_path, next_caption):
    text = ('# 財務狀況\n\n截至12月31日止年度（收入）/支出，單位：人民幣千元。\n\n'
            '- 費用：2026年(19)；2025年(14)。\n\n' + next_caption + '\n\n- 投資：2026年9；2025年4。')
    graph = compile_requirement_graph(authored(tmp_path, text), comparison_contract='document_ast')
    required = evaluation_projection(graph)
    candidate = read_candidate_markdown(text, sample_id=required['sample_id'])
    for view in [required, candidate]:
        expenses = [f for f in view['business'] if f['attribute'] == '費用']
        investments = [f for f in view['business'] if f['attribute'] == '投資']
        assert len(expenses) == len(investments) == 2
        for field in expenses:
            assert field['qualifiers']['display_sign'] == '（收入）/支出'
            assert field['qualifier_sources']['display_sign']['lines'] == [3, 3]
            assert field['qualifiers']['currency'] == '人民幣'
        for field in investments:
            assert 'display_sign' not in field['qualifiers']
            assert field['qualifiers']['currency'] == '美元'
            assert field['qualifier_sources']['unit']['lines'] == [7, 7]


















def test_flat_records_preserve_group_paths_dates_and_blank_amounts():
    from moparse_eval.three_layer import read_candidate_markdown

    body = '\n'.join(['设备表', '', '（人民币万元）', '',
        '- 范围：设备表；甲组: / 保养费；附注：4；2028年3月31日：14（单位：人民币万元）；2027年3月31日：。',
        '- 范围：设备表；乙组 / 保养费；附注：6；2028年3月31日：19；2027年3月31日：7。',
        '- 范围：设备表；完工(自制)/采购；附注：；2028年3月31日：8%；2027年3月31日：12%。'])
    graph = read_candidate_markdown(body)
    fields = [f for f in graph['business'] if f.get('printed_table_title')]
    assert len(fields) == 6
    indexed = {(f['attribute'], tuple(f['identity_facets'].get('group', [])), f['qualifiers']['period']): f for f in fields}
    fee = indexed['保养费', ('甲组',), '2028年3月31日']
    assert fee['value'] == '14' and fee['qualifiers']['unit'] == '人民币万元' and fee['qualifiers']['note'] == '4'
    origin = fee['row_evidence'][0]['source']
    line = body.splitlines()[origin['lines'][0]-1].removeprefix('- ')
    assert line[slice(*origin['text_span'])] == '甲组:'
    empty = indexed['保养费', ('甲组',), '2027年3月31日']
    assert empty['value'] == '' and empty['value_source']['text_span'][0] == empty['value_source']['text_span'][1]
    other = indexed['保养费', ('乙组',), '2028年3月31日']
    assert other['value'] == '19' and 'unit' not in other['qualifiers']
    assert indexed['完工(自制)/采购', (), '2027年3月31日']['qualifiers']['unit'] == '%'


def test_table_notes_keep_their_own_titled_table_and_stop_at_a_barrier():
    from moparse_eval.adapters import html_cells
    from moparse_eval.three_layer import read_candidate

    def read(separated):
        cells = html_cells('<table><tr><th>指标</th><th>2028年</th><th>2027年</th></tr>'
                           '<tr><td>租金</td><td>11</td><td>9</td></tr><tr><td>设备</td><td>3</td><td>2</td></tr></table>')
        pages = []
        for i, caption in enumerate(['租金明细表', '维修明细表']):
            triple = [{'id': f't{i}', 'kind': 'figure_title', 'text': caption},
                      {'id': f'b{i}', 'kind': 'table', 'cells': cells},
                      {'id': f'n{i}', 'kind': 'vision_footnote', 'text': '附注为本表的组成部分。'}]
            if separated and i:
                triple.insert(2, {'id': 'new', 'kind': 'image', 'text': ''})
            pages.append({'page': i + 1, 'blocks': triple})
        return read_candidate({'sample_id': 'local', 'pages': pages, 'status': 'success'})

    joined = read(False)
    contexts = joined['native_context']['by_block']
    assert [(contexts[f'n{i}']['table_note_owner']['title'], contexts[f'n{i}']['table_note_owner']['table_source']['block'])
            for i in range(2)] == [('租金明细表', 'b0'), ('维修明细表', 'b1')]
    assert not any(i['reason'] == 'prose_endpoint_role_collision' for i in joined['blockers'])
    assert 'table_note_owner' not in read(True)['native_context']['by_block']['n1']


def test_scoped_amount_list_note_has_one_owner_and_retains_an_unparsed_condition():
    from moparse_eval.three_layer import read_candidate_markdown

    body = ('设备表\n\n（人民币万元）\n\n- 范围：设备表；租金；附注：；2028年：17；2027年：8。\n\n'
            '附注为本表的组成部分。')
    correct = read_candidate_markdown(body)
    physical = next(u for u in correct['syntax'] if u['text'] == '附注为本表的组成部分。')
    assert physical['table_note_owner']['title'] == '设备表'
    assert not any(i.get('text', '').startswith('范围：') for i in correct['blockers'])
    changed = read_candidate_markdown(body.replace('2028年：17', '仅在租金上涨时；2028年：17'))
    assert not any(f.get('printed_table_title') for f in changed['business'])
    assert not any(u.get('table_note_owner') for u in changed['syntax'])




def test_two_signature_pages_keep_literal_signer_role_and_date_without_joining_a_claim():
    from moparse_eval.lexical_content import signed_date_offset
    from moparse_eval.three_layer import read_candidate

    date = '2028年3月14日'
    def page(i, signer):
        return {'page': i, 'blocks': [
            {'id': f'p{i}', 'kind': 'text', 'text': f'（本页无正文，为《设备公告》之{signer}签章页）'},
            {'id': f'd{i}', 'kind': 'text', 'text': date}]}
    pages = [page(1, '发行人'), page(2, '主承销商')]
    pages[-1]['blocks'].append({'id': 'next', 'kind': 'text', 'text': '公司仅在交付完成时才付款。'})
    actual = read_candidate({'sample_id': 'signatures', 'pages': pages, 'status': 'success'})
    ends = [e for e in actual['prose_endpoints'] if e['source'].get('block') in {'d1', 'd2'}]
    assert {e['identity']['signer'] for e in ends} == {'发行人', '主承销商'}
    for e in ends:
        owner = e['signer_source']
        marker = pages[owner['page']-1]['blocks'][0]['text']
        assert marker[slice(*owner['text_span'])] == e['identity']['signer']
    assert not any(x.get('signature_declaration') for x in actual['text'] if x['source']['block'] == 'next')
    prefix = '发行人：甲科技有限公司'
    assert signed_date_offset(prefix + date) == len(prefix)
    assert signed_date_offset('交易发生于' + date) is None


def test_flat_explicit_record_keeps_each_date_subcolumn_unit_and_operator():
    from moparse_eval.record_ast import read_explicit_column_record
    text = ('财务指标：设备完好率；标准值：≥75（单位：%）；2028年 / 年末：88（单位：%）；'
            '2028年 / 月均：86（单位：%）；2027年 / 年末：不适用。')
    row = read_explicit_column_record(text, {'path':'#item','text_span':[7,7+len(text)]})
    limit, current, previous = row['children']
    assert limit['operator']['text']=='≥' and limit['number']['text']=='75'
    assert [f['number']['text'] for f in current['children']]==['88','86']
    assert previous['children'][0]['status']['text']=='不适用'
    for f in current['children']:
        for token in [f['label'],f['number'],f['unit']]:
            a,b=token['source']['text_span']
            assert text[a-7:b-7]==token['text']
        a,b=f['period_source']['text_span']
        assert text[a-7:b-7]=='2028年'
    assert read_explicit_column_record(text.replace('月均','年末'),{}) is None
    assert read_explicit_column_record(text.replace('86（单位：%）','86（仅限二季度）'),{}) is None










def test_marked_latex_option_requires_a_single_positive_mark_in_adjacent_fields():
    from moparse_eval.field_sequence_requirements import adjacent_printed_choice

    def unit(text, block):
        return {'text':text,'kind':'text','scope':['申请'],'parents':[],'source':{'path':'doc','block':block,'page':2}}
    question=unit('是否已经受理？','question')
    selected=unit(r'$\surd$ 是','yes')
    empty=unit('□ 否','no')
    fact=adjacent_printed_choice(question,selected,empty)
    assert fact['value']=='是' and fact['value_source']['block']=='yes'
    mark=fact['role_basis']['choices'][0]
    assert selected['text'][slice(*mark['mark_source']['text_span'])]==r'$\surd$'
    assert adjacent_printed_choice(question,selected,unit('√ 否','no')) is None
    assert adjacent_printed_choice(question,selected,{**empty,'scope':['异议']}) is None


def test_bilingual_nominal_identifier_keeps_names_and_excludes_a_printed_action():
    from moparse_eval.lexical_content import bilingual_nominal_label
    assert bilingual_nominal_label('ABC 上海银行')
    assert not bilingual_nominal_label('ABC 上海采购')
    assert not bilingual_nominal_label('ABC 不同意支付')


def test_hyphenated_document_number_keeps_one_local_field_and_its_full_literal(tmp_path):
    for number in ('2031-008', '2031 - 008'):
        text='公告编号：'+number
        required=compile_requirement_graph(authored(tmp_path,text),comparison_contract='document_ast')
        actual=read_candidate_markdown(text)
        native,=[f for f in actual['business'] if f['attribute']=='公告编号']
        assert native['value']==number and native['source']['text_span']==[5,len(text)]
        assert native['source']['attribute_source']['text_span']==[0,4]
        assert not actual['blockers']
        assert not required['unresolved']
        assert len(required['comparison_coverage']['retained_semantic_requirements']['B'])==1
        assert not required['source_form_requirements']
























def test_native_statement_roles_with_empty_line_numbers_bind_only_their_own_block_and_cell():
    from moparse_eval.source_obligations import _same_statement

    source = {'path': 'sdk', 'lines': [], 'block': 'entry', 'page': 2, 'cell': 'row-2/left', 'text_span': [12, 17]}
    assert _same_statement(source, dict(source))
    for wrong in ({'block': 'other'}, {'page': 3}, {'cell': 'row-2/right'}, {'block_lines': [2, 2]}, {'text_span': [11, 16]}):
        assert not _same_statement(source, {**source, **wrong})


def test_whitespace_cell_stays_an_empty_source_and_rejects_hidden_content():
    from moparse_eval.requirement_ast import read_content_ast, validate_content_ast

    original = '\xa0 \xa0'
    node = read_content_ast(original, {'path': 'grid', 'cell': 'r1c1'})
    validate_content_ast(node, lambda source: original)
    with pytest.raises(ValueError):
        validate_content_ast(node, lambda source: ' 3 ')


def test_full_source_bank_preserves_fields_owned_by_the_record_and_rejects_a_forged_cut():
    from moparse_eval.scalar_evidence import validate_scored_scalars
    from moparse_eval.three_layer import canonical

    graph = read_candidate_markdown('4、海风贸易有限公司，注册资本240万美元；注册地址：和平路8号；法定代表人：刘敏；经营范围：进出口贸易。')
    fields = [f for f in graph['business'] if f.get('attribute') == '注册资本']
    assert len(fields) == 1
    def check(bank, active):
        validate_scored_scalars(active, bank['text_projection'], canonicalize=canonical, complete=bank)

    check(graph, [])
    check(graph, fields)
    missing = deepcopy(graph)
    missing['business'] = [f for f in missing['business'] if f['id'] != fields[0]['id']]
    with pytest.raises(ValueError):
        check(missing, [])
    with pytest.raises(ValueError):
        check(graph, [{**fields[0], 'value': '241'}])
    forged = deepcopy(graph)
    f = next(f for f in forged['business'] if f['id'] == fields[0]['id'])
    f['value_source']['text_span'][0] += 1
    with pytest.raises(ValueError):
        check(forged, [])
























def test_compound_modifier_spelling_preserves_the_rest_of_the_statement_and_protects_names():
    from moparse_eval.lexical_content import clause_decision

    sentence = 'Probability-based filters use the output-to-GDP ratio.'
    sentence = sentence.replace('Probability', 'The probability')
    actual = sentence.replace('probability-based', 'probabilitybased').replace('to-GDP', 'toGDP')
    assert clause_decision(sentence, actual)['rule'] == 'same_printed_compound_modifier'
    for required, candidate in [(sentence, actual.replace('GDP', 'GNP')),
                                 ('They re-sign the form.', 'They resign the form.'),
                                 ('The code is "model-based weights".', 'The code is "modelbased weights".')]:
        proof = clause_decision(required, candidate)
        assert not proof or proof['status'] != 'equivalent'


def test_only_a_damaged_formula_in_the_same_defined_slot_can_prove_a_conflict():
    from moparse_eval.lexical_content import clause_decision

    statement = 'The charge is calculated as (a − b) × c, where c is the rate.'
    damaged = statement.replace('(a − b)', '((a − b)')
    proof = clause_decision(statement, damaged)
    assert proof['rule'] == 'unbalanced_delimiters_in_the_locally_defined_formula'
    for side, text in [('required', statement), ('actual', damaged)]:
        a, b = proof[side]['span']
        assert text[a:b] == proof[side]['text']
    for candidate in [damaged.replace('charge', 'deposit'), statement.replace('(a − b)', '((a − b))')]:
        decision = clause_decision(statement, candidate)
        assert not decision or decision['rule'] != proof['rule']


def test_wrapped_equality_or_separator_in_a_numbered_title_only_changes_its_printed_slot():
    from moparse_eval.lexical_content import clause_decision

    equation = '注：平均价格＝销售收入/销售量；成本率＝销售成本/销售收入。'
    wrapped = equation.replace('＝', ' (=) ')
    citation = '本期依《工业公告第22号——能源用量》核对。'
    alternate = citation.replace('——', '一一')
    for left, other, rule in [(equation, wrapped, 'same_printed_equations_with_wrapped_equal_sign'),
                               (citation, alternate, 'same_quoted_document_title_number_and_subtitle')]:
        assert clause_decision(left, other)['rule'] == rule
    for left, other in [(equation, wrapped.replace('销售量', '库存量')), (equation, wrapped.replace(' (=) ', ' (>) ', 1)),
                        (citation, alternate.replace('22', '23')), (citation, alternate.replace('用量', '价格'))]:
        decision = clause_decision(left, other)
        assert not decision or decision['status'] != 'equivalent'




def test_only_a_repeated_typed_running_title_is_removed_from_candidate_prose_endpoints():
    from moparse_eval.three_layer import read_candidate

    def read(text, kind, count):
        return read_candidate({'sample_id':'independent','pipeline':'test','status':'completed', 'relations':[],
            'pages':[{'page':i + 1, 'blocks':[{'id':f'unit-{i}', 'native_path':f'unit-{i}', 'kind':kind,
                'text':text, 'text_format':'plain', 'native_sequence':[i + 1, 1]}]} for i in range(count)]})
    title = 'Airline Annual Financial Report 2030'
    for text, kind, count, remembered in [(title, 'page_footer', 2, 2), (title, 'page_footer', 1, 0),
            (title, 'text', 2, 0), ('Revenue was USD 400.', 'page_footer', 2, 0)]:
        graph = read(text, kind, count)
        literals = [row for row in graph['text'] if row['text'] == text]
        assert sum(s['text'] == text for s in graph['text_projection']['source_fragments']) == count
        assert sum('running_report_title' in row for row in literals) == remembered
        if remembered:
            assert not any(row['reason'] == 'prose_endpoint_role_collision' for row in graph['blockers'])








def test_printed_math_equivalence_preserves_all_variable_indices_operators_and_definitions():
    from moparse_eval.lexical_content import clause_decision

    text = 'Cost is calculated as (aₜ − bₜ) × Rateₜ₋₁, where aₜ is the total annual demand and bₜ is prior supply.'
    tex = r'Cost is calculated as \( (a_{t} - b_{t}) \times \text{Rate}_{t-1} \) , where \( a_{t} \) is the total annual demand and \( b_{t} \) is prior supply.'
    for variant, status in [(tex, 'equivalent'), (tex.replace('t-1', 't+1'), 'conflict'),
            (tex.replace('- b_', '+ b_'), 'conflict'), (tex.replace('Rate', 'Loss'), 'conflict')]:
        proof = clause_decision(text, variant)
        assert proof['status'] == status
        assert proof['rule'] == 'printed_formula_operators_indices_and_source_definitions'
        for raw, side in [(text, 'required'), (variant, 'actual')]:
            a, b = proof[side]['span']
            assert 'Rate' in raw[a:b] or 'Loss' in raw[a:b]
    for variant in [tex.replace('prior supply', 'future supply'), tex.replace('t-1', 't}−{1'),
                    tex.replace('Cost is', 'Revenue is'), tex.replace('\\times', '\\unknown')]:
        proof = clause_decision(text, variant)
        assert not proof or proof['status'] != 'equivalent'




def test_math_extension_preserves_existing_literal_projection_outside_supported_notation():
    from moparse_eval.expected_readback import elements

    raw = r'Value: $\frac{a_{1}\;x\;b_{2}}{D}$.'
    record, = elements(raw)
    assert record.raw == raw
    assert record.text == r'Value: $\frac{a_{1};x;b_{2}}{D}$.'













































@pytest.mark.parametrize("kind", ["header", "footer", "page_header", "page_footer"])
@pytest.mark.parametrize("representation", ["plain", "markdown"])
def test_native_page_band_owns_its_possessive_document_label(kind, representation):
    from moparse_eval.three_layer import read_candidate

    def graph(text, source_role):
        return read_candidate({"sample_id": "controlled", "pipeline": "test", "relations": [],
            "pages": [{"page": 1, "blocks": [{"id": "band", "native_path": "source/5",
                "kind": source_role, "text_format": representation, "text": text}]}]})

    for literal in ("Auditor’s Interim Review", "Directors’ Report", "Treasurer's Message"):
        typed = graph(literal, kind)
        node, = typed["syntax"]
        assert node["kind"] == ("page_footer" if "footer" in kind else "page_header")
        assert node["syntax_evidence"]["native_page_role"] == kind
        assert node["source"]["path"] == "source/5" and node["text"] == literal
        assert not any(issue["reason"] == "narrative_predicate_unresolved" for issue in typed["blockers"])
        assert any(fragment["text"] == literal for fragment in typed["text_projection"]["source_fragments"])
        ordinary, = graph(literal, "text")["syntax"]
        assert ordinary["kind"] == "text" and "native_page_role" not in ordinary["syntax_evidence"]

    for literal in ("Revenue: 400 USD", "Auditor’s Review: revenue fell 8%.", "The board must not approve transfers."):
        typed = graph(literal, kind)
        assert not any("native_page_role" in node["syntax_evidence"] for node in typed["syntax"])
        if representation == "markdown" or kind in ("header", "footer"):
            body = graph(literal, "text")
            assert [(f["role"], f["attribute"], f["value"]) for f in typed["business"]] == [
                (f["role"], f["attribute"], f["value"]) for f in body["business"]]
