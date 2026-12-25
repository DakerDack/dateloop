# 系统设计、验收与演示证据素材

## 1. 系统组成与边界

DateLoop 的业务流程为：包装图片上传 → 日期区域检测 → OCR → 日期解析 → 用户反馈 → 异步回流 Label Studio → 人工复核 → 数据集版本发布 → YOLO/PaddleOCR 训练与验证 → 模型注册/准入 → active 切换/回滚。

主要组件：
- FastAPI：预测、快照、反馈、统计、数据发布、模型注册、部署切换与回滚。
- Gradio：上传图片、展示检测框/OCR/日期解析、反馈表单、统计与部署管理界面。
- PostgreSQL：业务对象、反馈状态、幂等键、部署状态与审计。
- MinIO：原图、不可变预测快照、manifest 和模型产物。
- Worker：异步领取有误反馈，调用 Label Studio 公共 REST API，支持去重/重试。
- Label Studio：外部标注与复核平台；系统通过 API 交互，不直接改其数据库。
- YOLO + PaddleOCR：日期区域检测与字符识别。

系统架构、时序和状态机的 Mermaid 源码：
- ../architecture/closed_loop.md
- ../report/figures/closed_loop.mmd
- ../report/figures/feedback_flow.mmd
- ../report/figures/switch_rollback.mmd
- ../demo/runbook.md

## 2. 关键工程设计证据

- 不可变预测快照：反馈引用当时 snapshot_id，模型切换后仍能还原反馈所对应的原始预测。
- 反馈二分：正确反馈 status=confirmed，不创建无意义的 Label Studio 任务；有误反馈进入 worker 队列。
- 幂等与去重：请求级 Idempotency-Key、跨用户 dedup_key 分离；重复反馈聚合 report_count，不重复创建任务。
- Worker：异步处理 pending/failed，使用 PostgreSQL 锁避免重复领取，失败可退避重试。
- 版本血缘：dataset_id、config_hash、git_commit、weights_sha256、评估脚本 commit 和环境摘要。
- 模型切换：不可变模型对象 + active 引用原子切换；失败时 fail-closed；回滚保留审计。
- 数据划分：manifest 强制 group_id，train/val/locked_test 组隔离；locked_test 不参与训练、调参、准入或候选选择。

## 3. 自动化测试与 CI

- C 系统基线：55 个契约测试 + 107 个 API/单元测试 = 162 项。
- 仓库 README 记录 CI 运行契约测试、API 测试和 manifest 示例校验；B loader/evolution smoke 为独立 workflow。
- PR #35 为四代 VAL 归因、课程账本、冷启动预检和安全源码包新增测试；其 push CI / PR CI / loader-smoke 已在固定 head 上通过（以 PR #35 当前 Actions 为准）。
- 测试通过仅证明代码逻辑/接口/合成门禁，不等同于真实训练、真人计时、正式 locked_test 或生产部署已完成。

## 4. IT-63：V0→V1→V0 真实模型切换/回滚

日期：2026-12-08。使用本机 native API 与 Gradio；切换前 V0、切换 V1、回滚 V0，三阶段 predict 均为 simulated=false；最终 active V0。证据：
- docs/evidence/IT-63/README.md
- docs/evidence/IT-63/final-demo-v0.png
- docs/evidence/IT-63/final-demo-v1.png
- docs/evidence/IT-63/final-demo-v0-after.png

边界：默认 admission policy 仍 draft；外部生产部署未授权；locked_test 读取 0。

## 5. IT-64：重放、轻量化与连续 native 演示

日期：2026-12-24。
- native_demo=PASS
- replay=PASS
- lightweight=PARTIAL（真实 ONNX 对照无压缩/整体提速收益）
- 使用现有 V0/V1；未训练新模型；locked_test 读取 0。
证据目录：docs/evidence/IT-64/，详见 README.md。

## 6. IT-65：最终复合演示

日期：2026-12-24；status=PASS；本机 native API + worker + Label Studio + Gradio；最终 active V0；locked_test 读取 0。

| 步骤 | 可核验结果 |
|---|---|
| 初始 V0 预测 | simulated=false，识别结果为真实 native 输出 |
| 正确反馈 | status=confirmed；不创建 Label Studio task；confirmed 统计 7→8 |
| 错误反馈 | status=converted；关联 Label Studio task 21、annotation 4 |
| 切换 V1 | HTTP 200；预测使用 V1；simulated=false |
| 回滚 V0 | HTTP 200；预测恢复 V0；simulated=false |
| 无效目标切换 | HTTP 503 / MODEL_RUNTIME_UNAVAILABLE；active 指针保持不变 |
| 冷重启 | 重启后 active 仍为 V0；readiness=native:ok；simulated=false |

证据：
- docs/evidence/IT-65/README.md
- docs/evidence/IT-65/composite_demo_receipt.json

IT-65 是本机教学演示，不等于外部生产部署或正式 locked_test E2E。

## 7. 运行模式的必要区分

- Docker 默认 API 可能使用 Mock，simulated=true。
- 本机 native API（端口 8090）加载真实 YOLO/PaddleOCR 权重，simulated=false。
- Gradio native 演示实例使用 7861。
- 默认 configs/admission_policy.json 仍为 draft；课堂切换使用独立 demo-active 配置副本。
- 外部生产部署和生产级认证未完成。

## 8. 证据目录索引

| 证据目录 | 可支撑内容 | 注意事项 |
|---|---|---|
| IT-03–IT-13 | 初期部署、健康检查、API、反馈、LS smoke、UI | 按各 README 区分 Mock/native 阶段 |
| IT-17 | 一键 E2E、反馈、统计、UI | 早期部分截图为 Mock，不可当 native 识别截图 |
| IT-24/26/27/28 | Gate2、准入、模型/部署证据 | 查看具体回执和版本时间 |
| IT-29/30/36 | native 识别、E2E smoke、fail-closed | native 与 Docker 默认 Mock 分开 |
| IT-44–IT-50 | V1 per-model 目录、缓存与数据/模型门禁 | 配合 handoff JSON |
| IT-63 | V0/V1/V0 UI 截图与回滚 | 最终 active V0 |
| IT-64 | ONNX、重放、连续 native 演示 | 轻量化负结果 |
| IT-65 | 正确/错误反馈、LS、切换/回滚、冷重启 | 最新完整复合演示 |

