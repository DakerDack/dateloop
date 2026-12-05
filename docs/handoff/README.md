# G4 GitHub-first evidence handoff (A / B / C)

DateLoop 仓库为 **private**。在现有成员访问权限内，G4 阶段默认使用 GitHub 分支/PR/仓库内版本化文件交接小型证据，**不再为了 JSON、SHA 回执、验收摘要反复由用户手工转发 ZIP**。

## 最简操作

1. **证据文件**：各组直接将无凭据、可共享的 `*.json`、`*.sha256`、测试日志摘要、版本/验收回执提交到 `docs/handoff/<milestone>/` 或 `docs/evidence/`，在原 PR 评论给出精确 commit + path 链接。不要只贴一句 PASS；记录输入 SHA、实际命令/范围、结果与仍未通过的门禁。
2. **原始报告优先**：若下游脚本需要原始 JSON 的特定字段，直接提交**实际运行的、经过安全检查的原始 verifier JSON**；不要让下游从评论摘要重新拼造报告。以后新增证据请明确是 `raw`、`derived` 或 `summary`，保留来源 SHA。不得覆盖历史验收件或补造旧时间戳。
3. **PR 协作**：A 的 V1 数据冻结在 PR #19，C 的模型 API/实际回滚/反馈联调在 PR #6，G4 跨组收尾在 Issue #20。各组在对应线程评论新文件路径与“现在由谁操作”，不用重新安排私下文件转发。
4. **例外很少**：账号/令牌、`.env`、私密链接、个人数据、许可证不允许入库的原始图像/标注，以及大型二进制权重不提交普通 Git 仓库。模型权重已在 C 本地接收并真实加载；不为简化 JSON 交接而重新上传约 98 MB staging 权重。确需共享较大合法二进制时，经组内确认可考虑 Git LFS / 访问受控对象存储，并保留 SHA。
5. **验收权限不变**：记录入 GitHub 不自动表示 A 正式冻结、C Gate2 原始验收、ModelVersion 注册、active admission、切换或外部生产部署通过。locked_test 按既定授权继续封存。

## 当前可直接消费的 B 证据

- [B V1 Active 原始训练血缘哈希关联技术签收](./v1-active/B_training_binding_ACCEPTED_20261205.json)
- 数据集草稿 `ds_01M85SK7S187B6B4PNNRJG722S`，父 V0 `ds_01M7Z8YXMFND3K9ZVA0MRFZ4F8`。
- B 核验：4,987/4,987 条路径/大小/SHA 索引一致，其中 4,962 个继承条目为封存索引比对，25 个 Active 新增文件实际字节重算哈希 25/25；Random 0；无 locked_test 对象读取。
- **A 下一步**：复核 GitHub JSON 及引用的原始哈希，结合 C 实际 strict verifier JSON、独立发布授权执行 `finalize_v1_active_release.py --training-binding <此文件本地路径>`，成功后发布 `frozen=true` DatasetVersion 和 SHA，并把真实回执入库。
- **C 下一步**：可并行推进真实 API/反馈闭环；在 A 正式冻结后按注册前清单复核。任何正式 model register/switch 仍待独立审查、许可。

## 可验证性说明

本 PR 里的 B JSON 是**对 B 既有私密验收回执的 GitHub 友好规范化副本**，并非声称其 Git blob SHA 与原始 JSON 的字节 SHA 相同。JSON 明列原始 B 回执 SHA 及 A/B 原始输入 SHA，供比对。若下游需以原始字节 SHA 为唯一审计凭据，应在同一仓库补交经检查的原始文件，不能把规范化副本当成旧原件。
