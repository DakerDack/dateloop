# A 组数据准备状态

## 当前交付状态（2026-11-22）

- 正式 V0 已冻结并上传。用户通过审核表确认了检测框、OCR 和分组，Label Studio 的来源预测血缘仍保留。训练、验证和锁定测试集分别有 1,413、177 和 177 张图，组与图像哈希均无跨划分重复。
- C 已独立完成正式数据验收，严格校验锁定名单并逐对象核对 7,289 个远端对象，错误数为 0。[C 验收记录](https://github.com/DakerDack/dateloop/issues/5#issuecomment-7076167301)
- B 已收到正式私密交接材料并修复 OCR 裁剪路径兼容性。V0 仍待 B 完成正式训练数据远端核验，并确认 YOLO、PaddleOCR 两个入口均能加载数据并启动训练。[B 交接记录](https://github.com/DakerDack/dateloop/pull/18#issuecomment-7076124230)
- V1 排除组清单已准备。本地试点有 8 张许可明确的真实照片，已通过 B 的候选清单读取检查。A、B 待确认正式来源和每轮预算，B、C 待确认反馈信号。正式 V0 模型就绪后，由 B 验证特征提取和选样。[V1 来源讨论](https://github.com/DakerDack/dateloop/issues/5#issuecomment-7076361798)

以下保留数据准备过程和各次检查记录。正式版本的获取和验收见 [V0 数据交接](evidence/FORMAL_DATASET_ID_HANDOFF_20261121.md)。

## 来源核查

ExpDate 官方页面将 Products-Real 描述为 1,767 张真实包装照片（原划分 train 1,102、test 665），数据集许可为 CC BY 4.0，要求注明 KIST 和论文作者；见 [官方数据说明](https://felizang.github.io/expdate/index_expdate.html) 和 [官方下载目录](https://drive.google.com/drive/folders/1YuxWzVj6bT6gs6XlewEGetYrdgwZt7EH)。这是来源自述，并非本地实测。Products-Synth 不满足本任务的真实图片要求。来源记录见 `data/manifests/source_archive_audit.json`。

官方页面列出 date、due mark、production mark、code mark 和测试集 exp 等类别，不能不经核查将所有类别映射为 date_region；需检查实际标注和图片，并与 B 确认日期框范围。现有转录也需逐图人工核对，不可直接当作已验收真值。

## 初始工作计划

1. 从官方目录获取 Products-Real 原始压缩包和标注，放入单独的原始数据目录，保留压缩包不覆盖；记录下载时间、文件大小、SHA256，检查压缩包完整性和许可证附件。若来自镜像，另记录来源及与官方版本的对应关系。
2. 盘点图片、标注及尺寸，检查损坏文件、类别、框和转录，按内容哈希查重；人工检查近重复和同商品关联，记录来源及 group_id。无法可靠确定的分组先隔离，不强行分入不同集合。
3. A、B 确认标注类别和分组后，按组划分 train、val、locked_test，检查重复与组隔离，冻结测试名单。正式跨模块 manifest 用 locked_test；YOLO/OCR 文件夹使用 test。
4. 用 Label Studio 核对并补充全部日期框和原始文字，根据已确认的框裁剪 OCR 图，保留原文字和原图追溯关系。逐项检查路径、坐标、标签、跨划分关系，每个划分至少抽查 10 张，不足则全查。
5. 输出 dataset_id 为 dateloop-v0 的交付目录及 manifest，记录来源、版本、样本/裁剪、划分和哈希；请 B 用真实训练入口做前置检查和加载验证，记录结果。未经实际通过不可标记 READY。
6. 另行收集真实未标注照片作为候选池；确保其 group_id 不与正式数据跨划分。交接 manifest 使用 candidate_pool，B 的 JSONL 使用 split 为 pool，并维护排除组清单。

原始 Products-Real 压缩包已放入工作区并完成本地 SHA-256、ZIP CRC、图片解码和来源框审计；本地哈希不能证明与官方镜像完全一致，官方页面和许可信息已记录在 `data/manifests/source_archive_audit.json`。

## 2026-11-05 本地审计结果

`Products-Real.zip` 大小 660,701,583 字节，SHA-256 为 `31dff6e0045ab6f4683c9e20b5dd04fedd751c174b681193744a013637e38da6`。ZIP CRC 检查通过，1,767 张图片均可解码；原始 train 1,102 张、evaluation 665 张，标注文件各一份。哈希只标识本地文件，官方未提供校验值，不能据此证明来源一致。

自动检查共发现 1,977 个 date/exp 框，均有非空 transcription；另有 due、prod、code 标注，不应直接当作日期。检查发现 test_00236 的 due 框超出图片下边界；test_00302、test_00545、test_00573 的原始像素尺寸与标注不一致，但 EXIF orientation 均为 6，转正后尺寸匹配。后续转换必须统一先按 EXIF 转正再使用标注坐标，并逐张核对框位置。其余框均通过基于标注尺寸的边界检查。详情见 `data/manifests/data_audit.json`。

未发现字节哈希完全相同的图片；全图 dHash 距离不超过 3 的候选为 0。这只能排除特定的近似关系，不能排除不同角度的同商品照片或跨组泄漏。官方原划分不等于本项目已冻结的分组划分。

`data/review/date_boxes_to_review.csv` 列出全部来源日期框和原始转录；group_id、确认文字和审核状态留空或标记未审核。`data/review/sample_*.jpg` 为固定随机种子抽取原 train 和 evaluation 各 10 张，以及 4 张异常图的缩略图；红框只显示 date/exp，供定位，不替代原图逐项检查。原始 test 只有 exp 明确标记有效期，其他日期是否完整标注须人工检查。该复核清单及缩略图不是训练集，也未代表完成视觉验收。

仍需逐图确认文本与框、补漏标，识别同商品关联组并划分三组，才能生成可信的 YOLO 与 OCR 数据。候选池需要额外的真实未标注图片，B 的训练加载验收也仍未执行。

人工初看抽样图发现 `train/img_00348.jpg` 与 `train/img_00349.jpg` 为高度相似的同商品包装照片，应人工核实并同组处理；它们未被严格 dHash 阈值检出，说明不能依赖该自动筛查结果作为分组依据。

已创建 `data/label_studio/`，包含经方向处理的 1,767 张复核图片、Label Studio 项目配置、含 1,977 个来源预标注框的任务文件及使用说明。原始标注作为 predictions，尚未人工确认，不是 V0 数据集。生成过程见 `scripts/prepare_review.py`。

文件引用与预标注检查：1,767 个任务、1,767 个唯一复核编号、1,977 个框，图片路径均存在，归一化框坐标均在范围内。分组候选清单含 9,865 对（视觉相似及相邻编号），已包含 img_00348/img_00349；其余未列出的图片对仍可能属于同组。`data/review/image_groups.csv` 为每张图提供待人工填写的 group_id。尚未启动 Label Studio 或验证其实际导入，故不能视为人工标注完成。

## 2026-11-06 OCR 复核准备

`data/review/ocr_crops/` 包含 1,977 张由来源框生成的 PNG 复核裁剪；`data/review/ocr_review.csv` 保存来源图片、框序号、来源文字、待确认文字和审核状态。来源转录未自动记为真值。裁剪基于现有来源框并带少量边缘：如果 Label Studio 中移动、删除或新增框，必须为相应最终框重新裁剪并核对文字，不能继续沿用旧裁剪。

可运行 `scripts/check_review_readiness.py` 检查分组、文字复核及 Label Studio 导出覆盖。2026-11-06 的结果：1,767 张图片未完成分组审核、1,977 条文字未确认，尚无人工检测标注导出；结果为 not ready。该检查仅反映覆盖，不证明标注或分组正确，亦不代表训练前置检查。最终仍需实际检查组泄漏、标注坐标、图片和训练加载。

环境：本机 python 命令不可用，但可用 Codex 附带的 Python；Docker 引擎未启动，尚未实际导入或运行 Label Studio。

2026-11-08 后续：Label Studio 本地服务已运行并完成 annotation 提交；Docker Desktop 进程可启动但 Linux engine 仍无法连接，DockerCli 切换时对日志目录返回访问拒绝，因此 PR #6 的 MinIO 对象级检查仍未执行。

## 2026-11-06 本地服务启动

项目内独立安装 Label Studio 1.23.2。使用项目目录内 runtime 存放数据库和密钥，开启本地文件访问，仅绑定 127.0.0.1:8080；登录页 HTTP 200。启动脚本 `scripts/start_label_studio.ps1`（在 PowerShell 中运行）；依赖文件、runtime 和日志均为本地运行材料，不应提交到 Git。当前数据库用户数为 0，尚未创建账户、项目或导入标注任务。需要用户首次在本地页面创建账户后才能继续导入。此服务为本地开发服务。

## 2026-11-06 Label Studio 项目导入

本地项目 ID 1 已创建，官方导入接口返回 task_count=1767、prediction_count=1767、annotation_count=0；本地文件夹已注册为项目存储。抽查任务 1、2 的图片请求均 HTTP 200，详情均有一组预测及一个框。未实际完成浏览器画面抽查；其余任务与框仍需逐图人工审核。请勿对已注册的本地存储执行同步，以免新增重复任务。

## 2026-11-06 已审核工作包

已将本批 64 张已提交检测框的图片及 75 条用户确认 OCR 文字整理至 `data/review/batch64_working/`，保存 YOLO 归一化框、OCR 图片与标签、原图对应关系及 SHA-256。自动验证 64 张图片、75 张裁剪图、75 条 OCR 路径均可读取，标签坐标与哈希检查无异常。工作包未分组冻结，split 均为空，不是 `dateloop-v0`，不可作为正式验收或模型效果评估依据。图片组信息为生成时的快照，后续分组修改后必须重新生成新版本并验证。

## 跨批次关联辅助检查

对首批 64 张各自的最多 3 个机器候选进行图片对照，检查材料在 `data/review/cross_group_sheets/`。发现 `train_img_00030` 与原 evaluation 的 `evaluation_test_00103` 为相似深色瓶装，已保守列入同一暂定组；另记录牛奶与果汁包装疑似关联。候选由全图低分辨率相似度生成，误报多且会漏检，仅检查少数候选不能证明全库无泄漏。当前分组表共 19 条暂定记录，未冻结。已生成的 batch64_working manifest 是旧分组快照，最终发布前须重新生成。

用户重新核对后确认 img_00008 为 `29NOV2021`、img_00025 为 `07FEB2022`；img_00060 无斜杠，保留 `2021 07 02`。已更新复核表并生成 batch64_working_v2；旧 batch64_working 为过期工作快照，不应使用。分组与划分仍未完成。

2026-11-10 响应 B 的加载联调请求，生成 `data/review/dateloop_batch64_loader_smoke.zip`。全部样本来自原 train，临时 train/val 分别有 52/12 张图片、63/12 个检测框及对应的人工核对 OCR 转录。已知暂定组保持在同一划分，未确认分组仍待审核。已检查图像解码、YOLO 坐标、OCR 原文、来源文件哈希和 ZIP 内 208 个文件。框来自首批 Label Studio 提交记录，逐图视觉验收仍待完成。

样例 ZIP 的 SHA-256 为 `5738c8e0e2e472365bc6755f4a918ae04223c08aad437be024367b44e2fb8cbd`。待 B/C 提供组内共享目录或可写且允许 B 读取的对象位置后交接，并核验 B 端加载。[Issue #5 回复](https://github.com/DakerDack/dateloop/issues/5#issuecomment-6766925171)

B 已确认样例适用于真实图片与标签读取和 detector→OCR 接口联调，并请 C 确认可供 A 上传、B 只读的组内 MinIO 位置或共享目录。位置确认后，A 上传 ZIP 并在 Issue #5 留下对象引用、SHA-256 和包内结构，B 读取后复核哈希及加载结果。[B 的回复](https://github.com/DakerDack/dateloop/issues/5#issuecomment-6766966195)

## 2026-11-08 Label Studio 批量提交

按用户授权，使用官方 `POST /api/tasks/{task_id}/annotations/` 将剩余 1,703 个来源 prediction 转为项目 annotation，保留 `parent_prediction`。最终 API 核验：项目 1 共 1,767 个任务、1,767 个 prediction、1,767 个 active annotation；每个任务恰有 1 条 annotation 和 1 条 prediction。抽查 task 1、65、1548、1767 的 parent_prediction 分别与 prediction ID 一致。task 65 是单条 smoke 提交，task 66–1767 通过批处理；首轮 220 个请求因 JWT 过期返回 401，刷新 token 后全部成功。提交记录见 `data/review/annotation_submit_log.jsonl`，最终汇总见 `annotation_submission_audit_20261108.json`。

这些 annotation 在 Label Studio 中已显示为完成，但其中 1,703 条来自未人工审核的来源预标注。它们不能直接作为人工真值、V0 READY 数据、OCR 真值或分组划分依据；后续仍需视觉框审核、OCR 文字核对、group_id 分组和 train/val/locked_test 隔离检查。

2026-11-08：已生成完整自动候选工作包 `data/review/dateloop_v0_auto_candidate/`，包含 1,767 张、1,977 框和 OCR 来源转录，train/val/locked_test 临时映射为 870/232/665。它仅供 B 做加载和预实验，不是正式 V0。新增空 candidate_pool 说明，当前未收集到额外真实未标注图片。

候选工作包验收（2026-11-08）：manifest SHA-256 `ac1f2e3ebd3b9482cfd159c0598b6bde45efa4fa108f6c847bffad99c0fa8bbd`；train/val/locked_test 为 870/232/665；YOLO 框 1,977、OCR 标签 1,977，路径检查错误数 0。候选包的精确字节重复和 dHash<=3 候选均为 0，但这不是同商品分组证明。详见 `data/review/dateloop_v0_auto_candidate/candidate_leakage_audit.json`。

训练前置检查（2026-11-08）：`scripts/check_training_preflight.py` 对 YOLO `data.yaml`、三划分图片/标签、OCR 列表、跨划分不重叠及 OCR-to-sample 追溯检查均为 0 issues；报告 `data/review/dateloop_v0_auto_candidate/training_preflight.json` 明确仍是 provisional。

人工复核队列已按每批最多 100 条拆分到 `data/review/manual_review_batches/`，索引为 `index.json`；队列生成不改变任何 review_status，接受状态仍以原始复核 CSV 为准。

## 2026-11-11 交付巡检

本地复核表仍为：OCR 75/1,977 条已确认，1,977 个检测框待视觉验收，19/1,767 张图片有暂定组、正式冻结为 0。联调 ZIP 的 SHA-256 与校验文件一致；候选包的本地交付、训练前置和锁定集核对报告均为 0 个问题，仍标记为临时候选。`data/manifests/` 未见正式冻结清单。

本次无法读取 GitHub：连接器不可用，`gh` 报告现有登录失效且无法连接 API。上次核实的状态为 PR #6 开放、CI 通过，Issue #5 等待 C 确认可供 A 上传、B 读取的组内共享位置。本次未核实远端是否有新回复。恢复访问后先查看 Issue #5 和 PR #6；如共享位置已确认，再交接联调 ZIP 并让 B 核验读取和哈希。

后续已恢复 GitHub 读取。PR #6 当前提交的 CI 通过，Issue #5 仍在等组内共享位置。A 已提交 [PR #7](https://github.com/DakerDack/dateloop/pull/7) 并请求 B、C 审查。它将逐图检测框复核绑定到 Label Studio 标注 ID 和导出结果的 SHA-256，修订标注会使对应旧记录失效。回归测试通过。

从完整导出生成了本地 `data/review/detection_review.csv`，1,767 行均为待复核。全量预检报告在 `data/review/review_readiness_20261111.json`，检测审核通过 0 张，分组待确认 1,767 张，OCR 待确认 1,902 条。复核时依据原图确认全部日期框，修正后重新导出，再按 [操作说明](data-review-readiness.md) 更新逐图复核记录。

已提交 [PR #8](https://github.com/DakerDack/dateloop/pull/8) 处理检测框更新后的 OCR 裁剪血缘。从当前完整导出重新裁剪 1,977 张，全部可读且与新清单的 SHA-256 相符。75 条既有确认文字逐字沿用，其对应裁剪与原记录像素一致。其余 1,902 条待审。新表及摘要在 `data/review/ocr_from_ls_20261111/`，包含标注 ID、区域 ID、裁剪坐标和哈希。框修订后，用最新导出再按 [OCR 刷新说明](refresh-ocr-review.md) 生成复核表。

已提交 [PR #9](https://github.com/DakerDack/dateloop/pull/9)，提供分组划分和锁定成员检查。工具在全部分组确认后按 A/B 确认的比例分配整组，输出统一的 train/val/locked_test 归属和成员哈希。后续版本可加载已确认的旧计划，保留锁定测试成员及图片哈希。用当前真实表运行时，工具报告 1,767 张待确认，未生成划分。六项本地数据测试通过。组确认后按 [划分说明](plan-group-splits.md) 生成名单，再与最终标注及对象 URI 一起做正式校验。

已推送 [草稿 PR #10](https://github.com/DakerDack/dateloop/pull/10)，串联已确认分组、日期框和 OCR 复核，生成 YOLO/PaddleOCR 目录、本地清单及锁定测试成员的图像与标注哈希。八项本地数据测试通过，覆盖训练文件生成、OCR 裁剪像素一致性和锁定测试标注保护。真实数据因 1,767 张待确认分组而未生成 V0。PR #10 依赖 #7、#8、#9，运行方式见 [交付包说明](build-reviewed-dataset.md)。

2026-11-11 补查原 train/evaluation 的 20,773 对筛查候选。局部特征对齐筛出 35 对，逐对检查后将 4 对、8 张图加入暂定组，其中 2 对原图商品条码一致。另有 10 对疑似同场景待查。当前为 27 张有暂定分组，1,740 张未分组，正式确认仍为 0。将暂定分组表与旧工作划分对账后，发现 5 个暂定组横跨旧 `locked_test`，另有 2 个跨 train/val。旧工作包限定为加载和格式检查。详细证据及对照图在 `data/review/cross_split_visual_20261111/`，待人工确认后按整组重新划分。含样本编号的 GitHub 评论未获自动审批，证据仅保存在本地。

2026-11-14 已落实 B 的两项审查意见。PR #7 要求检测框审核记录含责任人及带时区的时间，原 1,767 条待审记录已补齐空列。草稿 PR #10 要求用上一版冻结时独立保存的 SHA-256 校验旧锁定清单。9 项本地测试通过。全量预检仍显示 1,767 张检测待审、1,767 张分组待确认、1,902 条 OCR 待审。

64 张联调 ZIP 已重新核对 SHA-256。[已回复 Issue #5](https://github.com/DakerDack/dateloop/issues/5#issuecomment-6859757792)，请 C 或 B 提供 A 可上传、B 可读取的组内位置。位置确认后 A 上传，B 复算哈希并验证真实数据读取。V0 正式交付另需人工复核、按组冻结及对象读取验证。

恢复推进后，B 已复审确认 [PR #7](https://github.com/DakerDack/dateloop/pull/7#pullrequestreview-5907661127) 和 [PR #10](https://github.com/DakerDack/dateloop/pull/10#pullrequestreview-5897695467) 的两处修复，PR 仍待合入。Issue #5 尚未提供组内共享位置。首批 64 张的 75 个检测框已生成带整图和原框边缘放大图的复核材料，助手完成初筛并记录 8 张优先核对项，见 [首批检测框复核](../data/review/batch64_box_review/README.md)。人工复核表未因初筛而改变。优先确认异常项及日期重复写法，随后逐图记录审核人、时间和对应标注结果。

已用原像素放大图复核首批 8 个疑点，保存 1 处检测框调整建议和待核对的 OCR 裁剪。重复印刷的日期和时刻前点号应使用统一规则，已在 [Issue #5](https://github.com/DakerDack/dateloop/issues/5#issuecomment-6894479207) 请 B/C 确认。下一批已对照 30 张图的 37 条 OCR 裁剪，保存两条空格与日期边界疑点供人工核对。原标注和人工确认计数保持原样。

为 G2 纯人工与预标注耗时/漏标对照，已生成 `data/review/g2_annotation_trial/` 的四个导入任务包、独立参考任务包和排除名单。用工作 train 的 24 张图形成 48 次分配，验证每位标注员的每个模式均有 6 张单框、6 张多框。同图在两人之间分别采用两种模式。真实任务留在本地，脚本与 [操作说明](annotation-efficiency-trial.md) 提交到 [PR #11](https://github.com/DakerDack/dateloop/pull/11)。尚待运行两位标注员的计时会话及独立参考审核。最终划分前须将试跑照片和关联组排除在 val 与 locked_test 之外。

## 2026-11-15 下游交付阻塞复查

- B 的真实加载联调包已经备好，SHA-256 与 Issue #5 中 B 确认的值一致。未查到 A 可上传、B 可读取的组内位置。B/C 提供对象前缀或共享目录后，A 上传，B 复核哈希并执行读取验证。见 [B 的联调交接说明](https://github.com/DakerDack/dateloop/issues/5#issuecomment-6766966195)。
- B 正式 V0 训练、C 正式数据契约冻结都需要 A 的冻结数据及锁定测试清单。检测通过 0/1,767 张，OCR 已确认 75/1,977 条，分组正式确认 0/1,767 张。C 的接口可继续联调，真实模型部署验收还需要 B 的权重和验证指标。见 [Issue #5](https://github.com/DakerDack/dateloop/issues/5) 和 [PR #6](https://github.com/DakerDack/dateloop/pull/6)。
- 补扫 1,767 张照片的商品条码，401 张可读到有效条码。六对匹配条码跨旧划分，其中两对已在暂定分组。逐对对照其余四对的商品与包装后，将八张照片加入四个暂定组。现有 35 张有暂定组，旧划分中 11 个暂定组跨划分，其中 7 个跨 locked_test。条码无法覆盖无可读条码的照片，仍须继续核对同商品和同场景关联。证据见 [本地条码扫描](../data/review/cross_split_visual_20261111/barcode_findings.json)。
- G2 的 [PR #11](https://github.com/DakerDack/dateloop/pull/11) 已包含计时和漏标统计。用更新后的分组重跑抽样，四个导入包、独立参考包、分配表和试跑排除名单均字节一致，已刷新分组输入哈希。[PR #9](https://github.com/DakerDack/dateloop/pull/9) 新增 `--train-only-ids`，将试跑图片及其已确认组保留在训练集，旧 val 或 locked_test 组冲突时停止。13 项本地测试通过，真实分组未完成，正式划分尚未生成。
- [PR #12](https://github.com/DakerDack/dateloop/pull/12) 向 C 的集成分支提交公开数据预标注来源字段。原始归档哈希、包内标注文件哈希和记录键可追溯到 Products-Real 的两个来源标注文件。[本地来源对照表](../data/review/source_preannotation_provenance_20261115.json) 覆盖 1,767 条现有导出标注及其预标注父记录。来源登记不改变人工复核进度。已通过本地契约样例、JSON Schema/Pydantic 来源分支及 strict 锁定测试示例校验。[CI](https://github.com/DakerDack/dateloop/actions/runs/43719949008) 的契约、API、适配器测试及示例清单校验均通过，待 C 审查后接入正式导出。
- [B 确认了重复日期与时间尾点的复核口径](https://github.com/DakerDack/dateloop/issues/5#issuecomment-6895027710)。[PR #13](https://github.com/DakerDack/dateloop/pull/13) 提交了 [操作说明](v0-date-label-review.md) 和 OCR 字典校验命令。用 B 训练分支固定的 PaddleOCR 字典复核，75 条已确认文字与 1,977 条来源转录全部通过字符及长度检查，14 项本地数据测试通过。来源转录的校验结果只作为审查线索。首批两张照片中的四处字典外日期已登记为待扩展，另外两张原图的框与转录均已排除时刻尾点。实际 V0 字典及归一化规则仍待 B 配置确认，标签配置版本待 C 确认。见 [字典检查](../data/review/ocr_dictionary_audit_20261115.json) 和 [原图复查](../data/review/batch64_box_review/README.md)。
- [草稿 PR #14](https://github.com/DakerDack/dateloop/pull/14) 基于 #10 增加正式发布材料的导出。只有已通过框、OCR、分组和裁剪检查的构建才允许生成平台标注、canonical manifest、锁定测试清单及 DatasetVersion 草稿。初版和后续版本的三划分合成样例均通过 #6 strict 校验，15 项本地数据测试通过。来源脚本逐条比较 Label Studio 绑定预测与原导入结果，并对照原 ZIP 审计哈希，复算 [1,767 条来源关联](../data/review/source_preannotation_provenance_verified_20261115.json)。真实数据尚未完成复核，仍待组内确认平台 ID、对象前缀及标签版本，随后由 B 实际读取两个训练入口并与 C 验证发布。详细步骤见 [发布说明](build-reviewed-dataset.md)。
- 逐对核对 13 个跨旧划分的场景候选。货架陈列、固定背景和拍摄角度的证据支持 10 对关联，合成 6 个暂定组、16 张照片；另三对保留待补证据。当前共有 51 张暂定分组，旧划分发现 17 个暂定组跨划分，其中 13 个横跨旧 `locked_test`。已用新分组复跑 G2 抽样，7 份分配相关文件字节相同，更新分组输入哈希。见 [场景复查与对照图索引](../data/review/cross_split_visual_20261111/scene_review_20261115.csv)。
- 另对照 30 张原图和 35 个现有裁剪。首要复核一处来源年份错误和一处疑似漏标生产日期，另有两条分隔符或空格候选。更正建议绑定当前导出哈希，待人工确认。见 [原图和候选更正](../data/review/batch95_124_visual_triage/README.md)。

## 2026-11-16 检测框优先复核批次

[PR #15](https://github.com/DakerDack/dateloop/pull/15) 提供按当前 Label Studio 导出生成离线复核页及验证回传 CSV 的功能。组内 [首批 12 张复核页](../data/review/detection_priority_batch/index.html) 把前期发现的框边界、疑似漏框及文字疑点放在一起。已检查实际图片路径，执行确认、撤销、导航和 CSV 下载的 JavaScript 测试，并通过 17 项本地数据测试。端口探测因沙箱限制未验证 Label Studio 跳转，真实浏览器的显示效果待实际使用确认。由复核人在页面逐图确认并下载 CSV 后，再按标注 ID、结果哈希与复核时间合并。正式复核计数保持为检测框 0/1,767、OCR 75/1,977、分组 0/1,767。

B 对 [PR #9](https://github.com/DakerDack/dateloop/pull/9) 的复审要求已落实。延续旧划分须提供冻结时独立存档的计划文件 SHA-256，首次生成时输出完整文件哈希。通过命令行验证了正常延续、漏传哈希及计划字节变更的拒绝逻辑；负例覆盖两组对换并同步重算内嵌锁定哈希。18 项本地测试通过。真实分组表仍有 1,767 张待确认，命令停止且未生成正式划分。

[PR #13](https://github.com/DakerDack/dateloop/pull/13) 按 B 的阶段性确认标明现有字典为暂定基线，正式训练前使用 B 的实际解析配置和字典复跑审计。OCR 原文精确匹配与 CER 按原文评价，日期语义归一化使用另行约定的版本。仍待 C 确认标签配置版本。

同一来源目录内，检查 6,247 个相似或相邻候选，逐图核对评分靠前的 33 对。26 对有同商品或同场景依据，新增 23 个暂定组并扩展 1 个旧组，暂定分组图片从 51 张增至 99 张。旧工作划分新增 9 个跨 train/val 的暂定组，共 26 个跨划分，其中 13 个跨旧锁定测试集。同轮发现一条明确 OCR 转录偏差，以及两张图存在第二件包装的标注范围疑点。证据见 [原图复查](../data/review/cross_split_visual_20261111/within_source_review_20261116.md)。

补齐 C 要求的 13 类反馈到复核操作的映射，并用 #6 契约枚举逐项核对。读取本地 Label Studio 项目 1 的配置，确认对应现有 `date_region` 单类项目。18 项本地测试通过。已向 C 提供控件映射、发布草稿采用的对象路径规则与 `annotation_sha256` 口径，可独立核对接口。C 的实际项目 ID、标签配置版本和组内对象位置仍待确认。见 [PR #13](https://github.com/DakerDack/dateloop/pull/13) 和 [交接回复](https://github.com/DakerDack/dateloop/issues/5#issuecomment-6905051008)。

当前卡点分别为 B 的真实图片联调缺少组内接收位置和读取验证，B 的正式 V0 训练及 C 的正式契约冻结缺少 A 的审核冻结数据。C 的真实模型部署另需 B 的权重和验证指标。本地复核记录仍为检测 0/1,767、OCR 75/1,977、分组 0/1,767。新发现的 99 张暂定组只用于引导复核。

复扫 1,767 张原图，10 组重复条码中有 8 组已在同一暂定组。逐图核对其余两对后，新增 2 个暂定组、4 张照片，累计 103 张暂定分组。旧工作划分仍有 26 个跨划分组，其中 13 个涉及旧测试集。已整理 [14 组、33 张原图的复核页](../data/review/locked_test_group_review_20261116/index.html)，包含这 13 组及一对同在旧测试集的同条码包装。复查时还发现 `train_img_00575` 首个裁剪上的年份与来源转录不一致，已登记原图和裁剪供复核。G2 重新抽样后的 7 个分配文件与现有文件字节一致，已更新分组输入哈希。见 [条码复查](../data/review/cross_split_visual_20261111/within_split_barcode_review_20261116.md)。

[PR #14](https://github.com/DakerDack/dateloop/pull/14) 已增加真实对象读取校验入口。正式构建输出 `upload_inventory.json`，逐文件绑定 manifest、平台标注、YOLO 训练文件和 OCR 文件的字节 SHA-256。读取脚本使用组内 MinIO 连接逐项获取对象并输出核验结果。三划分样例覆盖完整读取、OCR 文本变更和 YOLO 配置缺失，18 项本地测试通过。真实结果待对象上传后复验，B 仍需验证实际训练入口。[交接更新](https://github.com/DakerDack/dateloop/pull/14#issuecomment-6905266469)

G2 已导入本机 Label Studio 项目 2–6。24 张原图形成 48 个配对标注任务及 24 个独立参考任务，保留 24 条辅助组预测。通过应用接口逐项检查了 72 个任务的图像字节与任务数据，3 个试跑账号分别只能查看本组项目。现有主项目仍有 1,767 个任务及原记录。启动日志显示服务绑定 `127.0.0.1:8080`，本轮外部连通检查未能验证实际浏览器访问。角色账号需由实际参与人启用，项目中暂无人工提交。试跑结束使用 [本机试跑包](../data/review/g2_annotation_trial_studio/README.md) 和五份实际导出统计。 [PR #11 更新](https://github.com/DakerDack/dateloop/pull/11#issuecomment-6905445238)

对第 125–154 张原图和 33 个来源框完成目视初筛。第 151 张的 `MAY 2022` 与实印 `May 2022` 不一致，第 136、139 张各有日期间距待核对。已将三项建议绑定导出和裁剪哈希，并与另外三处先前发现的数字偏差放在同一复核页。正式 OCR 确认进度仍为 75/1,977。 [原图与优先复核](../data/review/batch125_154_visual_triage/README.md)

B 在 [PR #9 增量复审](https://github.com/DakerDack/dateloop/pull/9#pullrequestreview-5914343339) 确认旧划分文件可自洽改写的问题已修复。首次正式冻结仍须由 A 将原始计划文件及其 SHA-256 独立存入团队冻结记录。试跑样本及其关联组继续仅放 train。

对 108 条包含英文月份的来源裁剪逐条检查，提出 23 条待确认更正，其中空格 15 条、大小写 6 条、年份与分隔符各 1 条。已有一条在上一批记录，本轮新增 22 条。另有 7 条留待放大判定。两条既有人工确认的无空格转录与原图一致。新候选绑定原标注结果及裁剪 SHA-256，待复核人员提交后合入。 [裁剪和回填表](../data/review/month_text_review_20261116/README.md)

[PR #8](https://github.com/DakerDack/dateloop/pull/8) 已接通分批 OCR 确认回填。新表逐条对照导出、标注 ID、结果哈希及裁剪实际字节，并保留原文、复核人与审核时间。现有 23 行待审回填表全空时实测未生成新的确认表。19 项本地测试通过，包含失效框、变更裁剪和不完整复核记录的拒绝用例。 [推送说明](https://github.com/DakerDack/dateloop/pull/8#issuecomment-6913379746)

正式发布入口引用的检测复核、OCR 裁剪与分组模块原先分散在 #7、#8、#9 的独立分支。现以 C 的集成分支为底建立 [草稿 PR #16](https://github.com/DakerDack/dateloop/pull/16)，纳入 #7–#15 的既有贡献，并将数据测试加入 CI。按远端文件哈希组装的本地环境通过打包入口启动、19 项数据测试与三划分示例 strict 校验。GitHub 的推送和 PR CI 均通过，覆盖契约、API、19 项数据测试和示例清单。[PR CI](https://github.com/DakerDack/dateloop/actions/runs/43847968658)

已把人工排除记录接入 [PR #16](https://github.com/DakerDack/dateloop/pull/16) 的复核、OCR 刷新、分组、来源追溯和打包流程。保留原图及任务，记录审核人、时间及排除原因，打包核对记录和划分计划一致。回归验证排除无法辨认照片、保留 G2 关联组训练归属、拒绝改动排除理由及移除旧锁定成员。20 项本地测试及 GitHub CI 均通过。真实分组仍有 1,767 张待确认，未生成正式划分。 [CI](https://github.com/DakerDack/dateloop/actions/runs/43850920889)

## 2026-11-16 进度阻塞审计

本轮按成员 A 的 schedule 增加了“检查 A 的未完成进度是否阻塞其他成员或整个大作业”的固定检查项。当前证据显示，确有下游阻塞，但原因分为 A 的数据验收未完成和共同协作前置条件两类：

| 里程碑 | 当前证据 | 是否因 A 的未完成交付受阻 | 最短解阻动作 |
|---|---|---|---|
| B 真实数据联调 | 64 张联调包已校验，未有 A 可上传且 B 可读取的真实共享位置 | 共同依赖，A 可上传但缺接收位置 | C/B 提供对象前缀或组内共享目录，A 上传，B 复算 SHA-256 并读取 |
| B 正式 V0 训练 | 检测确认 0/1,767，分组确认 0/1,767，OCR 确认 75/1,977 | 是，A 的人工冻结数据尚未交付 | 逐图确认日期框、冻结 group_id，再刷新 OCR 并生成正式三划分 |
| C 正式数据契约冻结 | 真实平台 ID、对象前缀和标签配置版本未确认 | 共同依赖，不能由 A 猜测 | C 提供真实配置，A 以同一版本生成发布清单 |
| V1 候选池 | `pool/pool.jsonl` 为空，未发现额外授权的真实未标注图片 | 不是当前 V0 阻塞项，且没有可合法补入的来源 | V0 启动后由 B/C 提供真实候选来源或路径 |

本地 CSV 的当前计数为：检测 0/1,767 已确认，分组 0/1,767 已正式确认（103 张仅为 provisional），OCR 75/1,977 已确认。自动候选、来源转录和视觉初筛只能作为复核线索，不能替代人工真值。能够直接推进的脚本、测试、复核页、数据血缘和 PR #16 集成已完成并通过 20 项本地测试及 GitHub CI；剩余阻塞需要人工确认或 B/C 提供真实外部条件。

本轮新增只读审计脚本 `scripts/audit_a_downstream_blockers.py`，输出 `data/review/a_downstream_blocker_audit_20261116.json`。它会在每次巡检中重算上述计数，标出受影响里程碑、负责人和下一动作，不会改写任何 review CSV，也不会把 source prediction 或 provisional 分组提升为真值。该审计及数据测试共 25 项均通过。

为减少人工复核的启动成本，已生成 `data/review/detection_batch_001_20261116/index.html`，包含 100 张尚未确认的检测图片。它是 `queue_only` 复核队列，完成后必须由真实审核人填写带时区的审核信息，再用合并脚本写回复核表。

修复了 `scripts/start_label_studio.ps1` 的中文用户目录乱码问题，并关闭离线启动时的版本检查、遥测和 Sentry 外联。Label Studio 已成功绑定 `127.0.0.1:8080`；当前环境对本地套接字请求有限制，因此仅能以启动日志确认服务，浏览器访问仍需在用户侧确认。

已更新 `data/review/A_requirements_audit_20261116.json`。本地 handoff 验证报告 `data/review/dateloop_v0_auto_candidate/local_handoff_validation_20261116.json` 通过，覆盖 1,767 个样本、1,977 个框和 1,977 条 OCR 条目；报告仍明确标记为 provisional，不能替代人工验收和正式冻结。

直接读取 Label Studio SQLite 后生成 `data/review/label_studio_truth_audit_20261116.json`：主项目有 1,767 个任务、1,767 个 `source-unreviewed` prediction 和 1,767 个带 prediction 的 completion，没有不带 prediction 的人工 annotation 行。该证据确认当前数据库导入正常，但不能作为人工真值或完成验收的依据。

对同源候选中剩余 7 对待补证据样本完成了辅助视觉复查，记录在 `data/review/cross_split_visual_20261111/pending_pair_review_20261117.csv`。当前均建议保持分离，理由包括口味、规格或条码不同；记录明确标注为非人工真值，正式 group_id 仍需人工确认。

已生成 `data/review/ocr_batch_001_20261117/index.html`，包含 100 条尚未确认的 OCR 裁剪。页面要求逐条看图、勾选确认并填写复核人和带时区时间，才会导出供 `scripts/merge_ocr_reviews.py` 校验的 batch CSV；来源转录不会自动写入确认字段。

2026-11-17 复跑 `scripts/audit_a_downstream_blockers.py` 和 `scripts/audit_label_studio_truth.py`，最新报告分别为 `data/review/a_downstream_blocker_audit_20261117.json` 和 `data/review/label_studio_truth_audit_20261117.json`；计数无变化，人工真值仍未增加。

复核页面已由本地只读 HTTP 服务绑定 `127.0.0.1:8765`，入口分别是 `data/review/detection_batch_001_20261116/index.html` 和 `data/review/ocr_batch_001_20261117/index.html`。服务只读取工作区文件，人工导出的 CSV 仍需经过现有校验脚本后才能合并。

最新 `data/review/review_readiness_20261117.json` 仍为 `ready=false`：检测 0/1,767 已确认，分组 1,767 条待确认，OCR 1,902 条待确认。该报告只反映覆盖率，不把自动预测、来源转录或 provisional 分组视为人工真值。

已生成只读总入口 `data/review/index.html`，可从 `http://127.0.0.1:8765/data/review/index.html` 访问检测、OCR、Label Studio 和审计报告。

DateLoop A 组自动巡检已调整为每 10 分钟运行，内容包含 PR、Issue、本地审计、Label Studio 真值来源和下游阻塞检查。

已生成当前日期的要求审计 `data/review/A_requirements_audit_20261117.json`，复核总入口已更新为引用该文件。

新增 `scripts/validate_review_queues.py` 对检测框和 OCR 首批复核队列做只读检查，当前 100 张检测和 100 条 OCR 均通过队列完整性校验，报告为 `data/review/review_queue_validation_20261117.json`。

