# IT-63 最终演示（runbook v0.6）

- 日期：2026-12-08
- 范围：本机课程演示；V0→V1→V0 UI 切换/回滚；最终 active V0
- 证据：`final_demo_receipt.json`；三张 UI 截图（商品图区域已模糊）

| 状态 | model / deployment | 结果 |
| --- | --- | --- |
| 切换前 V0 | `mdl_01M81…` / `dep_82694…` | `simulated=False`，日期 `2019-08-18` |
| 切 V1 | `mdl_08DDEGSSG1A…` / `dep_894376…` | 200 active；`simulated=False` |
| 回滚 V0 | `mdl_01M81…` / `dep_82694…` | 200 active；`simulated=False` |

截图：

- `final-demo-v0.png`
- `final-demo-v1.png`
- `final-demo-v0-after.png`

边界：默认 `configs/admission_policy.json` 仍 draft；外部生产未授权；locked_test 读取 0；未重训。
