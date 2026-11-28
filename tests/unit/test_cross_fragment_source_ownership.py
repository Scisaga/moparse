"""Invented end-to-end source joins, boundaries and responsibility partitions."""

from copy import deepcopy

import pytest

from moparse_eval.document_requirements import _original_content_sources, _same_record
from moparse_eval.requirement_graph import (
    _semantic_literal,
    compile_requirement_graph,
    evaluation_projection,
    validate_requirement_graph,
)
from tests.unit.test_cjk_circumstance_contract import authored


def production(tmp_path, text):
    expected = authored(tmp_path, text)
    graph = compile_requirement_graph(expected, comparison_contract='document_ast')
    validate_requirement_graph(graph, expected=expected)
    return expected, graph, evaluation_projection(graph)






def test_local_join_cut_keeps_nonzero_offsets_partial_ends_and_real_whitespace():
    first = {'path': 'invented', 'lines': [3, 3], 'text_span': [7, 15], 'block': 'a'}
    middle = {'path': 'invented', 'lines': [5, 5], 'text_span': [2, 8], 'block': 'b'}
    last = {'path': 'invented', 'lines': [7, 7], 'text_span': [9, 16], 'block': 'c'}
    source = {**first, 'text_span': [10, 25], 'joined_fragments': [
        {'source': first, 'text': 'AB  CD E', 'projected_text': 'AB CD E', 'joined_span': [0, 7]},
        {'source': middle, 'text': ' middle', 'projected_text': 'middle', 'joined_span': [8, 14]},
        {'source': last, 'text': 'last ZZ', 'joined_span': [15, 22]},
    ]}
    # The middle raw source really has seven characters, including its space.
    source['joined_fragments'][1]['source'] = {**middle, 'text_span': [2, 9]}
    assert _original_content_sources(source) == [
        {**first, 'text_span': [11, 15]},
        {**middle, 'text_span': [2, 9]},
        {**last, 'text_span': [9, 12]},
    ]
    inserted = {**source, 'text_span': [14, 15]}
    assert _original_content_sources(inserted) == []  # inserted join space


@pytest.mark.parametrize('mutation', ['offset', 'source', 'order', 'delete', 'gap', 'literal'])
def test_full_graph_source_guard_rejects_changed_join_provenance(tmp_path, mutation):
    parts = ['背景。The board', 'shall pay 17 credits', 'only if approved by 4 directors.']
    expected, graph, _ = production(tmp_path, '# Governance\n\n' + '\n\n'.join(parts))
    source = deepcopy(next(n['source'] for n in graph['nodes'] if n['source'].get('joined_fragments')))
    fragments = source['joined_fragments']
    if mutation == 'offset':
        fragments[0]['source']['text_span'][0] += 1
    elif mutation == 'source':
        fragments[1]['source']['lines'] = [7, 7]
    elif mutation == 'order':
        fragments[1], fragments[2] = fragments[2], fragments[1]
    elif mutation == 'delete':
        fragments.pop(1)
    elif mutation == 'gap':
        fragments[1]['joined_span'][0] += 1
    else:
        fragments[1]['text'] = fragments[1]['text'].replace('17', '18')
    assert _semantic_literal(graph['sources'], source) is None
    changed = deepcopy(graph)
    fact = next(n for n in changed['nodes'] if n['source'].get('joined_fragments'))
    fact['source'] = source
    with pytest.raises(ValueError):
        validate_requirement_graph(changed, expected=expected)






def test_equal_literal_does_not_substitute_a_different_original_native_object():
    a = {'path': 'invented', 'lines': [], 'block': 'a', 'native_path': '/a', 'text_span': [0, 4]}
    assert not _same_record(a, {**a, 'block': 'b'})
    assert not _same_record(a, {**a, 'native_path': '/b'})
    assert not _same_record(a, {**a, 'cell': 'other'})
