# DateLoop A 组训练交接和实验准备

## V2 与 V3

A 在本机私密目录冻结了两份训练版本。B 可用已有的 V1 Active 训练视图和第一份增量包组装 V2，再用 V2 和第二份增量包组装 V3。各包的版本、父版、manifest SHA-256 和私密交接路径见对应记录。

| 版本 | 父版 | 新增训练组 | 新增图片 | 新增日期区域 | 训练图片 | 训练 OCR | 固定验证图 | 验证 OCR | 实际入训反馈 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| V2 | V1 Active | 4 | 4 | 5 | 1,425 | 1,605 | 177 | 191 | 0 |
| V3 | V2 | 4 | 4 | 4 | 1,429 | 1,609 | 177 | 191 | 0 |

两轮增量来自既有 V1 Random 对照的 8 个 Commons 独立组。A 完成人工标注，C 独立复核。原始图像的来源、作者、许可证和审核记录随私密包提供。按原审核编号排序，前 4 组进入 V2，后 4 组进入 V3。这些样本曾参加 Random 对照训练，此次首次加入 V1 Active 的正式版本链。

V2 继承父版的 1,775 行，V3 继承父版的 1,779 行。两轮各自与父版的组和图像哈希交集为 0。A 使用已冻结 manifest 的成员元数据核对划分，锁定测试样本对象读取为 0。两个训练视图分别核对 5,002 和 5,014 个训练与验证文件，均通过 B 的加载预检。训练标签与固定验证标签均有 SHA-256 校验。

[分工与合法候选使用规则](https://github.com/DakerDack/dateloop/issues/26) · [V2 交接](https://github.com/DakerDack/dateloop/issues/27#issuecomment-8029061216) · [V3 交接](https://github.com/DakerDack/dateloop/issues/27#issuecomment-8029129366)

## 反馈审核

C 的回执记录了 API 和 UI 各一次真实纠正，分别关联 Label Studio 任务 19 和 20。两条事件都有反馈、任务和标注关联，纠正文字一致。现有证据缺少原图字节、完整区域坐标、来源许可和分组信息。A 将两条记录暂缓纳入训练，保留事件级审核结果。新增图像数量按独立样本计算。

[C 的原始反馈回执](https://github.com/DakerDack/dateloop/blob/81b65bb11b9c39e39852ec96c6b11f69ca5553c0/docs/handoff/v1-active/C_feedback_loop_20261208.json)

## 组装与验证

在已收到私密增量包的机器上核对 ZIP 及内部 SHA-256。解压后用新的输出目录运行以下命令。父版目录应直接包含 `yolo/` 和 `ocr/`。输出的 YOLO 配置在 `yolo/data.yaml`，OCR 使用 `ocr/train.txt` 与 `ocr/val.txt`。训练配置按 B 的实验计划填写。

```sh
python scripts/assemble_increment_trainval.py --parent-root "$V1_ACTIVE" --package "$V2_DELTA" --output "$V2_VIEW"
python scripts/model_evolution/check_handoff.py --root "$V2_VIEW"
python scripts/assemble_increment_trainval.py --parent-root "$V2_VIEW" --package "$V3_DELTA" --output "$V3_VIEW"
python scripts/model_evolution/check_handoff.py --root "$V3_VIEW"
```

## 冷启动与标注效率

冷启动从 V0 正式 train 与 Products-Real 原始 train 的交集中抽样。按组 ID 排序后以 Python 随机种子 42 抽取 50 个组，每组保留审核编号最小的一张图，前 10 张为嵌套子集。来源为 KIST 的 ExpDate Products-Real，许可为 CC BY 4.0。初始日期框和文字经过 A 人工审核。10 图子集有 12 个日期区域，50 图子集有 56 个。两份训练视图均用同一 177 图、191 区域的固定验证集并通过加载预检。训练和评测由 B 执行。

G2 的 24 个训练组、48 个计时任务和 24 个独立参考任务已通过包校验。实际会话需要两名未看过所选图片的标注员和一名独立复核员。当前真实导出为 0，耗时和漏标率待实际会话。

[原始数据说明](https://felizang.github.io/expdate/index_expdate.html) · [G2 协议](https://github.com/DakerDack/dateloop/pull/11)

## AI 协作记录

Codex 参与脚本编写、文件哈希复核、训练视图组装、加载预检和交接记录整理。新增数据沿用 A 的原始标注及 C 的独立复核，训练数量取自实际文件清单和预检输出。
