"""Independent final-Markdown oracles for four explicitly headed measurements.

The four answers, roles, qualifiers, raw spans, and weights are hand authored.
No compiler/reader output supplies an expected answer or a source position.
"""

from collections import Counter
from copy import deepcopy

import pytest

from moparse_eval.expected_readback import markdown_observation
from moparse_eval.three_layer import compile_markdown, read_candidate

SAMPLE = "invented-header-paths"
HEADING = "# Review\n\n## Revenue\n\n"
BASIS = "截至12月31日止年度"
SCHEMA = (BASIS + "。金額單位：人民幣千元。列说明："
          "2027年金額、佔總收入比（%）；2026年金額、佔總收入比（%）。")
COMPACT = HEADING + SCHEMA + "\n\n- North\n  - Delta：2027年17、60%；2026年11、55%\n"
SPLIT = (HEADING + SCHEMA + "\n\n- North\n  - Delta\n"
         "    - 2027年金額：17\n    - 2027年佔總收入比：60%\n"
         "    - 2026年金額：11\n    - 2026年佔總收入比：55%\n")
TABLE_BODY = (
    '<table><tr><th rowspan="3" scope="col">Group</th><th rowspan="3" scope="col">Item</th>'
    '<th id="basis" colspan="4" scope="colgroup">截至12月31日止年度</th></tr>'
    '<tr><th id="y27" colspan="2" scope="colgroup">2027年</th>'
    '<th id="y26" colspan="2" scope="colgroup">2026年</th></tr>'
    '<tr><th id="a27" scope="col">金額人民幣千元</th><th id="s27" scope="col">佔總收入比</th>'
    '<th id="a26" scope="col">金額人民幣千元</th><th id="s26" scope="col">佔總收入比</th></tr>'
    '<tr><th scope="rowgroup">North</th><th scope="row">Delta</th>'
    '<td id="value-a27" headers="basis y27 a27">17</td>'
    '<td id="value-s27" headers="basis y27 s27">60%</td>'
    '<td id="value-a26" headers="basis y26 a26">11</td>'
    '<td id="value-s26" headers="basis y26 s26">55%</td></tr></table>'
)
TABLE = HEADING + TABLE_BODY
FIELDS = [
    BASIS + " / 2027年 / 金額人民幣千元：17",
    BASIS + " / 2027年 / 佔總收入比：60%",
    BASIS + " / 2026年 / 金額人民幣千元：11",
    BASIS + " / 2026年 / 佔總收入比：55%",
]
PATH_BODY = "North: / Delta；" + "；".join(FIELDS)
PATH = HEADING + PATH_BODY
REFERENCES = {"compact": COMPACT, "list": SPLIT, "table": TABLE}

# Each tuple is an independent scalar, not a row-name question or a unit vote.
# subject, attribute, value, period, unit, currency, period basis, group, role.
FOUR = [
    ("Delta", "金額", "17", "2027年", "人民幣千元", "人民幣", BASIS, "North", "metric"),
    ("Delta", "佔總收入比", "60", "2027年", "%", None, BASIS, "North", "metric"),
    ("Delta", "金額", "11", "2026年", "人民幣千元", "人民幣", BASIS, "North", "metric"),
    ("Delta", "佔總收入比", "55", "2026年", "%", None, BASIS, "North", "metric"),
]
RAW_VALUE_SPANS = {("金額", "2027年"): [45, 47], ("佔總收入比", "2027年"): [76, 79],
                   ("金額", "2026年"): [110, 112], ("佔總收入比", "2026年"): [141, 144]}
RAW_VALUES = {("金額", "2027年"): "17", ("佔總收入比", "2027年"): "60%",
              ("金額", "2026年"): "11", ("佔總收入比", "2026年"): "55%"}
WORDS = Counter({"Review": 1, "Revenue": 1, "North": 1, "Delta": 1, BASIS: 4,
                 "2027年": 2, "2026年": 2, "金額": 2, "佔總收入比": 2,
                 "人民幣千元": 2, "%": 2, "17": 1, "60": 1, "11": 1, "55": 1})


def signature(fact):
    q = fact["qualifiers"]
    return (fact["subject"], fact["attribute"], fact["value"], q.get("period"), q.get("unit"),
            q.get("currency"), q.get("period_basis"), fact["identity_facets"].get("group"), fact["role"])


def require_four(facts):
    assert len(facts) == 4
    assert sorted(map(signature, facts), key=repr) == sorted(FOUR, key=repr)
    for fact in facts:
        q = fact["qualifiers"]
        assert set(q) == ({"period", "unit", "currency", "period_basis"} if fact["attribute"] == "金額"
                          else {"period", "unit", "period_basis"})
        assert fact["identity_facets"] == {"group": "North"}
        assert fact["scope"] == ["Review", "Revenue"]
        assert fact["source"]["path"]


def final_graph(markdown=PATH, pipeline="P07"):
    observation = markdown_observation(markdown, sample_id=SAMPLE, pipeline=pipeline, pages=[1])
    before = deepcopy(observation)
    graph = read_candidate(observation)
    assert observation == before
    return graph


def requirements(markdown=TABLE):
    return compile_markdown(markdown, sample_id=SAMPLE, path="<header-path-reference>")


def business(score):
    return [row for row in score["outcomes"] if row["layer"] == "B"]


@pytest.mark.parametrize("reference", REFERENCES.values(), ids=REFERENCES)
def test_four_requirements_have_fixed_roles_qualifiers_weight_and_no_extra_name_question(reference):
    graph = requirements(reference)
    require_four(graph["business"])
    assert graph["blockers"] == []
    assert Counter(atom["text"] for atom in graph["text"]) == WORDS
    assert sum(len(atom["text"]) for atom in graph["text"]) == 121
    # Four bindings + two amount fields with four qualifiers each, two share
    # fields with three qualifiers each + Review->Revenue heading relation.
    assert Counter(edge["type"] for edge in graph["relations"]) == {
        "field_binding": 4, "qualifier_scope": 14, "heading_parent": 1}


@pytest.mark.parametrize("pipeline", ["P07", "P08"])
def test_final_path_list_reads_four_actual_positions_and_all_printed_text(pipeline):
    graph = final_graph(pipeline=pipeline)
    require_four(graph["business"])
    assert graph["blockers"] == []
    assert Counter(atom["text"] for atom in graph["text"]) == WORDS
    assert sum(len(atom["text"]) for atom in graph["text"]) == 121
    for fact in graph["business"]:
        key = fact["attribute"], fact["qualifiers"]["period"]
        source = fact["source"]
        assert source["path"] == "markdown:L5:2" and source["lines"] == [5, 5]
        assert source["text_span"] == RAW_VALUE_SPANS[key]
        assert PATH_BODY[slice(*source["text_span"])] == RAW_VALUES[key]
    for atom in graph["text"]:
        for origin in atom.get("origins", [atom]):
            source = origin["source"]
            if source.get("lines") == [5, 5]:
                assert PATH_BODY[slice(*source["text_span"])] == origin["text"]
















def test_path_delimiters_do_not_globally_split_plain_field_values_urls_or_times():
    text = "Label: A / B\n\nLink: https://example.test/Room17\n\nTime: 9:00"
    graph = final_graph(text)
    assert graph["blockers"] == []
    assert [(f["attribute"], f["value"]) for f in graph["business"]] == [
        ("Label", "A / B"), ("Link", "https://example.test/Room17"), ("Time", "9:00")]
    assert any(atom["text"] == "A / B" for atom in graph["text"])
