# MELD 特征来源调查

调查日期为 2026 年 12 月 16 日。此记录针对本机 CDCP 的 MELD 预提取特征，不代表原始视频处理流程已经复现。

## 可核验的特征数据

[M3Net 作者的代码仓库](https://github.com/feiyuchen7/M3NET)在数据部分提供了[预提取特征下载目录](https://www.dropbox.com/sh/4b21lympehwdg4l/AADXMURD5uCECN_pvvJpCAy9a?dl=0)。本机下载其中两份文件，并与 `D:\CDCP\data\meld_multimodal_features.pkl` 比较。

| 文件 | SHA-256 |
| --- | --- |
| CDCP `meld_multimodal_features.pkl` | `7ad660ebd929861b0cbaada5b406223f58787fb1b0dc152aab3746164a355af2` |
| M3Net `MELD_features_raw1.pkl` | `d043b3ec1813c8917e2067af01e933ff0892d33d19d93595098aaf88c4b200b0` |
| M3Net `meld_features_roberta.pkl` | `58b2bdadc2eaec6abb40ac0cb3ffa3f31e929d636ece8197aecf1ca373a92951` |

共有 1,432 段对话。逐段比较表明，本机 CDCP 与 M3Net 的音频特征、视觉特征以及四组 RoBERTa 文本特征均逐元素完全一致，最大绝对差为零。发言 ID、说话人、标签、台词、训练集合和测试集合也一致。完整结果保存在 [m3net_comparison.json](m3net_comparison.json)。这证实对应的预提取数据相同，不能单独证明特征提取程序、模型权重和全部预处理参数。

运行以下命令可重新比较。公开文件当前存放在项目的 `.qa\provenance` 目录，该目录不作为项目源码的一部分。只使用来源可信的数据文件。受限反序列化可以减少风险，但不能当作处理不可信 pickle 的完整隔离环境。

```powershell
.\.venv-cuda\Scripts\python.exe -B research\compare_m3net_features.py D:\CDCP\data\meld_multimodal_features.pkl .qa\provenance\MELD_features_raw1.pkl .qa\provenance\meld_features_roberta.pkl
```

脚本按对话键遍历全部共同数据，逐数组比较形状和元素值，计算数值数组的最大绝对差，并报告缺失的键及文件 SHA-256。训练和测试集合按集合成员比较。

## 文本特征的可复现线索

[M3Net 论文第 4.2 节](https://openaccess.thecvf.com/content/CVPR2023/papers/Chen_Multivariate_Multi-Frequency_and_Multimodal_Rethinking_Graph_Neural_Networks_for_Emotion_CVPR_2023_paper.pdf)描述了针对情绪预测微调的 RoBERTa-large。该论文还描述了多层向量的归一化和平均。需要注意，本机 CDCP 的数据加载代码直接使用四组向量中的第一组。

[COSMIC 的 MELD 提取脚本](https://github.com/declare-lab/conv-emotion/blob/master/COSMIC/feature-extraction/roberta_feature_extract_meld.py)具有与公开数据文件相同的四组向量结构。脚本先将每句文字中的非 ASCII 字符去除，通过 Fairseq 的 `RobertaModel.encode` 编码，读取最后四层每句第一个 token 的 1024 维向量。第一组对应最后一层。脚本加载 `checkpoints/meld/checkpoint_best.pt`。

COSMIC 同时提供 [MELD 微调脚本](https://github.com/declare-lab/conv-emotion/blob/master/COSMIC/feature-extraction/roberta_train_meld.sh)和[特征提取说明](https://github.com/declare-lab/conv-emotion/blob/master/COSMIC/feature-extraction/README.md)。说明中提供了 RoBERTa-large 初始权重和预提取特征，尚未找到生成这份文本特征时使用的 MELD 微调检查点。重新微调可能产生不同的特征，需要通过本机特征比较工具逐样本验证。

进一步检查了 COSMIC 作者提供的 [erc-training.zip](https://drive.google.com/file/d/1TQYQYCoPtdXN2rQ1mR2jisjUztmOzfZr/view)，该链接由上述 COSMIC 说明文档提供。通过 HTTP Range 读取 ZIP 中央目录后，仅提取了其中 `erc-training/meld/meld_features_roberta.pkl`。解压文件的 CRC-32 为 `6e6c53de`，与 ZIP 目录一致，SHA-256 为 `58b2bdadc2eaec6abb40ac0cb3ffa3f31e929d636ece8197aecf1ca373a92951`。此值与前述 M3Net 同名文件完全一致，支持将 COSMIC 公开的预提取文本特征作为当前数据的上游来源。副本位于 `.qa/provenance/cosmic_meld_roberta.pkl`。

该压缩包目录包含各数据集的 RoBERTa、COMET 预提取特征，未发现 MELD 微调模型检查点。此证据确认了特征文件的来源，尚不能据此还原编码器参数。提取脚本中需要的 `checkpoints/meld/checkpoint_best.pt` 仍未找到。后续需要取得原始检查点及其依赖，或重新微调后与已知特征和模型输出比较。重新微调产生的模型应单独评估，不能视作原检查点。

## 音频和视觉特征的待核验项

M3Net 论文描述使用 openSMILE 提取声学特征，MELD 视觉特征使用预训练 DenseNet。当前公开材料尚未确定足以复现这两组数据的全部参数，包括 openSMILE 配置和后处理，以及视觉模型的具体权重、人脸处理和时间聚合方法。尚需进一步查找原始实现或对候选方案进行逐样本验证。

[MELD 数据集论文第 4.1 节](https://aclanthology.org/P19-1050.pdf)提到基线实验从 openSMILE 获取 6,373 维声学特征，再进行特征选择。论文没有给出足以据此还原本项目 300 维数组的完整选择器参数。该论文的基线未使用视觉特征，因此也不能据此还原本项目的视觉处理。

这里的输入文本来自 MELD 数据集台词。任意新视频还需要处理语音转写、话语切分和说话人信息，这些步骤的误差也需要独立评估。
