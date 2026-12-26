# 未完成项、限制与报告表述边界

本文件用于防止把部分验收或计划工作误写成已完成成果。

## 1. 正式 locked_test

截至 2026-12-26：
- locked_test 元数据已由 A 复核：177 图、177 独立组；195 是元数据中的 OCR 路径条目数，不是本文件确认的 GT 区域数。
- A 曾给出条件式一次性授权：只有专用 runner、固定候选/源码/环境 SHA、只读交付、持久 guard 和独立初始访问 0 审计全部通过后才开放。
- B 的 PR #32 已有专用单次 E2E runner；固定 V1 Active 候选；push CI 和 loader smoke 通过；真实非 locked VAL 双环境后端 smoke 通过。
- PR #32 仍为 Draft；C 已对固定 head `e9cddd3` 给出代码/审计 PASS，无新增代码阻断。A 的最终 approval SHA 尚未签发；独立只读源快照、持久 guard 与独立初始访问 0 审计仍未由合格保管者证明。
- 因此：**正式 locked_test 未开放、未读取、未运行，没有任何正式 test accuracy。**

禁止将 177 图/191 GT 的 VAL 数字标为 test；禁止推算 test 指标；禁止把 VAL smoke 说成 test smoke。

来源：[PR #32 当前状态](https://github.com/DakerDack/dateloop/pull/32) · [A 最终验收要求](https://github.com/DakerDack/dateloop/pull/32#issuecomment-8071285610)

## 2. 真实反馈没有入训

- 系统真实正确/错误反馈均有持久化与回流演示。
- A 审核了两条 API/UI 纠正记录，但因原图字节、完整框坐标、许可与 group 证据不足，暂缓入训。
- V2/V3 的新增样本来自历史 V1 Random 对照的 Commons 训练组，不是线上反馈样本。
- online_feedback 实际训练计数为 0。
- 可以写“系统反馈回流到 Label Studio 并完成标注复核”，不能写“用户反馈已自动加入训练并推动模型进化”。

## 3. 冷启动与人工效率实验

- 10/50 图训练视图已准备并通过加载/身份预检；R05 已完成 10 图与 50 图两组真实 YOLO 训练，采用匹配预算：每组 210 次实际优化器更新、1,050 个名义训练图像实例，seed=42，共同冻结 VAL 为 177 图/191 区域。
- R05 VAL 指标：10 图 mAP50=0.521220、mAP50-95=0.281493；50 图 mAP50=0.634153、mAP50-95=0.404922。50 图相对 10 图分别高 11.29 和 12.34 个百分点；Precision/Recall 也更高。
- A 已独立复核 R05 的归档、数据成员、配置/权重摘要、更新计数和 canonical VAL 指标。结果为单种子 YOLO 检测 pilot，不含 OCR/E2E，不是 locked_test，也不等于严格等 FLOPs；不能据此作多种子统计或普遍泛化结论。
- G2 真人预标注效率对照因未确认标注员/独立复核员而取消；真实计时导出为 0。
- 不得编造单图耗时、节省比例、漏标率、人工与预标注差异。

## 4. 轻量化结果是负结果

- ONNX detector 单独 CPU 推理更快。
- detector 文件与模型目录都变大。
- mAP 略降，包含 OCR 的全链路 p50/p95 更慢。
- 应明确写“本轮未取得模型压缩或整体推理加速收益”，不能只摘 detector latency 宣称整体加速。

## 5. 部署与服务边界

- Docker 默认 API 仍可能使用 Mock（simulated=true）。
- 真实模型推理使用本机 native API（simulated=false）。
- 默认 admission policy 仍为 draft；演示使用独立 demo-active 副本。
- 外部生产部署、生产级认证与灰度流量尚未完成/授权。
- IT-65 是本机复合演示 PASS，不等于外部生产部署。

## 6. 统计结论边界

- V1 Active vs V0、V1 Active vs V1 Random 的逐图配对检验均未显著（p=0.677639、0.237885）。
- Active 的策略不含真实 feedback score；不能声称“真实反馈选样显著优于随机”。
- V2/V3 的 E2E 指标没有单调提升；不能把版本号增加等同性能提升。
- C 独立重放和 B 统一 E2E 数值存在 1 区域/1 图差异，来自匹配/比较实现不同，应分开呈现。

## 7. 训练曲线与完整配置工件

- 本素材包已上传真实聚合指标、训练完成回执摘要、V0/V1 Active/Random 已确认的训练参数和四代 E2E 报告 SHA。
- 完整 run_metadata、resolved_config、best 权重、原始训练日志和逐样本 E2E JSON 仍在受控 Cloud Studio 私有目录；没有将它们复制进 GitHub。
- 目前素材包没有上传 V0–V3 的训练曲线截图。若教师明确要求曲线截图，应由 B 从 Cloud Studio 导出脱敏曲线图，并检查不含私密路径、样本 ID、原图或权重。
- V2/V3 的完整训练配置字段应从实际 metadata/config_snapshot 核验，不能仅凭草稿复制关系推断。

## 8. 报告终稿仍需成员确认

- 课程专用答题纸版本、题目名称、课程信息；指定答题纸原始模板文件未包含在本素材 PR 中，写作成员需使用教师发放的原件，不要自行仿造模板。
- A/B/C 姓名、学号、贡献比例由本人确认，不能根据 GitHub 用户名推断。
- 8–12 条可核验参考文献及正文引用。
- 正文中文、至少 2,000 字、全文不超过 20 页（以教师要求/模板为准）。
- 最终 DOCX/PDF、截图清晰度、图表编号、数字/哈希/日期一致性和源码包安全检查。

本目录只提供技术事实，不替代成员对最终答题纸、书目和分工比例的确认。