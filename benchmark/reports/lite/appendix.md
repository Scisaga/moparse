# Lite 附录

## 原始处理成本

时间单位为秒。原生计时从 worker 开始处理到 Native 结果与忠实导出就绪。quality800 为 800 输入页的一轮，perf80 为同一 80 页的三轮。每轮数字按保存的逐样本时长累计，预热与初始化在原始成本数据中单列。[原始计时及资源数据](data/processing-cost-summary.json)

| 原生配置 | quality800 | perf80 中位数（最小–最大） |
| --- | ---: | ---: |
| P01 | 1,565.35 | 199.90（199.42–201.00） |
| P02 | 1,478.30 | 186.33（186.27–187.19） |
| P03 | 11,576.99 | 937.51（893.87–1,001.96） |
| P04 | 11,826.90 | 778.31（778.19–967.77） |
| P05 | 2,908.12 | 276.46（275.32–278.23） |
| P06 | 1,619.34 | 202.44（202.14–202.87） |
| P07 | 2,411.70 | 276.90（274.57–279.99） |
| P08 | 3,327.53 | 311.49（310.53–316.18） |

P07 和 P08 的 CPU 后处理成本按历史执行正文单列。右列是 quality800 的交付状态。

| 交付组 | quality800 | perf80 中位数（最小–最大） | 完成 / 带告警 / 部分 / 失败 |
| --- | ---: | ---: | --- |
| P07-baseline | 216.09 | 28.02（27.74–28.40） | 126 / 16 / 31 / 0 |
| P07-current | 216.84 | 28.04（27.91–28.22） | 126 / 16 / 31 / 0 |
| P08-baseline | 194.05 | 28.91（28.82–29.27） | 127 / 14 / 32 / 0 |
| P08-current | 181.99 | 27.37（27.18–27.39） | 128 / 14 / 31 / 0 |

原生执行的 CPU 预处理分配为 8 核和 8 GiB 内存，推理进程分配为 4 核和 20 GiB 内存，自有 GPU 预算为 16 GiB。历史 CPU 后处理使用 8 核和 8 GiB 内存，串行且无 GPU。共驻 TTS 负载未受控制，期间观测到 5 个新增任务。评分使用 16 个 CPU 进程，评分耗时在解析计时之外。[计时边界与资源观测](data/processing-cost-summary.json)

## 原始交付记录

固定跨文档公共转换的阶段输入和原始测量仍可按既有执行身份追踪。[跨文档交付记录](data/cross-document-normalization/history-and-costs.json) · [阶段位置](data/cross-document-normalization/conversion-stage-matrix.json)

## 冻结复评对账

当前冻结复评逐份核对 T 的字符编辑、L 的 379,020 票和 B 的 154,332 票。每份输出的逐项账本可复算对应的层分和总分。五处输入边界在 12 组中沿用。冻结清单记录同一批 Expected、原生观测、实际交付及原始计时的校验值。[复评对账](../../runs/lite/scores/current/verification.json) · [逐项索引](../../runs/lite/scores/current/index.json)

## 旧评分产物清理

Lite 运行目录的实际磁盘占用由 99.85 GiB 降至 16.18 GiB，释放 83.67 GiB。删除旧逐项判决、要求图、读回副本、评分索引和临时评分软件。混合目录按文件用途处理。清单核对的 35,923 个保留路径大小、修改时间和文件身份一致。原始 Native、两代实际交付、资源和执行记录可从原路径追溯。[清理汇总](../../runs/lite/calibration/cleanup-summary.json) · [删除与保留清单](../../runs/lite/calibration/cleanup-files.json.gz) · [旧评分软件副本清单](../../runs/lite/calibration/cleanup-remaining-software.json.gz)

上一次清理删除了更早账本的 2,079 个文件、中断尝试的 1,933 个文件，以及 7 份旧软件校准结果。清理前后 34,597 个原生和交付文件、资源、计时和执行记录的路径、大小、文件身份与修改时间一致，3,555 个冻结输入的校验值也一致。历次抽查中事先写定的判据与原文位置单独保留。[清理清单](../../runs/lite/calibration/interpretation-cleanup.json.gz) · [历次独立判据及位置](../../runs/lite/calibration/prior-source-criteria.json.gz)

连续评分复评完成对账后替换了上一套正式账本。当前逐项账本、索引、冻结清单和核验记录约占 239 MiB。本轮独立留出判据和压缩校准证据合计约 190 KiB。[当前对账记录](../../runs/lite/scores/current/verification.json) · [本轮校准证据](../../runs/lite/calibration/continuous-calibration.json.gz)
