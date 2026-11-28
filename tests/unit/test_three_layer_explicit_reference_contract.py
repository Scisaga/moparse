"""Independent reference oracles through the public expected/native entrypoints."""

from copy import deepcopy

import pytest

from moparse_eval.requirement_graph import compile_requirement_graph, validate_requirement_graph
from moparse_eval.saved_native import read_saved_native
from moparse_eval.three_layer import read_candidate

PATH = '<reference-contract>'
SAMPLE = 'invented-reference-contract'


def expected(*lines, heading=None):
    targets = []
    context = [{'text': heading, 'source': {'path': PATH, 'lines': [1, 1]}}] if heading else []
    for number, text in enumerate(([heading] if heading else []) + list(lines), 1):
        is_heading = bool(heading and number == 1)
        targets.append({'id': f'source:{number}', 'kind': 'heading' if is_heading else 'text',
                        'text': text, 'raw_text': text, 'raw': text,
                        'reference': {'path': PATH, 'lines': [number, number]}, 'cells': [], 'parents': [],
                        'has_children': False, 'context': [heading] if heading else [],
                        'selected_heading_context': context, 'outside_selection_context': [],
                        'pages': [1], 'heading_level': 1 if is_heading else None})
    return {'sample_id': SAMPLE, 'document_id': 'invented-document', 'source_pages': [1],
            'standard': 'expected_only', 'scope': [{'lines': [1, len(targets)], 'pages': [1],
                'declared_source_pages': [1], 'outside_source_pages': []}], 'targets': targets}


def bindings(graph):
    return [(edge['left']['owner'], edge['right']) for edge in graph['relations']
            if edge['type'] == 'explicit_reference_target']




def test_ownerless_navigation_has_positive_nonbusiness_disposition_but_pending_relation_scope():
    graph = compile_requirement_graph(expected('See Note 3.'))
    assert graph['projections']['B'] == []
    assert not graph['semantic_complete']
    assert any(issue['reason'] == 'reference_owner_scope_unproven' and issue['layers'] == ['L']
               for issue in graph['unresolved'])
    assert not any('B' in issue['layers'] for issue in graph['unresolved'])
    assert all(row['layers']['B']['status'] == 'not_applicable' for row in graph['dispositions'])
    assert graph['explicit_references'][0]['owner_proof'] is None




def test_unknown_neighbor_cannot_be_declared_navigation_nonbusiness():
    graph = compile_requirement_graph(expected('See Note 3. Business conditions evolve unpredictably.', heading='North'))
    assert not graph['semantic_complete']
    assert any('Business conditions' in issue['text'] and 'B' in issue['layers'] for issue in graph['unresolved'])
    assert any(row['layers']['B']['status'] == 'unresolved' for row in graph['dispositions'])


def test_a_scope_label_without_an_actual_heading_cannot_own_a_reference():
    declaration = expected('See Note 3.')
    declaration['targets'][0]['context'] = ['North']
    declaration['targets'][0]['selected_heading_context'] = [
        {'text': 'North', 'source': {'path': PATH, 'lines': [99, 99]}}]
    graph = compile_requirement_graph(declaration)
    assert graph['explicit_references'][0]['owner_proof'] is None
    assert not graph['semantic_complete']
    assert any(item['reason'] == 'reference_owner_scope_unproven' for item in graph['unresolved'])


def test_a_known_reference_prefix_cannot_hide_an_uninterpreted_field_tail():
    graph = compile_requirement_graph(expected('Revenue: See Note 3 about future planning.', heading='North'))
    assert not graph['semantic_complete']
    assert graph['projections']['B'] == []
    assert any('B' in item['layers'] and 'future planning' in item['text'] for item in graph['unresolved'])


def test_reference_role_metadata_is_frozen_by_the_public_graph_guard():
    declaration = expected('See Note 3.', heading='North')
    graph = compile_requirement_graph(declaration)
    graph['reference_roles'][0]['text'] = 'Invented directive'
    with pytest.raises(ValueError, match='reference_roles'):
        validate_requirement_graph(graph, expected=declaration)


def test_docling_reference_text_uses_its_own_native_heading_source():
    texts = [{'self_ref': '#/texts/0', 'label': 'section_header', 'text': 'North', 'level': 1,
              'parent': {'$ref': '#/body'}, 'prov': [{'page_no': 1}]},
             {'self_ref': '#/texts/1', 'label': 'text', 'text': 'See Clause 2.4(a).',
              'parent': {'$ref': '#/texts/0'}, 'prov': [{'page_no': 1}]}]
    document = {'body': {'self_ref': '#/body', 'children': [{'$ref': '#/texts/0'}, {'$ref': '#/texts/1'}]},
                'texts': texts, 'tables': [], 'pictures': [], 'pages': {'1': {'size': {'width': 100, 'height': 100}}}}
    native = {'documents': [{'document': document}], 'pages': [{'page': 1, 'branch': 'docling',
                                                               'raw': {'native_document': '#/documents/0'}}]}
    observation = {'sample_id': SAMPLE, 'pipeline': 'invented-docling', 'status': 'completed',
                   'pages': [{'page': 1, 'blocks': []}], 'relations': []}
    before = deepcopy(native)
    observation = read_saved_native(native, observation)
    graph = read_candidate(observation)
    assert graph['business'] == []
    [reference] = graph['explicit_references']
    assert reference['target']['identifier'] == '2.4(a)'
    assert reference['directive_source']['path'] == '#/documents/0/document/texts/1'
    assert reference['owner_proof']['evidence'][0]['source']['path'] == '#/documents/0/document/texts/0'
    assert native == before
