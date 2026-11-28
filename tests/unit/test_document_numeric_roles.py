"""Numbers in text do not acquire a quantity contract from their glyphs."""

from copy import deepcopy

import pytest

from moparse_eval.requirement_graph import (
    compile_requirement_graph,
    evaluation_projection,
    validate_requirement_graph,
)
from tests.unit.test_cjk_circumstance_contract import authored


def production(tmp_path, body):
    original = authored(tmp_path, '# Records\n\n' + body)
    graph = compile_requirement_graph(original, comparison_contract='document_ast')
    validate_requirement_graph(graph, expected=original)
    return original, graph, evaluation_projection(graph)








@pytest.mark.parametrize('mutation', ['basis', 'source', 'role', 'delete'])
def test_forged_numeric_role_or_neighbor_unit_is_rejected(tmp_path, mutation):
    original, graph, _ = production(tmp_path, '董事會秘書接受專業培訓的時間為18小時以上。')
    changed = deepcopy(graph)
    leaf = next(n for n in changed['document_ast']['children'][1]['content']['children'] if n['text'] == '18')
    if mutation == 'basis':
        leaf['numeric_context']['unit']['text'] = '年'
    elif mutation == 'source':
        leaf['numeric_context']['unit']['source']['lines'] = [1, 1]
    elif mutation == 'role':
        leaf['numeric_context']['dimension'] = 'literal'
    else:
        leaf.pop('numeric_context')
    with pytest.raises(ValueError):
        validate_requirement_graph(changed, expected=original)
