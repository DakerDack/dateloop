# IT-29 API `/predict` 接入真实 native 模型

- 日期：2026-11-22
- 环境：本机 conda Python 3.11 native runtime（CPU），连接本地 Docker PostgreSQL/MinIO
- API：uvicorn `127.0.0.1:8090`，`INFERENCE_BACKEND=native`
- 结论：**API 请求路径已返回真实模型结果**，`simulated=false`；不是 Mock

## 验证结果

| 检查 | 结果 |
| --- | --- |
| `/health/ready` | 200；`inference=native:ok`，model 为已注册真实 V0 |
| `POST /api/v1/predict` | 201；`simulated=false` |
| 真实输出 | 1 个日期框、1 条训练后 OCR，C 侧日期解析成功 |
| 暖请求延迟 | 553.31 / 537.26 / 532.89 ms |
| 启动后首次推理 | 约 4.8 s（pipeline 首次推理的惰性初始化；启动预热只加载模型） |
| active model | 已注册真实 V0（policy `admission-v1` active） |

## Gradio 真实模型链路

- 启动第二个 web 容器（7861），`API_BASE_URL=http://host.docker.internal:8090`，指向 native API。
- 浏览器上传正式 val 图像 → 识别：界面显示真实模型 ID、`simulated=false`、真实日期与 OCR；截图 `ui-native-real.png`。
- 为不把真实商品图带入仓库，截图中的商品图区域已做强模糊；UI 文本与结果保留。完整未打码截图只保留在仓库外本地演示目录。
- UI 文案已改为按 `simulated` 动态显示，不再固定写“当前为 Mock”。

## 实现

- `Settings` 新增 `INFERENCE_BACKEND`、native 设备/权重/pipeline/PaddleOCR source/manifest 配置。
- `api.py` 在 native 模式下调用 `services.inference.adapters.NativeAdapter`；失败返回 503 `INFERENCE_UNAVAILABLE`，不回退 Mock。
- `main.py` 启动时预加载 native pipeline；readiness 增加 `inference` 检查。
- 默认 `INFERENCE_BACKEND=mock`，Docker API 行为不变。

## 边界

- 本验证使用本机 conda API（8090），不是 Docker `api` 容器；Docker API 仍默认 Mock。
- Gradio 容器目前指向 Docker API 8080，尚未切换到 native API；完整演示前需要决定 native API 的部署方式（conda 进程或带 YOLO/Paddle 的镜像）。
- 未公开原图、逐样本原文、权重、URI 或完整哈希。
