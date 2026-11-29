# MO-Parse 保存输出评测

评分器从已声明的 Expected 固定责任和票权。候选的文字、标题、原格、行列跨度和局部结构从本份 Native 或实际交付正文独立读取。T 核算字符替换、删除和插入。L 按结构要素的得分和权重核算父子、行列、期间、单位与顺序等关系。B 先定位文书、主体、记录及列位，再判断值与限定条件。单个数值事实的值或必需限定错误时，该事实得零。复合票内独立事实照各自得分结算。三层等权。[三层评分合同](../benchmark/evaluation-tasks.md#three-layer-evaluation)

共同参数定义在 `score_evidence.py`，适用于所有管线。L 的缺失层级和错列仍进入适用要素分母。定位后的普通 B 句段可用字符编辑与词项相似度计部分分。Expected 多种合理读法按组选择一个自洽的解释。候选对应位置同等可信时核对其共同支持的内容。逐项账本保留 `credit`、`weight`、原文位置、检索、冲突以及 `calculation` 中的实际要素、权重和运算。零分、部分分和满分均立即结算。程序读回故障重试一次，再次发生时中断执行。

## 保存输出评分

- `python -m moparse_eval score --run benchmark/runs/lite --case SAMPLE GROUP --output NEW_DIR` 以 16 个 CPU 进程评分并逐项对账，用于开发与留出抽验。
- `python -m moparse_eval score --run benchmark/runs/lite --freeze PATH --output NEW_DIR` 使用通过抽验的同版源码、依赖、参数、输入、责任和判据执行全量保存输出复评。
- `python -m moparse_eval report --run benchmark/runs/lite` 从 `benchmark/runs/lite/scores/current/` 的冻结索引和账本复算并更新唯一主报告。使用 `moparse_eval.trace_storage.read_score` 读取压缩的逐项账本。

程序先对样本中的所有责任出分。独立抽查在查阅程序分数前从两侧原文记录得分与位置，并配对复核误满分、误零分和部分分偏差。开发接触、留出覆盖及五处输入边界随报告记录。[原文验收](../benchmark/reports/lite/calibration.md) · [Lite 主报告](../benchmark/reports/lite/report.md)

`package` 和 `run` 分别负责材料化与执行编排。保存输出评分沿用历史观测和计时，解析和转换成本各按原边界展示。
