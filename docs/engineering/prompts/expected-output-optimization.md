# MO-Parse Lite 保存输出评分

工作目录为 `/opt/moparse`。用本份保存文字和 canonical Expected 比较，沿用 173 个选段、八组 Native、P07/P08 的两代正文及五处输入边界。以原文位置、独立判据和固定责任验证每项变化。[统一合同](../../../benchmark/evaluation-tasks.md) · [原文验收](../../../benchmark/reports/lite/calibration.md)

以 `python -m moparse_eval score --run benchmark/runs/lite --case SAMPLE GROUP --output DIR` 运行具名保存样本的校准，确保正式入口与原文点验使用同一评分实现。独立检查公告字段、卡片事实、表格换版、目录顺序、跨页文字和真实冲突，按验收记录对照实际得分及出处。

通过受控正反例、实际保存锚点和预先冻结的留出验收后，绑定当前评分代码与依赖、责任清单、保存输入和判据。以 `python -m moparse_eval score --run benchmark/runs/lite --freeze FREEZE` 使用 16 个 CPU 进程完成同批保存结果的正式比较。逐项账本和汇总对账后用 `python -m moparse_eval report --run benchmark/runs/lite` 更新唯一 Lite 主报告。保持工作区待审阅。[Lite 报告](../../../benchmark/reports/lite/report.md)
