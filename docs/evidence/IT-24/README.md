# IT-24 V0 正式数据集 Gate 2 验收

- 日期：2026-11-22
- 环境：本机 + 共享 MinIO（HTTPS，只读校验）
- 输入：A 通过私密渠道交付的 Gate 2 交接包（raw IDs/URIs/hashes 不进入仓库）
- 结论：**Gate 2 PASS**

## 验收结果

| 检查 | 结果 |
| --- | --- |
| 交接包内两份 inventory 的 SHA-256 | 与交接说明一致 |
| 远端 manifest 原始文件 SHA-256 | 与交接说明一致 |
| 远端 locked_test_list 原始文件 SHA-256 | 与交接说明一致 |
| `validate_manifest.py --locked-test-strict --check-objects` | `OK manifest (1767 rows)` |
| 逐对象真实 GET + 字节数 + SHA-256 | **7,289 / 7,289 通过，0 错误**（合计 696,189,207 bytes） |
| Manifest 行数 / split | 1,767；train 1,413、val 177、locked_test 177 |
| Locked-test 名单 | 177 条，严格模式通过 |
| Manifest `image_sha256` 与对象清单 | 1,767 / 1,767 一致 |
| Annotation 核心字段 canonical SHA-256 | 1,767 / 1,767 与 manifest 一致 |
| publication inventory（7,284）与 full inventory（7,289）共有对象 | 哈希全部一致 |

## 方法

1. 将私密交接包解压到仓库外的新目录，先校验成员文件哈希。
2. 用 C 的授权账号通过 HTTPS 读取远端 `manifest.json` 与 `locked_test_list.json`，核对原始文件 SHA-256。
3. 运行 `scripts/validate_manifest.py ... --locked-test-strict --check-objects`（schema、唯一性、group 不跨 split、锁定名单、对象存在性）。
4. 只读遍历 full inventory：对 7,289 个对象逐个 GET，流式计算字节数与 SHA-256；annotation 文件额外按契约核心字段重算 `annotation_sha256`。
5. 交叉核对 manifest 行与对象清单、publication/full 两份 inventory。

## 边界

- 本证据只代表 **Gate 2 数据发布验收**通过，不代表模型已训练、已准入或可部署。
- B 的 Gate 1 训练输入核验、正式 V0 训练、admission 与切换/回滚仍按各自门禁独立执行。
- 本目录不包含 dataset_id、对象 URI、完整哈希、凭据或原始数据；这些仅保留在私密交接与 C 本地记录中。
