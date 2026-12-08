# DateLoop Model Evolution Ledger v0.1

Status: Draft — pending review by A, B and C.

## Purpose

建立统一的YOLO和PaddleOCR实验记录，支持V0-V3进化归因、
数据与模型追溯，以及后续部署版本登记。

## Identity

- run_id: 每一次实验的唯一标识。
- task: yolo / ocr。
- round_id: V0 / V1 / V2 / V3。
- strategy: baseline / random /
  feedback_uncertainty_diversity。
- model_version: 模型版本，不得覆盖历史权重。

## Provenance

- dataset_version
- dataset_manifest_sha256
- train_config_sha256
- code_commit
- model_sha256
- source_run_metadata_sha256

## Evaluation

- eval_split: val / test
- evaluated_samples: 实际参与评估的样本数。
- YOLO: map50, map50_95。
- OCR: exact_match_accuracy, cer。
- new_samples: 本轮新增的训练图像数量。

指标统一使用0到1的比例值，不使用百分数。

## Rules

1. V0作为共同基线。
2. V1-V3的主动选样与随机选样分别登记。
3. 未完成训练和评价的模型不得登记为completed。
4. 一个run_id只能登记一次，不允许覆盖。
5. 锁定测试集不得用于训练、调参和模型准入。
6. 真实记录必须由训练与评价输出生成，不得手工编造。
7. 文件哈希需在正式登记前与实际文件重新核对。
8. 模型登记与部署登记是不同流程。

## Pending integration

- 与A确认Dataset Manifest字段及新增样本统计口径。
- 与C确认model_version、deployment_version引用方式。
- 将YOLO和OCR训练入口接入统一记录生成器。
- 为历史模型增加独立重放评价及环境校验。
