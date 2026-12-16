# MELD 预处理核验样本

本目录的片段属于 MELD 训练集，仅供研究和特征提取调试，不能用作独立测试集。使用时请遵守 MELD 数据集的授权和使用条款。

来源为 [MELD 原始数据集](https://huggingface.co/datasets/declare-lab/MELD)及其[公开镜像](https://huggingface.co/datasets/seniruk/MELD-emotion-detection-preprocessed)。通过 HTTP Range 从压缩包按需读取，并未下载完整数据集。下表中的数据键和发言编号可用于查找本机 `D:\CDCP\data\meld_multimodal_features.pkl`。样本的类别按本机数据记录。

| 文件 | 台词 | 标注 | SHA-256 | 核验情况 |
| --- | --- | --- | --- | --- |
| `dia0_utt0.mp4` | also I was the point person on my company’s transition from the KL-5 to GR-6 system. | 中性 | `b4ca439918dd3e1a2c5f26721ac1149108ab5a2f3402438189e20d739fe307f9` | 镜像文件名、镜像 CSV 和本机特征台词一致。自动转写与台词基本一致。 |
| `dia0_utt3.mp4` | So let’s talk a little bit about your duties. | 中性 | `7459cd3847cba4bfb1cec7fb45834cd9468b73dbcbc0d593dd59b9c7d3d7a4a8` | 镜像文件名、镜像 CSV 和本机特征台词一致。自动转写一致。 |
| `dia159_utt1.mp4` | What?! | 惊讶 | `0c798343aeabb917c9e8ea14dbcc0298ede4334ace5023d0e08947893adadcb3` | 与官方原始压缩包内同名文件逐字节一致。自动转写与标注台词不一致，需要进一步人工核对。 |
| `dia722_utt5.mp4` | So you didn't uh, choose Ross before me. | 悲伤 | `1544a733e6308248b626c10c0ecf3939c19b6496243b728ef94b1ac05ecc36ba` | 与官方原始压缩包内同名文件逐字节一致。自动转写遗漏语气词，主要内容一致。 |
| `dia682_utt6.mp4` | Oh, I know. Look at him. | 喜悦 | `886250b47fb8d7e97076ffac0140260109a1a0c8ebced89930e83c3c723e7a91` | 与官方原始压缩包内同名文件逐字节一致。自动转写遗漏首词，主要内容一致。 |

本地使用 FFmpeg 成功解码所有视频和音频流，使用 Whisper tiny.en 在 CPU 上进行了自动转写。短句识别可能出错，自动转写不能替代人工听取核验。`dia0` 两段尚未与官方视频逐字节对照。上面的核验只确认样本来源和部分台词，不能证明特征提取与模型训练一致，也不能证明任何端到端情绪识别效果。

这些片段对应的已有预提取特征可用 [check_meld_samples.py](../../research/check_meld_samples.py) 调用 CDCP。运行方式如下。

```powershell
.\.venv-cuda\Scripts\python.exe -B research\check_meld_samples.py
```

[本次输出](../../research/meld_sample_predictions.json)记录了每句独立输入时的七类概率、数据集标签和模型设备。该命令读取的是预提取特征，没有处理视频文件。这五句属于训练集，不能用来计算独立测试指标。

可以用 [prepare_media.py](../../research/prepare_media.py) 从视频导出单声道 16 kHz 音频和每秒约一帧的图片，供检查编码器输入。该工具生成的目录必须不存在，并记录源文件 SHA-256、音频长度和图片数量。示例如下。

```powershell
.\.venv-cuda\Scripts\python.exe -B research\prepare_media.py samples\meld\train\dia722_utt5.mp4 .qa\prepared-meld-sample
```

本机已对 `dia722_utt5` 实测得到约 2.752 秒音频和 3 帧图片。这是为检查素材选择的参数，尚未证明与训练过程一致，也没有保证音频和图片逐帧对齐。生成结果不能直接作为 CDCP 特征或情绪预测。
