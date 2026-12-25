# A 封存测试元数据交接（2026-12-24 22:19 后）

状态：**A 元数据只读核验 PASS；final-test 数据未解封、未运行；实际访问授权待单独确认；B/C 专用 E2E runner 和访问审计门禁待核验。** 本页只含脱敏聚合与不可变摘要，并非访问授权、下载路径或最终测试回执。A 本轮没有读取任何 locked_test 图片、标注、裁剪或对象内容。

## 1. 权威冻结身份

来自 A 本机 2026-12-04 补签的 frozen DatasetVersion、A 发布记录和 C 独立验收；补签是基于原冻结草稿（不是声称找回原签发文件），C 对其作父版绑定验收。

| 字段 | 实际值 |
|---|---|
| DatasetVersion / alias | `ds_01M7Z8YXMFND3K9ZVA0MRFZ4F8` / `dateloop-v0-formal-20261121` |
| frozen / parent | true / null |
| DatasetVersion SHA-256 | `37bace073cae1f1d78567cf74abd2f017bccd8e9f011fda944f9a80a3736747a` |
| 完整 frozen manifest 文件 SHA-256 | `0c164ca989a7ea437145dc7833d64154545c4d8b89d375c38cf81c4472b52602` |
| frozen locked_test list 文件 SHA-256 | `0d1eb050b299376e565fe8a93140dbe8ade01453708119fe001e598778168189` |
| split policy | `group-aware-8-1-1-v1` |
| V0 全量 | 1,767 图 |
| train | 1,413 图，1,357 distinct groups，1,591 OCR 路径 |
| val | 177 图，177 distinct groups，191 OCR 路径 |
| locked_test | 177 图、177 distinct groups，195 OCR 路径（由正式本机 handoff manifest 统计路径条目，未打开 GT/裁剪；运行器须核对预期 GT 数） |
| candidate_pool | 0 |

A 在冻结版本的本地 publication metadata 上重新计算 manifest/list 文件 SHA，均与补签 DatasetVersion、A 原冻结记录一致；DatasetVersion 文件 SHA 与 C 接受值相同。manifest 与 list 的 dataset_id 一致，list 177/177 unique sample IDs，全部 image_sha256 / annotation_sha256 / group_id metadata 对应，缺失与不匹配均为 0，跨 train/val/locked_test 的 group_id 冲突 0。本轮校验只读取本地 JSON 元数据并计算摘要/聚合，不输出明细或 URI。

证据：A 原 [分组与冻结审计](https://github.com/DakerDack/dateloop/issues/5#issuecomment-7045508768)，C 原 [Gate 2（历史发布完整性验证）](https://github.com/DakerDack/dateloop/issues/5#issuecomment-7076167301)，B 已独立 [复核 V0 manifest 文件 SHA](https://github.com/DakerDack/dateloop/issues/5#issuecomment-7095324857)，A [V1 正式冻结回执](https://github.com/DakerDack/dateloop/blob/main/docs/handoff/v1-active/A_formal_freeze_20261207/freeze_receipt.json) 中 parent_version/manifest/lock 三个 SHA 与本轮一致。C 本地签收记录 V0 supplemental acceptance accepted=true，ZIP/SHA256SUMS 3/3 OK，manifest/lock/inventory linkage 和 frozen=true 验收通过。历史 C Gate2 含存储完整性读取；不能把它与 B 的正式模型评估 read count 混作“全历史对象读取 0”。A 本轮样本对象读取=0；B 当前模型测试 preflight 未启动，以 B/C 实际审计为准。

## 2. 最终测试受控交接门禁（尚未授权）

B 已冻结 V1 Active 唯一候选并 [报告 fail-closed](https://github.com/DakerDack/dateloop/issues/28#issuecomment-8035733350)，现有 VAL evaluator 不得直接换 test 路径。A 侧冻结数据身份已可供核对。要解除最终测试前置，必须同时满足：

1. B/C 确认专用 locked-test runner，使用合成或非锁定数据做 smoke，固定原 E2E pipeline、匹配/阈值/裁剪协议；并验证读取计数/审计、一次性执行门禁和错误 fail-closed。候选仍为唯一 V1 Active，不训练、不换权重、不调参。
2. B/C 提供专用 runner commit + 文件 SHA、固定候选完整权重和 metadata SHA、固定配置/环境、冻结数据元数据 SHA，确认初始正式测试访问计数 0。锁定快照/受控包应另有授权回执，不能等同已存在的 V0 Gate1 train/val snapshot。
3. A 本人另行明确批准**一次性**访问于上述不可变候选与 runner 的专用受控执行；确认之前不开放、传输、读取锁定对象，不下发访问令牌。正式授权文件尚未签发。C/B 以已有私密受控通道实施最小范围/只读授权，使用项目约定方式，不把对象、访问地址、逐样本明细或凭据发到 GitHub。若原受控通道不可用，先报告阻塞，不用其他路径绕开。
4. 仅门禁全部 PASS 后，执行唯一一次完整检测→预测框裁剪→OCR→汇总；运行保存原始预测/日志/访问记录在受控私有环境。核对 177 图/177 组及冻结摘要（195 仅为待核验 GT 路径计数）；如缺项或运行中失败则记录并停止，不擅自重跑。仅提交脱敏指标、工件 SHA 和审计回执，不能用测试结果回调参数。

本次交接状态：`metadata_verified=true`，`locked_test_sample_objects_opened_by_A_this_check=0`，`final_test_access_authorized_by_A=false`（尚无本次授权回执），`final_test_run=false`。B/C 请返回第 1–2 项安全验证证据，再由 A 确认最终访问回执。