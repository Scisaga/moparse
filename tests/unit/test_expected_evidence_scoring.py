"""Independent checks through the scorer used by the formal Lite command."""

from pathlib import Path

import pytest

from moparse_eval.expected_readback import elements, markdown_observation
from moparse_eval.expected_scoring import grade_expected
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


def compare(expected, actual):
    return grade_expected(authored(expected), markdown_observation(actual, sample_id="fixture", pipeline="control", pages=[1]))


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
    assert [row["credit"] for row in at(late, "L", 3)] == [0, 1, 0, 1]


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
def test_parallel_metric_column_uses_its_own_measure_period_and_currency(period, amount, change, credits):
    expected = ("# Annual Summary\n\n## Fiscal 2025 Results\n\n"
                "- Revenue: $12 million; year on year: up 9.8%.\n")
    candidate = ("# Annual Summary\n\n<table>\n"
                 f"<tr><th colspan='2'>Fiscal {period} Results</th></tr>\n"
                 "<tr><th>Revenue</th><th>Operating Income</th></tr>\n"
                 f"<tr><td>{amount}</td><td>$12 million</td></tr>\n"
                 f"<tr><td>{change}</td><td>up 9.8% year on year</td></tr>\n</table>\n")
    graded = compare(expected, candidate)
    rows = at(graded, "B", 5)
    assert [row["credit"] for row in rows] == credits
    if period == "2025":
        assert [row["actual"][0]["source"]["column"] for row in rows] == [0, 0]
        assert [row["credit"] for row in at(graded, "L", 5)] == [1, 1]
        assert {position["row"] for position in at(graded, "T", 5)[0]["actual"]} == {1, 2, 3}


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
