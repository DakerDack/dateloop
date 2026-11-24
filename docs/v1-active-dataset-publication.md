# V1 Active 正式数据版本发布计划

本计划落实 [Issue #20](https://github.com/DakerDack/dateloop/issues/20) 的 A 侧数据版本治理。输入是已签收的 V0 发布元数据和 A/C 已验收的 Active 新增数据；输出目标是新的正式 DatasetVersion。输入预检、B 的派生训练视图和模型 staging 包均不是正式数据发布或注册授权。

## 版本与成员

父版本固定为 `ds_01M7Z8YXMFND3K9ZVA0MRFZ4F8`。为 Active 发布分配新的合法 `ds_` ID，设置 `parent_dataset_id` 为该 V0 ID，保留来源、人工初标和独立复核的血缘。只加入 Active 的 8 张图、8 个独立组和 9 个日期/OCR 区域，全部为 `train`。Random 臂不并入此版本；将来若需要发布 Random，应另建版本和独立回执。

完整子 manifest 保留父 manifest 的全部 1,767 行，不重排划分或替换对象。既有行的 `sample_id`、`group_id`、`split`、`image_uri`、`image_sha256`、`annotation_id`、`annotation_uri` 和 `annotation_sha256` 逐字段相同。尤其 val 和 locked_test 均保持 177 张，成员、组、标注与对象引用不变。目标计数为 total=1,775、train=1,421、val=177、locked_test=177。只读取父发布清单、版本记录和锁定名单等元数据；本轮不打开 protected 图片、标注对象或锁定集真值。

新增样本、标注和组须使用契约允许的 ID。私有 `review_id`、候选池 ID、Label Studio ID 与平台 `smp_`/`ann_`/组 ID 通过显式、一对一映射关联，不能假设两个命名空间相同。已有父行的 ID 不改；新增 ID 变化只改变发布标识，图像、YOLO 标签、OCR 裁剪和原文的训练字节必须与 B 实际使用的 Active 交付一致。新增来源记录为 `public_dataset`，保留 Commons 作者、许可证、原始/复核图片区别和复用说明；不得记为生产反馈。

锁定名单的成员行与父版本严格相同。子名单若包含新的 `dataset_id`，文件字节 SHA 会改变，应独立计算和记录；父锁定名单的可信 SHA 继续保留，不把两者混为同一文件。

## 先运行只读输入预检

从授权私密目录提供文件，预期父哈希从既有签收记录取得，不从待校验文件自己生成后充作可信值。

```text
python scripts/verify_v1_active_release_inputs.py --parent-manifest PATH_TO_PARENT_MANIFEST --parent-version PATH_TO_PARENT_DATASET_VERSION --parent-lock-list PATH_TO_PARENT_LOCK_LIST --expected-parent-manifest-sha256 TRUSTED_PARENT_MANIFEST_SHA256 --expected-parent-lock-sha256 TRUSTED_PARENT_LOCK_SHA256 --additions-zip PATH_TO_REVIEWED_ADDITIONS_ZIP --additions-receipt PATH_TO_ADDITIONS_RECEIPT --selection PATH_TO_FROZEN_B_SELECTION --output PATH_TO_NEW_AGGREGATE_PREFLIGHT_REPORT
```

`--selection` 必填，提供 B 已冻结的原始选样文件。预检核对父元数据、A/C 新增包及回执，验证两臂样本与分组和正式选样一致，并核对 Active 训练文件字节和原文。聚合回执可用于准备正式版本，完整发布仍须按下节流程执行。私密路径、逐样本 ID、图像、日期原文和完整交接哈希仅保存在组内授权目录。

## B 独立核对训练来源

B 独立保留其真实派生 train manifest、两组件运行 metadata、candidate staging manifest、V0 manifest、Active 新增交付与固定 VAL freeze 回执的实际字节 SHA。通过原样来源文件和显式映射证明：1,413 个 V0 train 成员全部保留，Active 新增恰为同一 8 图/9 区域，没有 Random、val 或 locked_test 新增到训练；YOLO 图像及标签、OCR 裁剪和原文标签与真实训练所读文件相同。只证明 ID 或数量相同不足以证明训练字节一致。

A 已持有 V0 与 Active 新增交付。B 通过私密渠道提供 Active `derived_train_manifest.json` 原件及 SHA、两个完成的运行 metadata 与最佳权重 SHA、OCR 续训来源、训练视图文件哈希清单、固定 VAL 列表与冻结回执 SHA，以及 staging artifact manifest 与成员哈希。C 如已收到 staging，可协助提取其元数据。A 核对血缘只需这些证据，权重和 V0 原图留在已授权环境。

新的 A 正式 manifest 与 B 派生视图属于不同格式，其文件 SHA 通常不同。B 应提供不可变的关联回执，记录两份实际 SHA、映射规则、按样本/组/图像/检测标签/OCR 字节核对的计数与差异数，及两组件训练 metadata 的绑定。无法从已保留文件证明实际训练内容时，明确缺少哪一项，不改写历史 metadata 来补造证据。原始 V1 训练版本与 `dataset_id=null` 的 staging provenance 继续保留。

## 完整发布和 C 验收仍待执行

当前尚需构建经过契约校验的完整子 manifest、9 区域的正式 annotation 对象、新增 ID 映射、子锁定名单、来源组合和 DatasetVersion 发布记录，并对新增对象生成完整 inventory。既有父对象继续引用原 URI；不要用会重写所有父行 URI 的通用重打包流程。现有 `stage_dataset_publication.py` 生成的是 `frozen=false` 草稿，不能直接当作本计划的完整增量发布器。

A 在受限存储的新版本前缀发布新增对象和版本元数据，保留父前缀不动。核对新增对象 GET/SHA、完整 manifest 与 inventory、父子行等价和 locked-test strict 成员字段；只有验收证据齐全后才生成真实签收的正式冻结记录。C Gate 2 必须独立复算子 manifest 及新增对象，记录继承父对象的已验收证据和本轮核验范围。会遍历读取 locked_test 对象的通用 `--check-objects` 不能在本轮直接运行；须先取得兼容封存范围的验收方式，或另行获得相应授权，不能把未执行的全量对象验证写成 PASS。

当前 C 契约要求 ModelVersion 引用合法非空 `ds_`，且 `status=registered` 需通过的 admission；因此 `dataset_id=null`、`registration_permitted=false` 的 staging 包原样不能注册。DatasetVersion schema 允许 `frozen=false`，现有注册存储层对数据集存在性的检查也不等于冻结、Gate 2 或授权检查。不得仅创建一个草稿数据集条目或改写 staging 字段来绕过这些门禁。

待新正式数据版本发布、B 的历史训练关联核验和 C Gate 2 完成，再由 A/B/C 对齐合法 ModelVersion 数据引用与不可变 provenance，并取得单独的正式注册/准入授权。数据发布不自动授权 active policy、部署、switch、rollback 或解封 locked_test。离线 candidate 加载与兼容性测试按既有授权独立进行。
