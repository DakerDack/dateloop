# 按已确认分组生成数据划分

先核对同商品、同次拍摄和近重复图片，再填写 `image_groups.csv`。每张入选图片都需要已确认的 `group_id` 和 `group_review_status=accepted`。使用对应的 Label Studio 图片索引和图片目录，两个清单的样本集合必须一致。

```text
python scripts/plan_group_splits.py --groups data/review/image_groups.csv --label-studio-dir data/label_studio --output data/manifests/group_split_v0.json --weights 7 2 1
```

示例比例为 7:2:1，首次生成时以 A、B 确认的比例替换。脚本按组分配，三个集合均须非空。实际比例会随组大小调整。字节相同的图片会报错，须从交付清单中去重后再生成。跨组近重复仍需结合原图和拍摄信息核对。

用 `--train-only-ids data/review/g2_annotation_trial/exclude_from_final_locked_test.txt` 隔离 G2 已暴露样本。名单中的图片及其已确认关联组全部分到 train，排除在正式 val 与 locked_test 之外。名单中的未知编号会报错。如果已有旧划分且名单涉及其 val 或 locked_test 组，脚本会停止，请在继续试跑前更换这些试跑样本。

冻结时保存计划文件，并将命令输出的 `plan_sha256` 独立存入团队冻结记录。这个哈希覆盖计划文件的完整字节，`locked_test_membership_sha256` 则覆盖锁定集成员及其身份。

后续版本用 `--previous-plan PATH_TO_CONFIRMED_PLAN --previous-plan-sha256 RECORDED_SHA256` 代替 `--weights`，并指定新的输出文件。使用上次冻结时独立记录的 SHA-256。脚本先核对上一版文件的完整字节，再载入内部锁定集校验。原有成员保留分组和归属，新成员进入训练集。验证集或锁定测试集的关联组不可新增训练样本。锁定测试图片被删除、替换或改组时，命令会报错。

输出包括 `review_id`、来源路径、`group_id`、划分和图片 SHA-256，YOLO 图片及其 OCR 裁剪应使用同一划分。锁定集成员 SHA-256 覆盖样本、来源、组和图片字节。正式 manifest 还须提供平台样本 ID、人工审核后的标注哈希、可访问的对象 URI，并通过 strict locked-test 校验。保留已确认的计划及哈希，避免在模型评估后调整测试成员。
