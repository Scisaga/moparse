"""Authored means/purpose operations, independent main facts and mutations."""


import pytest

from moparse_eval.narrative_requirements import read_narrative
from moparse_eval.source_requirements import plan_field_body

TEXT = "By integrating accounts and products, we build a platform.\n"






@pytest.mark.parametrize('text', ['THE INTEGRATED FINANCE STRATEGY',
    'Integrated finance-enabled core competitive moat and customer development'])
def test_participial_modifiers_and_hyphenated_nominals_do_not_invent_finite_subjects(text):
    reading = read_narrative(text, {'path': '<authored-nominal-heading>', 'lines': [1, 1]})
    assert not reading['facts'] and not reading['complete']


def test_action_tokens_inside_a_url_do_not_create_a_label_and_narrative_body():
    text = 'Regional deployment. https://example.test/integrated-services/provides-tools'
    assert plan_field_body(text, {'path': '<authored-uri>', 'lines': [1, 1]}) is None
