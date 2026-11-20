# DateLoop A 组完成审计（2026-11-21）

用户已确认全部检测框、OCR、group_id、train/val split 和 locked_test 内容无误。

- 检测框 accepted 1767/1767
- OCR accepted 1977/1977
- group accepted 1767/1767
- group-aware split train=1413、val=177、locked_test=177
- group collisions=0
- provisional group=0
- unreviewed group=0
- locked_test 哈希清单已生成，内容对账无错误
- 正式本地包：`data/review/dateloop_v0_formal_20261121/`
- 用户确认备份：`data/review/backups/manual_confirmation_20261121/`
- PR #16 提交：`2d21225702bc6e1e2f559572fe94a27b5bd0684a`
- PR #16 两条 CI：SUCCESS

正式 V0 仍等待正式对象存储 GET/SHA、B 正式训练验证和 C native adapter 验收。V1 candidate_pool 仍为空，因为没有额外授权的真实未标注图片。

本次 split 采用 group-aware 8:1:1 权重重新生成。原临时 split 存在 26 个跨划分 group，因此 locked_test 从 665 条调整为 177 条，以保证 group 隔离。
