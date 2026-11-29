"""Independent checks through the scorer used by the formal Lite command."""

from dataclasses import replace
from pathlib import Path

import pytest

from moparse_eval.expected_readback import elements, markdown_observation
from moparse_eval.expected_scoring import ScoreReadbackError, grade_expected
from moparse_eval.score_evidence import DEFAULT_PARAMETERS, calculate
from moparse_eval.score_requirements import fix_responsibilities, responsibility_row


def authored(markdown):
    document = elements(markdown)
    path = str(Path("fixture/expected.md"))
    lines = [1, len(markdown.splitlines())]
    return {
        "sample_id": "fixture",
        "document_id": "fixture",
        "source_pages": [1],
        "scope": [{"lines": lines, "pages": [1], "declared_source_pages": [1], "outside_source_pages": []}],
        "targets": [{
            "id": f"fixture:{index}", "kind": element.kind, "text": element.text,
            "raw": element.raw, "raw_text": element.text,
            "cells": element.cells, "parents": list(element.parents),
            "context": list(element.headings) + ([element.text] if element.kind == "heading" else []),
            "list_span": element.list_span, "has_children": element.has_children,
            "heading_level": element.native_heading_level,
            "reference": {"path": path, "lines": list(element.lines)}, "pages": [1],
        } for index, element in enumerate(document)],
        "authorized_raw_segments": [{"id": "authorized-raw:0", "source": {"path": path, "lines": lines}, "raw": markdown}],
    }


def compare(expected, actual, *, parameters=DEFAULT_PARAMETERS):
    observation = markdown_observation(actual, sample_id="fixture", pipeline="control", pages=[1])
    return grade_expected(authored(expected), observation, parameters=parameters)


def at(score, layer, line):
    return [row for row in score["outcomes"] if row["layer"] == layer
            and (row.get("source") or {}).get("lines") == [line, line]]


@pytest.mark.parametrize(("conclusion", "credit"), [("无", 1), ("没有", 1), ("有", 0)])
def test_notice_answer_depends_on_its_reported_conclusion(conclusion, credit):
    expected = "# 海港设备股份有限公司\n\n## 诉讼进展公告\n\n证券代码：006701\n\n本次事项对公司本报告期利润无重大影响。\n"
    actual = f"证券代码：006701\n\n# 海港设备股份有限公司 诉讼进展公告\n\n本次事项对公司本报告期利润{conclusion}重大影响。\n"
    result = compare(expected, actual)
    assert at(result, "B", 5)[0]["credit"] == 1
    assert at(result, "L", 5)[0]["credit"] == 1
    assert at(result, "B", 7)[0]["credit"] == credit
    assert at(result, "L", 7)[0]["credit"] == 1
    if conclusion == "有":
        assert at(result, "T", 7)[0]["edits"] == {"S": 1, "D": 0, "I": 0}


def test_wrong_issuer_cannot_answer_a_notice():
    expected = "# 海港设备股份有限公司\n\n## 诉讼进展公告\n\n证券代码：006701\n"
    wrong = "# 岛屿设备股份有限公司\n\n## 诉讼进展公告\n\n证券代码：006701\n"
    assert at(compare(expected, wrong), "B", 5)[0]["credit"] == 0


def test_empty_candidate_can_be_scored_when_expected_has_content():
    expected = "# 股份有限公司\n\n## 复牌提示性公告\n\n证券代码：000333　公告编号：2025-018\n"
    score = compare(expected, "")
    assert score["software_readback"] == []
    assert all(layer["score"] == 0 for layer in score["layers"].values())
    assert all(row["actual"] == [] for row in score["outcomes"])
    assert score["layers"]["T"]["edits"] == {"S": 0, "D": score["layers"]["T"]["denominator"], "I": 0}


def test_combined_issuer_and_notice_title_stays_in_the_local_lineage():
    expected = (
        "# 海港设备股份有限公司\n\n## 关于订单变化的公告\n\n"
        "## 一、订单概况\n\n公司本季签署新订单。\n\n"
        "## 二、财务影响\n\n本次事项对公司利润无重大影响。\n"
    )
    joined = expected.replace("# 海港设备股份有限公司\n\n## 关于订单变化的公告",
                              "# 海港设备股份有限公司 关于订单变化的公告")
    relation, = (row for row in at(compare(expected, joined), "L", 11) if row["role"] == "document_scope")
    assert relation["credit"] == 1
    assert {tuple(item["lines"]) for item in relation["actual"]} == {(1, 1), (7, 7), (9, 9)}


@pytest.mark.parametrize(("tail", "box", "credit"), [
    ("- 018", [121, 11, 150, 20], 1),
    ("- 019", [121, 11, 150, 20], 0),
    ("- 018", [10, 28, 40, 38], 0),
])
def test_announcement_identifier_can_continue_in_the_same_printed_band(tail, box, credit):
    expected = "# 海港设备股份有限公司\n\n## 复牌提示性公告\n\n证券代码：000333　公告编号：2025-018\n"
    raw = [
        ("证券代码：000333 公告编号：2025", [10, 10, 120, 21], "text"),
        (tail, box, "text"),
        ("海港设备股份有限公司 复牌提示性公告", [20, 40, 180, 55], "title"),
    ]
    blocks = [{"id": f"n:{i}", "native_path": f"#/raw/{i}", "text": text, "kind": kind,
               "bbox": bounds, "bbox_page": 1, "coordinate_origin": "TOPLEFT"}
              for i, (text, bounds, kind) in enumerate(raw)]
    score = grade_expected(authored(expected), {"sample_id": "fixture", "pages": [{"page": 1, "blocks": blocks}]})
    assert [row["credit"] for row in at(score, "B", 5)] == [1, credit]
    if credit:
        field = at(score, "B", 5)[1]["actual"][0]
        assert [cut["path"] for cut in field["value_sources"]] == ["#/raw/0", "#/raw/1"]
        assert any(cut["path"] == "#/raw/1" for cut in at(score, "T", 5)[0]["actual"])


@pytest.mark.parametrize(("second", "credit"), [
    ("Audit Committee of the Board", 1),
    ("Compensation Committee of the Board", 0),
])
def test_same_line_positions_recover_dotted_definitions_inside_merged_rows(second, credit):
    expected = ("# Definitions\n\n- 2017 Plan: Company 2017 Equity Plan\n\n"
                "- AC: Audit Committee of the Board\n")
    name, definition = "2017 Plan . . .\nAC . . .", f"Company 2017 Equity Plan\n. . . {second}"
    cells = [{"id": f"cell:{row}:{col}", "row": row, "col": col, "text": text}
             for row in range(2) for col, text in enumerate((name, definition))]
    blocks = [{"id": "title", "kind": "title", "text": "Definitions"},
              {"id": "table", "kind": "table", "cells": cells}]
    score = grade_expected(authored(expected), {"sample_id": "fixture", "pages": [{"page": 1, "blocks": blocks}]})
    assert at(score, "B", 3)[0]["credit"] == 1
    fact, = at(score, "B", 5)
    assert fact["credit"] == credit and at(score, "L", 5)[0]["credit"] == 1
    assert all(actual["printed"][slice(*actual["source"]["text_span"])] == second for actual in fact["actual"])


def test_missing_card_badge_keeps_answers_and_only_own_currency_can_count():
    expected = (
        "# Annual Results\n\n## Operating Expenses\n\n+6%\n\nOperating expenses were 6 per cent higher than 2023.\n\n"
        "## Gross Profit\n\n+10%\n\nGross profit of $18,500 million was 10 per cent higher than 2023, "
        "with gross profit margin at 74 per cent, 1 percentage point higher than 2023.\n"
    )
    actual = expected.replace("+6%\n\n", "").replace("$18,500", "18,500")
    result = compare(expected, actual)
    assert at(result, "T", 5)[0]["edits"]["D"] == 3
    assert at(result, "L", 5)[0]["credit"] == 0
    assert at(result, "B", 5)[0]["credit"] == 1
    assert at(result, "B", 7)[0]["credit"] == 1
    gross, = at(result, "B", 13)
    assert gross["credit"] == 0.75
    assert [fact["credit"] for fact in gross["facts"]] == [0, 1, 1, 1]
    assert gross["facts"][0]["missing_components"] == ["currency"]
    assert "18,500 million" in gross["facts"][0]["source"][0]["text"]


def test_card_fact_with_wrong_parent_fails():
    expected = (
        "# Results\n\n## Revenue\n\n+9%\n\n2024 revenue was $900 million, 9 per cent higher than 2023.\n\n"
        "## Expenses\n\n+6%\n\nExpenses were 6 per cent higher than 2023.\n"
    )
    actual = expected.replace("## Revenue", "## TEMP").replace("## Expenses", "## Revenue").replace("## TEMP", "## Expenses")
    correct = compare(expected, expected)
    wrong = compare(expected, actual)
    assert wrong["layers"]["L"]["numerator"] < correct["layers"]["L"]["numerator"]
    assert wrong["layers"]["B"]["numerator"] < correct["layers"]["B"]["numerator"]


def test_split_join_and_duplicate_character_capacity():
    first = "We approved the independent review on Friday."
    expected = f"# Results\n\n{first} It will start in May.\n"
    split = f"# Results\n\n{first}\n\nIt will start in May.\n"
    result = compare(expected, split)
    extra = compare(expected, split + f"\n{first}\n")
    assert result["layers"]["T"]["score"] == 100
    assert result["layers"]["B"]["score"] == 100
    assert extra["layers"]["T"]["edits"]["I"] == len(first)
    ranges = [row for row in extra["outcomes"] if row["role"] == "candidate_insertion"]
    assert any(row["edit_details"][0]["candidate"] == first for row in ranges)


def test_toc_page_is_literal_and_order_is_separate():
    expected = "# Contents\n\n- Management …… 03\n- Equity …… 15\n"
    wrong = compare(expected, expected.replace("…… 03", "…… 30"))
    correct = compare(expected, expected)
    assert wrong["layers"]["B"]["numerator"] == correct["layers"]["B"]["numerator"] - 1
    assert wrong["layers"]["L"]["numerator"] == correct["layers"]["L"]["numerator"]


def test_directory_literal_keeps_the_page_from_its_own_entry():
    expected = ("# Contents\n\n## Programme\n\n- Project approval: 04\n- Delivery dates: 19\n\n"
                "## Reporting\n\n- Accounting report: 31\n- Capital note: 46\n")
    actual = ("# Contents\n\n## Programme\n\n04 Project approval\n\n19 Delivery dates\n\n"
              "## Reporting\n\n31 Accounting report\n\n46 Capital note\n")
    good = compare(expected, actual)
    assert at(good, "B", 5)[0]["credit"] == 1
    bindings = [row for row in at(good, "L", 5) if row["role"] in {"toc_entry_page", "toc_parent"}]
    assert len(bindings) == 2 and all(row["credit"] == 1 for row in bindings)
    row, = at(good, "T", 5)
    assert row["actual"][0]["matched_text"] == "04 Project approval"
    wrong = compare(expected, actual.replace("04 Project approval", "40 Project approval"))
    assert at(wrong, "B", 5)[0]["credit"] == 0
    assert at(wrong, "T", 5)[0]["actual"][0]["matched_text"] == "40 Project approval"


def test_detached_notice_metadata_keeps_other_labels_in_the_literal_alignment():
    expected = "# 远洋设备股份有限公司2025年公告\n\n证券代码：000017；证券简称：远洋设备；公告编号：2025-008。\n"
    actual = ("证券代码：000017\n\n证券简称：远洋设备\n\n公告编号：2025-008\n\n"
              "# 远洋设备股份有限公司2025年公告")
    good = compare(expected, actual)
    assert [row["credit"] for row in at(good, "B", 3)] == [1, 1, 1]
    literal, = at(good, "T", 3)
    assert [item["matched_text"].rstrip("；;。") for item in literal["actual"]] == [
        "证券代码：000017", "证券简称：远洋设备", "公告编号：2025-008",
    ]
    wrong = compare(expected, actual.replace("2025-008", "2025-080"))
    assert [row["credit"] for row in at(wrong, "B", 3)] == [1, 1, 0]


def test_half_year_header_and_per_share_unit_stay_with_the_same_row():
    expected = "# 财务摘要\n\n- 基本每股收益（元/股）：2025年1-6月1.215；2024年度2.194。\n"
    table = ("# 财务摘要\n\n| 项目 | 2025年1-6月 | 2024年度 |\n|---|---|---|\n"
             "| 基本每股收益（元/股） | 1.215 | 2.194 |\n")
    listed = ("# 财务摘要\n\n- 项目：基本每股收益(元/股)；2025年1-6月：1.215；2024年度：2.194。\n")
    for actual in (table, listed):
        assert [row["credit"] for row in at(compare(expected, actual), "B", 3)] == [1, 1]
        different = compare(expected, actual.replace("1-6月", "1-9月"))
        assert [row["credit"] for row in at(different, "B", 3)] == [0, 1]
        bare = compare(expected, actual.replace("元/股", "元"))
        assert [row["credit"] for row in at(bare, "B", 3)] == [0, 0]


def test_parenthesized_positive_growth_uses_its_printed_direction():
    expected = ("# Results\n\n2025年，市场拓展成效明显，全年总体营收48万元，同比增长6.5%，增速比上年提高0.9个百分点。"
                "其中，东部地区营收32万元，同比下降3.7%，其余收入来自西部地区。\n")
    same = expected.replace("增长6.5%", "增长 (6.5%) ").replace("下降3.7%", "下降 (3.7%) ")
    assert at(compare(expected, same), "B", 3)[0]["credit"] == 1
    wrong = same.replace("下降", "增长")
    assert at(compare(expected, wrong), "B", 3)[0]["credit"] < 1


@pytest.mark.parametrize(("header", "value", "credit"), [
    ("2024 $m", "16,281", 1),
    ("2025 $m", "16,281", 0),
    ("2024 US$m", "16,281", 0),
    ("2024 $m", "16,218", 0),
])
def test_amount_in_named_record_keeps_its_own_axes(header, value, credit):
    expected = "# Key Financials\n\n- Cash flow ($m): 2024: 16,281; Change: 10%.\n"
    actual = f"# Key Financials\n\n| Metric | {header} | Change |\n|---|---|---|\n| Cash flow | {value} | 10% |\n"
    result = compare(expected, actual)
    result_amount, = [row for row in at(result, "B", 3) if row["expected"].get("attribute") == "Cash flow"]
    assert result_amount["credit"] == credit


def test_borrowings_are_not_exchangeable_across_tables():
    expected = ("# Financing\n\n## Current Borrowings\n\n- Borrowings (RMB million): 2024: 17; 2023: 11.\n\n"
                "## Non-current Borrowings\n\n- Borrowings (RMB million): 2024: 51; 2023: 13.\n")
    source = ("# Financing\n\n## Current Borrowings\n\n"
              "| Metric | 2024 RMB million | 2023 RMB million |\n|---|---|---|\n| Borrowings | 17 | 11 |\n\n"
              "## Non-current Borrowings\n\n"
              "| Metric | 2024 RMB million | 2023 RMB million |\n|---|---|---|\n| Borrowings | 51 | 13 |\n")
    good = compare(expected, source)
    swapped = compare(expected, source.replace("| 17 | 11 |", "| 51 | 13 |", 1).rsplit("| 51 | 13 |", 1)[0] + "| 17 | 11 |\n")
    assert good["layers"]["B"]["numerator"] == good["layers"]["B"]["denominator"] == 4
    assert swapped["layers"]["B"]["numerator"] == 0
    assert swapped["layers"]["L"]["numerator"] == good["layers"]["L"]["numerator"]


def test_footer_insertions_keep_both_source_and_change():
    wanted = "# Summary\n\nThe board approved the plan.\n"
    result = compare(wanted, wanted + "\nPage 28\n")
    assert result["layers"]["T"]["edits"]["I"] == 7
    extra, = [row for row in result["outcomes"] if row["role"] == "candidate_insertion"]
    assert extra["actual"][0]["lines"] == [5, 5]
    assert extra["edit_details"][0]["candidate"] == "Page 28"


def test_flat_native_index_exposes_literal_page_slots():
    entries = (("03", "Annual Review"), ("08", "Income"), ("08", "Expenses"),
               ("16", "Assets"), ("21", "Liabilities"), ("25", "Accounting Notes"))
    expected = "# Contents\n\n" + "".join(f"- {title} …… {page}\n" for page, title in entries)
    content = "\n\n".join(f"{page} {title}" for page, title in entries)
    observation = {
        "sample_id": "fixture", "pipeline": "control", "status": "success", "relations": [],
        "pages": [{"page": 1, "blocks": [
            {"id": "title", "kind": "heading", "text": "Management Discussion"},
            {"id": "index", "kind": "text", "text_format": "markdown", "text": content},
        ]}],
    }
    result = grade_expected(authored(expected), observation)
    assert result["layers"]["B"]["numerator"] == result["layers"]["B"]["denominator"] == 6
    page, = [row for row in result["outcomes"] if row["layer"] == "B" and row["expected"]["subject"] == "Annual Review"]
    assert page["actual"][0]["value"] == "03"


def test_visible_certificate_label_can_bind_an_unpunctuated_code():
    result = compare("# 月报\n\n出版物准印证号：粤B L0230032\n",
                     "# 月报\n\n出版物准印证号粤B L0230032\n")
    assert at(result, "B", 3)[0]["credit"] == 1
    assert at(result, "L", 3)[0]["credit"] == 1


def test_editorial_dash_is_still_literal_text():
    expected = "# Summary\n\nThe policy applies to public borrowers — including state enterprises.\n"
    result = compare(expected, expected.replace(" — ", " "))
    assert result["layers"]["B"]["score"] == 100
    assert result["layers"]["T"]["edits"]["D"] == 2


def test_title_metadata_can_split_at_all_printed_labels():
    heading = "# 远洋设备意见书\n\n"
    fields = ("证券代码：008608", "证券简称：远洋设备 A", "公告编号：2026-08")
    expected = heading + "　".join(fields) + "\n"
    actual = heading + "\n\n".join(fields).replace("设备 A", "设备A") + "\n"
    result = compare(expected, actual)
    assert at(result, "T", 3)[0]["edits"] == {"S": 0, "D": 0, "I": 0}
    assert result["layers"]["T"]["edits"] == {"S": 0, "D": 0, "I": 0}


def test_merged_metadata_reads_each_value_at_its_label():
    expected = "# 华南设备报告\n\n证券代码：008608　证券简称：华南设备　公告编号：2026-08\n"
    result = compare(expected, expected.replace("　", " "))
    rows = at(result, "B", 3)
    assert [row["actual"][0]["value"] for row in rows] == ["008608", "华南设备", "2026-08"]
    assert all(row["credit"] == 1 for row in rows)


