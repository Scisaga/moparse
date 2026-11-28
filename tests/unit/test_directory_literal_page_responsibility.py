"""Declared directories bind literal page slots, parent groups and headings."""

from copy import deepcopy

import pytest

from moparse_eval.requirement_graph import (
    compile_requirement_graph,
    evaluation_projection,
    validate_requirement_graph,
)
from moparse_eval.source_obligations import audit_source_obligations
from tests.unit.test_cjk_circumstance_contract import authored

TEXT = '# Contents\n\n## North\n\n- Safety and Review Committee: 017\n\n## South\n\n- Notes to the Accounts: 028'


def production(tmp_path):
    original = authored(tmp_path, TEXT)
    graph = compile_requirement_graph(original, comparison_contract='document_ast')
    validate_requirement_graph(graph, expected=original)
    return original, graph, evaluation_projection(graph)






@pytest.mark.parametrize('change', ['drop_page_edge', 'drop_parent_edge', 'borrow_page', 'borrow_parent', 'invent_attribute'])
def test_literal_navigation_proof_requires_its_own_source_slots_and_relations(tmp_path, change):
    _, graph, _ = production(tmp_path)
    changed = deepcopy(graph)
    facts = [f for f in changed['nodes'] if f['id'] in changed['projections']['B']]
    first, second = facts
    if change.startswith('drop_'):
        kind = 'toc_entry_page' if change == 'drop_page_edge' else 'toc_parent'
        edge = next(e for e in changed['relations'] if e['type'] == kind)
        changed['relations'].remove(edge)
        changed['projections']['L'].remove(edge['id'])
    elif change == 'borrow_page':
        first['value_source'] = deepcopy(second['value_source'])
    elif change == 'borrow_parent':
        first['row_evidence'][-1] = deepcopy(second['row_evidence'][-1])
    else:
        first['attribute_source'] = deepcopy(first['value_source'])
    audited = audit_source_obligations(changed['source_obligation_inventory'], changed)
    assert not audited['semantic_complete']
