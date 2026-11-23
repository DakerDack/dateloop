# IT-34 公开前删除 64 图联调 release/tag

- 日期：2026-11-23
- 执行人：C（用户明确授权）
- 对象：release `data-batch64-smoke-20261118`（id `449684357`）与 tag
- 结果：**删除完成；release/tag 均不存在；仓库仍为 private**

## 操作与回执

| 步骤 | 结果 |
| --- | --- |
| `DELETE /releases/449684357` | HTTP 204 |
| `DELETE /git/refs/tags/data-batch64-smoke-20261118` | HTTP 204 |
| release 详情查询 | HTTP 404 |
| tag ref 查询 | HTTP 404 |
| release 列表匹配 | 0 |
| tag 列表匹配 | 0 |
| 仓库可见性 | private=true |
| Git 跟踪/历史敏感文件名审计 | 无 `.env`/权重/原始数据 |

完整脱敏回执见 `cleanup_receipts.txt`。

## 边界

- 本次删除的是私有仓库的联调 release asset（19,225,523 bytes 的 ZIP）及其 tag；删除后不可恢复。
- 仓库仍保持 private；Issue #17 继续作为“转公开前最终复核”的开放门禁。
- V1 的 8 组/19 组私密候选包不在该 release 中，未受影响。