def test_text_alignment_uses_the_named_row_before_edit_distance():
    expected = (
        "# 经营结果\n\n- 核心费用：2024年(311,532)；2023年(283,644)；同比变动9.8%。\n\n"
        "## 分类明细\n\n- 核心费用合计：2024年311,532；2023年283,644；同比变动9.8%。\n"
    )
    header = "| 项目 | 2024年 | 2023年 | 同比变动 |\n|---|---|---|---|\n"
    actual = (f"# 经营结果\n\n{header}| 核心费用 | (311532) | 283644) | 98% |\n\n"
              f"## 分类明细\n\n{header}| 核心费用合计 | 311,532 | 283,644 | 9.8% |\n")
    result = compare(expected, actual)
    first, = at(result, "T", 3)
    second, = at(result, "T", 7)
    assert "98%" in [part["text"] for part in first["actual"]]
    assert "9.8%" in [part["text"] for part in second["actual"]]
    assert first["actual"][0]["block"] != second["actual"][0]["block"]


def test_projected_cash_flow_cannot_answer_reported_cash_flow():
    expected = "# Financial overview\n\n## Reported cash flows\n\n- Cash flow ($m): 2024: 16,281; 2023: 14,828.\n"
    actual = ("# Financial overview\n\n## Projected cash flows\n\n"
              "| Metric | 2024 $m | 2023 $m |\n|---|---|---|\n| Cash flow | 16,281 | 14,828 |\n")
    rows = at(compare(expected, actual), "B", 5)
    assert [row["credit"] for row in rows] == [0, 0]
    assert all(row["reason"] == "conflicting_record" for row in rows)


def test_opinion_under_another_printed_subject_is_a_conflict():
    expected = ("# Independent audit\n\n## Opinion on Northern Shipping\n\n"
                "In our opinion, the financial statements present fairly the financial position in all material respects.\n")
    assert at(compare(expected, expected), "B", 5)[0]["credit"] == 1
    wrong = compare(expected, expected.replace("Northern Shipping", "Southern Shipping"))
    row, = at(wrong, "B", 5)
    assert row["credit"] == 0
    assert row["reason"] == "mismatched_local_scope"


@pytest.mark.parametrize(("participant", "credit"), [("買方", 1), ("卖方", 0)])
def test_named_participant_in_the_same_condition(participant, credit):
    expected = "# 交易公告\n\n本公司仅在买方于签约后三十日内支付定金时提供担保。\n"
    result = compare(expected, expected.replace("买方", participant))
    assert at(result, "B", 3)[0]["credit"] == credit


def test_native_wrapped_label_uses_its_own_page_value():
    expected = "# 信用报告\n\n- 优先证券信用等级：AA⁺级\n"
    observation = {
        "sample_id": "fixture", "pipeline": "control", "status": "success", "relations": [],
        "pages": [{"page": 1, "blocks": [
            {"id": "head", "kind": "heading", "text": "信用报告"},
            {"id": "label", "kind": "text", "text": "优先证券信用等级：", "bbox": [10, 50, 90, 60]},
            {"id": "rating", "kind": "text", "text": "AA+级", "bbox": [98, 50, 121, 60]},
        ]}, {"page": 2, "blocks": [
            {"id": "overview", "kind": "text", "text": "优先证券信用等级：AA*级"},
        ]}],
    }
    result = grade_expected(authored(expected), observation)
    fact, = at(result, "B", 3)
    assert fact["credit"] == 1
    assert fact["actual"][0]["source"]["block"] == "rating"
    assert fact["actual"][0]["attribute_source"]["block"] == "label"
    observation["pages"][0]["blocks"][2]["bbox"] = [350, 115, 373, 125]
    assert at(grade_expected(authored(expected), observation), "B", 3)[0]["credit"] == 0


def test_parenthesized_identifier_in_a_native_multiline_block():
    expected = "# 董事任命公告\n\n（股份代號：0047）\n"
    observation = {
        "sample_id": "fixture", "pipeline": "control", "status": "success", "relations": [],
        "pages": [{"page": 1, "blocks": [
            {"id": "head", "kind": "heading", "text": "董事任命公告"},
            {"id": "listing", "kind": "text", "text": "(在香港註冊成立)\n(股份代號:0047)"},
        ]}],
    }
    result = grade_expected(authored(expected), observation)
    assert at(result, "B", 3)[0]["credit"] == 1
    observation["pages"][0]["blocks"][1]["text"] = "(在香港註冊成立)\n(股份代號:047)"
    assert at(grade_expected(authored(expected), observation), "B", 3)[0]["credit"] == 0


def test_table_bands_bind_period_unit_and_direction_to_their_cells():
    expected = (
        "# 毛利及毛利率\n\n截至12月31日止年度。金額單位：人民幣千元。各項分別列示2024年金額、毛利率，"
        "2023年金額、毛利率，同比金額變動、毛利率變動。\n\n"
        "- 毛利合計：2024年57,433、12.60%；2023年50,248、11.20%；同比金額變動14.30%；毛利率變動上升1.40個百分點。\n"
    )
    actual = (
        "# 毛利及毛利率\n\n<table>\n"
        "<tr><th></th><th colspan='4'>截至12月31日止年度</th><th rowspan='2' colspan='2'>同比變動</th></tr>\n"
        "<tr><th></th><th colspan='2'>2024年</th><th colspan='2'>2023年</th></tr>\n"
        "<tr><th></th><th>金額人民幣千元</th><th>毛利率</th><th>金額人民幣千元</th><th>毛利率</th>"
        "<th>金額變動</th><th>毛利率變動</th></tr>\n"
        "<tr><td>毛利合計</td><td>57,433</td><td>12.60%</td><td>50,248</td><td>11.20%</td><td>14.30%</td>"
        "<td>上升1.40個百分點</td></tr>\n</table>\n"
    )
    good = compare(expected, actual)
    rows = at(good, "B", 5)
    assert [row["credit"] for row in rows] == [1] * 6
    amount = rows[0]["actual"][0]["qualifier_sources"]
    assert amount["period"]["row"] == 1
    assert amount["unit"]["row"] == 2
    assert [row["credit"] for row in at(good, "L", 5) if row["role"] == "field_binding"] == [1] * 6
    wrong = compare(expected, actual.replace("上升1.40", "下降1.40"))
    assert [row["credit"] for row in at(wrong, "B", 5)] == [1] * 5 + [0]


def test_issuer_and_adjacent_subtitle_can_form_the_document_title():
    issuer = "远洋设备股份有限公司"
    subtitle = "关于募集资金使用情况的报告"
    section = "\n\n## 一、资金用途\n\n剩余募集资金用于设备采购。\n"
    expected = f"# {issuer}{subtitle}{section}"
    actual = f"# {issuer}\n\n{subtitle}{section}"
    good = compare(expected, actual)
    assert at(good, "B", 5)[0]["credit"] == at(good, "L", 5)[0]["credit"] == 1
    wrong = compare(expected, actual.replace(issuer, "山川设备股份有限公司"))
    assert at(wrong, "B", 5)[0]["credit"] == 0


def test_citation_dash_is_literal_but_preserves_the_printed_reference():
    expected = '# Review\n\nSee "— Funding risk factors" for the assumptions behind the projected balance.\n'
    same_title = compare(expected, expected.replace("— ", ""))
    assert same_title["layers"]["B"]["score"] == 100
    assert same_title["layers"]["T"]["edits"]["D"] == 2


def test_adjacent_page_titles_support_the_heading_parent_position():
    expected = "# Operating Strategy\n\n## COMMUNITY CARE\n\nWe offer appointment support.\n"
    actual = ("# Cover\n\nPreface.\n\n# Operating Strategy\n\n# OUR CAPABILITIES\n\n"
              "## COMMUNITY CARE\n\nWe offer appointment support.\n")
    source = authored(expected)
    reference = fix_responsibilities(source)
    wanted = {"text": "COMMUNITY CARE", "role": "heading", "scope": ["Operating Strategy"],
              "source": source["targets"][1]["reference"], "requirement_id": "heading-position"}
    reference["rows"].append(responsibility_row("L", "heading-position", "document_scope", wanted))
    reference["denominators"]["L"] += 1

    def heading_position(markdown):
        observation = markdown_observation(markdown, sample_id="fixture", pipeline="control", pages=[1])
        result = grade_expected(source, observation, reference=reference)
        slot, = [row for row in at(result, "L", 3) if row["role"] == "document_scope"]
        return slot

    slot = heading_position(actual)
    assert slot["credit"] == 1
    assert any(piece["text"] == "COMMUNITY CARE" and piece["lines"] == [9, 9] for piece in slot["actual"])
    unrelated = actual.replace("# OUR CAPABILITIES", "An unrelated paragraph.\n\n# OUR CAPABILITIES")
    assert heading_position(unrelated)["credit"] == 0


def test_compact_row_preserves_year_amount_and_ratio_currency_slots():
    expected = ("# 财务概览\n\n- 渠道收入\n  - 2024年，美元百万元：720\n  - 2024年，人民币百万元：5,200\n"
                "- 渠道毛利率\n  - 2024年，美元列：9.2%\n  - 2024年，人民币列：8.7%\n")
    candidate = ("# 财务概览\n\n- 渠道收入；2024 / (美元百万元)：720；2024 / (人民币百万元)：5,200。\n"
                 "- 渠道毛利率；2024 / (美元百万元)：9.2%；2024 / (人民币百万元)：8.7%。\n")
    score = compare(expected, candidate)
    for line in (3, 4, 5, 6, 7, 8):
        assert at(score, "B", line)[0]["credit"] == 1
    for line in (4, 5, 7, 8):
        assert next(row for row in at(score, "L", line) if row["role"] == "document_scope")["credit"] == 1
    usd, = at(score, "T", 4)
    rmb, = at(score, "T", 5)
    assert usd["actual"][0]["matched_text"] == "2024 / (美元百万元)：720"
    assert rmb["actual"][0]["matched_text"] == "2024 / (人民币百万元)：5,200。"
    assert usd["actual"][0]["canonical_span"][1] < rmb["actual"][0]["canonical_span"][0]
    wrong = compare(expected, candidate.replace("：720", "：5,200").replace("人民币百万元)：5,200", "人民币百万元)：720"))
    assert [at(wrong, "B", line)[0]["credit"] for line in (4, 5, 7, 8)] == [0, 0, 1, 1]
    missing_column = compare(expected, candidate.replace("；2024 / (人民币百万元)：8.7%", ""))
    assert at(missing_column, "B", 8)[0]["credit"] == 0


def test_transaction_amount_uses_the_printed_activity_in_its_own_row():
    head = "# 独立交易报告\n\n单位：元　币种：人民币\n\n"
    expected = (head + "- 关联交易方：海岸运输有限公司；关联交易类型：接受劳务；关联交易内容：货物运输；关联交易金额：180。\n"
                "- 关联交易方：海岸运输有限公司；关联交易类型：接受劳务；关联交易内容：装卸服务；关联交易金额：125。\n")
    grid = (head + "| 关联交易方 | 关联交易类型 | 关联交易内容 | 关联交易金额（元人民币） |\n"
            "|---|---|---|---|\n")
    loading = "| 海岸运输有限公司 | 接受劳务 | 装卸服务 | 125 |\n"
    shipping = "| 海岸运输有限公司 | 接受劳务 | 货物运输 | 180 |\n"
    good = compare(expected, grid + loading + shipping)
    wrong = compare(expected, grid + loading.replace("125", "180") + shipping.replace("180", "125"))
    for line, activity in ((5, "货物运输"), (6, "装卸服务")):
        amount, = [row for row in at(good, "B", line) if row["expected"].get("attribute") == "关联交易金额"]
        conflict, = [row for row in at(wrong, "B", line) if row["expected"].get("attribute") == "关联交易金额"]
        assert amount["credit"] == 1 and conflict["credit"] == 0
        assert any(label["value"] == activity for label in amount["actual"][0]["row_identity"])
    assert next(row for row in at(good, "B", 5) if row["expected"].get("attribute") == "关联交易内容")["credit"] == 1


def test_spanning_table_header_keeps_printed_physical_unit_and_as_of_date():
    expected = "# 天然氣披露\n\n天然氣儲量（十億立方英尺），於12月31日。\n\n- 探明儲量：2024年2,047；2023年1,915。\n"
    actual = ("# 天然氣披露\n\n<table>\n"
              "<tr><th rowspan='2'>儲量類別</th><th colspan='2'>天然氣儲量(十億立方英尺)</th></tr>\n"
              "<tr><th>於2024年12月31日</th><th>於2023年12月31日</th></tr>\n"
              "<tr><td>探明儲量</td><td>2,047</td><td>1,915</td></tr>\n</table>\n")
    complete = at(compare(expected, actual), "B", 5)
    assert [row["credit"] for row in complete] == [1, 1]
    assert complete[0]["actual"][0]["qualifier_sources"]["unit"]["row"] == 0
    assert complete[0]["actual"][0]["qualifier_sources"]["period_basis"]["row"] == 1
    wrong = compare(expected, actual.replace("於2024年12月31日", "於2024年6月30日"))
    assert [row["credit"] for row in at(wrong, "B", 5)] == [0, 1]


def test_dollar_symbol_alone_does_not_supply_million_scale():
    expected = "# Financials\n\n- Cargo fees / $m: Q1 2024: 351; Q2 2024: 492; Total 2024: 1,758.\n"
    actual = ("# Financials\n\n| | Q1 2024 $ | Q2 2024 $ | Total 2024 $ |\n"
              "|---|---|---|---|\n| Cargo fees | 351 | 492 | 1,758 |\n")
    missing_scale = compare(expected, actual)
    assert [row["credit"] for row in at(missing_scale, "B", 3)] == [0, 0, 0]
    assert [row["credit"] for row in at(missing_scale, "L", 3) if row["role"] == "field_binding"] == [1, 1, 1]
    scaled = compare(expected, actual.replace("2024 $", "2024 $m"))
    assert [row["credit"] for row in at(scaled, "B", 3)] == [1, 1, 1]
    unlabeled_total = compare(expected, actual.replace("2024 $", "2024 $m").replace("Total 2024", "2024"))
    assert [row["credit"] for row in at(unlabeled_total, "B", 3)] == [1, 1, 0]


def test_self_referenced_notice_fact_keeps_business_credit_under_misplaced_section():
    head = "# 设备贸易股份有限公司\n\n## 诉讼结果公告\n\n### 一、诉讼对利润的可能影响\n\n"
    statement = "本次公告的诉讼不会对公司本期利润或期后利润造成影响。\n\n"
    scope = "### 二、备查文件\n\n"
    expected = head + statement + scope + "民事裁定书。\n"
    candidate = head + scope + statement + "民事裁定书。\n"
    wrong_position = compare(expected, candidate)
    assert at(wrong_position, "B", 7)[0]["credit"] == 1
    assert next(row for row in at(wrong_position, "L", 7) if row["role"] == "document_scope")["credit"] == 0
    foreign = compare(expected, candidate.replace("设备贸易", "海洲实业"))
    assert at(foreign, "B", 7)[0]["credit"] == 0
    later_notice = "## 人事任免公告\n\n"
    assert at(compare(expected, head + later_notice + scope + statement), "B", 7)[0]["credit"] == 0


def test_reordered_notice_closing_keeps_answer_and_distinct_order_relations():
    head = "# 设备贸易股份有限公司\n\n## 诉讼结果公告\n\n### 一、其他事项\n\n"
    prior = "本公司已记录报告期内发生的重大诉讼。\n\n"
    section = "### 二、诉讼影响\n\n"
    statement = "本次公告的诉讼不会对本报告期利润造成影响。\n\n"
    appendix = "### 三、备查文件\n\n民事裁定书。\n\n"
    signer = "设备贸易股份有限公司董事会\n"
    closing = "特此公告\n\n"
    expected = head + prior + section + statement + appendix + closing + signer
    candidate = head + prior + section + signer + "\n" + closing + appendix + statement
    result = compare(expected, candidate)
    for line in (11, 17, 19):
        assert at(result, "B", line)[0]["credit"] == 1
        assert next(row for row in at(result, "L", line) if row["role"] == "document_scope")["credit"] == 0
    assert next(row for row in at(result, "L", 7) if row["role"] == "reading_order")["credit"] == 1
    assert next(row for row in at(result, "L", 17) if row["role"] == "reading_order")["credit"] == 0
    wrong = compare(expected, candidate.replace(signer, "远洋贸易股份有限公司董事会\n"))
    assert at(wrong, "B", 17)[0]["credit"] == at(wrong, "B", 19)[0]["credit"] == 0


def test_financial_comparison_clauses_keep_their_independent_facts():
    expected = ("# 年度报告\n\n——报告期内公司实现营业收入2,000万元，比2024年增加200万元，增长11%；"
                "加权平均净资产收益率为10%，比2024年下降1个百分点。\n")
    printed = expected.replace("增长11%", "增长(11%)")
    good, = at(compare(expected, printed), "B", 3)
    wrong, = at(compare(expected, printed.replace("11%", "12%")), "B", 3)
    assert [fact["credit"] for fact in good["facts"]] == [1] * 5
    assert [fact["credit"] for fact in wrong["facts"]] == [1, 1, 0, 1, 1]


def test_as_of_operator_and_full_date_are_separate_relationships():
    expected = "# 募集资金管理情况\n\n- 合计；截至2025年3月31日募集资金金额(元)：785。\n"
    actual = ("# 募集资金管理情况\n\n| 开户行 | 账号 | 截至2025年3月31日募集资金金额(元) |\n"
              "| --- | --- | --- |\n| 合计 | | 785 |\n")
    good = compare(expected, actual)
    late = compare(expected, actual.replace("3月31日", "6月30日"))
    assert at(good, "B", 3)[0]["credit"] == 1
    assert at(late, "B", 3)[0]["credit"] == 0
    assert [row["credit"] for row in at(good, "L", 3)] == [1, 1, 1, 1]
    assert [row["credit"] for row in at(late, "L", 3)] == pytest.approx([2 / 3, 1, 0, 1])


def test_price_columns_preserve_printed_row_label_and_require_price_unit():
    expected = (
        "# 對外銷售\n\n截至12月31日止年度，銷售量單位：千噸（液化氣另註）；"
        "平均實現價格單位：人民幣元/噸（液化氣：人民幣元/千立方米）；變化率單位：%。\n\n"
        "- 液化氣（百萬立方米）：銷售量2025年42、2024年35、變化率20；平均實現價格2025年230、2024年200、變化率15。\n"
    )
    actual = (
        "# 對外銷售\n\n<table>\n"
        "<tr><th rowspan='3'>項目</th><th colspan='4'>截至12月31日止年度</th></tr>\n"
        "<tr><th colspan='2'>銷售量</th><th colspan='2'>平均實現價格</th></tr>\n"
        "<tr><th>2025年</th><th>2024年</th><th>2025年</th><th>2024年</th></tr>\n"
        "<tr><td>液化氣(百萬立方米)</td><td>42</td><td>35</td><td>230</td><td>200</td></tr>\n</table>\n"
    )
    def prices(score):
        return [row for row in at(score, "B", 5) if row["expected"]["attribute"] == "平均實現價格"]

    missing = compare(expected, actual)
    assert [row["credit"] for row in prices(missing)] == [0, 0]
    assert all("unit" not in row["actual"][0]["qualifiers"] for row in prices(missing))
    edges = [row for row in at(missing, "L", 5)
             if row["role"] == "field_binding" and row["expected"]["right"]["attribute"] == "平均實現價格"]
    assert len(edges) == 2 and all(row["credit"] == 1 for row in edges)
    assert all(row["actual"][0]["row_label"] == "液化氣(百萬立方米)" for row in edges)
    complete = compare(expected, actual.replace(">平均實現價格<", ">平均實現價格(人民幣元/千立方米)<"))
    assert [row["credit"] for row in prices(complete)] == [1, 1]
    assert all(row["actual"][0]["qualifier_sources"]["unit"]["row"] == 1 for row in prices(complete))


