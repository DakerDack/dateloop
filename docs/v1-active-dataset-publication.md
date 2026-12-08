# V1 Active 正式数据版本发布计划

本计划落实 [Issue #20](https://github.com/DakerDack/dateloop/issues/20) 的 A 侧数据版本治理。输入是已签收的 V0 发布元数据和 A/C 已验收的 Active 新增数据；输出目标是新的正式 DatasetVersion。输入预检、B 的派生训练视图和模型 staging 包均不是正式数据发布或注册授权。

## 版本与成员

父版本固定为 `ds_01M7Z8YXMFND3K9ZVA0MRFZ4F8`。为 Active 发布分配新的合法 `ds_` ID，设置 `parent_dataset_id` 为该 V0 ID，保留来源、人工初标和独立复核的血缘。只加入 Active 的 8 张图、8 个独立组和 9 个日期/OCR 区域，全部为 `train`。Random 臂不并入此版本；将来若需要发布 Random，应另建版本和独立回执。

完整子 manifest 保留父 manifest 的全部 1,767 行，不重排划分或替换对象。既有行的 `sample_id`、`group_id`、`split`、`image_uri`、`image_sha256`、`annotation_id`、`annotation_uri` 和 `annotation_sha256` 逐字段相同。尤其 val 和 locked_test 均保持 177 张，成员、组、标注与对象引用不变。目标计数为 total=1,775、train=1,421、val=177、locked_test=177。只读取父发布清单、版本记录和锁定名单等元数据；本轮不打开 protected 图片、标注对象或锁定集真值。

新增样本、标注和组须使用契约允许的 ID。私有 `review_id`、候选池 ID、Label Studio ID 与平台 `smp_`/`ann_`/组 ID 通过显式、一对一映射关联，不能假设两个命名空间相同。已有父行的 ID 不改；新增 ID 变化只改变发布标识，图像、YOLO 标签、OCR 裁剪和原文的训练字节必须与 B 实际使用的 Active 交付一致。新增来源记录为 `public_dataset`，保留 Commons 作者、许可证、原始/复核图片区别和复用说明；不得记为生产反馈。

锁定名单的成员行与父版本严格相同。子名单若包含新的 `dataset_id`，文件字节 SHA 会改变，应独立计算和记录；父锁定名单的可信 SHA 继续保留，不把两者混为同一文件。

## 先运行只读输入预检

从授权私密目录提供父版冻结记录、manifest 和锁定名单。三个预期 SHA-256 均从既有签收记录取得。预检校验父 DatasetVersion 的契约及 `frozen=true`，并把后续检查绑定到同一份父版本文件。

```text
python scripts/verify_v1_active_release_inputs.py --parent-manifest PATH_TO_PARENT_MANIFEST --parent-version PATH_TO_FROZEN_PARENT_DATASET_VERSION --parent-lock-list PATH_TO_PARENT_LOCK_LIST --expected-parent-manifest-sha256 TRUSTED_PARENT_MANIFEST_SHA256 --expected-parent-version-sha256 TRUSTED_PARENT_VERSION_SHA256 --expected-parent-lock-sha256 TRUSTED_PARENT_LOCK_SHA256 --contracts-dir PATH_TO_SCHEMAS --additions-zip PATH_TO_REVIEWED_ADDITIONS_ZIP --additions-receipt PATH_TO_ADDITIONS_RECEIPT --selection PATH_TO_FROZEN_B_SELECTION --output PATH_TO_NEW_AGGREGATE_PREFLIGHT_REPORT
```

`--selection` 必填，提供 B 已冻结的原始选样文件。预检核对父元数据、A/C 新增包及回执，验证两臂样本与分组和正式选样一致，并核对 Active 训练文件字节和原文。聚合回执可用于准备正式版本，完整发布仍须按下节流程执行。私密路径、逐样本 ID、图像、日期原文和完整交接哈希仅保存在组内授权目录。

## B 独立核对训练来源

B 独立保留其真实派生 train manifest、两组件运行 metadata、candidate staging manifest、V0 manifest、Active 新增交付与固定 VAL freeze 回执的实际字节 SHA。通过原样来源文件和显式映射证明：1,413 个 V0 train 成员全部保留，Active 新增恰为同一 8 图/9 区域，没有 Random、val 或 locked_test 新增到训练；YOLO 图像及标签、OCR 裁剪和原文标签与真实训练所读文件相同。只证明 ID 或数量相同不足以证明训练字节一致。

A 已持有 V0 与 Active 新增交付。B 通过私密渠道提供 Active `derived_train_manifest.json` 原件及 SHA、两个完成的运行 metadata 与最佳权重 SHA、OCR 续训来源、训练视图文件哈希清单、固定 VAL 列表与冻结回执 SHA，以及 staging artifact manifest 与成员哈希。C 如已收到 staging，可协助提取其元数据。A 核对血缘只需这些证据，权重和 V0 原图留在已授权环境。

新的 A 正式 manifest 与 B 派生视图属于不同格式，其文件 SHA 通常不同。B 应提供不可变的关联回执，记录两份实际 SHA、映射规则、按样本/组/图像/检测标签/OCR 字节核对的计数与差异数，及两组件训练 metadata 的绑定。无法从已保留文件证明实际训练内容时，明确缺少哪一项，不改写历史 metadata 来补造证据。原始 V1 训练版本与 `dataset_id=null` 的 staging provenance 继续保留。

## 构建私密发布草稿

在前述预检输入上，使用同一 SHA 绑定的 Label Studio 原生导出和正式契约生成草稿。填入原始标注员的 Label Studio 数字账号、对应的组内伪匿名 ID、沿用的日期归一化规则和新的子版本 ID。

```text
python scripts/stage_v1_active_release.py --parent-manifest PATH_TO_PARENT_MANIFEST --parent-version PATH_TO_FROZEN_PARENT_DATASET_VERSION --parent-lock-list PATH_TO_PARENT_LOCK_LIST --expected-parent-manifest-sha256 TRUSTED_PARENT_MANIFEST_SHA256 --expected-parent-version-sha256 TRUSTED_PARENT_VERSION_SHA256 --expected-parent-lock-sha256 TRUSTED_PARENT_LOCK_SHA256 --additions-zip PATH_TO_REVIEWED_ADDITIONS_ZIP --additions-receipt PATH_TO_ADDITIONS_RECEIPT --selection PATH_TO_FROZEN_B_SELECTION --label-studio-export PATH_TO_ORIGINAL_EXPORT --contracts-dir PATH_TO_SCHEMAS --dataset-id NEW_CHILD_ID --dataset-alias ACTIVE_ALIAS --created-at UTC_TIME --created-by PUBLISHER_ALIAS --labeler-id ORIGINAL_NUMERIC_ACCOUNT --annotator-id ANNOTATOR_PSEUDONYM --normalize-rule-version PARENT_NORMALIZATION_RULE --output PATH_TO_NEW_PRIVATE_DRAFT
```

`objects/` 包含完整子 manifest、锁定名单、8 份新增契约标注和 26 份原字节训练文件。`train-additions/` 下的训练文件需与父版本训练集组合。`private_provenance.json` 保存新增平台 ID、C 复核和来源署名的对应关系。`increment_inventory_draft.json` 保存新对象哈希，适用范围为本次增量。`dataset_version_draft.json` 保持 `frozen=false`，待实际发布和验收后再冻结。

## 正式发布与 C 验收

A 在受限存储的新版本前缀发布新增对象和版本元数据，保留父对象的原始引用。C Gate 2 独立复算子 manifest 和新增对象，记录父版本已通过的验收证据和本轮核验范围。正式冻结记录以实测的新增对象 GET/SHA、父子行等价和 locked-test strict 校验为依据。使用下面的增量命令保护锁定样本。

V0 已取得历史 manifest、锁定名单和库存验收。历史库存中的 A 版 DatasetVersion 字节仍为草稿。C 提供的重建版本可用于本地预检，并作为补充签发的佐证。 [C 来源说明](https://github.com/DakerDack/dateloop/pull/19#issuecomment-7339025165) · [B 核对要求](https://github.com/DakerDack/dateloop/pull/19#issuecomment-7347215649)

若原签发文件缺失，先由 A 按现有 V0 ID 补充签发正式 DatasetVersion，沿用历史已验收数据和契约。DatasetVersion 的 `created_at` 沿用 manifest 的创建时间，补充回执用实际签发时间 `issued_at`，并记录历史 A 草稿、C 重建佐证和本次新文件的各自 SHA-256，以及对应的 manifest、锁定名单、库存 SHA-256 和批准引用。C 独立核对新记录、历史清单关联和新文件 SHA-256 后，A 与 C 将已签收的新摘要用于下方的父版输入。随后 C 核验 V1 增量前缀和字节，私下交回新版 Gate 2 报告。两个步骤只用父版元数据和子版新增对象。

对本地草稿和授权后的上传使用同一个增量验收入口。C 从私密签收记录取得增量清单哈希和父哈希。

```text
python scripts/verify_v1_active_increment.py --draft PATH_TO_PRIVATE_DRAFT --parent-manifest PATH_TO_PARENT_MANIFEST --parent-version PATH_TO_FROZEN_PARENT_DATASET_VERSION --parent-lock-list PATH_TO_PARENT_LOCK_LIST --expected-parent-manifest-sha256 TRUSTED_PARENT_MANIFEST_SHA256 --expected-parent-version-sha256 TRUSTED_PARENT_VERSION_SHA256 --expected-parent-lock-sha256 TRUSTED_PARENT_LOCK_SHA256 --expected-inventory-sha256 ACCEPTED_INCREMENT_INVENTORY_SHA256 --contracts-dir PATH_TO_SCHEMAS --report PATH_TO_NEW_PRIVATE_REPORT
```

默认检查本地 36 个增量对象、8 份新增标注的核心哈希、父行与锁定成员。逐项比对 YOLO 坐标与正式日期框，并核对 OCR 裁剪、训练列表和标注原文。上传后由 C 使用自己的只读凭据加 `--check-remote`。该命令在逐个 GET 并复算哈希前后各枚举一次子版本前缀，两次均须精确匹配 36 个键。凭据需要列举该前缀和读取这 36 个对象的权限。父版本对象沿用原 Gate 2 回执。本地验收、远端增量验收和正式冻结分别记录。

取得正式发布授权后，使用 C 私下交付的新版 Gate 2 报告、其验收引用和 A 已核验的 B 训练关联报告生成最终版本文件。Gate 2 报告须绑定已签收的父 DatasetVersion 和 V1 DatasetVersion 草稿的字节哈希，并记录读取前后各 36/36 的精确对象集合。旧报告继续作为历史增量对象验收依据。最终导出会重新验证草稿，并核对报告中的版本和哈希。

```text
python scripts/finalize_v1_active_release.py --draft PATH_TO_PRIVATE_DRAFT --parent-manifest PATH_TO_PARENT_MANIFEST --parent-version PATH_TO_FROZEN_PARENT_DATASET_VERSION --parent-lock-list PATH_TO_PARENT_LOCK_LIST --expected-parent-manifest-sha256 TRUSTED_PARENT_MANIFEST_SHA256 --expected-parent-version-sha256 TRUSTED_PARENT_VERSION_SHA256 --expected-parent-lock-sha256 TRUSTED_PARENT_LOCK_SHA256 --expected-inventory-sha256 ACCEPTED_INCREMENT_INVENTORY_SHA256 --contracts-dir PATH_TO_SCHEMAS --c-gate2-report PATH_TO_C_ACCEPTED_REPORT --training-binding PATH_TO_A_TRAINING_BINDING --c-acceptance-reference C_ACCEPTANCE_REFERENCE --authorization-reference RELEASE_AUTHORIZATION_REFERENCE --output PATH_TO_NEW_PRIVATE_RELEASE_DIRECTORY
```

私下向 B/C 交接 `dataset_version.json` 和 `freeze_receipt.json`。回执包含子版与父版 ID、正式 manifest、DatasetVersion、锁定名单的 SHA-256，以及验收材料引用。两个导出文件保存在增量对象目录之外。C 在已获授权的实例可用 `POST /api/v1/datasets/publish` 登记该版本，再用 `GET /api/v1/datasets/{dataset_id}` 核对读回的版本字段。登记结果须单独记录。

当前 C 契约要求 ModelVersion 引用合法非空 `ds_`，且 `status=registered` 需通过的 admission；因此 `dataset_id=null`、`registration_permitted=false` 的 staging 包原样不能注册。DatasetVersion schema 允许 `frozen=false`，现有注册存储层对数据集存在性的检查也不等于冻结、Gate 2 或授权检查。不得仅创建一个草稿数据集条目或改写 staging 字段来绕过这些门禁。

待新正式数据版本发布、B 的历史训练关联核验和 C Gate 2 完成，再由 A/B/C 对齐合法 ModelVersion 数据引用与不可变 provenance，并取得单独的正式注册/准入授权。数据发布不自动授权 active policy、部署、switch、rollback 或解封 locked_test。离线 candidate 加载与兼容性测试按既有授权独立进行。
