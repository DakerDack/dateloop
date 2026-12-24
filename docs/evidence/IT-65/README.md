# IT-65 最终 main 复合演示（正确/错误反馈 + 切换/回滚 + 冷重启）

- 日期：2026-12-24
- 范围：本机 native API 8090 + worker + Label Studio + Gradio；默认 policy 仍 draft，演示使用 demo-active 副本
- 结果：PASS；最终 active V0；locked_test 读取 0

| 步骤 | 结果 |
| --- | --- |
| 初始 V0 predict | `simulated=false`，OCR `4.09.2022` |
| 正确反馈 | `fb_0370…` → `confirmed`，`ls_task_id=null`；stats confirmed 7→8 |
| 错误反馈 | `fb_491F…`（`box_offset`，改正 `2019.08.18`）→ `converted`；LS task 21 annotation 4 |
| switch V1 | 200；predict `simulated=false`；model/deployment 为 V1 |
| rollback V0 | 200；predict `simulated=false`；恢复 V0 |
| 错误目标 switch | 503 `MODEL_RUNTIME_UNAVAILABLE`；指针不变 |
| 冷重启 | 重启 native API 后 active 仍 V0，`native:ok`，predict `simulated=false` |

证据：`composite_demo_receipt.json`。

## 附加修复

- `apps/web/app.py`：图片更换/清空时清空旧结果与 `snapshot_state`，防止对旧快照误提交；新增 `tests/unit/test_web_snapshot_reset.py`。
- 根 README、`docs/report/README.md`、Gradio 部署/说明页的过时“仅有 Mock/待 B”文字更新为当前 V1/切换/反馈状态；保留 Docker 默认 Mock 与默认 policy draft 限制。