def test_repeated_change_columns_keep_their_bands_and_local_units():
    expected = (
        "# 對外銷售\n\n截至12月31日止年度，銷售量單位：千噸（液化氣另註）；"
        "平均實現價格單位：人民幣元/噸（液化氣：人民幣元/千立方米）；變化率單位：%。\n\n"
        "- 液化氣（百萬立方米）：銷售量2025年42、2024年35、變化率20；平均實現價格2025年230、2024年200、變化率15。\n"
    )
    actual = (
        "# 對外銷售\n\n<table>\n"
        "<tr><th rowspan='3'>項目</th><th colspan='2'>销售量(千噸)</th><th rowspan='3'>变化率(%)</th>"
        "<th colspan='3'>平均實現價格</th></tr>\n"
        "<tr><th colspan='2'>截至12月31日止年度</th><th colspan='2'>截至12月31日止年度</th>"
        "<th rowspan='2'>变化率(%)</th></tr>\n"
        "<tr><th>2025年</th><th>2024年</th><th>2025年</th><th>2024年</th></tr>\n"
        "<tr><td>液化氣(百萬立方米)</td><td>42</td><td>35</td><td>20</td>"
        "<td>230</td><td>200</td><td>15</td></tr>\n</table>\n"
    )
    rows = at(compare(expected, actual), "B", 5)
    assert [row["credit"] for row in rows] == [1, 1, 1, 0, 0, 1]
    assert [row["actual"][0]["source"]["column"] for row in rows] == [1, 2, 3, 4, 5, 6]
    assert rows[0]["actual"][0]["qualifier_sources"]["unit"]["column"] == 0
    assert [rows[n]["actual"][0]["qualifier_sources"]["column_group_start"]["column"] for n in (2, 5)] == [1, 4]
    swapped = actual.replace(">20<", ">15<").replace(">200</td><td>15<", ">200</td><td>20<")
    assert [row["credit"] for row in at(compare(expected, swapped), "B", 5)] == [1, 1, 0, 0, 0, 0]


@pytest.mark.parametrize(("period", "amount", "change", "credits"), [
    ("2025", "$12 million", "up 9.8% year on year", [1, 1]),
    ("2025", "$12 million", "down 9.8% year on year", [1, 0]),
    ("2025", "$12 million", "up 98% year on year", [1, 0]),
    ("2025", "€12 million", "up 9.8% year on year", [0, 1]),
    ("2025", "12 million", "up 9.8% year on year", [0, 1]),
    ("2024", "$12 million", "up 9.8% year on year", [0, 0]),
])
@pytest.mark.parametrize("caption_inside_table", [True, False])
def test_parallel_metric_column_uses_its_own_measure_period_and_currency(period, amount, change, credits,
                                                                       caption_inside_table):
    expected = ("# Annual Summary\n\n## Fiscal 2025 Results\n\n"
                "- Revenue: $12 million; year on year: up 9.8%.\n")
    caption = f"Fiscal {period} Results"
    opening = f"<table>\n<tr><th colspan='2'>{caption}</th></tr>\n" if caption_inside_table else f"## {caption}\n\n<table>\n"
    candidate = (f"# Annual Summary\n\n{opening}"
                 "<tr><th>Revenue</th><th>Operating Income</th></tr>\n"
                 f"<tr><td>{amount}</td><td>$12 million</td></tr>\n"
                 f"<tr><td>{change}</td><td>up 9.8% year on year</td></tr>\n</table>\n")
    graded = compare(expected, candidate)
    rows = at(graded, "B", 5)
    assert [row["credit"] for row in rows] == credits
    if period == "2025":
        assert [row["actual"][0]["source"]["column"] for row in rows] == [0, 0]
        assert [row["credit"] for row in at(graded, "L", 5)] == [1, 1]
        assert {position["row"] for position in at(graded, "T", 5)[0]["actual"]} == (
            {1, 2, 3} if caption_inside_table else {0, 1, 2}
        )


def test_row_of_named_proposal_fields_is_scored_against_same_group_and_id():
    expected = ("# Meeting Agenda\n\n"
                "- Category: Board proposals; Matter: 4 Adopt a revised reporting charter and provide a quarterly "
                "risk disclosure to the independent oversight panel; Page: 7; Recommendation: FOR; "
                "Approval threshold: Two thirds of votes cast; Effect of abstentions: Against; "
                "Effect of missing proxies: Excluded.\n")
    table = ("# Meeting Agenda\n\n<table>\n"
             "<tr><td></td><th>Matter</th><th>Page</th><th>Recommendation</th><th>Approval threshold</th>"
             "<th>Effect of abstentions</th><th>Effect of missing proxies</th></tr>\n"
             "<tr><th colspan='7'>Board proposals</th></tr>\n"
             "<tr><td>4</td><td>Adopt a revised reporting charter and provide a quarterly risk disclosure to the "
             "independent oversight panel</td><td>7</td><td>FOR</td><td>Two thirds of votes cast</td>"
             "<td>Against</td><td>Excluded</td></tr>\n"
             "</table>\n")
    good, = at(compare(expected, table), "B", 3)
    assert good["credit"] == 1
    assert good["facts"][1]["actual"]["value_prefix"]["text"] == "4"
    wrong_page, = at(compare(expected, table.replace(">7<", ">8<")), "B", 3)
    assert [fact["credit"] for fact in wrong_page["facts"]] == [1, 1, 0, 1, 1, 1, 1]
    other, = at(compare(expected, table.replace("Board proposals", "Investor proposals")), "B", 3)
    assert other["credit"] == 0


def test_ranking_card_uses_only_its_own_ordinal():
    expected = "# Service survey\n\n- 2024年前三季度客户满意度：No.1。（全年数据尚未发布）\n"
    blocks = [
        ("heading", "Service survey", [10, 5, 125, 20]),
        ("text", "No.2", [12, 30, 36, 49]),
        ("text", "2024年前三季度客户满意度（全年数据尚未发布）", [10, 50, 120, 75]),
        ("text", "No.1", [130, 30, 154, 49]),
        ("text", "2023年客户满意度", [129, 50, 235, 75]),
    ]
    def score(mark, reference=expected):
        candidate = [{"id": f"native:{i}", "kind": role, "text": mark if i == 1 else text, "bbox": box,
                      "bbox_page": 1, "coordinate_origin": "TOPLEFT"}
                     for i, (role, text, box) in enumerate(blocks)]
        return grade_expected(authored(reference), {"sample_id": "fixture", "pipeline": "control",
                              "pages": [{"page": 1, "blocks": candidate}]})

    good, = at(score("No.1"), "B", 3)
    wrong, = at(score("No.2"), "B", 3)
    assert good["credit"] == 1 and wrong["credit"] == 0
    assert [position["block"] for position in wrong["actual"]] == ["native:1", "native:2"]
    compound = expected.rstrip() + "；連續6年上榜。\n"
    literal, = at(score("No.1", compound), "T", 3)
    assert [position["block"] for position in literal["actual"]] == ["native:1", "native:2"]
    assert literal["actual"][0]["matched_text"] == "No.1"
    assert literal["edits"]["D"] > 0
    ranked, = at(score("No.1", compound), "B", 3)
    assert [fact["credit"] for fact in ranked["facts"]] == [1.0, 0.0]
    assert [position["block"] for position in ranked["actual"]] == ["native:1", "native:2"]


def test_numbered_definition_uses_its_label_and_value_from_one_native_row():
    expected = "# 担保补充事项\n\n- 20、额外担保条件：无。\n"
    candidate = ("# 担保补充事项\n\n<table>\n"
                 "<tr><td>19</td><td>适用期限</td><td>自签订日生效</td></tr>\n"
                 "<tr><td>20</td><td>额外担保条件</td><td>无</td></tr>\n"
                 "</table>\n")
    good, = at(compare(expected, candidate), "B", 3)
    assert good["credit"] == 1
    assert good["actual"][0]["record_axis"]["text"] == "20"
    wrong, = at(compare(expected, candidate.replace(">20<", ">21<")), "B", 3)
    assert wrong["credit"] == 0


def test_same_note_label_in_the_next_section_keeps_its_own_value():
    first = "### 按材料划分的出货量\n\n资料来源：季度报表。\n\n"
    second = "### 按市场划分的出货量\n\n资料来源：行业调查。\n"
    result = compare(first + second, first + second)
    assert at(result, "B", 3)[0]["credit"] == 1
    assert at(result, "B", 7)[0]["credit"] == 1
    swapped = compare(first + second, first.replace("季度报表", "行业调查") + second.replace("行业调查", "季度报表"))
    assert at(swapped, "B", 3)[0]["credit"] == 0
    assert at(swapped, "B", 7)[0]["credit"] == 0


def test_short_cjk_heading_keeps_spaces_in_character_edits():
    expected = "# 概况\n"
    aligned, = at(compare(expected, "# 概　　况\n"), "T", 1)
    assert aligned["edits"] == {"S": 0, "D": 0, "I": 1}
    assert aligned["strict_edits"] == {"S": 0, "D": 0, "I": 2}
    assert aligned["actual"][0]["matched_text"] == "概　　况"
    wrong, = at(compare(expected, "# 况　　概\n"), "T", 1)
    assert wrong["edits"]["D"] == 2


def test_bilingual_metric_uses_both_labels_and_its_own_year_currency():
    expected = (
        "# 財務數據\n\n"
        "- Revenue / 營業額；單位：RMB’000 / 人民幣千元；2024：6,300；2023（Restated / 經重述）：5,000。\n"
    )
    printed = (
        "# 財務數據\n\n<table>\n"
        "<tr><th colspan='2'></th><th>2024二零二四年RMB'000人民幣千元</th>"
        "<th>2023二零二三年RMB'000人民幣千元(Restated)(經重述)</th></tr>\n"
        "<tr><td>Revenue</td><td>營業額</td><td>6,300</td><td>5,000</td></tr>\n"
        "</table>\n"
    )
    def fields(candidate):
        return at(compare(expected, candidate), "B", 3)

    good = fields(printed)
    assert [row["credit"] for row in good] == [1, 1]
    first = good[0]["actual"][0]
    assert [piece["column"] for piece in first["row_label_sources"]] == [0, 1]
    assert first["source"]["column"] == first["qualifier_sources"]["period"]["column"] == 2
    assert [row["credit"] for row in fields(printed.replace("RMB'000人民幣千元", "USD'000美元千元", 1))] == [0, 1]
    assert [row["credit"] for row in fields(printed.replace("2024二零二四年", "2022二零二二年"))] == [0, 1]
    assert [row["credit"] for row in fields(printed.replace("(Restated)(經重述)", ""))] == [1, 0]


def test_mislabeled_title_requires_printed_heading_and_matching_body_position():
    expected = (
        "# 行業統計\n\n## 分地区统计\n\n"
        "本段根据实际销售记录列出各地区的业务规模。\n\n## 分产品统计\n\n"
        "调查期间产品销售达到预期，所有主要类别均保持增长。\n"
    )
    blocks = [
        ("heading", "行業統計", [10, 10, 125, 21]),
        ("heading", "分地区统计", [10, 32, 122, 45]),
        ("text", "本段根据实际销售记录列出各地区的业务规模。", [10, 52, 270, 72]),
        ("figure_title", "分产品统计", [10, 98, 123, 112]),
        ("text", "调查期间产品销售达到预期，所有主要类别均保持增长。", [10, 118, 310, 134]),
    ]
    def score(order):
        candidate = [{"id": f"native:{i}", "kind": role, "text": text, "bbox": box,
                      "bbox_page": 1, "coordinate_origin": "TOPLEFT"}
                     for i, (role, text, box) in enumerate(order)]
        return grade_expected(authored(expected), {"sample_id": "fixture", "pipeline": "control",
                              "pages": [{"page": 1, "blocks": candidate}]})

    good = score(blocks)
    b, = at(good, "B", 9)
    assert b["credit"] == 1 and b["scope_sources"][0]["text"] == "分产品统计"
    assert any(row["credit"] == 1 for row in at(good, "L", 9) if row["role"] == "document_scope")
    wrong = score([*blocks[:3], blocks[4], blocks[3]])
    assert at(wrong, "B", 9)[0]["credit"] == 0


@pytest.mark.parametrize(("value", "credit"), [("17.2", 1), ("172", 0)])
def test_complete_measurement_clause_in_a_longer_block(value, credit):
    expected = "北區2024年市場滲透率為17.2%。該區客戶分布涉及不同服務類別。\n"
    rows = at(compare(expected, expected.replace("17.2", value)), "B", 1)
    rate, = [row for row in rows if row["expected"].get("attribute") == "為"]
    assert rate["credit"] == credit
    assert rate["actual"][0]["source"]["lines"] == [1, 1]


def test_market_share_and_rank_use_distinct_columns_and_ignore_neighbor_values():
    expected = "# 线下销售统计\n\n- 电水壶：线下份额35.9%；排名1\n- 风扇：线下份额27.8%；排名2\n"
    header = "# 线下销售统计\n\n| 品类 | 线下份额 | 排名 |\n| --- | --- | --- |\n"
    actual = header + "| 电水壶 | 35.9% | 1 |\n| 风扇 | 27.8% | 2 |\n"
    good, = at(compare(expected, actual), "B", 3)
    assert good["credit"] == 1
    assert [fact["actual"]["source"]["column"] for fact in good["facts"]] == [1, 2]
    wrong = header + "| 电水壶 | 27.8% | 1 |\n| 风扇 | 35.9% | 2 |\n"
    bad, = at(compare(expected, wrong), "B", 3)
    assert [fact["credit"] for fact in bad["facts"]] == [0, 1]


def test_two_ranking_statements_and_inline_card_label_keep_separate_sources():
    expected = (
        "# Regional Awards\n\n## North Industry Index\n\nNo. 9 in the market index\n\n"
        "## International Services Panel\n\nNo. 1 in the support index\n\nNo. 31 in the delivery index\n"
    )
    parts = [
        ("heading", "Regional Awards"),
        ("heading", "North Industry Index"),
        ("text", "No.9 in the market index"),
        ("text", "International Services Panel No.1 in the support index No.31 in the delivery index"),
    ]
    def score(values):
        blocks = [{"id": f"native:{i}", "kind": role, "text": phrase, "bbox": [10, i * 44, 420, i * 44 + 30],
                   "bbox_page": 1, "coordinate_origin": "TOPLEFT"} for i, (role, phrase) in enumerate(values)]
        return grade_expected(authored(expected), {"sample_id": "fixture", "pipeline": "control",
                              "pages": [{"page": 1, "blocks": blocks}]})

    both = score(parts)
    first, = at(both, "B", 9)
    second, = at(both, "B", 11)
    assert first["credit"] == second["credit"] == 1
    assert first["actual"][0]["text_span"] != second["actual"][0]["text_span"]
    assert first["scope_sources"][0]["text"] == "International Services Panel"
    foreign = [*parts[:-1], ("text", parts[-1][1].replace("International Services Panel", "North Industry Index"))]
    assert at(score(foreign), "B", 9)[0]["credit"] == 0


def test_serialized_financial_record_uses_day_first_dates_and_local_units():
    opening = "# Carrying Amounts\n\n## (A) Other Holdings\n\n"
    expected = (
        opening + "## (B) Assets Held at Fair Value\n\n"
        "- Assets / Public bonds / $m: At 31 Dec 2024: 600; At 31 Dec 2023: 500; Change: 20%.\n"
    )
    candidate = (
        opening + "(B) Assets Held at Fair Value\n\n"
        "Assets / Public bonds；At 31 Dec 2024$m：600；At31 December 2023$m：500；Change：20%。\n"
    )
    good = compare(expected, candidate)
    literal, = at(good, "T", 7)
    assert literal["actual"][0]["lines"] == [7, 7]
    business = at(good, "B", 7)
    assert all(row["credit"] == 1 for row in business)
    assert business[0]["actual"][1]["lines"] == [5, 5]
    incorrect = compare(expected, candidate.replace("2024$m：600", "2024€m：600"))
    answers = at(incorrect, "B", 7)
    if len(answers) == 1 and answers[0].get("facts"):
        answers = answers[0]["facts"]
    assert [row["credit"] for row in answers] == [0, 1, 1]
    misplaced = compare(expected, candidate.replace("(B) Assets Held at Fair Value\n\n", ""))
    assert at(misplaced, "B", 7)[0]["credit"] == 0


def test_adjacent_long_exact_sentences_share_one_cell_without_reusing_characters():
    one = "The operating team reviews incident records with all service leads"
    two = "Managers compare the weekly reports to clarify operational responsibilities"
    expected = f"# Operational Risk\n\n- {one}\n- {two}\n"
    actual = f"# Operational Risk\n\n<table><tr><td>{one}{two}</td></tr></table>\n"
    outcome = compare(expected, actual)
    first, = at(outcome, "T", 3)
    second, = at(outcome, "T", 4)
    assert first["edits"] == second["edits"] == {"S": 0, "D": 0, "I": 0}
    left, right = first["actual"][0], second["actual"][0]
    assert left["cell"] == right["cell"] and left["canonical_span"][1] == right["canonical_span"][0]


def test_wrapped_record_aligns_its_printed_fields_and_keeps_extra_scope():
    expected = "# interim metrics\n\n- 账面余额（百万元）：2024年1-9月381。\n"
    candidate = ("# interim metrics\n\n- 项目：账面余额(百万元)；2024年1-6月：381。\n"
                 "- 范围：前三季度；项目：账面余额(百万元)；2024年1-9月：386。\n")
    score = compare(expected, candidate)
    literal, = at(score, "T", 3)
    assert literal["edits"] == {"S": 2, "D": 0, "I": 1}
    assert literal["actual"][0]["lines"] == [4, 4]
    assert "2024年1-9月：386" in literal["actual"][0]["matched_text"]
    assert any("前三季度" in piece["matched_text"] for row in score["outcomes"]
               if row["role"] == "candidate_insertion" for piece in row["actual"])


