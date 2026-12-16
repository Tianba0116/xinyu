# MELD 音频与视觉特征核验

本记录对应 CDCP 的预提取数据及 2026 年 12 月 16 日的素材检查。研究输出不能直接作为 CDCP 的输入。

## 特征来源线索

已知本机 CDCP 特征与 M3Net 发布的数据逐元素一致，证据见[特征来源调查](MELD_FEATURE_PROVENANCE.md)。[M3Net 论文补充材料](https://openaccess.thecvf.com/content/CVPR2023/supplemental/Chen_Multivariate_Multi-Frequency_and_CVPR_2023_supplemental.pdf)第 A 节描述 MELD 音频使用 openSMILE 的 IS10 配置，视觉使用在 FER+ 数据集上预训练的 DenseNet。

这一说明还不足以重建完整的提取流程。原始 IS10 的 1582 个输出如何生成 CDCP 需要的 300 个特征尚不明确。视觉模型的具体权重、342 维向量的产生方式、人脸处理和跨帧聚合方法也没有确定。使用候选实现后还应进行逐样本数值比较和有标注样本的评估。

## 本机已有特征的统计

本机数据包含 13,708 句，其中训练集合 11,098 句，测试集合 2,610 句。训练集合包含原始 MELD 的验证集。以下统计从所有对话的音频和视觉数组直接计算，音频原始类型是 float32。

| 特征 | 范围或数量 | 说明 |
| --- | --- | --- |
| 音频 | 300 维 | 在 13,708 句中有 122 个坐标始终为零 |
| 音频 | 44.08% | 所有音频数组中零元素的比例 |
| 音频 | 1 句 | 全部 300 维为零的句子数量 |
| 视觉 | 342 维 | 测试集有 258 句整行全零，训练集合有 3,502 句整行全零 |
| 视觉 | 3,760 句 | 全部视觉特征为零的句子数量，占总数约 27.43% |

零向量的具体来源尚未核实，不能仅凭这一现象断定视频缺失或人脸检测失败。候选提取器需要考虑原始流程如何处理缺失数据。

## IS10 候选实验

对[已取得的五条训练集视频](../samples/meld/README.md)，使用 FFmpeg 提取 16 kHz 单声道 WAV，再由 openSMILE 2.6.0 的 `IS10`、`Functionals` 提取到每句 1582 维。用于本实验的隔离环境为 `.venv-audio-research`，提取代码在 [extract_is10.py](extract_is10.py)，输出暂存为 `.qa/media-batch/is10.npz`。

为了排除简单的取值方法，分别把前 300 维直接比较和逐元素经过 tanh 后比较。逐样本结果保存在 [is10_candidate_comparison.json](is10_candidate_comparison.json)。直接截取时的余弦相似度约为 0.009 至 0.098，先截取再做 tanh 时约为 -0.023 至 0.091。候选向量与已有特征明显不同。

这一实验只检查了选用的 WAV 参数和两种简单处理方法，不能排除其他声道、采样率、特征选择、归一化或编码器组合。也不能据此推断论文实际使用的后处理。可运行下方命令重新比较。

```powershell
.\.venv-cuda\Scripts\python.exe -B research\check_is10_candidate.py .qa\media-batch\is10.npz
```

该比较读取本机可信的 MELD pickle 和不含对象数组的 NPZ。视频属于训练集，不能用于独立测试集效果评估。
