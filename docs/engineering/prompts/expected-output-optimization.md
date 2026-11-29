# MO-Parse Lite 保存输出评分

在 `/opt/moparse` 保护现有工作区，沿 `score_run → evaluate_saved → grade_expected` 核对实际调用链。输入为 173 个声明选段的 canonical Expected、单份保存 Native 或实际交付 Markdown，以及原始观测。沿用五处输入边界和历史计时。当前任务只用 CPU，不读取 PDF、图片、PDF 文本层或 OCR，不调用解析服务或模型。交付留在本地，保持未提交和未推送。[统一合同](../../../benchmark/evaluation-tasks.md) · [原文验收](../../../benchmark/reports/lite/calibration.md)

1. 从正式 `score` 入口给具名样本的全部 L/B 责任先出一个有限分数，原票权和分母完整入账。检查 `calculation`、原文位置和汇总可复算。L 核对结构要素，B 定位后核对单项事实与限定。权重和相似度阈值按责任类型统一管理。程序读回错误应重试，持续失败则保留执行故障。
2. 在程序落账后、查阅分数前，从 Expected 与本份候选逐项记录独立判断和源位置。按家族、形态和比较组抽查满分、部分分、零分，优先核对字段未定位、错格满分以及错金额、年份、主体、币种、否定和目录页码。保留三处开发表格例、公告与卡片、34 份原输出定位及 S5 大表的原文追踪。用合成对照证明参数变化按权重作用于预期关系，完整匹配、错值和其他责任各按原判据结算。
3. 在调参前固定每组 3 份、共 36 份留出，P07/P08 两代正文同选段成对。记录历史开发接触。一轮修改后用原样本列出逐项修正和回退，再到新家族抽验。留出用于调参后列为开发，另取独立样本。共享读回或检索修复优先依据本表、同一正文和实际原位。
4. 受控对照、实际锚点及独立留出通过后冻结源码、依赖、参数、输入、责任清单与判据。用 `python -m moparse_eval score --run benchmark/runs/lite --freeze FREEZE --output NEW_DIR` 以 16 个 CPU 进程复评 2,076 份。每组 T 1,551,149 字符、L 31,585 项、B 12,861 项。逐项验证每票有限、完整入账和三层等权汇总。
5. 在本地保留一套对账后的正式账本和轻量校准证据。用 `python -m moparse_eval report --run benchmark/runs/lite` 更新唯一 Lite 主报告，分别展示八组 Native 与 P07/P08 baseline、current 配对。列明实际抽验覆盖、开发暴露、错例和残余读回误差。[Lite 主报告](../../../benchmark/reports/lite/report.md)