def test_numbered_choices_have_separate_sources_and_do_not_cross_the_next_subject():
    first = "□适用 √不适用"
    second = "√适用 □不适用"
    expected = f"# 投资情况\n\n总体分析\n\n{first}\n\n1、债权投资\n\n{first}\n\n2、股权投资\n\n{second}\n"
    result = compare(expected, expected)
    assert at(result, "B", 5)[0]["actual"][0]["lines"] == [5, 5]
    assert at(result, "B", 9)[0]["actual"][0]["lines"] == [9, 9]
    assert at(result, "L", 9)[0]["actual"][0]["lines"] == [9, 9]
    assert at(result, "L", 13)[0]["actual"][0]["lines"] == [13, 13]
    removed = compare(expected, expected.replace(f"1、债权投资\n\n{first}", "1、债权投资"))
    assert at(removed, "L", 9)[0]["credit"] == 0
    assert at(removed, "L", 13)[0]["credit"] == 1
    assert at(removed, "B", 9)[0]["state"] == "missing"
    changed = compare(expected, expected.replace(f"1、债权投资\n\n{first}", f"1、债权投资\n\n{second}"))
    assert at(changed, "B", 9)[0]["state"] == "conflict"
    assert at(changed, "L", 9)[0]["credit"] == 1
    split = expected.replace(f"1、债权投资\n\n{first}", "1、债权投资\n\n□适用\n\n√不适用\n\n其他事项\n\n√适用 □不适用")
    supported = compare(expected, split)
    sources = at(supported, "L", 9)[0]["actual"]
    assert [part["lines"] for part in sources] == [[9, 9], [11, 11], [7, 7]]
    inline = expected.replace(f"1、债权投资\n\n{first}", f"1、债权投资 {first}")
    supported = compare(expected, inline)
    sources = at(supported, "L", 9)[0]["actual"]
    assert [part["lines"] for part in sources] == [[7, 7], [7, 7]]
    assert sources[0]["text_span"][0] >= sources[1]["text_span"][1]


def test_untagged_choice_label_still_separates_neighboring_applicability():
    expected = "# 投资情况\n\n对外投资总体分析\n\n□适用 √不适用\n\n期末债券投资\n\n√适用 □不适用\n"
    actual = expected.replace("\n\n□适用 √不适用", "")
    score = compare(expected, actual)
    assert at(score, "B", 5)[0]["state"] == "missing"
    assert at(score, "B", 9)[0]["credit"] == 1
    assert at(score, "B", 9)[0]["actual"][0]["lines"] == [7, 7]


def test_repeated_numbered_subjects_bind_to_their_nearest_printed_subsection():
    part1 = "## （一）日常业务\n\n### 1、已披露的事项\n\n□适用 √不适用"
    part2 = "## （二）其他业务\n\n### 1、已披露的事项\n\n√适用 □不适用"
    expected = f"# 交易说明\n\n{part1}\n\n{part2}\n"
    flat = expected.replace("### ", "## ").replace("## （二）", "（二）")
    result = compare(expected, flat)
    for line, parent in ((7, 3), (13, 9)):
        relation, = [r for r in at(result, "L", line) if r["reason"] == "own_numbered_item_choice"]
        assert relation["actual"][0]["lines"] == [line, line]
        assert relation["actual"][-1]["lines"] == [parent, parent]


def test_choice_geometry_can_prove_ownership_while_reading_order_is_wrong():
    expected = "# 交易说明\n\n## 1、已披露事项\n\n□适用 √不适用\n\n## 2、其他事项\n"
    blocks = [
        {"id": "main", "kind": "heading", "text": "交易说明"},
        {"id": "choice", "kind": "text", "text": "□适用 √不适用", "bbox": [12, 35, 77, 45]},
        {"id": "owner", "kind": "heading", "text": "1、已披露事项", "bbox": [10, 20, 100, 30]},
        {"id": "next", "kind": "heading", "text": "2、其他事项", "bbox": [10, 55, 100, 65]},
    ]
    score = grade_expected(authored(expected), {"sample_id": "fixture", "pipeline": "control", "status": "success",
                                               "pages": [{"page": 1, "blocks": blocks}]})
    choice, = [r for r in at(score, "L", 5) if r["reason"] == "own_numbered_item_choice"]
    assert choice["actual"][0]["block"] == "choice"
    order, = [r for r in at(score, "L", 3) if r["id"].startswith("L:content-order")]
    assert order["credit"] == 0 and order["reason"] == "order_conflict"


@pytest.mark.parametrize(("currency", "credit"), [("人民币", 1), ("美元", 0), ("", 0)])
def test_table_amount_cites_both_parts_of_shared_currency_declaration(currency, credit):
    expected = "# 财务信息\n\n单位：元 币种：人民币\n\n- 净收益：371,299.31。\n"
    declaration = f"单位：元 币种：{currency}" if currency else "单位：元"
    actual = f"# 财务信息\n\n{declaration}\n\n| 项目 | |\n|---|---|\n| 净收益 | 371,299.31 |\n"
    result = compare(expected, actual)
    amount, = at(result, "B", 5)
    assert amount["credit"] == credit
    if credit:
        sources = amount["actual"][0]["qualifier_sources"]
        assert sources["unit"]["text_span"] == [3, 4]
        assert sources["currency"]["text_span"] == [8, 11]


@pytest.mark.parametrize(("values", "credits"), [
    (("36K+", "104K+"), (1, 1)), (("104K+", "36K+"), (0, 0)),
    (("36K", "104,000+"), (0, 1)),
])
def test_detached_count_badges_keep_their_labels_and_the_lower_bound(values, credits):
    expected = "# Care metrics\n\n- Partner clinics: 36K+.\n- Partner facilities: 104K+.\n"
    blocks = [{"id": "h", "kind": "heading", "text": "Care metrics"}]
    for index, (value, label) in enumerate(zip(values, ("Partner clinics", "Partner facilities"), strict=True)):
        left = 10 + 200 * index
        blocks.extend([
            {"id": f"badge-{index}", "kind": "text", "text": value, "bbox": [left, 20, left + 50, 40]},
            {"id": f"label-{index}", "kind": "text", "text": label, "bbox": [left, 45, left + 110, 55]},
        ])
    result = grade_expected(authored(expected), {"sample_id": "fixture", "pipeline": "control", "status": "success",
                                                "pages": [{"page": 1, "blocks": blocks}]})
    for index, credit in enumerate(credits):
        field, = at(result, "B", index + 3)
        assert field["credit"] == credit
        if credit:
            assert field["actual"][0]["source"]["block"] == f"badge-{index}"
            assert field["actual"][0]["attribute_source"]["block"] == f"label-{index}"


@pytest.mark.parametrize(("number", "credit"), [("1 . 9亿", 1), ("1 9亿", 0), ("1.8亿", 0)])
def test_multiple_printed_number_spellings_are_compared_before_conflict(number, credit):
    expected = "# 平台运营\n\n- 平台提供1.9亿余条数据，服务8,000多家单位。\n"
    actual = f"# 平台运营\n\n- 平台提供{number}余条数据，服务8000多家单位。\n"
    fact, = at(compare(expected, actual), "B", 3)
    assert fact["credit"] == credit


@pytest.mark.parametrize(("status", "credit"), [("並預計", 1), ("並已於", .5)])
def test_compound_growth_summary_requires_its_subject_period_and_forecast(status, credit):
    title = "# 全球光伏、風電市場概覽\n\n"
    expected = title + "複合年增長率：\n\n- 合計：2020年至2024年24.0%；2024年至2030年（估計）15.1%。\n"
    text = ("全球光伏和風電合計累計裝機量從2020年1,505 GW增長至2024年3,555 GW，複合年增長率為24.0%，"
            f"{status}2030年增長至8,258 GW，2024年至2030年複合年增長率為15.1%。")
    fact, = at(compare(expected, title + text), "B", 5)
    assert fact["credit"] == credit
    assert [entry["credit"] for entry in fact["facts"]] == [1, int(credit == 1)]
    assert all(entry["source"][0]["lines"] == [3, 3] for entry in fact["facts"])
    wrong = text.replace("和風電合計", "合計")
    wrong_fact, = at(compare(expected, title + wrong), "B", 5)
    assert wrong_fact["credit"] == 0


@pytest.mark.parametrize(("amount", "share", "change", "credits"), [
    ("1,270", "21.50", "12.00", [1, 1, 1]),
    ("9,990", "21.50", "12.00", [0, 1, 1]),
    ("1,270", "99.50", "12.00", [1, 0, 1]),
    ("1,270", "21.50", "15.00", [1, 1, 0]),
])
def test_compound_amount_share_and_change_are_independent(amount, share, change, credits):
    header = "# 收入变动\n\n单位：人民币百万元\n\n"
    expected = header + "- 租赁服务收入：金额1,270；占业务总收入比重21.50%；较上年同期增减12.00%。\n"
    actual = header + (f"- 项目：租赁服务收入；金额：{amount}（单位：人民币百万元）；"
                       f"占业务总收入比重：{share}；较上年同期增减(%)：{change}。\n"
                       "- 项目：合计；金额：5,907（单位：人民币百万元）；占业务总收入比重：100.00；较上年同期增减(%)：15.00%。\n")
    fact, = at(compare(expected, actual), "B", 5)
    assert fact["credit"] == sum(credits) / 3
    assert [entry["credit"] for entry in fact["facts"]] == credits
    assert fact["facts"][1]["actual"]["unit_source"]["lines"] == [6, 6]
    missing_scale, = at(compare(expected, actual.replace("100.00", "1.00")), "B", 5)
    assert missing_scale["facts"][1]["credit"] == 0


def test_compound_row_does_not_borrow_labels_from_the_neighboring_record():
    header = "# 收入变动\n\n单位：人民币百万元\n\n"
    expected = header + "- 租赁服务收入：金额1,270；占业务总收入比重21.50%；较上年同期增减12.00%。\n"
    actual = header + (
        "- 项目：其他服务收入；金额：1,270（单位：人民币百万元）；占业务总收入比重(%)：21.50；较上年同期增减(%)：12.00。\n\n"
        "| | | | |\n|---|---|---|---|\n| 租赁服务收入 | 1,270 | 21.50 | 12.00 |\n"
    )
    fact, = at(compare(expected, actual), "B", 5)
    assert fact["credit"] == 0 and fact["reason"] == "named_row_columns_unproven"
    assert all(entry["lines"] in ([7, 9], [9, 9]) for entry in fact["actual"])
    assert [entry["text"] for entry in fact["actual"]] == ["租赁服务收入", "1,270", "21.50", "12.00"]


@pytest.mark.parametrize(("declaration", "group", "credit"), [
    ("货币单位：人民币万元", "每股指标", 1),
    ("货币单位：美元万元", "每股指标", 0),
    ("单位：万元", "每股指标", 0),
    ("货币单位：人民币万元", "其他指标", 0),
])
def test_each_dated_share_uses_local_unit_and_the_printed_group_currency(declaration, group, credit):
    header = "# 财务信息\n\n"
    expected = header + (
        "货币单位：人民币万元。\n\n- 利润：2024年25；2023年20；2022年16；本年同比增减25.00%。\n"
        "- 每股指标\n  - 基本每股收益（元）：2024年1.25；2023年1.00；2022年0.80；本年同比增减25.00%。\n"
    )
    actual = header + (f"({declaration})\n\n- 项目：利润；2024年：25；2023年：20；2022年：16；本年同比增减：25.00%。\n"
                       f"- 项目：{group}: / 基本每股收益(元)；"
                       "2024年：1.25；2023年：1.00；2022年：0.80；本年同比增减：25.00%。\n")
    facts = at(compare(expected, actual), "B", 7)
    assert [row["credit"] for row in facts[:3]] == [credit] * 3
    if credit:
        evidence = facts[0]["actual"][0]["qualifier_sources"]
        assert evidence["currency"]["lines"] == [3, 3] and evidence["unit"]["lines"] == [6, 6]


@pytest.mark.parametrize(("value", "credit"), [("1,450.07", 1), ("9,450.07", 0)])
def test_named_table_financial_fields_preserve_the_spanning_header_and_local_currency(value, credit):
    header = "# 资金往来\n\n## 1、存款业务\n\n单位：元 币种：人民币\n\n"
    expected = header + (
        "- 关联方：远山实业有限公司；关联关系：子公司；期初余额：1,000.00；"
        "本期发生额 / 本期合计存入金额：1,450.07；本期发生额 / 本期合计取出金额：230.05；期末余额：2,220.02。\n"
    )
    actual = header + (
        '<table><tr><th rowspan="2">关联方</th><th rowspan="2">关联关系</th><th rowspan="2">期初余额</th>'
        '<th colspan="2">本期发生额</th><th rowspan="2">期末余额</th></tr>'
        '<tr><th>本期合计存入金额</th><th>本期合计取出金额</th></tr>'
        f'<tr><td>远山实业有限公司</td><td>子公司</td><td>1,000.00</td><td>{value}</td><td>230.05</td><td>2,220.02</td></tr>'
        '</table>\n'
    )
    result = compare(expected, actual)
    facts = [row for row in at(result, "B", 7) if "本期合计存入金额" in row["expected"].get("attribute", "")
             or row["expected"].get("value") == "1,450.07"]
    assert facts and facts[0]["credit"] == credit
    if credit:
        assert facts[0]["actual"][0]["source"]["column"] == 3


def test_present_row_without_own_column_settles_business_credit_at_zero():
    header = "# 资金往来\n\n## 1、存款业务\n\n单位：元 币种：人民币\n\n"
    expected = header + "- 关联方：远山实业有限公司；期初余额：1,450.07；期末余额：2,220.02。\n"
    actual = header + (
        '<table><tr><td></td><td></td><td></td></tr>'
        '<tr><td>远山实业有限公司</td><td>1,450.07</td><td>2,220.02</td></tr></table>\n'
    )
    scores = at(compare(expected, actual), "B", 7)
    balance, = [row for row in scores if row["expected"].get("attribute") == "期初余额"]
    assert balance["state"] == "missing" and balance["credit"] == 0
    assert balance["reason"] == "named_row_columns_unproven"
    assert balance["actual"][0]["text"] == "远山实业有限公司"


@pytest.mark.parametrize(("second", "credit"), [(True, 1), (False, 0)])
def test_repeated_lettered_clauses_use_their_own_printed_definition(second, credit):
    parent = "(iii) For the purposes of this calculation:"
    first = "“d” is the number of calendar days in:"
    later = "“dₒ” is the number of trading days in:"
    a = "(A) where the calendar is adjusted, the relevant observation period; or"
    b = "(B) where the calendar is fixed, the relevant trading period."
    expected = f"- {parent}\n  - {first}\n  - {a}\n  - {b}\n  - {later}\n  - {a}\n  - {b}\n"
    texts = [parent, first, a, b, r'“\( \mathbf{d}_{\mathbf{o}} \)” is the number of trading days in:']
    if second:
        texts.extend([a, b])
    observation = {"sample_id": "fixture", "pages": [{"page": 1, "blocks": [
        {"id": f"letter:{i}", "kind": "text", "text": text} for i, text in enumerate(texts)
    ]}]}
    result = grade_expected(authored(expected), observation)
    first_child, = [r for r in at(result, "L", 3) if r["role"] == "document_scope"]
    child, = [r for r in at(result, "L", 6) if r["role"] == "document_scope"]
    assert (first_child["credit"], child["credit"]) == (1, credit)
    if credit:
        assert [pos["block"] for pos in child["actual"]] == ["letter:5", "letter:4", "letter:0"]
    assert at(result, "B", 6)[0]["credit"] == credit


@pytest.mark.parametrize(("subscript", "credit"), [("o", 1), ("0", 0)])
def test_merged_lettered_clauses_stay_with_their_tex_definition(subscript, credit):
    parent = "(iii) For the purposes of this calculation:"
    a, b = "(A) where the calendar is adjusted, the relevant observation period; or", "(B) the trading period."
    expected = f"- {parent}\n  - “dₒ” is the number of trading days in:\n  - {a}\n  - {b}\n"
    lettering = r'$\text{" } \mathbf{d}_{\mathbf{SUBSCRIPT}} \text{" }$'.replace("SUBSCRIPT", subscript)
    texts = [parent, lettering + " is the number of trading days in:", a + "\n" + b]
    observation = {"sample_id": "fixture", "pages": [{"page": 1, "blocks": [
        {"id": f"merged:{i}", "kind": "text", "text": text} for i, text in enumerate(texts)
    ]}]}
    result = grade_expected(authored(expected), observation)
    child, = at(result, "B", 4)
    assert child["credit"] == credit
    if credit:
        assert child["actual"][0]["text_span"] == [len(a) + 1, len(a + "\n" + b)]
        assert child["actual"][1]["block"] == "merged:1"


def test_single_cell_title_interrupts_the_preceding_section():
    expected = ("# Market review\n\n## Reportable divisions\n\n"
                "The company reports operating income for its principal divisions.\n\n"
                "## Customer markets\n\nThese four markets use the company's new platform.\n\n- Gaming\n")
    parts = [
        ("heading", "Market review", [10, 10, 200, 24]),
        ("text", "Reportable divisions", [10, 30, 300, 44]),
        ("text", "The company reports operating income for its principal divisions.", [10, 49, 430, 63]),
        ("table", "", [10, 73, 500, 86]),
        ("text", "These four markets use the company's new platform.", [12, 93, 420, 107]),
        ("text", "Gaming", [295, 145, 365, 162]),
    ]
    blocks = [{"id": f"title:{i}", "kind": kind, "text": text, "bbox": box,
               "bbox_page": 1, "coordinate_origin": "TOPLEFT"}
              for i, (kind, text, box) in enumerate(parts)]
    blocks[3]["cells"] = [{"id": "title-cell", "row": 0, "col": 0, "text": "Customer markets"}]
    result = grade_expected(authored(expected), {"sample_id": "fixture", "pages": [{"page": 1, "blocks": blocks}]})
    answer, = at(result, "B", 11)
    assert answer["credit"] == 1
    assert any(p["block"] == "title:3" for p in answer["scope_sources"])


@pytest.mark.parametrize(("currency", "credit"), [("人民币", 1), ("美元", 1 / 3)])
@pytest.mark.parametrize("table", [False, True])
def test_inline_per_share_unit_keeps_the_local_currency_on_both_sides(currency, credit, table):
    heading = "# 会计数据\n\n"
    expected = heading + (
        "单位：人民币百万元\n\n"
        "- 基本每股收益（元/股）：2024年境内审计1.25；2023年境内审计数1.00；本年比上年增减25.00%。\n"
    )
    actual = heading + f"单位：{currency}百万元\n\n"
    if table:
        actual += ("| 项目 | 2024年境内审计 | 2023年境内审计数 | 本年比上年增减(%) |\n"
                   "| --- | --- | --- | --- |\n| 基本每股收益（元 / 股） | 1.25 | 1.00 | 25.00% |\n")
    else:
        actual += ("- 范围：会计数据；主要会计数据：基本每股收益(元/股)；2024年境内审计：1.25；"
                   "2023年境内审计数：1.00；本年比上年增减(%)：25.00。\n")
    result, = at(compare(expected, actual), "B", 5)
    assert result["credit"] == credit
    assert result["facts"][0]["expected"]["currency_source"]["lines"] == [3, 3]
    assert result["facts"][0]["actual"]["currency_source"]["lines"] == [3, 3]


def test_math_operator_shape_locates_one_formula_without_discarding_symbol_errors():
    expected = r"$\left[\prod_{i=1}^{d_o}\left(1+\frac{A_i}{D}\right)-1\right]$" + "\n"
    equation = r"\[ \left[ \prod_ {\mathrm{i}=1} ^{\mathrm{do}} \left(1 + \frac{\mathrm{A}_i}{\mathrm{D}}\right) - 1\right] \]"
    observation = {"sample_id": "fixture", "pages": [{"page": 1, "blocks": [
        {"id": "eq", "kind": "equation", "text": equation},
    ]}]}
    result = grade_expected(authored(expected), observation)
    row, = at(result, "T", 1)
    assert row["actual"][0]["block"] == "eq" and row["reason"] == "own_printed_formula_alignment"
    assert sum(row["edits"].values()) > 0 and sum(row["strict_edits"].values()) > 0
    assert not any(row["role"] == "candidate_insertion" for row in result["outcomes"])


