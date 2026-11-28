"""Independent text-only literal-label, provenance and final-outcome probes."""

from copy import deepcopy

import pytest

from moparse_eval.requirement_graph import (
    compile_requirement_graph,
    evaluation_projection,
    validate_requirement_graph,
)
from tests.unit.test_cjk_circumstance_contract import authored
from tests.validation.lite_stage5_assertions import IEA, check_literal_source

SOURCE = '# Disclosures\n\nNote: (2) Regional clients hold valid service contracts.'
DEFINITIONS = ('# Hardware\n\nNote: kW = kilowatt; GWh = gigawatt hour.\n\n'
               'Different projections can lead to uncertain estimates.')


def production(tmp_path, text=SOURCE):
    expected = authored(tmp_path, text)
    graph = compile_requirement_graph(expected, comparison_contract='document_ast')
    validate_requirement_graph(graph, expected=expected)
    return expected, graph, evaluation_projection(graph)










@pytest.mark.parametrize('mutation', ['delete', 'duplicate', 'source', 'offset'])
def test_source_Oracle_rejects_full_source_with_incomplete_or_wrong_literal_projection(tmp_path, mutation):
    expected, graph, _ = production(tmp_path, SOURCE)
    target = expected['targets'][1]
    independent = {**expected, 'sample_id': IEA}
    # Only this invented field's source location is renamed for the helper's
    # finite syntax declaration; no real source text is used as candidate.
    target = deepcopy(target)
    target['reference']['lines'] = [914, 914]
    changed = deepcopy(graph)
    for n in changed['nodes']:
        if n['source'].get('lines') == [3, 3]:
            n['source']['lines'] = [914, 914]
    check_literal_source(changed, independent, target)
    label = next(n for n in changed['nodes'] if n.get('kind') == 'text' and n['text'] == 'Note')
    if mutation == 'delete':
        changed['projections']['T'].remove(label['id'])
    elif mutation == 'duplicate':
        duplicate = {**deepcopy(label), 'id': 'extra-literal'}
        changed['nodes'].append(duplicate)
        changed['projections']['T'].append(duplicate['id'])
    elif mutation == 'source':
        label['source']['path'] = 'different-source'
    else:
        label['source']['text_span'] = [1, 5]
    with pytest.raises(AssertionError):
        check_literal_source(changed, independent, target)




def test_source_Oracle_cannot_exempt_an_equation_sign_inside_a_literal_value(tmp_path):
    expected, graph, _ = production(tmp_path, DEFINITIONS)
    target = deepcopy(expected['targets'][1])
    target['reference']['lines'] = [914, 914]
    independent = {**expected, 'sample_id': IEA}
    changed = deepcopy(graph)
    for node in changed['nodes']:
        if node['source'].get('lines') == [3, 3]:
            node['source']['lines'] = [914, 914]
    check_literal_source(changed, independent, target)
    value = next(n for n in changed['nodes'] if n.get('kind') == 'text' and n['text'] == 'kW = kilowatt')
    changed['nodes'].remove(value)
    changed['projections']['T'].remove(value['id'])
    for start, end in [(6, 8), (11, 19)]:
        node = {**deepcopy(value), 'id': value['id'] + f':{start}',
                'text': target['raw_text'][start:end],
                'source': {**deepcopy(value['source']), 'text_span': [start, end]}}
        changed['nodes'].append(node)
        changed['projections']['T'].append(node['id'])
    with pytest.raises(AssertionError, match='missing literal responsibility'):
        check_literal_source(changed, independent, target)






def test_unbound_table_note_qualifier_remains_rejected_instead_of_certifying_a_source(tmp_path):
    # Retain the independently discovered unsupported case. It is outside
    # the fixed two samples and supplies no accepted table/source capability.
    source = '# Disclosures\n\n| Name | Note |\n| --- | --- |\n| Orion | 18 MW |'
    with pytest.raises(ValueError, match='qualifier note None'):
        production(tmp_path, source)
