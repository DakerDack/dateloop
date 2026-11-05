# IT-13 Gradio 前端证据

- 日期：2026-11-05
- 组件：`apps/web`（Gradio 5.50.0，Python 3.12 Docker 镜像）
- 入口：`http://localhost:7860`
- 依赖：API（`http://api:8080`）、Label Studio（`http://localhost:8081`）

## 功能

- 上传图片 → `/predict` → 检测框标注图、OCR、归一化日期、snapshot_id；
- `simulated=true` 明确展示 Mock 状态；
- 有误/正确标记、13 类错误多选、改正文本/备注；
- 提交反馈 → feedback_id/status/report_count/priority，刷新统计；
- 统计：pending/syncing/converted/failed/rejected + 按错误类型计数；
- 部署管理页：模型/部署列表、切换（需 admission report/policy）与回滚按钮。

## 实测

| 检查 | 结果 |
| --- | --- |
| Web 页面 | HTTP 200 |
| 识别函数 | 返回 snapshot、标注图 120×60、OCR/日期 |
| 反馈函数 | 提交成功；worker 数秒内 converted |
| 统计 | converted 计数增加，按错误类型正确 |
| 部署列表 | 显示当前 mock model + active deployment |
| 标注图 | `annotated.png` |

原始输出：`ui-functions.txt`、`annotated.png`。

## 构建说明

- 本机 venv 是 Python 3.9，Gradio 5 需要 >=3.10，因此用 Docker Python 3.12 构建；
- 本次通过清华 PyPI 镜像构建，约 50 秒：

```bash
docker compose build --build-arg PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple web
```

- `requirements.txt` 固定 `gradio==5.50.0`。

## 限制（必须如实说明）

- **“正确”标记不持久化**：不会创建 feedback/LS 任务；当前只显示确认信息；
- 推理仍 Mock（`simulated=true`），框/文字来自固定输出；
- 部署管理使用容器内 env token，未做 UI 登录/权限；
- 模型切换需真实 admission report/policy；当前只有 Mock/dummy；
- 无生产级 HTTPS/认证，仅绑定 127.0.0.1 本地演示。

## 下一步

1. 接 B 的真实 YOLO/PP-OCR adapter，替换 Mock；
2. 增加 correct feedback 持久化（需要契约/API 扩展）；
3. UI 登录/权限与部署管理保护；
4. 演示前用新任务/新媒体 URL，避免过期签名。