@pytest.mark.parametrize(("marker", "substitutions"), [("1", 0), ("3", 1)])
def test_note_marker_format_preserves_its_number_and_raw_evidence(marker, substitutions):
    expected = "¹ Measured in the first quarter. ² Estimated for the following year.\n"
    actual = f"$^{{{marker}}}$ Measured in the first quarter. $^{{2}}$ Estimated for the following year.\n"
    result = compare(expected, actual)
    row, = at(result, "T", 1)
    assert row["edits"] == {"S": substitutions, "D": 0, "I": 0}
    assert sum(row["strict_edits"].values()) > 0


@pytest.mark.parametrize(("first_header", "credit"), [
    ("Q12024$m", 1), ("Q32024$m", 0), ("Q12023$m", 0), ("Q12024USDm", 0), ("Q12024", 0),
])
def test_reporting_period_and_amount_bind_to_their_printed_native_column(first_header, credit):
    expected = (
        "# Market results\n\n## Exchange fees\n\n"
        "- Market fees / $m: Q1 2024: 365; Q2 2024: 360; Total 2024: 725.\n"
    )
    matrix = [
        ["Metric", first_header, "Q22024$m", "Total2024$m"],
        ["Market fees", "365", "360", "725"],
    ]
    cells = [
        {"id": f"table:{row}:{col}", "native_path": f"#/raw/2/cells/{row}/{col}", "row": row, "col": col, "text": value}
        for row, values in enumerate(matrix) for col, value in enumerate(values)
    ]
    candidate = {"sample_id": "fixture", "pages": [{"page": 1, "blocks": [
        {"id": "report", "kind": "heading", "level": 1, "text": "Market results"},
        {"id": "section", "kind": "heading", "level": 2, "text": "Exchange fees"},
        {"id": "table", "kind": "table", "native_path": "#/raw/2", "cells": cells},
    ]}]}
    score = grade_expected(authored(expected), candidate)
    results = at(score, "B", 5)
    assert [row["credit"] for row in results] == [credit, 1, 1]
    first = results[0]
    assert first["expected"]["qualifiers"]["period"] == "Q1 2024"
    if credit:
        proof = first["actual"][0]
        assert proof["source"]["native_path"] == "#/raw/2/cells/1/1"
        period = proof["qualifier_sources"]["period"]
        assert period["native_path"] == "#/raw/2/cells/0/1"
        assert first_header[slice(*period["text_span"])] == "Q12024"
        period_edges = [row for row in at(score, "L", 5) if row["role"] == "qualifier_scope"
                        and row["expected"]["left"]["type"] == "period"]
        assert [row["credit"] for row in period_edges] == [1, 1, 1]
        assert period_edges[0]["actual"][0]["scope_sources"][0]["block"] == "section"


@pytest.mark.parametrize(("unit", "credit"), [("百万", 1), ("百萬", 1), ("千", 0), ("百万级", 0)])
def test_serialized_row_scale_stays_with_its_own_printed_metric(unit, credit):
    prefix = "# 城市数据\n\n## 年度统计\n\n"
    expected = prefix + "- 城镇就业人员（百万）：2023：40.5；2024：41.25。\n"
    line = f"范围：年度统计；项目：城镇就业人员({unit})；2023：40.5；2024：41.25。"
    result = compare(expected, prefix + "- " + line + "\n")
    rows = at(result, "B", 5)
    assert [row["credit"] for row in rows] == [credit, credit]
    if credit:
        for row in rows:
            proof, = row["actual"]
            assert proof["attribute"] == "城镇就业人员"
            assert proof["qualifier_sources"]["unit"]["lines"] == [5, 5]
            assert proof["printed"][slice(*proof["qualifier_sources"]["unit"]["text_span"])] == unit
        assert all(row["credit"] == 1 for row in at(result, "L", 5))


@pytest.mark.parametrize(("title", "repeat", "credit"), [
    ("Summary of recent work", False, 1),
    ("Summary of reccent work", False, 1),
    ("Summary of recent work", True, 2 / 3),
    ("Summary of future work", False, 2 / 3),
])
def test_header_role_requires_a_local_title_and_its_own_opening_item(title, repeat, credit):
    opening = "Approved the revised risk management policy for the reporting period."
    second = "Monitored the portfolio and regional credit exposure."
    expected = f"# Committee report\n\n## Risk committee\n\n### Summary of recent work\n\n- {opening}\n\n- {second}\n"
    parts = [
        ("doc_title", "Committee report", 1, [10, 10, 280, 22]),
        ("section_header", "Risk committee", 2, [10, 25, 210, 37]),
        ("header", title, None, [10, 81, 230, 95]),
        ("text", f"• {opening}", None, [10, 103, 440, 115]),
        ("text", f"• {second}", None, [10, 126, 430, 139]),
    ]
    blocks = [{"id": f"native:{index}", "native_path": f"#/raw/{index}", "kind": kind, "text": text,
               "level": level, "bbox": box, "bbox_page": 1, "coordinate_origin": "TOPLEFT"}
              for index, (kind, text, level, box) in enumerate(parts)]
    pages = [{"page": 1, "blocks": blocks}]
    if repeat:
        pages.append({"page": 2, "blocks": [{"id": "native:repeat", "kind": "header", "text": title}]})
    result = grade_expected(authored(expected), {"sample_id": "fixture", "pages": pages})
    layout, = [row for row in at(result, "L", 7) if row["role"] == "document_scope"]
    assert layout["role"] == "document_scope" and layout["credit"] == credit
    assert at(result, "B", 7)[0]["credit"] == 1
    if credit == 1:
        assert any(source["path"] == "#/raw/2" and source["text"] == title for source in layout["actual"])
    else:
        assert layout["state"] == "partial"
        assert [(item["label"], item["state"]) for item in layout["scope_checks"]] == [
            ("Committee report", "supported"), ("Risk committee", "supported"),
            ("Summary of recent work", "missing"),
        ]
        assert result["layers"]["L"]["credit_counts"]["partial"] >= 1
    order = [row for row in result["outcomes"] if row["role"] == "reading_order"]
    assert order and all(row["credit"] == 1 for row in order)


@pytest.mark.parametrize(("repeated", "credit"), [(False, 1), (True, 0)])
def test_selected_top_level_heading_uses_nonrepeated_header_with_its_own_opening(repeated, credit):
    opening = "The processing cycle starts with a recorded input and retains the same source for all calculations."
    next_paragraph = "The validation stage checks the result and records the status in an audit log."
    expected = f"## Input Processing\n\n{opening}\n\n{next_paragraph}\n"
    blocks = [
        {"id": "title", "kind": "header", "text": "Input Processing", "bbox": [10, 10, 130, 20]},
        {"id": "start", "kind": "text", "text": opening, "bbox": [10, 25, 240, 80]},
        {"id": "next", "kind": "text", "text": next_paragraph, "bbox": [10, 84, 240, 120]},
    ]
    for block in blocks:
        block.update(bbox_page=1, coordinate_origin="TOPLEFT")
    pages = [{"page": 1, "blocks": blocks}]
    if repeated:
        pages.append({"page": 2, "blocks": [{"id": "repeat", "kind": "header", "text": "Input Processing"}]})
    score = grade_expected(authored(expected), {"sample_id": "fixture", "pages": pages})
    relation, = (row for row in at(score, "L", 5) if row["role"] == "document_scope")
    assert relation["credit"] == credit
    if credit:
        assert any(item["block"] == "title" for item in relation["actual"])


def test_similar_field_needs_independent_row_evidence_and_checks_value_afterward():
    expected = (
        "# Member activity\n\n## Income report\n\n"
        "| Counterparty | Advisory expenses 2024 | Advisory expenses 2023 |\n"
        "| --- | --- | --- |\n"
        "| Cedar Group | 80 | 71 |\n"
    )
    typo = expected.replace("expenses", "expnses")
    result = compare(expected, typo)
    def expense(score):
        return next(row for row in score["outcomes"] if row["layer"] == "B"
                    and row["expected"].get("attribute") == "Advisory expenses 2024")

    matched = expense(result)
    assert matched["credit"] == 1
    hit, = [hit for hit in matched["retrieval"] if hit["decision"] == "used"]
    assert hit["method"] == "similar_label" and hit["row_identity"][0]["value"] == "Cedar Group"
    assert any(hit["label"] == "Advisory expnses 2023" and hit["decision"] != "used" for hit in matched["retrieval"])
    assert result["layers"]["T"]["edits"] == {"S": 0, "D": 2, "I": 0}
    for candidate in (typo.replace("Cedar Group", "Cedar Trust"), typo.replace("2024", "2022")):
        row = expense(compare(expected, candidate))
        assert row["credit"] == 0 and all(hit["decision"] != "used" for hit in row["retrieval"])
    changed = compare(expected, typo.replace("| 80 |", "| 800 |"))
    assert expense(changed)["state"] == "conflict"
    assert changed["layers"]["L"]["numerator"] == result["layers"]["L"]["numerator"]


@pytest.mark.parametrize(("left", "right", "credit", "state"), [
    ("365", "365", 1, "supported"), ("365", "999", 0, "conflict"),
    ("999", "365", 0, "conflict"), ("998", "999", 0, "conflict"),
])
def test_competing_amount_positions_preserve_shared_period_and_only_agreed_amount(left, right, credit, state):
    prefix = "# Market results\n\n## Exchange fees\n\n"
    expected = prefix + "- Market fees / $m: Q1 2024: 365; Q2 2024: 360.\n"
    candidate = prefix + (
        "| Metric | Q12024$m | Q12024$m | Q22024$m |\n"
        "| --- | --- | --- | --- |\n"
        f"| Market fees | {left} | {right} | 360 |\n"
    )
    result = compare(expected, candidate)
    first, second = at(result, "B", 5)
    assert first["state"] == state and first["credit"] == credit and second["credit"] == 1
    assert {item["source"]["column"] for item in first["actual"]} == {1, 2}
    assert {hit["source"]["column"] for hit in first["retrieval"] if hit["qualifier_checks"]["period"]} == {1, 2}
    relations = [row for row in at(result, "L", 5) if row["expected"].get("fact_id") == first["id"]]
    assert relations and all(row["state"] == "supported" and row["credit"] == 1 for row in relations)
    assert sum(result["layers"]["B"]["credit_counts"].values()) == result["layers"]["B"]["denominator"]
    assert result["layers"]["T"]["edits"]["I"] > 0


def test_competing_records_keep_the_common_facts_inside_one_business_vote():
    header = "# 收入变动\n\n单位：人民币百万元\n\n"
    expected = header + "- 租赁服务收入：金额1,270；占业务总收入比重21.50%；较上年同期增减12.00%。\n"
    row = "- 项目：租赁服务收入；金额：1,270（单位：人民币百万元）；占业务总收入比重(%)：21.50；较上年同期增减(%)：12.00。\n"
    score = compare(expected, header + row + row.replace("21.50", "31.50"))
    business, = at(score, "B", 5)
    assert business["state"] == "partial"
    assert business["credit"] == pytest.approx(2 / 3)
    assert [fact["credit"] for fact in business["facts"]] == [1, 0, 1]
    assert [fact["state"] for fact in business["facts"]] == ["supported", "conflict", "supported"]
    assert [alt["actual"][0]["source"]["lines"] for alt in business["facts"][1]["alternatives"]] == [[5, 5], [6, 6]]
    assert score["layers"]["B"]["denominator"] == 2 and score["layers"]["B"]["credit_counts"]["partial"] == 1
    assert score["layers"]["B"]["score"] == pytest.approx(250 / 3)

    incompatible = compare(expected, header + row.replace("21.50", "31.50") + row.replace("12.00", "18.00"))
    partial, = at(incompatible, "B", 5)
    assert [fact["credit"] for fact in partial["facts"]] == [1, 0, 0]
    assert partial["credit"] == pytest.approx(1 / 3)
    assert incompatible["layers"]["B"]["score"] == pytest.approx(200 / 3)


def test_duplicated_passage_can_still_have_a_known_scope_and_reading_order():
    header = "# Committee report\n\n## Risk committee\n\n### Summary of recent work\n\n"
    first = "- Approved the revised risk management policy for the reporting period.\n\n"
    second = "- Monitored the portfolio and regional credit exposure.\n"
    expected = header + first + second
    score = compare(expected, header + first + first + second)
    scopes = [row for row in at(score, "L", 7) if row["role"] == "document_scope"]
    assert len(scopes) == 1 and scopes[0]["credit"] == 1
    assert at(score, "B", 7)[0]["credit"] == 1
    order, = [row for row in at(score, "L", 7) if row["role"] == "reading_order"]
    assert order["credit"] == 1
    assert {source["lines"][0] for source in order["actual"]} >= {7, 9, 11}
    shifted = compare(expected, header + first + second + "\n" + first)
    uncertain, = [row for row in at(shifted, "L", 7) if row["role"] == "reading_order"]
    assert uncertain["state"] == "ambiguous" and uncertain["credit"] == 0


def test_scope_similarity_matches_ancestors_in_order_after_a_level_is_omitted():
    root = "# Committee report\n\n"
    body = "- Approved the revised risk management policy for the reporting period.\n"
    expected = root + "## Risk committee\n\n### Summary of recent work\n\n" + body
    located = compare(expected, root + "## Summary of recent work\n\n" + body)
    missing, = [row for row in at(located, "L", 7) if row["role"] == "document_scope"]
    assert missing["credit"] == pytest.approx(2 / 3)
    assert [check["state"] for check in missing["scope_checks"]] == ["supported", "missing", "supported"]
    assert [s["lines"] for s in missing["scope_checks"][1]["checked_interval"]] == [[1, 1], [3, 3]]
    reordered = compare(expected, root + "## Summary of recent work\n\n### Risk committee\n\n" + body)
    wrong, = [row for row in at(reordered, "L", 7) if row["role"] == "document_scope"]
    assert wrong["credit"] == pytest.approx(2 / 3)
    assert [check["state"] for check in wrong["scope_checks"]].count("conflict") == 1


def test_scope_similarity_scores_a_near_title_at_its_actual_ancestor_position():
    prefix = "# Committee report\n\n## Risk committee\n\n"
    expected = prefix + "### Summary of recent work\n\n- Approved the revised risk management policy.\n"
    candidate = prefix + "### Summary of recnt work\n\n- Approved an updated risk management policy.\n"
    result = compare(expected, candidate)
    row, = [row for row in at(result, "L", 7) if row["role"] == "document_scope"]
    near = row["scope_checks"][2]
    assert near["matched_label"] == "Summary of recnt work"
    assert near["actual"][0]["lines"] == [5, 5]
    assert near["credit"] == pytest.approx(18 / 19)
    assert row["credit"] == pytest.approx((2 + 18 / 19) / 3)


def test_list_label_cannot_use_an_incidental_mention_in_another_passage():
    required = "# Activities\n\n## Active workstreams\n\n- Grid services\n"
    actual = ("# Activities\n\nThe overview mentions Grid services demand in one paragraph.\n\n"
              "## Active workstreams\n\nOperating teams address three workstreams.\n")
    score = compare(required, actual)
    assert at(score, "B", 5)[0]["credit"] == 0
    assert next(r for r in at(score, "L", 5) if r["role"] == "document_scope")["credit"] == 0
    present = compare(required, actual + "\n- Grid services\n")
    assert at(present, "B", 5)[0]["credit"] == 1
    assert next(r for r in at(present, "L", 5) if r["role"] == "document_scope")["credit"] == 1


@pytest.mark.parametrize(("parent", "credit"), [
    ("Compliance committee", 1),
    ("Compliance commitee", (2 + 18 / 19) / 3),
    ("", 2 / 3),
])
def test_native_flat_title_band_with_independent_local_heading(parent, credit):
    expected = (
        "# Annual report\n\n## Compliance committee\n\n### Review schedule\n\n"
        "The review team will meet with representatives every quarter.\n"
    )
    titles = ["Annual report", parent, "Review schedule"]
    blocks = [{"id": f"title:{index}", "kind": "title", "level": 1, "text": text}
              for index, text in enumerate(titles) if text]
    blocks.append({"id": "body", "kind": "text", "text": "The review team will meet with representatives every quarter."})
    score = grade_expected(authored(expected), {"sample_id": "fixture", "pages": [{"page": 1, "blocks": blocks}]})
    row, = [row for row in at(score, "L", 7) if row["role"] == "document_scope"]
    assert row["credit"] == pytest.approx(credit)
    if parent:
        assert any(source["block"] == "title:1" for source in row["actual"])
    else:
        assert [c["credit"] for c in row["calculation"]["components"]] == [1, 0, 1]


@pytest.mark.parametrize(("item", "credit"), [("Item 1. Services", 1), ("Item 2. Services", 2 / 3)])
def test_printed_numbered_native_title_owns_later_local_sections(item, credit):
    expected = ("# Part I\n\n## Item 1. Services\n\n### Engineering\n\n"
                "The engineering team is responsible for the underlying service architecture.\n\n"
                "### Delivery\n\nThe team implements support and delivery processes for its customers.\n")
    raw = [
        ("heading", "Part I"), ("heading", item), ("heading", "Engineering"),
        ("text", "The engineering team is responsible for the underlying service architecture."),
        ("heading", "Delivery"), ("text", "The team implements support and delivery processes for its customers."),
    ]
    blocks = [{"id": f"raw:{index}", "kind": role, "level": 1, "text": text}
              for index, (role, text) in enumerate(raw)]
    score = grade_expected(authored(expected), {"sample_id": "fixture", "pages": [{"page": 1, "blocks": blocks}]})
    row, = [row for row in at(score, "L", 11) if row["role"] == "document_scope"]
    assert row["credit"] == pytest.approx(credit)
    if credit < 1:
        assert row["scope_checks"][1]["state"] == "conflict"


def test_one_complete_local_title_cannot_also_supply_its_missing_parent():
    text = "The report describes funding exposures by size, geography and asset type."
    expected = f"# Funding risk\n\n## Summary of Funding Risk\n\n{text}\n"
    score = compare(expected, f"# Summary of Funding Risk\n\n{text}\n")
    row, = [row for row in at(score, "L", 5) if row["role"] == "document_scope"]
    assert row["credit"] == .5
    assert [check["state"] for check in row["scope_checks"]] == ["missing", "supported"]


def test_repeated_figure_side_uses_own_caption_contents():
    a = "左图：在海湾园区，企业使用120兆瓦光伏发电，供应本地车间。该装置连续运行已经超过三年。"
    b = "左图：在山间小镇，业主建设储能设施，缓解配网容量紧张。当地商户使用清洁电力。"
    md = f"# 项目展示\n\n{a}\n\n{b}\n"
    score = compare(md, md)
    assert [at(score, "B", line)[0]["credit"] for line in (3, 5)] == [1, 1]
    for line in (3, 5):
        assert at(score, "B", line)[0]["actual"][0]["lines"] == [line, line]
    wrong = compare(md, md.replace("120兆瓦", "180兆瓦"))
    assert at(wrong, "B", 3)[0]["credit"] < 1
    assert at(wrong, "B", 5)[0]["credit"] == 1


