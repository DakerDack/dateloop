# G2 纯人工与预标注效率对照

两位标注员独立完成同一批图片，每张图在一人手中从空白开始，在另一人手中显示来源预标注。每位标注员只看每张图一次。两人各做一半纯人工和一半预标注修正，顺序相反。按一框、多框各抽 12 张作为试跑规模，记录参数和实际参与人。如替换预标注模型，固定权重、版本和预测快照后另开一轮。

原工作划分试跑名单中的 6 张照片随后进入正式锁定测试集。表中的旧任务仅供审计，勿开始旧会话。已按冻结训练集重抽 24 张照片，每张来自不同组，排除旧试跑及已登记看过的样本和关联组。待两位未看过新样本的标注员及一位独立审核人就位后，确认回避清单再导入新任务包。

```text
python scripts/prepare_annotation_efficiency_trial.py --tasks data/label_studio/tasks.json --working-manifest PATH_TO_FROZEN_LOCAL_MANIFEST_WITH_REVIEW_IDS --groups data/review/image_groups.csv --exclude-ids PATH_TO_ALREADY_SEEN_IDS --output data/review/g2_annotation_trial
```

`--exclude-ids` 使用每行一个本地 review_id 的文件，纳入旧试跑样本和所有参与者已经看过的样本，再按分组一并排除。使用已冻结划分、仍以本地 `review_id` 作为 `sample_id` 的 manifest。选图限原 train 且处于正式 train。导入前根据正式发布 manifest 复查试跑图片及其组的划分。

1. 在同一个专用 Label Studio 实例建立三个独立账号和五个空项目。Community Edition 按角色分设三个组织，每个账号仅属于对应组织，项目按角色各分配 2、2、1 个。五个项目统一使用 `date_region`，在 `<RectangleLabels>` 中设置 `canRotate="false"`，采用水平矩形。为两位标注员分开导入 `rN_manual.json` 和 `rN_assisted.json`，按 `trial.json` 顺序完成。手工项目和参考项目关闭预填，辅助项目仅加载 predictions。正式导入前用非试验图片验证权限隔离、图片可读、旋转控件关闭、预标注可见性和导出，并核对三位参与者的 `completed_by` 数字 ID 互不相同。
2. 每张图从可编辑开始计时，到首次有效提交结束。保留 Label Studio 导出的 `lead_time`、任务 ID 和首份有效结果。发生中断时单独记录原因，汇报各组排除数。两组均要求画出所有符合范围的日期框并按同一规则处理。
3. 独立审核人用 `reference_without_predictions.json` 对原图建立参考框，审核时不看实验输出。参考单独留存审核人、时间和日期范围，不使用来源框当作真值。
4. 以同一 `trial_id` 配对汇总。两组各报告每图有效时长中位数、每图耗时的配对差和有效配对数。按同类水平框 IoU ≥ 0.5 一对一匹配，报告匹配总数、未匹配参考框数与漏标率，同时记录多框和误框。报告一框与多框的分层结果。试跑样本量有限，保留原始日志和样本选择证据供复核。

本试跑测量检测框标注。OCR 转录另有审核流程。输出文件和分配映射保存在组内，完成实际人工会话后再填写计时和漏标结果。

使用已生成的私密便携包时，按本节在同一试验实例创建五个新项目。在 Label Studio 项目设置中给包内配置的 `<RectangleLabels>` 控件加上 `canRotate="false"` 再保存。使用组织者包解压目录作为该实例的本地文件根目录。原 ZIP、哈希清单、任务 JSON 和主标注实例配置继续使用现有版本。

每个任务完成后保留首次有效提交，改框前先导出 JSON。四个实验导出沿用各任务包文件名，独立参考导出命名为 `reference.json`，五份文件放在独立的导出目录里。两位标注员和独立审核人各用不同的 Label Studio 账号。参考人使用空白任务；每个样本都提交一次，即使审核后没有目标。工具会核对分配覆盖和原图对应关系。

```text
python scripts/score_annotation_efficiency_trial.py --trial data/review/g2_annotation_trial --exports PATH_TO_LABEL_STUDIO_EXPORTS --output data/review/g2_efficiency_result.json
```

计时中断用 `--timing-exclusions` 指向列为 `trial_id,mode,reason` 的 CSV。计时排除仅影响耗时统计，框质量继续计入。报告包含逐图的任务与标注 ID、统计分母和输入 SHA-256；结合操作记录复核首份提交、审核独立性和中断原因。
