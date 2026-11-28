"""One source-bound parent responsibility, while independent relations survive."""

from copy import deepcopy

import pytest

from moparse_eval.document_requirements import _without_grammar_analysis
from moparse_eval.requirement_graph import (
    compile_requirement_graph,
    evaluation_projection,
    validate_requirement_graph,
)
from tests.unit.test_cjk_circumstance_contract import authored

BODY = 'The archive retains security code 004721 for the retired issue.'


def production(tmp_path):
    text = '# Terms\n\n' + BODY
    original = authored(tmp_path, text)
    graph = compile_requirement_graph(original, comparison_contract='document_ast')
    validate_requirement_graph(graph, expected=original)
    return original, graph, evaluation_projection(graph)




@pytest.mark.parametrize('kind', ['heading_parent', 'heading_membership', 'heading_order',
                                'list_membership', 'prose_reading_order'])
def test_relation_type_and_shared_source_cannot_erase_a_distinct_responsibility(tmp_path, kind):
    _, graph, required = production(tmp_path)
    # A controlled, independently injected relation tests the filter boundary;
    # it is not a pre-filled substitute for the production-chain cases above.
    changed = deepcopy(required)
    original_scope = next(e for e in changed['relations'] if e['type'] == 'prose_heading_membership')
    independent = {**deepcopy(original_scope), 'type': kind, 'id': 'independent:test'}
    changed['relations'].append(independent)
    retained = _without_grammar_analysis(changed, graph['source_form_requirements'])
    assert independent in retained['relations']
    assert original_scope not in retained['relations']


@pytest.mark.parametrize('mutation', ['different_parent', 'different_endpoint', 'different_origin',
                                     'borrowed_provenance', 'unowned_span'])
def test_parent_responsibility_needs_both_endpoints_and_its_actual_source(tmp_path, mutation):
    _, graph, required = production(tmp_path)
    changed = deepcopy(required)
    edge = next(e for e in changed['relations'] if e['type'] == 'prose_heading_membership')
    if mutation == 'different_parent':
        edge['left'] = ['Elsewhere']
    elif mutation == 'different_endpoint':
        edge['right']['scope'] = ['Elsewhere']
    elif mutation == 'different_origin':
        edge['source']['lines'] = [5, 5]
    elif mutation == 'borrowed_provenance':
        edge['scope_evidence']['sources'][0]['lines'] = [5, 5]
    else:
        edge['source']['text_span'] = [0, len(BODY) + 1]
    retained = _without_grammar_analysis(changed, graph['source_form_requirements'])
    assert edge in retained['relations']
    assert not retained['content_relation_ownership']