@pytest.mark.parametrize(("parent", "child", "credit"), [
    ("Compliance commitee", "Review schedule", 18 / 19),
    ("Compliance committee", "Review scheduel", 12 / 14),
])
def test_explicit_heading_ancestry_gives_partial_credit_for_an_aligned_label(parent, child, credit):
    expected = "# Annual report\n\n## Compliance committee\n\n### Review schedule\n"
    candidate = f"# Annual report\n\n## {parent}\n\n### {child}\n"
    report = compare(expected, candidate)
    edge, = [row for row in at(report, "L", 5) if row["role"] == "heading_parent"]
    assert edge["state"] == "partial" and edge["credit"] == pytest.approx(credit)
    assert {item["text"] for item in edge["actual"]} == {parent, child}


def test_repeated_heading_keeps_the_shared_parent_and_retains_a_conflicting_alternative():
    prefix = "# Annual report\n\n## Controls committee\n\n"
    child = "### Review schedule\n\n"
    other = "## Audit committee\n\n"
    expected = prefix + child + other + "### Audit calendar\n"

    def relation(candidate):
        score = compare(expected, candidate)
        return next(row for row in at(score, "L", 5) if row["role"] == "heading_parent")

    agreed = relation(prefix + child + child + other + "### Audit calendar\n")
    assert agreed["credit"] == 1 and agreed["state"] == "supported"
    assert len(agreed["alternatives"]) == 2
    conflict = relation(prefix + other + child + "### Audit calendar\n")
    assert conflict["credit"] == 0 and conflict["state"] == "conflict"
    mixed = relation(prefix + child + other + child + "### Audit calendar\n")
    assert mixed["credit"] == 0 and mixed["state"] == "ambiguous"
    assert {item["state"] for item in mixed["alternatives"]} == {"supported", "conflict"}


def test_named_record_layout_counts_confirmed_column_positions_independently_of_values():
    header = "# 收入变动\n\n单位：人民币百万元\n\n"
    expected = header + "- 租赁服务收入：金额1,270；占业务总收入比重21.50%；较上年同期增减12.00%。\n"
    first = "- 项目：租赁服务收入；金额：1,270（单位：人民币百万元）；占业务总收入比重(%)：21.50"
    single = first + "；较上年同期增减(%)：12.00。\n"

    def scope(report):
        return next(row for row in at(report, "L", 5) if row["role"] == "document_scope")

    missing = scope(compare(expected, header + first + "。\n"))
    assert missing["credit"] == pytest.approx(2 / 3)
    assert [column["state"] for column in missing["column_checks"]] == ["supported", "supported", "missing"]
    assert missing["column_checks"][1]["alternatives"][0][0]["label_source"]["lines"] == [5, 5]

    equivalent = compare(expected, header + single + single.replace("21.50", "31.50"))
    assert scope(equivalent)["credit"] == 1 and at(equivalent, "B", 5)[0]["credit"] == pytest.approx(2 / 3)
    assert all(len(column["alternatives"]) == 2 for column in scope(equivalent)["column_checks"])

    for share, credit in (("21.50", 1), ("31.50", 2 / 3)):
        repeated = first + f"；占业务总收入比重(%)：{share}" + "；较上年同期增减(%)：12.00。\n"
        result = compare(expected, header + repeated)
        assert scope(result)["credit"] == 1 and at(result, "B", 5)[0]["credit"] == pytest.approx(credit)


def test_directory_title_similarity_and_repeated_positions_have_independent_layout_credit():
    prefix = "# Contents\n\n"
    early = "- Road network overview …… 03\n"
    later = "- Capital note …… 19\n"
    expected = prefix + early + later
    typo = compare(expected, prefix + early.replace("network", "netwok").replace("03", "30") + later)
    bind = next(row for row in at(typo, "L", 3) if row["role"] == "toc_entry_page")
    order = next(row for row in at(typo, "L", 3) if row["role"] == "navigation_order")
    assert bind["credit"] == order["credit"] == pytest.approx(18 / 19)
    assert bind["actual"][0]["subject"] == "Road netwok overview"
    assert at(typo, "B", 3)[0]["credit"] == 0

    repeated = early.replace("03", "30")
    both_before = compare(expected, prefix + early + repeated + later)
    bind = next(row for row in at(both_before, "L", 3) if row["role"] == "toc_entry_page")
    order = next(row for row in at(both_before, "L", 3) if row["role"] == "navigation_order")
    assert bind["credit"] == order["credit"] == 1
    assert at(both_before, "B", 3)[0]["state"] == "ambiguous"
    across = compare(expected, prefix + early + later + repeated)
    order = next(row for row in at(across, "L", 3) if row["role"] == "navigation_order")
    assert order["credit"] == 0 and order["state"] == "ambiguous"


def test_directory_parent_similarity_uses_the_printed_group_and_penalizes_a_different_group():
    prefix = "# Contents\n\n## Compliance committee\n\n"
    first = "- Review schedule: 04\n"
    next_groups = "- Delivery checklist: 12\n\n## Audit committee\n\n- Audit calendar: 27\n"
    expected = prefix + first + next_groups
    close = compare(expected, prefix.replace("committee", "commitee") + first + next_groups)
    parent = next(row for row in at(close, "L", 5) if row["role"] == "toc_parent")
    assert parent["credit"] == pytest.approx(18 / 19)
    assert parent["actual"][0]["identity_facets"]["toc_parent"] == ["Compliance commitee"]
    moved = compare(expected, prefix + next_groups + first)
    parent = next(row for row in at(moved, "L", 5) if row["role"] == "toc_parent")
    assert parent["credit"] == 0 and parent["state"] == "conflict"
    assert parent["actual"][0]["identity_facets"]["toc_parent"] == ["Audit committee"]


def test_similar_field_cannot_answer_with_the_amount_in_another_table():
    header = "| Counterparty | Advisory expenses 2024 |\n| --- | --- |\n"
    expected = (
        "# Member activity\n\n## Income report\n\n" + header + "| Cedar Group | 80 |\n\n"
        "## Financing report\n\n" + header + "| Cedar Group | 98 |\n"
    )
    candidate = expected.replace("expenses", "expnses").replace("| 80 |", "| 98 |", 1)
    candidate = candidate[:candidate.rfind("| 98 |")] + "| 80 |\n"
    score = compare(expected, candidate)
    rows = [row for row in score["outcomes"] if row["layer"] == "B"
            and row["expected"].get("attribute") == "Advisory expenses 2024"]
    assert len(rows) == 2
    assert all(row["state"] == "conflict" and row["credit"] == 0 for row in rows)
    assert all(any(hit["method"] == "similar_label" and hit["decision"] == "scope_conflict"
                   for hit in row["retrieval"]) for row in rows)


@pytest.mark.parametrize(("surface", "readings"), [
    ("storage and network equipment", {"shared_head", "right_head"}),
    ("storage equipment and network equipment", {"shared_head"}),
    ("equipment for both storage and network", {"shared_head"}),
    ("storage and equipment for network", {"right_head"}),
])
def test_complete_supported_nominal_reading_earns_original_vote(surface, readings):
    base = "We increased investments in storage and network equipment. Revenue was EUR 27 million."
    reference = "# Operations\n\n" + base
    candidate = reference.replace("storage and network equipment", surface)
    row, = at(compare(reference, candidate), "B", 3)
    assert row["credit"] == 1 and {choice[0] for choice in row["interpretations"]["selected"]} == readings
    assert row["actual"] and row["weight"] == 1
    missing, = at(compare(reference, candidate.split(" Revenue")[0]), "B", 3)
    assert missing["credit"] == pytest.approx(.5)
    wrong, = at(compare(reference, candidate.replace("27 million", "72 million")), "B", 3)
    assert wrong["credit"] == pytest.approx(.5)


def test_coupled_statements_cannot_borrow_incompatible_readings():
    reference = ("# Capacity\n\nWe invest in storage and network equipment. "
                 "Our funding for storage and network equipment will continue.")
    candidate = reference.replace("in storage and network equipment", "in storage equipment and network equipment")
    candidate = candidate.replace("for storage and network equipment", "for storage and equipment for network")
    row, = at(compare(reference, candidate), "B", 3)
    assert row["credit"] == .5 and len(row["interpretations"]["selected"]) == 2


@pytest.mark.parametrize(("owner", "credit"), [("Table A", 1), ("Table B", 1), ("Table C", 0)])
def test_note_can_be_reported_under_either_authorized_owner(owner, credit):
    reference = "# Accounts\n\nNote (may appear under Table A or Table B): Amounts include accrued fees.\n"
    candidate = f"# Accounts\n\n## {owner}\n\nNote: Amounts include accrued fees.\n"
    for layer in ("B", "L"):
        row, = [r for r in at(compare(reference, candidate), layer, 3) if r["role"] in {"source_form_assertion", "document_scope"}]
        assert row["credit"] == credit and row["actual"]
        if credit:
            assert row["interpretations"]["selected"] == [owner]


def test_same_named_table_in_another_section_cannot_supply_the_allowed_note():
    expected = "# Accounts\n\n## Fees\n\nNote (may appear under Table A or Table B): Fees include duty.\n"
    delivery = "# Accounts\n\n## Sales\n\n### Table A\n\nNote: Fees include duty.\n"
    for layer in ("L", "B"):
        row, = [r for r in at(compare(expected, delivery), layer, 5)
                if r["role"] in {"source_form_assertion", "document_scope"}]
        assert row["credit"] == 0


def test_figure_source_must_belong_to_the_numbered_caption():
    expected = "# Trends\n\n![Figure 1-2 Demand](assets/demand.png)\n\n(Source: Survey A)\n"
    right = "# Trends\n\nFigure 1-2 Demand (Source: Survey A)\n\nFigure 1-20 Output (Source: Survey B)\n"
    wrong = right.replace("Survey A", "Survey C").replace("Survey B", "Survey A")
    for candidate, credit in [(right, 1), (wrong, 0)]:
        row, = at(compare(expected, candidate), "B", 5)
        assert row["credit"] == credit and row["reason"] == "source_of_numbered_figure"
        assert all("1-20" not in item["text"] for item in row["actual"])


def test_split_year_columns_keep_their_own_dates_values_and_unit_origins():
    from moparse_eval.score_document import Document
    from moparse_eval.score_records import split_year_header_fields
    source = "| | 產量（萬於2024年 | 噸）於2023年 |\n|---|---|---|\n|類別|12月31日|12月31日|\n|原料|71|92|"
    def read(text):
        return list(split_year_header_fields(Document(markdown_observation(
            text, sample_id="fixture", pipeline="control", pages=[1]))))
    fields = read(source)
    assert [(f["value"], f["qualifiers"]["period"], f["qualifiers"]["unit"]) for f in fields] == [
        ("71", "2024年", "萬噸"), ("92", "2023年", "萬噸")]
    assert [s["column"] for s in fields[0]["qualifier_sources"]["unit"]] == [1, 2]
    assert read(source.replace("於2023年", "於2024年")) == []
    assert read(source.replace("噸）於2023年", "噸於2023年")) == []


def test_interleaved_fiscal_header_preserves_column_order_scale_and_group_boundaries():
    from moparse_eval.score_document import Document
    from moparse_eval.score_records import split_year_header_fields

    header = "| | 截至9月302025年（人民幣百 | 日止年度2024年萬元） | 變化率(%) |\n|---|---|---|---|\n"
    rows = "| 國內： | 40 | 38 | 5 |\n| 零售 | 14 | 11 | 27 |\n| 海外： | 40 | 38 | 5 |\n| 零售 | 19 | 18 | 6 |"

    def fields(text):
        doc = Document(markdown_observation(text, sample_id="fixture", pipeline="control", pages=[1]))
        return [f for f in split_year_header_fields(doc) if f["attribute"] == "零售"]

    result = fields(header + rows)
    assert [(f["identity_facets"]["group"], f["qualifiers"]["period"], f["value"]) for f in result] == [
        ("國內", "2025年", "14"), ("國內", "2024年", "11"), ("海外", "2025年", "19"), ("海外", "2024年", "18")]
    assert result[0]["qualifiers"]["unit"] == "人民幣百萬元" and result[0]["qualifiers"]["currency"] == "CNY"
    assert result[0]["qualifiers"]["period_basis"] == "截至9月30日止年度"
    assert [c["column"] for c in result[0]["qualifier_sources"]["currency"]] == [1, 2]
    assert result[1]["qualifier_sources"]["period"]["column"] == 2
    for invalid in (header.replace("2024", "2025"), header.replace("萬元）", "萬元"), header.replace("日止年度", "日或年度")):
        assert not fields(invalid + rows)


def test_count_badge_preserves_marked_scale_and_bound():
    from moparse_eval.score_patterns import printed_count_floor
    assert printed_count_floor(r"$3 6 _ {\mathrm {K} +}$") == 36000
    assert printed_count_floor(r"$3 - 6 _ {\mathrm {K} +}$") is None
    assert printed_count_floor("36κ+") is None
    assert printed_count_floor("~36K") is None


@pytest.mark.parametrize(("entries", "credit"), [
    ("审计说明\n\n附件\n\n1-2", 1),
    ("审计说明\n\n附件\n\n1-3", 0),
    ("附件\n\n审计说明\n\n1-2", 0),
    ("审计说明\n\n附件\n\n## 第二份报告\n\n1-2", 0),
    ("审计说明\n\n附件\n\n| 其他资料 |\n| --- |\n| 说明 |\n\n1-2", 0),
])
def test_delivered_index_assigns_page_range_to_its_adjacent_entry(entries, credit):
    reference = "# 报告\n\n## 索引\n\n- 附件：1–2。\n"
    delivery = "# 报告\n\n索引\n\n页码\n\n" + entries + "\n"
    row, = at(compare(reference, delivery), "B", 5)
    assert row["credit"] == credit
    if row["actual"] and row["reason"] != "index_entry_has_no_page":
        evidence = row["actual"][0]
        assert evidence["attribute_source"]["lines"] == [9, 9]
        assert evidence["source"]["lines"] == [11, 11]
        assert {"索引", "页码"} <= {s["text"] for s in evidence["scope_sources"]}


def test_blank_index_page_requires_its_own_entry_and_assigned_neighbor():
    reference = "# 索引\n\n- 审计说明：原目录页码留空。\n- 附件：01–02。\n"
    delivery = "索引\n\n页码\n\n审计说明\n\n附件\n\n01-02"
    score = compare(reference, delivery)
    blank, = at(score, "B", 3)
    assert blank["credit"] == 1 and blank["reason"] == "index_entry_has_no_page"
    assert {s["text"] for s in blank["actual"][0]["scope_sources"]} >= {"索引", "页码", "附件", "01-02"}
    assert at(score, "B", 4)[0]["credit"] == 1
    swapped = compare(reference, delivery.replace("审计说明\n\n附件", "附件\n\n审计说明"))
    assert at(swapped, "B", 3)[0]["credit"] == at(swapped, "B", 4)[0]["credit"] == 0
    assert at(swapped, "B", 4)[0]["state"] == "missing"
    assert at(compare(reference, delivery.replace("01-02", "1-2")), "B", 4)[0]["credit"] == 0


def test_named_columns_can_be_the_subject_of_a_physical_row():
    ref = ("# 聘任情况\n\n- 境内机构名称：原聘任：远山集团；现聘任：东岸集团。\n"
           "- 境内机构报酬：原聘任：120；现聘任：125。\n")
    grid = ("# 聘任情况\n\n| | 原聘任 | 现聘任 |\n|---|---|---|\n"
            "| 境内机构名称 | 远山集团 | 东岸集团 |\n| 境内机构报酬 | 120 | 125 |\n")
    positive = compare(ref, grid)
    facts = at(positive, "B", 3)
    assert len(facts) == 2 and all(f["credit"] == 1 for f in facts)
    for col, fact in enumerate(facts, 1):
        witness = fact["actual"][0]
        assert (witness["subject_source"]["row"], witness["subject_source"]["column"]) == (0, col)
        assert (witness["attribute_source"]["row"], witness["attribute_source"]["column"]) == (1, 0)
        assert (witness["source"]["row"], witness["source"]["column"]) == (1, col)
    assert all(x["credit"] == 1 for x in at(positive, "L", 3) if x["role"] == "field_binding")
    swapped = grid.replace("原聘任 | 现聘任", "现聘任 | 原聘任")
    assert [f["credit"] for f in at(compare(ref, swapped), "B", 3)] == [0, 0]
    other = grid.replace("东岸集团", "南岸集团") + "\n# 其他业务\n\n" + grid.split("\n\n")[1]
    assert [f["credit"] for f in at(compare(ref, other), "B", 3)] == [1, 0]


def test_explicit_blank_and_printed_cell_have_order_and_separate_capacity():
    from moparse_eval.score_business import FieldHit
    from moparse_eval.score_document import Document

    text = "| 项目 | 甲列 | 乙列 |\n|---|---|---|\n| 业务 | | 文字 |\n"
    doc = Document(markdown_observation(text, sample_id="fixture", pipeline="control", pages=[1]))
    table = next(iter(doc.tables.values()))
    label, printed = table.rows[1]
    blank = doc.blank_table_cells[label.table, 1][1]
    hits = [FieldHit({"source": part.source, "explicit_empty_cell": part is blank}, (part,), "typed")
            for part in (printed, blank, label)]
    assert [hit.proof[0] for hit in sorted(hits, key=lambda hit: hit.source_order)] == [label, blank, printed]
    blank_key, span = hits[1].occurrence
    assert [hit.overlaps({blank_key: [span]}) for hit in hits] == [False, True, False]


@pytest.mark.parametrize(("claim", "credit"), [("出貨量增加", 1), ("出貨量下降", .5), ("出貨額增長", .5)])
def test_shipment_claim_keeps_its_physical_measure_and_trend(claim, credit):
    expected = "# 季度業務\n\n本季製成品出貨增長。部分運輸合同已續期。\n"
    row, = at(compare(expected, expected.replace("出貨增長", claim)), "B", 3)
    assert row["credit"] == credit and row["weight"] == 1


def test_numbered_subscriber_and_column_unit_both_bind_the_saved_amount():
    expected = ("# 认购数量\n\n- 序号1，认购方：甲公司\n  - 募集资金金额（万元）：36\n"
                "- 序号2，认购方：乙公司\n  - 募集资金金额（万元）：48\n")
    grid = ("# 认购数量\n\n|序号|认购方|募集资金金额（万元）|\n|---|---|---|\n"
            "|1|甲公司|36|\n|2|乙公司|48|\n")
    positive, = at(compare(expected, grid), "B", 4)
    assert positive["credit"] == 1
    assert [axis["value"] for axis in positive["actual"][0]["row_identity"]] == ["1", "甲公司"]
    for changed in (grid.replace("万元", "元"), grid.replace("甲公司|36", "乙公司|36"),
                    grid.replace("甲公司|36", "甲公司|48")):
        assert at(compare(expected, changed), "B", 4)[0]["credit"] == 0


