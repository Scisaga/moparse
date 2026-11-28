"""Independent reading/capacity counterexamples; invented text and JSON only."""



from moparse_eval.three_layer import canonical, read_candidate_markdown


def literal(identifier, text, *, line=1, kind="text", **extra):
    return {"id": identifier, "text": text, "role": "literal", "syntax_kind": kind,
            "source": {"path": "invented.md", "lines": [line, line]}, **extra}












































def test_spaced_slash_in_an_explicit_code_is_not_a_row_label_boundary():
    graph = read_candidate_markdown("- Code: XY / 047\n  - Detail: retained\n")
    code, detail = graph["business"]
    assert (code["attribute"], code["value"]) == ("Code", "XY / 047")
    assert detail["record_id"] == code["record_id"]
    assert detail["identity_facets"] == {"Code": "XY / 047"}






def test_existing_canonical_policy_and_real_internal_spaces_remain_unchanged():
    assert canonical("推进 7G-X业务") == canonical("推进7G-X业务")
    assert canonical("回购后 拟注销数量") != canonical("回购后拟注销数量")
    assert canonical("Code 4 7") != canonical("Code 47")












def printed_cell(identifier, text, row, *, table="table-a", col=0):
    return {**literal(identifier, text), "source": {"path": table, "block": table, "page": 1,
            "cell": f"{table}/{row}/{col}", "row": row, "col": col}}
