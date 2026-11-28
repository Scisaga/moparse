"""Literal words inside a bound scalar key are not extra prose operators."""

from copy import deepcopy

import pytest

from moparse_eval.requirement_graph import compile_requirement_graph
from moparse_eval.source_obligations import audit_source_obligations
from tests.unit.test_cjk_circumstance_contract import authored


@pytest.mark.parametrize('mutation', ['delete', 'wrong_label', 'borrow_value'])
def test_scalar_label_role_proof_requires_its_own_complete_field_binding(tmp_path, mutation):
    text = '# Metrics\n\nCoverage of local and regional hospitals: 88%.\n\nOther coverage: 57%.'
    original = authored(tmp_path, text)
    graph = compile_requirement_graph(original, comparison_contract='document_ast')
    changed = deepcopy(graph)
    fact = next(n for n in changed['nodes'] if n.get('attribute') == 'Coverage of local and regional hospitals')
    edge = next(e for e in changed['relations'] if e.get('fact_id') == fact['id'] and e['type'] == 'field_binding')
    if mutation == 'delete':
        changed['relations'].remove(edge)
    elif mutation == 'wrong_label':
        edge['right']['attribute'] = 'Other coverage'
    else:
        fact['value_source']['lines'] = [5, 5]
    audited = audit_source_obligations(changed['source_obligation_inventory'], changed)
    and_obligation = next(o for o in changed['source_obligation_inventory']['obligations'] if o['text'] == 'and')
    row = next(r for r in audited['dispositions'] if r['obligation_id'] == and_obligation['id'])
    assert row['status'] == 'pending'
