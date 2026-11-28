# MO-Parse 保存输出评测

## 评分方法

评分器以声明范围内的 Expected 为唯一答案。程序分别从 Expected 和单份候选提取带原位的文档结构，先依据标题、主体、行列和期间建立对应，再评 T 字符编辑、L 版面与逻辑关系、B 业务可答性。三层等权，每项保留取用的原文位置和判定依据。[三层评分合同](../benchmark/evaluation-tasks.md#three-layer-evaluation) · [原文验收例](../benchmark/reports/lite/calibration.md)

## 命令与结果

`python -m moparse_eval score --run benchmark/runs/lite --freeze PATH --output NEW_DIR` 用 16 个 CPU 进程对保存输入执行冻结评分。单份开发验收使用 `--case SAMPLE GROUP --output NEW_DIR`。`package` 和 `run` 分别负责数据材料化和执行编排，评分直接读取已有 Native 和实际交付正文。

正式结果位于 `benchmark/runs/lite/scores/current/`。压缩逐项账本可用 `moparse_eval.trace_storage.read_score` 打开。`python -m moparse_eval report --run benchmark/runs/lite` 根据当前冻结结果重算汇总并更新主报告。[Lite 主报告](../benchmark/reports/lite/report.md) · [逐项索引](../benchmark/runs/lite/scores/current/index.json)
