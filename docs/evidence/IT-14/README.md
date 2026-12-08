# IT-14 演示排练与截图证据

- 日期：2026-11-05
- 环境：本机 Docker Compose；PostgreSQL/MinIO/Label Studio/API/worker/web 全部运行
- 目标：按 `docs/demo/runbook.md` 走一遍完整流程，留下截图与日志，暴露现场问题

## 环境检查

| 检查 | 结果 |
| --- | --- |
| postgres / minio / label-studio / api | healthy |
| migrate | Exited (0)，alembic 0001 |
| worker | running，`worker result: converted` |
| web | HTTP 200（`http://localhost:7860`） |
| readiness | DB/MinIO/LS ok；metadata_store=postgres；worker=ok |

## 排练流程与结果

1. 打开 Gradio 首页，截图 `ui-home.png`；
2. 上传/构造图片 → 识别：得到 snapshot、标注图、OCR/日期、`simulated=true`；
3. 选择“有误”+“反光”+改正文本，提交反馈：
   - feedback `fb_C451BF9CEA7E43E6BFAEC9C976`；
   - worker 数秒内转 converted；
4. 统计：converted 增加，glare/wrong_character 计数正确；
5. 部署管理：显示 mock model + active deployment；
6. 点击“正确”标记：UI 明确提示**不持久化**、不创建 LS 任务（已知限制）；
7. 重启 API 后复验：feedback 仍 200 converted，LS task 10；stats 保留；web 仍 200；
8. readiness 仍 `worker=ok`、`persistence=postgres`。

## 证据文件

| 文件 | 内容 |
| --- | --- |
| `ui-home.png` | Gradio 首页截图（识别/反馈/统计） |
| `rehearsal-annotated.png` | 识别后的标注图（Mock 框） |
| `rehearsal-part1.txt` | 识别/反馈/统计/部署列表/正确标记提示 |
| `rehearsal-part2.txt` | API 重启后的持久化复验 |
| `rehearsal-state.json` | snapshot_id / feedback_id |

## 现场发现的问题

| 编号 | 问题 | 影响 | 处理 |
| --- | --- | --- | --- |
| R-14-01 | “正确”反馈不持久化 | 不满足严格意义上的正确/有误双向反馈 | 已如实告知；需和 B 讨论契约扩展 |
| R-14-02 | 首页统计包含此前测试数据 | 截图数字不“干净” | 正式演示前可清空测试 feedback 或使用新库；截图仅用于功能 |
| R-14-03 | 推理仍是 Mock | 框/文字固定，不是真实模型 | 明确 `simulated=true`；B 模型接入后替换 |
| R-14-04 | 部署管理使用服务端 env token | 无 UI 登录 | 仅绑 127.0.0.1 本地演示；生产需认证 |
| R-14-05 | 媒体签名 TTL 1h | 旧 LS 任务图片会过期 | 演示前新建任务/重新签名 |

## 结论

- 现场主流程（识别→反馈→回流→统计→持久化）可用，Gradio 截图可作为报告/答辩证据。
- 但不能把 Mock 输出、正确反馈、轻量化或正式指标写成已完成；需等 B 的模型/指标与 A 的数据。
- 正式演示前建议：清空测试 feedback、准备合法样例、重新创建任务并确认媒体 URL 未过期。
