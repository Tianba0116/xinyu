<div align="center">

<img src="docs/branding/readme-banner.svg" alt="心屿，一个面向多模态情绪识别的交互空间" width="100%">

# 心屿 · Xinyu

**轻量多模态情绪识别与交互系统**

让模型的情绪感知，以更直观的方式呈现。

[开始体验](#开始体验)　 · 　[项目能力](#项目能力)　 · 　[论文与模型](#论文与模型)　 · 　[部署指南](#部署指南)

</div>

<br>

<p align="center">
  <img src="docs/screenshots/home.png" alt="心屿交互页面，包含视频样例、设备选择和对话输入" width="100%">
</p>

<div align="center"><sub>选择样本 · 运行识别 · 观察情绪变化</sub></div>

<br>

## 关于心屿

心屿面向多模态情绪识别研究，将模型推理、结果展示与对话体验融入一个本地网页。你可以浏览对话样本，选择不同模态，并查看情绪预测、概率分布与实际运行设备。

项目支持本地 CPU / GPU 推理，也提供远程 API 接入方式。当前模型权重来自我们的 ACM Multimedia 2026 论文，详见[论文与模型](#论文与模型)。这里的“轻量”描述项目的交互与部署定位，参数量、速度和资源消耗尚未经过基准测试。

> [!NOTE]
> **当前识别使用已提取的特征。** MELD 视频样例可播放，点击识别后会调用对应的已有特征和模型权重。新上传的视频、音频和文字目前可用于预览或交互，自动特征提取尚未接通。

---

## 项目能力

**多模态情绪识别**<br>
使用已有文本、音频和视觉特征进行融合推理，也可以选择单模态分类头，对照七类情绪概率。

**样本与结果展示**<br>
播放 MELD 视频样例，查看台词和数据集标注。浏览测试集发言，或导入对齐的 `.npz` 特征，查看模型结果、设备与耗时。

**灵活部署与交互**<br>
在本地选择 CPU 或 GPU，也可配置兼容接口的远程 HTTPS 服务。网页提供录音录像、附件预览、心情手记和呼吸练习。默认陪伴回复使用本地规则和预设文案。

远程路径已通过测试服务验证，真实远程模型服务尚未部署验证。模型结果仅供研究与交互参考，不能作为心理健康诊断依据。

---

## 开始体验

在已经配置好环境和模型文件的 Windows 电脑上，双击 [`start.cmd`](start.cmd)。网页打开后，可以按照以下步骤体验。

1. 在侧栏选择 **MELD 视频样例**，播放一段视频。
2. 选择融合、文本、音频或视觉，点击 **运行本机 CDCP 识别**。
3. 查看情绪预测、七类概率、运行设备与耗时，并与数据集标注对照。

这五段视频属于训练集，模型使用相应的单句预提取特征实时计算。视频中的画面和声音不会在点击按钮时重新解析，训练样例也不能用于独立评估。样本来源见[视频样本说明](samples/meld/README.md)。

模型服务启动后通常会持续占用一部分内存或显存。单次推理较短，显存读数不一定发生明显变化。网页顶部的 **设备** 按钮可以查看和切换实际设备。

---

## 论文与模型

当前项目接入的模型权重来自我们的 ACM Multimedia 2026 研究工作。

> **Conflict-Aware Dual-Path Context Propagation for Multimodal Emotion Recognition in Conversation**<br>
> ACM Multimedia 2026 · pp. 8625–8634

[阅读论文](https://doi.org/10.1145/3767308.3835462)　 · 　[模型源码](https://github.com/Tianba0116/CDCP)　 · 　[模型权重](https://drive.google.com/drive/folders/1Ap1O49H6_80hWhFLLlZnluEuWs-NtPBR)　 · 　[预提取特征](https://drive.google.com/drive/folders/1J1mvbqQmVodNBzbiOIxRiWOtkP6qqP-K)

<details>
<summary><strong>查看本机 MELD 特征复测记录</strong></summary>

按原评估组批，对 2,610 句测试特征的融合推理得到 Accuracy **68.47%**、Weighted F1 **67.54%**。该结果对应预提取特征，不能用于描述新视频的端到端表现。单模态复测及特征溯源见[接入说明](BACKEND.md)和[特征来源调查](research/MELD_FEATURE_PROVENANCE.md)。

原训练脚本按测试集 F1 保存最佳权重，现有权重元数据与这一记录方式一致。仅凭元数据无法确认完整训练过程。如果该权重沿用此流程，测试集参与了选模，需要在论文中说明，并使用独立数据评估泛化能力。

</details>

---

## 部署指南

### 已有运行环境

双击 [`start.cmd`](start.cmd)，启动器会优先使用已配置的 CUDA 环境，并在 8765 至 8775 端口查找相同版本的服务或可用端口。也可以手动启动。

```powershell
.\.venv-cuda\Scripts\python.exe -B server.py
```

手动启动后访问 [http://127.0.0.1:8765/](http://127.0.0.1:8765/)。如果端口被占用，可添加 `--port 8766` 并打开对应地址。修改 Python 代码、权重、插件或远程配置后，需要停止相应服务并重新启动。

<details>
<summary><strong>在新机器上配置本地模型</strong></summary>

本机验证环境为 Windows、Python 3.12.10、NumPy 1.26.4 和 PyTorch 2.7.1+cu128。请根据显卡和驱动选择兼容的 PyTorch 版本。

创建 GPU 环境。

```powershell
py -3.12 -m venv .venv-cuda
.\.venv-cuda\Scripts\python.exe -m pip install numpy==1.26.4
.\.venv-cuda\Scripts\python.exe -m pip install torch==2.7.1 --index-url https://download.pytorch.org/whl/cu128
```

也可以创建 CPU 环境。

```powershell
py -3.12 -m venv .venv-cdcp
.\.venv-cdcp\Scripts\python.exe -m pip install numpy==1.26.4
.\.venv-cdcp\Scripts\python.exe -m pip install torch==2.7.1 --index-url https://download.pytorch.org/whl/cpu
```

准备模型代码、特征与权重。

1. 下载[论文模型原工程](https://github.com/Tianba0116/CDCP)，确保其中包含 `model.py`、`MOE.py` 和 `data/meld_multimodal_features.pkl`。
2. 将 MELD 权重放入本项目的 `model` 目录，文件名为 `best_meld.pt`。程序递归查找该文件，要求恰好有一份。
3. 如果原工程不在本项目同级的 `CDCP` 目录，通过环境变量 `CDCP_HOME` 指定其路径。

本机使用的模型代码基于上游提交 `34bf85abbfc44cb8a202d1308a6ccab23875f05f`，并应用了[设备兼容补丁](patches/cdcp-device-compatibility.patch)。在项目目录中，假设原工程位于同级 `CDCP` 目录，可以检查并应用补丁。

```powershell
$patch = Join-Path (Get-Location) 'patches\cdcp-device-compatibility.patch'
git -C ..\CDCP apply --check $patch
# 确认检查成功后，再执行下面的命令
git -C ..\CDCP apply $patch
```

补丁已经应用时无需重复执行。检查失败时应先核对上游版本和已有修改。准备完成后启动服务，CPU 环境命令如下。

```powershell
.\.venv-cdcp\Scripts\python.exe -B server.py
```

权重和虚拟环境被 `.gitignore` 排除，需要按来源提供方的条件单独准备。直接复制目录或制作压缩包时，这些文件仍可能被包含。当前 IEMOCAP 权重无法完整读取，尚未启用。

</details>

<details>
<summary><strong>导入多模态特征与配置远程 API</strong></summary>

融合输入为逐句对齐的 `text`、`visual`、`audio`、`speakers` 数组，形状依次为 `T × 1024`、`T × 342`、`T × 300`、`T × 9`。`T` 为 1 至 64，`speakers` 为独热编码。单模态模式使用相应模态和说话人特征。模型预测该对话的最后一句，独立对话与原评估组批的输出可能不同。

特征需要与训练时的提取方式兼容。项目提供[特征样例](web/samples/dialogue-features.npz)、[特征对照工具](compare_features.py)和[提取流程调查](research/MELD_FEATURE_PROVENANCE.md)。

远程服务地址和令牌通过服务进程中的 `CDCP_REMOTE_ORIGIN`、`CDCP_REMOTE_TOKEN` 配置。地址需要使用 HTTPS，服务需要实现兼容接口和认证。页面在连接以及发送视频或特征文件前会提示确认。私有 CA、接口格式和部署注意事项见[接入说明](BACKEND.md)。

</details>

---

## 测试与目录

在已配置的环境中运行测试。

```powershell
.\.venv-cuda\Scripts\python.exe -B -m unittest discover -s tests -v
```

接口和远程调用测试使用替身或本地 TLS 测试服务。媒体测试在缺少样例或 FFmpeg 时会跳过，模型效果仍需使用真实权重和数据单独验证。

```text
web/          交互界面与样例资源
samples/      MELD 视频样本与来源说明
research/     特征溯源、对照与素材检查
patches/      模型设备兼容补丁
tests/        接口与工具测试
server.py     本地服务
BACKEND.md    详细接入与部署说明
```

## 数据与使用说明

本地服务默认监听 `127.0.0.1`，聊天和手记仅保存在当前页面，刷新或关闭页面后清空。远程 API 接收确认发送的素材，数据保存与使用方式取决于服务提供方。

MELD 视频与特征、论文模型代码和权重均需遵循各自来源的许可与使用条款。仓库包含 MELD 视频和特征样例，公开再分发前需要核实相应权限。本地服务本身没有面向公网的 TLS 和鉴权，公开部署需要配置 HTTPS、认证和访问控制。

<br>

<div align="center"><sub>心屿 · 面向研究与交互的多模态情绪识别</sub></div>
