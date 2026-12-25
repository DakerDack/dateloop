# DateLoop 课程代码补全：真实执行入口（2026-12-26）

本文件是代码运行说明，不是课程报告。全部工具以真实训练/VAL 文件为输入，不生成模拟成绩，不访问 locked_test。已有四代权重、训练日志保持不变。

## 1. 四代真实 VAL 错误分析

脚本：scripts/model_evolution/summarize_four_gen_val.py

~~~bash
cd /workspace/dateloop
python scripts/model_evolution/summarize_four_gen_val.py \
 --private-root /workspace/private_dateloop \
 --v0 "/workspace/private_dateloop/<V0真实目录>/e2e_val_report.json" \
 --v1 "/workspace/private_dateloop/<V1真实目录>/e2e_val_report.json" \
 --v2 "/workspace/private_dateloop/<V2真实目录>/e2e_val_report.json" \
 --v3 "/workspace/private_dateloop/<V3真实目录>/e2e_val_report.json" \
 --out /workspace/private_dateloop/evaluations/course-four-gen-attribution-r01
~~~

每个报告旁必须存在实际 detector_stage.json，双方通过 SHA 精确绑定。脚本对四代检查相同冻结 VAL、样本/GT 成员、推理参数；汇总匹配正确、文本错误、未匹配 GT、额外预测框、整图正确，并对相邻版本同一 GT 的改进和退化计数。只输出聚合 CSV/JSON，不输出样本 ID、OCR 文本和任何私有预测裁剪。不推断统计因果。

## 2. V0–V3 课程进化账本

脚本：scripts/model_evolution/build_course_ledger.py

用户提供私有索引 JSON，按照 V0/V1/V2/V3 依次填写四条，字段示例：

~~~json
{
  "schema_version": "dateloop-course-ledger-input-v1",
  "rounds": [
    {
      "round": "V0",
      "dataset_id": "填A真实训练数据版本ID",
      "parent_dataset_id": null,
      "train_manifest": "/workspace/private_dateloop/<V0真实manifest.json>",
      "yolo_metadata": "/workspace/private_dateloop/<V0真实YOLO run_metadata.json>",
      "ocr_metadata": "/workspace/private_dateloop/<V0真实OCR run_metadata.json>",
      "e2e_val_report": "/workspace/private_dateloop/<V0真实E2E>/e2e_val_report.json",
      "new_images": 0,
      "new_regions": 0
    }
  ]
}
~~~

以上仅一条示例，真实运行必须填写四条，且索引中的路径均须真实存在。可选填 ocr_gt_crop_report。自动校验 YOLO/OCR 已完成训练状态、完整 Git commit、manifest 文件 SHA、模型权重 SHA 与同一 VAL 指标，生成账本 JSON/CSV，并据 VAL 选择最高的候选。新增样本数/区域数标明是人工来源清单声明，需 A 独立核对，脚本不假装能从聚合报告中推断来源。

~~~bash
python scripts/model_evolution/build_course_ledger.py \
 --private-root /workspace/private_dateloop \
 --index /workspace/private_dateloop/ledger-input.json \
 --out /workspace/private_dateloop/evaluations/course-ledger-r01
~~~

## 3. 真实 10/50 图冷启动入口

脚本：scripts/model_evolution/prepare_cold_start_10_50.py

使用 A 已审核私下交付的 train_10/ 与 train_50/ 完整 train/val 视图。默认不训练，只做真实图片、YOLO 标签、OCR train/val 清单预检，要求 10 图是 50 图的字节级子集，VAL 图/标签/OCR 完全相同；建立与父 manifest 和预训练权重 SHA 绑定的四份冻结实验配置。实际路径请换成 Cloud Studio 上存在的文件。

~~~bash
python scripts/model_evolution/prepare_cold_start_10_50.py \
 --views "/workspace/private_dateloop/<A冷启动解压根目录>" \
 --parent-manifest "/workspace/private_dateloop/<A父版manifest.json>" \
 --dataset-version "ds_<A真实数据版本ID>" \
 --yolo-weights "/workspace/<YOLO预训练权重>" \
 --ocr-weights "/workspace/<OCR预训练权重>" \
 --out /workspace/private_dateloop/evaluations/coldstart-plan-r01
~~~

需要启动真实双模型训练时，**首次执行就必须添加 --execute**，脚本会顺序调用现有 run_yolo.py、run_ocr.py。当前 Tesla V100 上统一 YOLO CPU、OCR 使用原 PaddleOCR 环境；模型训练和最终验证指标必须来自真实运行，不能以配置文件存在冒充 PASS。不可复用已存在 experiment_id 输出目录。

## 4. 源码提交包

脚本：scripts/package_course_source.py

~~~bash
python scripts/package_course_source.py \
 --repo /workspace/dateloop \
 --output /workspace/private_dateloop/submission/DateLoop_course_source.zip
~~~

只允许干净 Git commit 的受控源代码/配置/测试/文档进入 ZIP，含逐文件 SHA-256 清单。排除私有原图、测试集、权重、凭据、运行证据和其他大文件。此为源码包，不是携带私有权重的完整可立即运行环境；需要单独说明受控资产获取方式。

## 5. 合成单元测试

~~~bash
python -m pytest tests/test_summarize_four_gen_val.py \
 tests/test_build_course_ledger.py \
 tests/test_prepare_cold_start_10_50.py \
 tests/test_package_course_source.py -q
~~~

测试仅验证程序逻辑与失败保护，不代表真实冷启动实验、真人预标注计时、反馈样本入训或最终 locked_test 已完成。真人试验已有 prepare_annotation_efficiency_trial.py 与 score_annotation_efficiency_trial.py，缺的是实际标注员数据，不能使用 AI 模拟时间冒充。真实反馈样本若来源、授权、完整标注、组隔离不足，必须维持 online_feedback=0，不得强行纳入训练。