def test_legal_name_absence_requires_inspection_of_every_delivered_text_block():
    expected = "# 身份\n\nNORTH RIDGE CO., LTD.\n"
    candidate = markdown_observation("公司名称\n\nA\n\nB", sample_id="fixture", pipeline="control", pages=[1])
    def fact():
        return at(grade_expected(authored(expected), candidate), "B", 3)[0]
    assert fact()["state"] == "missing"
    assert fact()["absence_check"]["letters_printed"] == ["a", "b"]
    candidate["errors"] = [{"reason": "saved_observation_unreadable"}]
    with pytest.raises(ScoreReadbackError, match="saved_observation_unreadable"):
        fact()
    candidate["errors"] = []
    candidate["pages"][0]["blocks"][-1]["text"] = "NORTH RIDGE CO., LTD."
    assert fact()["credit"] == 1


def test_numbered_table_preserves_an_explicit_blank_and_a_unit_from_the_owning_column():
    expected = ("# 认购数量\n\n- 序号1，认购方：甲公司\n  - 募集资金金额（万元）：原表留空。\n"
                "- 序号2，认购方：乙公司\n  - 募集资金金额（万元）：48\n")
    grid = "# 认购数量\n\n|序号|认购方|募集资金金额（万元）|\n|---|---|---|\n|1|甲公司||\n|2|乙公司|48|\n"
    blank, = at(compare(expected, grid), "B", 4)
    assert blank["credit"] == 1 and blank["actual"][0]["printed"] == ""
    assert blank["actual"][0]["source"]["column"] == 2
    assert at(compare(expected, grid), "B", 6)[0]["credit"] == 1
    assert at(compare(expected, grid.replace("甲公司||", "甲公司|0|")), "B", 4)[0]["credit"] == 0
    assert at(compare(expected, grid.replace("甲公司||", "甲公司|")), "B", 4)[0]["credit"] == 0


def test_complete_continuous_report_includes_partial_and_zero_credits(tmp_path, monkeypatch):
    from moparse_eval import expected_report

    totals = {"score": 50, "denominator": 10}
    layers = {name: totals | {"credit_counts": {"partial": 2, "correct": 4, "incorrect": 4}}
              for name in "TLB"}
    groups = {name: {"layers": layers, "score": 50} for name in (*expected_report.PIPELINES, *expected_report.FINAL_GROUPS)}
    parameters = DEFAULT_PARAMETERS.manifest()
    index = {"state": "complete", "analysis_workers": 16, "parameters": parameters,
             "protocol": expected_report.PROTOCOL, "groups": groups, "records": [],
             "software": {"software_id": "fixture"}, "declared_samples": 1}
    monkeypatch.setattr(expected_report, "reconcile_scores", lambda path: index)
    monkeypatch.setattr(expected_report, "read_json", lambda path: {
        "software_id": "fixture", "parameters": parameters, "validation": {},
    })
    output = expected_report.render(tmp_path / "index.json", tmp_path).read_text()
    assert "| P01 | 50.00 | 50.00 | 50.00 | 50.00 |" in output
    assert "| P01 | 4 | 2 | 4 | 4 | 2 | 4 |" in output


def test_dated_paragraph_under_numbered_heading_proves_only_its_own_year_and_parent():
    expected = ("## 經營業績\n\n截至9月30日止年度，金額單位：人民幣百萬元；變化率單位：%。\n\n"
                "- 外部收入：2025年92；2024年81；變化率13.6。\n"
                "  - 設備收入：2025年62；2024年51；變化率21.6。\n")
    table = ("## 經營業績\n\n| 項目 | 截至9月302025年（人民幣百 | 日止年度2024年萬元） | 變化率 |\n"
             "|---|---|---|---|\n|外部收入|92|81|13.6|\n|設備收入|62|51|21.6|\n|其他收入|30|30|0|\n")
    section = "\n### (1) 外部收入\n\n2025年，本公司設備收入為人民幣0.62億元。\n"
    def amounts(text):
        return [r for r in at(compare(expected, text), "B", 6) if "period" in r["expected"].get("qualifiers", {})]
    first, second = amounts(table + section)
    assert first["credit"] == 1 and second["credit"] == 0
    proof, = first["actual"]
    assert proof["source"]["row"] == 2 and proof["source"]["column"] == 1
    assert [s["text"] for s in proof["scope_sources"][:4]] == ["外部收入", "外部收入", "2025年", "設備收入"]
    assert amounts(table + section.replace("2025年", "2024年"))[0]["credit"] == 0
    assert amounts(table.replace("|62|", "|64|") + section)[0]["credit"] == 0
    wrong, _ = amounts(table + section.replace("0.62億元", "0.92億元"))
    assert (wrong["credit"], wrong["reason"]) == (0, "incompatible_values_of_same_fact")
    assert "人民幣0.92億元" in {s["text"] for s in wrong["actual"][0]["scope_sources"]}
    assert amounts(table + section.replace("0.62億元", "0.6億元"))[0]["credit"] == 1
    assert amounts(table.replace("|62|", "|61|") + section.replace("0.62億元", "0.6億元"))[0]["credit"] == 0
    for altered in ("", section.replace("(1) 外部收入", "(1) 其他收入"),
                    section.replace("本公司設備收入", "子公司設備收入"), section.replace("設備收入為", "設備收入並非"),
                    section.replace("2025年", "另表如下。\n\n2025年")):
        assert amounts(table + altered)[0]["credit"] == 0


@pytest.mark.parametrize("storage", ["list", "grid"])
def test_quarter_columns_stay_with_their_table_row_period_unit_and_amount(storage):
    scope = "附表8 2025年仓储概览（季末余额）"
    expected = (f"### {scope}\n\n单位：万吨。\n\n"
                "- 项目：入库量；第一季度：31；第二季度：43。\n"
                "- 项目：出库量；第一季度：24；第二季度：35。\n")
    if storage == "list":
        candidate = ("范围：附表 8 / 2025年仓储概览 / (季末余额)；项目：入库量；第一季度：31（单位：万吨）；第二季度：43（单位：万吨）。\n\n"
                     "范围：附表 8 / 2025年仓储概览 / (季末余额)；项目：出库量；第一季度：24（单位：万吨）；第二季度：35（单位：万吨）。\n")
    else:
        candidate = ("附表 8\n\n### 2025年仓储概览\n\n（季末余额）\n\n单位：万吨。\n\n"
                     "| 项 目 | 第一季度 | 第二季度 |\n|---|---|---|\n|入库量|31|43|\n|出库量|24|35|\n")
    def result(delivery):
        return at(compare(expected, delivery), "B", 5)
    first, second = result(candidate)
    assert [first["credit"], second["credit"]] == [1, 1]
    proof, = first["actual"]
    assert proof["qualifiers"]["period"] == "第一季度" and proof["qualifiers"]["unit"] == "万吨"
    assert proof["qualifier_sources"]["period"] != proof["source"]
    assert proof["scope_sources"]
    aliases = candidate.replace("第一季度", "Q1").replace("第二季度", "Second quarter")
    assert [r["credit"] for r in result(aliases)] == [1, 1]
    assert [r["credit"] for r in result(aliases.replace("Q1", "Q1 2024"))] == [0, 1]
    for wrong in (candidate.replace("附表 8", "附表 8.1"), candidate.replace("2025年", "2024年"),
                  candidate.replace("仓储概览", "物流概览"), candidate.replace("万吨", "吨")):
        assert [r["credit"] for r in result(wrong)] == [0, 0]
    other = candidate.replace("附表 8", "附表 9")
    assert [r["credit"] for r in result(candidate.replace("31", "39") + "\n" + other)] == [0, 1]
    swapped = candidate.replace("第一季度", "待替换").replace("第二季度", "第一季度").replace("待替换", "第二季度")
    assert [r["credit"] for r in result(swapped)] == [0, 0]
    period = [r for r in at(compare(expected, candidate), "L", 5)
              if r["role"] == "qualifier_scope" and r["expected"]["left"]["type"] == "period"]
    assert len(period) == 2 and all(r["credit"] == 1 for r in period)


def test_serialized_summary_requires_caption_aggregate_neighbors_and_the_childs_own_value():
    scope = "附表4 港口资产简表（2025年6月30日）"
    expected = (f"### {scope}\n\n单位：亿元。\n\n- 项目：港口；资产：63。\n"
                "- 项目：港口 / 东港；资产：31。\n- 项目：港口 / 西港；资产：32。\n")
    def delivery(aggregate="港口", one="东港", two="西港", value="31", caption=scope):
        return "\n\n".join(f"范围：{caption}；项目：{name}；资产：{n}（单位：亿元）。"
                            for name, n in [(aggregate, "63"), (one, value), (two, "32")])
    def row(candidate):
        return at(compare(expected, candidate), "B", 6)
    key, amount = row(delivery())
    assert key["credit"] == amount["credit"] == 1
    assert len(key["actual"][0]["row_identity"]) == 2
    assert len(key["actual"][0]["value_sources"]) == 2
    evidence, = amount["actual"]
    assert evidence["source"]["lines"] == [3, 3]
    assert evidence["qualifier_sources"]["unit"]["text_span"] != evidence["source"]["text_span"]
    assert {r["credit"] for r in at(compare(expected, delivery()), "L", 6) if r["role"] == "field_binding"} == {1}
    assert [r["credit"] for r in row(delivery(value="32"))] == [1, 0]
    for candidate in (delivery(aggregate="全市"), delivery(one="新区 / 东港"), delivery(caption=scope.replace("4", "14")),
                      delivery(caption=scope.replace("6月", "5月")), delivery().replace("；项目：东港", "；项目：西港")):
        assert row(candidate)[1]["credit"] == 0


def test_numbered_quarter_column_can_prove_the_leaf_and_period_without_inventing_its_parent():
    scope = "附表5 2025年存量概览（季末余额）"
    expected = (f"### {scope}\n\n单位：亿元。\n\n- 项目：库存；第一季度：55；第二季度：66。\n"
                "- 项目：库存 / 在途储备；第一季度：25；第二季度：35。\n")
    def line(name, q1, q2):
        return f"范围：{scope}；项目：{name}；第一季度：{q1}（单位：亿元）；第二季度：{q2}（单位：亿元）。"
    stored = line("库存", 55, 66) + "\n\n" + line("在途储备", 25, 35)
    score = compare(expected, stored)
    facts = at(score, "B", 6)
    assert all(r["credit"] == 0 and r["reason"] == "record_parent_unproven" and r["actual"] for r in facts)
    links = at(score, "L", 6)
    bindings = [r for r in links if r["role"] == "field_binding"]
    assert len(bindings) == 2
    for r in bindings:
        assert r["credit"] == pytest.approx(2 / 3)
        assert r["actual"][0]["source"]["lines"] == [3, 3]
        assert r["row_path"]["matched"] == ["在途储备"]
    assert all(r["credit"] == 1 for r in links if r["role"] == "qualifier_scope")
    aliases = compare(expected, stored.replace("第一季度", "Q1").replace("第二季度", "第2季度"))
    assert [r["credit"] for r in at(aliases, "L", 6) if r["role"] == "field_binding"] == pytest.approx([2 / 3] * 2)
    full = compare(expected, stored.replace("项目：在途储备", "项目：库存 / 在途储备"))
    assert [r["credit"] for r in at(full, "B", 6)] == [1, 1]
    for different, candidate in (
        (expected, stored.replace("项目：在途储备", "项目：原料 / 在途储备")),
        (expected + "- 项目：原料 / 在途储备；第一季度：21；第二季度：32。\n", stored),
        (expected, stored + "\n\n" + line("在途储备", 21, 32)),
        (expected, stored.replace("附表5", "附表6")),
    ):
        result = compare(different, candidate)
        assert all(r["credit"] == 0 for r in at(result, "B", 6))
        assert all(r["credit"] == 0 for r in at(result, "L", 6) if r["role"] == "field_binding")


def test_numbered_caption_separates_ordinals_years_and_dotted_subtables():
    from moparse_eval.score_table_axes import numbered_caption

    assert numbered_caption("附表 8 / 2025年 / 季末余额") == numbered_caption("附表8 2025年季末余额")
    assert numbered_caption("附表 8.12 数据") != numbered_caption("附表 81.2 数据")
    assert numbered_caption("附表 8 / 2025年统计 (-1)") != numbered_caption("附表 8 / 2025年统计 (1)")


def test_repeated_numbered_caption_requires_its_printed_chapter():
    title = "附表3 2026年现金流量"
    section = f"### {title}\n\n单位：亿元。\n\n- 项目：收入；第一季度：17；第二季度：29。"
    reference = "# 甲部\n\n" + section + "\n\n# 乙部\n\n" + section.replace("17", "71")
    row = f"范围：{title}；项目：收入；第一季度：17（单位：亿元）；第二季度：29（单位：亿元）。"
    for heading, credits in [("# 甲部\n\n", [1, 1]), ("# 乙部\n\n", [0, 0]), ("", [0, 0])]:
        assert [r["credit"] for r in at(compare(reference, heading + row), "B", 7)] == credits


def test_two_incompatible_values_in_one_numbered_table_keep_the_column_relation():
    title = "附表2 2025年经营指标"
    reference = f"### {title}\n\n单位：亿元。\n\n- 项目：收入；第一季度：19；第二季度：25。"
    line = f"范围：{title}；项目：收入；第一季度：19（单位：亿元）；第二季度：25（单位：亿元）。"
    score = compare(reference, line + "\n\n" + line.replace("19", "91"))
    first, second = at(score, "B", 5)
    assert (first["credit"], first["state"], first["reason"]) == (0, "conflict", "incompatible_values_of_same_fact")
    assert {entry["source"]["lines"][0] for entry in first["actual"]} == {1, 3}
    assert second["credit"] == 1
    assert all(r["credit"] == 1 for r in at(score, "L", 5) if r["role"] == "qualifier_scope")


def test_native_numbered_table_keeps_caption_parts_unit_header_and_data_cell_on_its_page():
    expected = ("### 附表9 2025年库存概览（季末余额）\n\n单位：亿元。\n\n"
                "- 项目：库存；第一季度：23；第二季度：28。")
    headings = [
        {"id": "ordinal", "kind": "text", "text": "附表 9"},
        {"id": "title", "kind": "heading", "text": "2025年库存概览"},
        {"id": "basis", "kind": "text", "text": "（季末余额）"},
        {"id": "scale", "kind": "text", "text": "单位：亿元"},
    ]
    cells = [{"id": f"cell-{i}-{j}", "native_path": f"#/table/cells/{i}/{j}",
              "row": i, "col": j, "text": value}
             for i, row in enumerate([["项 目", "Q1", "Q2"], ["库存", "23", "28"]])
             for j, value in enumerate(row)]
    table = {"id": "table", "kind": "table", "native_path": "#/table", "cells": cells}
    def grade(pages):
        return grade_expected(authored(expected), {"sample_id": "fixture", "pages": pages})
    first, second = at(grade([{"page": 1, "blocks": [*headings, table]}]), "B", 5)
    assert first["credit"] == second["credit"] == 1
    proof, = first["actual"]
    assert proof["source"]["native_path"] == "#/table/cells/1/1"
    assert proof["qualifier_sources"]["period"]["native_path"] == "#/table/cells/0/1"
    assert proof["qualifier_sources"]["unit"]["block"] == "scale"
    assert {s["block"] for s in proof["scope_sources"]} >= {"ordinal", "title", "basis"}
    across = grade([{"page": 1, "blocks": headings}, {"page": 2, "blocks": [table]}])
    assert [r["credit"] for r in at(across, "B", 5)] == [0, 0]


def test_quarter_alias_needs_the_same_reporting_year_even_without_a_numbered_table():
    expected = "### 2025年经营统计\n\n单位：亿元。\n\n- 项目：库存；第一季度：23；第二季度：28。"
    matched = expected.replace("第一季度", "Q1")
    other = matched.replace("2025年", "2024年")
    assert [r["credit"] for r in at(compare(expected, matched), "B", 5)] == [1, 1]
    foreign = compare(expected, other)
    for row in at(foreign, "B", 5):
        assert (row["credit"], row["state"], row["reason"]) == (0, "conflict", "quarter_in_different_reporting_year")
        assert row["actual"][0]["quarter_year_conflict"]["heading_source"]["lines"] == [1, 1]
    assert all(r["credit"] == 0 for r in at(foreign, "L", 5) if r["role"] in {"field_binding", "qualifier_scope"})
    for parts in ([other, matched], [matched, other]):
        assert [r["credit"] for r in at(compare(expected, "\n\n".join(parts)), "B", 5)] == [1, 1]


def test_column_weight_changes_only_the_supported_fraction_of_its_fixed_relation():
    caption = "附表9 2025年物资储备（季末余额）"
    expected = (f"### {caption}\n\n单位：万吨。\n\n- 项目：原料；第一季度：47；第二季度：53。\n"
                "- 项目：原料 / 备件；第一季度：31；第二季度：35。\n")
    part = f"范围：{caption}；项目：备件；第一季度：31（单位：万吨）；第二季度：35（单位：万吨）。"
    neighbor = f"范围：{caption}；项目：原料；第一季度：47（单位：万吨）；第二季度：53（单位：万吨）。"
    tuned = replace(DEFAULT_PARAMETERS, weights=tuple(
        (rule, feature, 2.0 if (rule, feature) == ("field_binding", "column") else weight)
        for rule, feature, weight in DEFAULT_PARAMETERS.weights
    ))

    def field(score, line):
        return next(row for row in at(score, "L", line) if row["role"] == "field_binding")

    complete = part.replace("项目：备件", "项目：原料 / 备件")
    for candidate, before, after, business in (
        (part, 2 / 3, 3 / 4, 0),
        (complete, 1, 1, 1),
        (complete.replace("：31（", "：98（"), 1, 1, 0),
    ):
        delivery = neighbor + "\n\n" + candidate
        standard, adjusted = compare(expected, delivery), compare(expected, delivery, parameters=tuned)
        original, changed = field(standard, 6), field(adjusted, 6)
        assert original["credit"] == before and changed["credit"] == after
        assert calculate(changed["calculation"]) == after
        assert changed["weight"] == original["weight"] == 1
        assert at(adjusted, "B", 6)[0]["credit"] == at(standard, "B", 6)[0]["credit"] == business
        assert field(adjusted, 5)["credit"] == field(standard, 5)["credit"] == 1
        assert adjusted["layers"]["T"] == standard["layers"]["T"]
        assert adjusted["layers"]["L"]["denominator"] == standard["layers"]["L"]["denominator"]


