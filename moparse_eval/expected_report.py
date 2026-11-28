"""Render the sole Lite report from a reconciled, frozen index."""

from collections import defaultdict
from os.path import relpath
from pathlib import Path

from .expected_evaluation import FINAL_GROUPS, PIPELINES, combine_layers, reconcile_scores
from .expected_scoring import LAYERS, PROTOCOL
from .packaging import read_json


def _digits(value):
    return "待核" if value is None else f"{value:.2f}"


def _score_columns(record):
    values = [_digits(record["layers"][layer]["score"]) for layer in LAYERS]
    return " | ".join([*values, _digits(record["score"])])


def _paired_change(baseline, current):
    base = [baseline["layers"][layer]["score"] for layer in LAYERS] + [baseline["score"]]
    final = [current["layers"][layer]["score"] for layer in LAYERS] + [current["score"]]
    return " | ".join("待核" if a is None or b is None else f"{b-a:+.2f}" for a, b in zip(base, final, strict=True))


def render(index_path: Path, output: Path):
    index = reconcile_scores(index_path)
    if (index["state"] != "complete" or index["analysis_workers"] != 16
            or index["protocol"] != PROTOCOL or set(index["groups"]) != set(PIPELINES + FINAL_GROUPS)):
        raise ValueError("Lite reporting requires the complete frozen scoring run")
    freeze_path = index_path.parent / "freeze.json"
    freeze = read_json(freeze_path)
    if freeze["software_id"] != index["software"]["software_id"]:
        raise ValueError("the index differs from its frozen software")
    groups = index["groups"]
    denominators = "、".join(f"{key} {groups['P01']['layers'][key]['denominator']:,}" for key in LAYERS)
    readback = [row for row in index["records"] if row["software_readback"]]
    holdout = freeze["validation"].get("holdout_coverage", {})
    lines = [
        "# MO-Parse Lite 评测报告", "",
        f"冻结版本 `{freeze['software_id'][:12]}` 以 16 个 CPU 进程比较了 {index['declared_samples']} 个选段的 "
        f"{len(index['records']):,} 份保存输出。每组分母为 {denominators}。三层等权。"
        f"[原文验收](calibration.md) · [逐项索引]({relpath(index_path, output)}) · "
        f"[冻结输入与软件]({relpath(freeze_path, output)}) · [五处输入边界](../../diagnostics/three-layer-input-boundary.md)",
        "", "## Native 比较", "",
        "按同一 Expected 范围累计逐项得分。L 和 B 的待判项保留在分母和账本中。", "",
        "| 管线 | T | L | B | 总分 | L 待判项 | B 待判项 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for group in PIPELINES:
        score = groups[group]
        lines.append(f"| {group} | {_score_columns(score)} | {score['layers']['L']['pending_weight']:,} | "
                     f"{score['layers']['B']['pending_weight']:,} |")
    lines.extend(["", "## 文档家族", "",
                  "各行合并该家族的八组 Native。各选段在同一组中各计一次。", "",
                  "| 家族 | 文档 | 选段 | T | L | B | 总分 |",
                  "| --- | ---: | ---: | ---: | ---: | ---: | ---: |"])
    families = defaultdict(list)
    for record in index["records"]:
        if record["group"] in PIPELINES:
            families[record["family_id"]].append(record)
    for family, records in sorted(families.items()):
        docs = {row["document_id"] for row in records}
        samples = {row["sample_id"] for row in records}
        score = combine_layers(records)
        lines.append(f"| {family} | {len(docs)} | {len(samples)} | {_score_columns(score)} |")
    lines.extend(["", "## P07 与 P08 实际正文配对", "",
                  "每个管线按相同选段对照实际 baseline 和 current 正文。变化以百分点计。", "",
                  "| 交付 | T | L | B | 总分 | L 待判项 | B 待判项 |",
                  "| --- | ---: | ---: | ---: | ---: | ---: | ---: |"])
    for group in FINAL_GROUPS:
        score = groups[group]
        lines.append(f"| {group} | {_score_columns(score)} | {score['layers']['L']['pending_weight']:,} | "
                     f"{score['layers']['B']['pending_weight']:,} |")
    for pipeline in ("P07", "P08"):
        delta = _paired_change(groups[f"{pipeline}-baseline"], groups[f"{pipeline}-current"])
        lines.append(f"| {pipeline} 配对变化 | {delta} | — | — |")
    lines.extend([
        "", "## 原文与边界", "",
        "深振业题名前的股票代码、简称和公告编号各自可答。五粮液的代码保留前导零，第三节明确印出本期利润无重大影响。港交所费用正文支持同比增加 6%，Paddle 原生块缺独立角标。EBITDA 金额缺币种时，该金额失分，已表达的同比、利润率和利润率变化各自核对。华为 P02 本表印出的 98% 对 Expected 的 9.8% 按错值扣分。中石化天然气的销量和变化率可答，均价因价格单位缺证失分。[原文与位置](calibration.md)", "",
        "账本记录实际采用的原文、字符编辑、关系和事实。五处输入边界逐项注明可见部分及输入范围。开发样本、实质错例和校准范围见原文验收。[原文验收](calibration.md)", "",
    ])
    if holdout:
        lines.extend([
            f"封版抽验使用 {holdout['cases']} 份保存输出，涉及 {holdout['selections']} 个选段及 {holdout['families']} 个文档家族。"
            "抽验判据在评分前记录。这些选段未进入本轮开发样本清单，所属家族均有既往开发暴露。"
            "本报告的全量分数适用于本次声明的 Lite 保存输出及其输入口径。[封版判据](calibration.md#封版抽验)", "",
        ])
    lines.extend(["## 软件读回", "",
                  f"软件读回异常涉及 {len(readback):,} 份保存输出，共 {sum(row['software_readback'] for row in readback):,} 条。", ""])
    if readback:
        lines.extend(["| 组 | 选段 | 条数 |", "| --- | --- | ---: |"])
        lines.extend(f"| {row['group']} | [{row['sample_id']}]({relpath(index_path.parent / row['path'], output)}) | "
                     f"{row['software_readback']} |" for row in readback)
        lines.extend(["", "相应组汇总显示待核。原始分母和逐项软件读回原因保存在账本。", ""])
    lines.extend([
        "原始 Native 与后处理计时及其执行条件见附录。评分另用 16 个 CPU 进程。[原始计时](appendix.md)",
    ])
    (output / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return output / "report.md"
