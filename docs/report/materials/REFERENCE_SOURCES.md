# 可核验参考来源候选（供报告成员选择）

本文件提供与本项目技术模块相关的原始论文和官方文档入口，不是已写好的“相关工作”章节。建议根据正文实际论述选取 8–12 条；不要为了凑数量引用与项目无关的材料，也不要把官方软件文档当作同行评审论文。

## 论文与技术报告

1. **Du, Y. et al. (2020). PP-OCR: A Practical Ultra Lightweight OCR System.** arXiv:2009.09941.  
   https://arxiv.org/abs/2009.09941  
   用途：PP-OCR 系列的系统设计、检测/识别拆分与轻量 OCR 背景。项目使用的是 PP-OCRv5 训练/识别配置，引用该论文时需说明它是 PP-OCR 系列早期论文，不代表本项目实际使用版本的全部细节。

2. **Settles, B. (2009). Active Learning Literature Survey.** Computer Sciences Technical Report 1648, University of Wisconsin–Madison.  
   https://minds.wisc.edu/items/37538f44-36ae-413e-8967-e6c831e17a8e  
   用途：主动学习的基本设置、query strategy 与人工标注成本背景。

3. **Lewis, D. D., & Gale, W. A. (1994). A Sequential Algorithm for Training Text Classifiers.** Proceedings of SIGIR 1994, pp. 3–12.  
   https://doi.org/10.1007/978-1-4471-2099-5_1  
   用途：uncertainty sampling 的早期经典工作。项目的 Active/Random 结果只是代理不确定性+多样性对照，不能据此声称复现或验证了该方法的普遍优势。

4. **Sculley, D. et al. (2015). Hidden Technical Debt in Machine Learning Systems.** Advances in Neural Information Processing Systems 28.  
   https://proceedings.neurips.cc/paper/2015/hash/86df7dcfd896fcaf2674f757a2463eba-Abstract.html  
   用途：机器学习系统中的数据依赖、配置、反馈环与系统维护成本；可用于解释为什么项目需要快照、数据/模型版本与审计。

5. **Gebru, T. et al. (2021). Datasheets for Datasets.** Communications of the ACM, 64(12), 86–92.  
   https://doi.org/10.1145/3458723  
   用途：数据集来源、组成、采集、标注、许可、推荐用途与维护的文档化；对应本项目 manifest、来源与许可审计。

6. **Mitchell, M. et al. (2019). Model Cards for Model Reporting.** Proceedings of FAT* 2019, pp. 220–229.  
   https://doi.org/10.1145/3287560.3287596  
   用途：模型适用范围、评测协议、性能特征与限制的透明报告。

7. **Roberts, D. R. et al. (2017). Cross-validation strategies for data with temporal, spatial, hierarchical, or phylogenetic structure.** Ecography.  
   https://doi.org/10.1111/ecog.02881  
   用途：存在结构依赖时，随机拆分可能低估泛化误差；可辅助说明 group-aware split 的动机。需说明该文讨论的领域背景与本项目包装图像并不完全相同。

8. **Pineau, J. et al. (2021). Improving Reproducibility in Machine Learning Research (A Report from the NeurIPS 2019 Reproducibility Program).** Journal of Machine Learning Research, 22, 1–20.  
   https://www.jmlr.org/papers/v22/20-303.html  
   用途：训练细节、代码、数据、计算资源、指标定义与复现材料的完整记录。

## 官方软件/技术文档

9. **Ultralytics. YOLOv8 documentation.**  
   https://docs.ultralytics.com/models/yolov8  
   用途：项目使用的 YOLOv8 模型族、训练/验证/推理/导出接口。引用时注明是官方文档，访问日期由报告成员按最终提交日补充。

10. **PaddlePaddle. PaddleOCR documentation — PP-OCRv5.**  
    https://www.paddleocr.ai/v3.3.1/en/version3.x/pipeline_usage/OCR.html  
    用途：PP-OCRv5 pipeline、检测与识别模块、推理配置。项目实际运行版本为 PaddleOCR 3.2.0，文档版本需与最终引用时核对。

11. **HumanSignal. Label Studio documentation — Overview and ML integration.**  
    https://labelstud.io/guide/get_started  
    https://labelstud.io/guide/ml  
    用途：标注任务、模型预测/预标注与 ML backend 的官方工作流。

## 使用提醒

- 上述候选中包含学术论文、技术报告和官方软件文档，引用格式应按类型分别处理。
- YOLOv8、PP-OCRv5、Label Studio 的官方文档属于技术资料，不应标注成期刊/会议论文。
- 如果报告需要“8–12 篇文献”，优先选用前 8 条学术来源，再按实际使用的工具补充官方文档。
- 引用的每条来源必须在正文中有对应论述；不要堆砌书目。