def test_numbered_quarter_preserves_each_proven_level_of_a_partially_printed_row_path():
    scope = "附表12 2026年库存概览（季末余额）"
    expected = (f"### {scope}\n\n单位：亿元。\n\n"
                "- 项目：仓储 / 成品 / 待发货；第一季度：23；第二季度：28。\n"
                "- 项目：仓储 / 原料 / 待发货；第一季度：11；第二季度：16。")
    def record(path, a, b):
        return f"范围：{scope}；项目：{path}；Q1：{a}（单位：亿元）；Q2：{b}（单位：亿元）。"
    def layout(result, line):
        return [r for r in at(result, "L", line) if r["role"] == "field_binding"]
    first = record("成品 / 待发货", 23, 28)
    second = record("原料 / 待发货", 11, 16)
    partial = compare(expected, first + "\n\n" + second)
    for number, printed, group in [(5, first, "成品"), (6, second, "原料")]:
        for edge in layout(partial, number):
            assert edge["credit"] == .75
            assert edge["row_path"]["matched"] == [group, "待发货"]
            sources = edge["actual"][0]["row_path_sources"]
            assert [printed[slice(*src["text_span"])] for src in sources] == [group, "待发货"]
        assert all(r["credit"] == 1 for r in at(partial, "L", number) if r["role"] == "qualifier_scope")
        assert all(r["credit"] == 0 and r["reason"] == "record_parent_unproven" for r in at(partial, "B", number))
    full = compare(expected, first.replace("项目：成品", "项目：仓储 / 成品") + "\n\n" + second)
    assert [r["credit"] for r in at(full, "B", 5)] == [1, 1]
    for wrong in (first.replace("成品 / 待发货", "外购 / 成品 / 待发货"),
                  first.replace("成品 / 待发货", "待发货"), first.replace("附表12", "附表12.1"),
                  first + "\n\n" + record("成品 / 待发货", 32, 38)):
        score = compare(expected, wrong + "\n\n" + second)
        assert [r["credit"] for r in layout(score, 5)] == [0, 0]
        assert [r["credit"] for r in at(score, "B", 5)] == [0, 0]


def test_numbered_native_quarters_use_only_ancestors_covering_the_original_value_row():
    expected = ("### 附表13 2026年仓储季度统计\n\n单位：亿元。\n\n"
                "- 项目：甲部 / 成品 / 待发货；第一季度：23；第二季度：28。\n"
                "- 项目：甲部 / 成品 / 已发货；第一季度：12；第二季度：16。\n"
                "- 项目：乙部 / 成品 / 待发货；第一季度：63；第二季度：66。")
    def cell(row, col, text, height=1):
        return {"id": f"c-{row}-{col}", "native_path": f"#/grid/{row}/{col}", "row": row, "col": col,
                "row_span": height, "text": text}
    def delivery(root_span=2, second_quarter="16", conflict=False, first_header="一级项目"):
        cells = [cell(0, k, v) for k, v in enumerate([first_header, "二级项目", "三级项目", "第一季度", "Q2"])]
        cells += [cell(1, 0, "甲部", root_span), cell(1, 1, "成品", 2), cell(1, 2, "待发货"), cell(1, 3, "23"), cell(1, 4, "28"),
                  cell(2, 2, "已发货"), cell(2, 3, "12"), cell(2, 4, second_quarter),
                  cell(3, 0, "乙部"), cell(3, 1, "成品"), cell(3, 2, "待发货"), cell(3, 3, "63"), cell(3, 4, "66")]
        if conflict:
            cells.append(cell(2, 0, "丙部"))
        blocks = [{"id": "scope", "kind": "heading", "text": "附表13 2026年仓储季度统计"},
                  {"id": "scale", "kind": "text", "text": "单位：亿元"},
                  {"id": "sheet", "kind": "table", "cells": cells}]
        return grade_expected(authored(expected), {"sample_id": "fixture", "pages": [{"page": 1, "blocks": blocks}]})
    grade = delivery()
    assert [[r["credit"] for r in at(grade, "B", line)] for line in (5, 6, 7)] == [[1, 1]] * 3
    proof = at(grade, "B", 6)[0]["actual"][0]
    assert proof["source"]["native_path"] == "#/grid/2/3"
    assert [(s["native_path"], s["row_span"]) for s in proof["row_path_sources"]] == [
        ("#/grid/1/0", 2), ("#/grid/1/1", 2), ("#/grid/2/2", 1)]
    assert [s["native_path"] for s in proof["row_header_sources"]] == ["#/grid/0/0", "#/grid/0/1", "#/grid/0/2"]
    assert proof["qualifier_sources"]["period"]["native_path"] == "#/grid/0/3"
    assert proof["qualifier_sources"]["unit"]["block"] == "scale"
    for damaged in (delivery(root_span=1), delivery(conflict=True)):
        assert [r["credit"] for r in at(damaged, "B", 6)] == [0, 0]
        binding = [r for r in at(damaged, "L", 6) if r["role"] == "field_binding"]
        assert [r["credit"] for r in binding] == [.75, .75]
        assert [r["credit"] for r in at(damaged, "B", 7)] == [1, 1]
    assert [r["credit"] for r in at(delivery(second_quarter="66"), "B", 6)] == [1, 0]
    assert [r["credit"] for r in at(delivery(first_header="说明"), "B", 6)] == [0, 0]


def test_numbered_table_owners_can_read_a_document_with_paragraph_order_edges():
    scope = "附表18 2026年运营概览"
    text = (f"### {scope}\n\n单位：亿元。\n\n- 项目：收入；第一季度：11；第二季度：13。\n\n"
            "### Operating committee\n\n- Approved the storage plan for the reporting period.\n\n"
            "- Monitored incoming shipments and regional stock levels.")
    fixed = fix_responsibilities(authored(text))
    assert any(row["role"] == "reading_order" and isinstance(row["expected"], list) for row in fixed["rows"])
    native = markdown_observation(text, sample_id="fixture", pipeline="control", pages=[1])
    result = grade_expected(authored(text), native, reference=fixed)
    assert [r["credit"] for r in at(result, "B", 5)] == [1, 1]
    assert all(r["credit"] == 1 for r in result["outcomes"] if r["role"] == "reading_order")


def test_annual_row_keeps_prior_amount_and_signed_rate_in_their_own_cells():
    expected = ("## 經營業績\n\n截至6月30日止年度，金額單位：人民幣百萬元；變化率單位：%。\n\n"
                "- 服務收入：2026年150；2025年160；變化率(6.25)。\n"
                "  - 維護收入：2026年75；2025年100；變化率(25)。\n")
    table = ("## 經營業績\n\n| 項目 | 截至6月302026年（人民幣百 | 日止年度2025年萬元） | 變化率(%) |\n"
             "|---|---|---|---|\n|服務收入|150|160|(6.25)|\n|維護收入|75|100|(25)|\n|安裝收入|75|60|25|\n")
    statement = "\n### (2) 服務收入\n\n2026年，本集團維護收入為人民幣0.75億元，同比降低25%。\n"
    def facts(delivery):
        return at(compare(expected, delivery), "B", 6)
    score = compare(expected, table + statement)
    selected = at(score, "B", 6)
    assert [r["credit"] for r in selected] == [1, 1, 1]
    ids = {r["id"]: col for col, r in enumerate(selected, 1)}
    for row in selected:
        proof, = row["actual"]
        assert (proof["source"]["row"], proof["source"]["column"]) == (2, ids[row["id"]])
    for row in score["outcomes"]:
        if row["layer"] == "L" and (col := ids.get(row["expected"].get("fact_id"))):
            assert row["credit"] == 1 and row["actual"][0]["source"]["column"] == col
    assert "同比降低25%" in {s["text"] for s in selected[1]["actual"][0]["scope_sources"]}
    assert selected[2]["actual"][0]["qualifier_sources"]["unit"]["column"] == 3
    assert [r["credit"] for r in facts(table.replace("|75|100|", "|75|95|") + statement)] == [1, 0, 1]
    disagreement = facts(table + statement.replace("降低", "增加"))
    assert [r["credit"] for r in disagreement] == [1, 1, 0]
    assert disagreement[2]["reason"] == "incompatible_values_of_same_fact"
    for altered in (statement.replace("同比", "环比"), statement.replace("同比", "安裝收入同比"),
                    statement.replace("同比降低", "同比未降低"), statement.replace("同比降低25%", "同比降低25個百分點"),
                    statement.replace("2026年", "2025年")):
        assert facts(table + altered)[2]["credit"] == 0
    assert facts(table.replace("2025年", "2024年") + statement)[1]["credit"] == 0
    assert facts(table + "\n### 其他資料\n" + statement)[1]["credit"] == 0


def test_serialized_quarter_row_keeps_its_last_field_and_all_extra_characters():
    from moparse_eval.three_layer import canonical

    expected = ("### 附表12 2025年库存概览\n\n单位：箱。\n\n"
                "- 项目：周转箱；第一季度：153.0；第二季度：264.0；第三季度：375.0；第四季度：486.0。\n")
    line = ("范围：附表 12 / 2025年库存概览；项目：周转箱；第一季度：153.0（单位：箱）；第二季度：264.0（单位：箱）；"
            "第三季度：375.0（单位：箱）；第四季度：486.0（单位：箱）。")
    other = line.replace("附表 12", "附表 21")
    def result(own):
        score = compare(expected, other + "\n\n" + own)
        row, = at(score, "T", 5)
        assert all(s["lines"] == [3, 3] for s in row["actual"])
        assert "第四季度" in "".join(s["matched_text"] for s in row["actual"])
        # A unit can belong to this row, the stand-alone unit, or an insertion.
        # Every character from this physical line must occur exactly once.
        cuts = sorted(s["canonical_span"] for r in score["outcomes"] if r["layer"] == "T"
                      for s in r["actual"] if s.get("lines") == [3, 3])
        assert cuts[0][0] == 0 and cuts[-1][1] == len(canonical(own))
        assert all(a[1] == b[0] for a, b in zip(cuts, cuts[1:], strict=False))
        return row
    row = result(line)
    assert row["edits"]["S"] == row["edits"]["D"] == 0
    wrong = result(line.replace("486.0", "489.0"))
    assert wrong["edits"]["S"] == 1 and wrong["edits"]["D"] == 0
    assert any("9" in edit["candidate"] for edit in wrong["edit_details"] if edit["op"] == "replace")


def test_joined_notice_uses_two_independent_labeled_code_spans():
    title = "# Northern Facilities Limited"
    expected = title + "\n\nStock Code: 0167 (HKD counter) and 80167 (RMB counter)\n\n(Debt Stock Code: 0500)"
    delivery = title + ("\n\n(Limited issuer) Stock Code:0167(HKD counter) and 80167 (RMB counter)"
                        " Debt Stock Code:0500)")
    for candidate, debt in ((delivery, 1), (delivery.replace("0500", "0050"), 0)):
        scored = compare(expected, candidate)
        stock, = at(scored, "B", 3)
        debt_code, = at(scored, "B", 5)
        assert stock["credit"] == 1
        assert debt_code["credit"] == debt
        start, end = debt_code["actual"][0]["text_span"]
        assert debt_code["actual"][0]["text"][start:end].startswith("Debt Stock Code:")


def test_paired_year_and_date_columns_use_the_printed_row_specific_scale():
    heading = "## Membership summary\n\n"
    band = "Amounts are in RMB million unless otherwise stated. Columns cover 2024 / December 31, 2024; 2023 / December 31, 2023."
    name = "Number of new subscriptions"
    required = heading + band + ("\n\n### RESIDENTIAL\n\n"
                                 f"- {name} (in million); 2024 / December 31, 2024: 132.5; 2023 / December 31, 2023: 116.3.")
    table = heading + ("<table><tr><td></td><td>2024/December</td><td>2023/December</td></tr>"
                       "<tr><td>In RMB million</td><td>December 31, 2024</td><td>December 31, 2023</td></tr>"
                       "<tr><td>RESIDENTIAL</td><td></td><td></td></tr>"
                       f"<tr><td>{name} (in million)</td><td>132.5</td><td>116.3</td></tr></table>")
    serialized = heading + (f"范围：Membership summary；RESIDENTIAL / {name} (in million)；"
                            "2024/December31, 2024：132.5；2023/December31, 2023：116.3。")
    for candidate in (table, serialized):
        rows = at(compare(required, candidate), "B", 7)
        assert [r["credit"] for r in rows] == [1, 1]
        assert rows[0]["actual"][0]["qualifiers"]["unit"] == "million"
    wrong = table.replace("December 31, 2024", "December 30, 2024")
    assert [r["credit"] for r in at(compare(required, wrong), "B", 7)] == [0, 1]


def test_grid_prose_inherits_its_own_numbered_row_heading():
    title = "# 重大事项"
    owner = "影响权益安排的因素"
    clause = "（2）公司不会根据外部评级变化调整现有支付义务。"
    required = title + f"\n\n- 2、{owner}\n  - {clause}"
    actual = (title + f"\n\n<table><tr><td>2</td><td>{owner}</td>"
              f"<td>（1）各方已确认支付日期。{clause}</td></tr></table>")
    for candidate, credit in ((actual, 1), (actual.replace("<td>2</td>", "<td>3</td>"), 0)):
        scored = compare(required, candidate)
        business, = at(scored, "B", 4)
        assert business["credit"] == credit
        if credit:
            assert business["actual"][0]["row"] == 0 and business["actual"][0]["column"] == 2


def test_amount_resolves_through_own_project_and_numbered_row():
    heading = "# 资金账户\n\n"
    required = heading + ("- 序号：1；项目：期初资金余额；金额（元）：123,456.78。\n"
                          "- 序号：2；项目：期末资金余额；金额（元）：237,789.65。")
    table = heading + ("| 序号 | 项目 | 金额(元) |\n| --- | --- | --- |\n"
                       "| 1、 | 期初资金余额 | 123, 456. 78 |\n"
                       "| 2、 | 期末资金余额 | 237,789.65 |")
    score = compare(required, table)
    amount = next(row for row in at(score, "B", 3) if row["expected"].get("attribute") == "金额")
    assert amount["credit"] == 1
    assert amount["actual"][0]["source"]["column"] == 2
    assert [item["value"] for item in amount["actual"][0]["row_identity"]] == ["1、", "期初资金余额"]
    switched = table.replace("123, 456. 78", "237,789.65").replace(
        "| 2、 | 期末资金余额 | 237,789.65 |", "| 2、 | 期末资金余额 | 123,456.78 |",
    )
    bad = compare(required, switched)
    amount = next(row for row in at(bad, "B", 3) if row["expected"].get("attribute") == "金额")
    assert amount["credit"] == 0
    assert amount["actual"][0]["source"]["column"] == 2


def test_numbered_shareholders_bind_their_own_names_and_rates():
    title = "# 股东信息\n\n"
    expected = title + ("- 序号：1；股东名称：广远投资；持股比例（%）：12.50。\n"
                        "- 序号：2；股东名称：云洲实业；持股比例（%）：9.70。")
    table = title + ("| 序号 | 股东名称 | 持股比例(%) |\n| --- | --- | --- |\n"
                     "| 1 | 广远投资 | 12.50 |\n| 2 | 云洲实业 | 9.70 |")
    results = at(compare(expected, table), "B", 4)
    assert [row["credit"] for row in results] == [1, 1, 1]
    assert [row["actual"][0]["source"]["column"] for row in results] == [0, 1, 2]
    other_rate = table.replace("| 2 | 云洲实业 | 9.70 |", "| 2 | 云洲实业 | 12.50 |")
    assert [row["credit"] for row in at(compare(expected, other_rate), "B", 4)] == [1, 1, 0]


def test_adjacent_printed_group_rows_distinguish_repeated_children():
    expected = (
        "# 样品处理\n\n完成件数，截至12月31日。\n\n"
        "- 东区：2027年首检合格件35、废件2，复检合格件55、废件4；2026年首检合格件22、废件3，复检合格件40、废件6。\n"
        "  - 并表项目：2027年首检合格件20、废件2，复检合格件39、废件3；2026年首检合格件20、废件3，复检合格件34、废件6。\n"
        "- 西区：2027年首检合格件11、废件1，复检合格件25、废件6；2026年首检合格件9、废件0，复检合格件27、废件4。\n"
        "  - 并表项目：2027年首检合格件10、废件1，复检合格件12、废件2；2026年首检合格件9、废件0，复检合格件14、废件4。\n"
    )
    table = (
        "# 样品处理\n\n| | 首检 | 2027年 | 复检 | 截至12月 | 31日首检 | 2026年 | 复检 | |\n"
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |\n"
        "| 完成件数 | 合格件 | 废件 | 合格件 | 废件 | 合格件 | 废件 | 合格件 | 废件 |\n"
        "| 东区 | 35 | 2 | 55 | 4 | 22 | 3 | 40 | 6 |\n"
        "| 并表项目 | 20 | 2 | 39 | 3 | 20 | 3 | 34 | 6 |\n"
        "| 西区 | 11 | 1 | 25 | 6 | 9 | 0 | 27 | 4 |\n"
        "| 并表项目 | 10 | 1 | 12 | 2 | 9 | 0 | 14 | 4 |\n"
    )
    score = compare(expected, table)
    for line, group, candidate_row in [(6, "东区", 3), (8, "西区", 5)]:
        facts = at(score, "B", line)
        assert [row["credit"] for row in facts] == [1] * 8
        chosen, = facts[0]["actual"]
        assert (chosen["source"]["row"], chosen["source"]["column"]) == (candidate_row, 1)
        assert any(w["text"] == group and w["row"] == candidate_row - 1 for w in chosen["scope_sources"])
    wrong_group = compare(expected, table.replace("| 东区 |", "| 北区 |"))
    assert all(row["credit"] == 0 for row in at(wrong_group, "B", 6))
    wrong_value = compare(expected, table.replace("| 并表项目 | 20 |", "| 并表项目 | 10 |"))
    assert [row["credit"] for row in at(wrong_value, "B", 6)] == [0] + [1] * 7
    assert [row["credit"] for row in at(wrong_value, "B", 8)] == [1] * 8


def test_directory_section_title_and_page_share_their_own_row():
    expected = "# 目录\n\n- 第一节 范围……2\n- 第二节 职责……05\n- 第三节 说明……11\n- 第四节 附录……16"
    table = ("# 目录\n\n<table><tr><td>第一节</td><td>范围....</td></tr>"
             "<tr><td>第二节</td><td>职责....05</td></tr><tr><td>第三节</td><td>说明....11</td></tr>"
             "<tr><td>第四节</td><td>附录16</td></tr><tr><td colspan=\"2\">附加行</td></tr></table>")
    scored = compare(expected, table)
    results = [row for row in scored["outcomes"] if row["layer"] == "B"]
    assert [row["credit"] for row in results] == [0, 1, 1, 1]
    first_page, = results[1]["actual"]
    assert first_page["source"]["row"] == first_page["source"]["column"] == 1
    assert [item["text"] for item in first_page["row_sources"]] == ["第二节", "职责"]
    assert [row["credit"] for row in scored["outcomes"] if row["role"] == "navigation_order"] == [1, 1, 1]
    wrong = compare(expected, table.replace("....05", "....5"))
    assert [row["credit"] for row in wrong["outcomes"] if row["layer"] == "B"] == [0, 0, 1, 1]
    assert [row["credit"] for row in wrong["outcomes"] if row["role"] == "toc_entry_page"] == [0, 1, 1, 1]
    without_index = compare(expected, table.replace("# 目录", "# 操作说明"))
    assert all(row["credit"] == 0 for row in without_index["outcomes"] if row["layer"] == "B")
