# 在本机接入情绪识别和对话模型

服务只监听本机。打开 [本地网页](http://127.0.0.1:8765/)。手动启动 GPU 环境可运行 `.\.venv-cuda\Scripts\python.exe -B server.py`，CPU 环境可运行 `.\.venv-cdcp\Scripts\python.exe -B server.py`。端口被占用时可改用 `--port 8766`。

## 运行设备

服务启动时读取环境变量 `CDCP_DEVICE`，可选 `auto`、`cpu` 和 `cuda`，默认 `auto`。自动模式优先尝试 GPU，初始化失败时保留 CPU 并在状态中说明原因。手动选择 GPU 时，如果 CUDA 不可用或模型计算失败，接口返回错误，已经运行的模型保持在原设备。切换完成前会在目标设备实际运行一次模型。GPU 推理耗时包含传输与结果同步。

`GET /api/status` 的 `device` 对象报告 `requested`、`actual`、`cudaAvailable`、`cudaReason`、`name` 和 `torchVersion`。实际使用 GPU 时可附带 `memory`，其中 `allocatedMiB` 与 `reservedMiB` 是本进程的 PyTorch 显存，`freeMiB` 与 `totalMiB` 是整块显卡的显存。运行中的服务支持向 `POST /api/device` 提交 `{"device":"auto"}`、`{"device":"cpu"}` 或 `{"device":"cuda"}` 切换设备。设备选择只对当前运行的服务生效。

检测到 NVIDIA 显卡不代表 GPU 路径已验证。需安装支持设备架构的 PyTorch CUDA 版本，并检查切换后的 `actual`、显存与真实推理结果。在本机 RTX 5060、PyTorch 2.7.1+cu128 环境，已验证 CPU 与 GPU 间切换，以及融合和三个单模态头对样本和特征包的计算。原始音视频预处理未包含在推理耗时中。

## 已部署的 CDCP 样本模型

[适配器](cdcp_adapter.py) 从本项目 `model` 下递归查找唯一的 `best_meld.pt`。默认从相邻的 `D:\CDCP` 读取网络定义及 `data\meld_multimodal_features.pkl`。可用环境变量 `CDCP_HOME` 指定原工程目录。权重使用严格匹配模式读取，融合模式使用 `all_prob`。文本、音频和视觉单模态使用该权重中原有的监督分类头，其训练数据仍然是预提取特征。

- `GET /api/samples` 返回测试集样本编号和台词，`POST /api/sample` 接收 `{"id":"dia0_utt0"}`，只对本地已有样本做推理。
- 样本请求可附 `"modality":"fusion"`、`"text"`、`"audio"` 或 `"visual"`。默认融合，文本、音频或视觉选项使用对应单模态分类头和说话人信息。返回中的 `modality`、`modalities` 和 `device` 表示实际运行方式。状态接口的 `modalities` 返回支持的选项。
- 对全部 2,610 句 MELD 测试特征的本机评估，融合、文本头、音频头、视觉头的 Accuracy 分别为 68.47%、66.51%、49.00%、48.08%，Weighted F1 分别为 67.54%、65.08%、37.98%、31.25%。这不是原始文本、录音或视频的端到端评估。音频与视觉单模态效果有限，展示时应标明实际输入和指标。
- 原工程的训练脚本以测试集 F1 选择并保存最佳权重，权重元数据与这一做法一致。仅凭元数据无法证明完整训练过程。如果该权重确实按此流程选择，测试集参与了选模，复测数字不能作为独立选模之后的无偏泛化结果。
- 原模型的图阈值及频域运算受组批和填充长度影响。每次请求按原评估代码的顺序重建当前样本所在批次，再取出对应一句的概率。耗时包括整批推理，未包含从原视频生成特征的耗时。
- 类别索引 0 到 6 分别对应中性、惊讶、恐惧、悲伤、喜悦、厌恶、愤怒。使用本机 MELD 划分的 `dia{对话键-1153}_utt{语句编号}` 逐句比对，共 2,610 条，映射一致。推理输入不包含真实情绪标签。
- 本机复测命令为 `.\.venv-cdcp\Scripts\python.exe -B cdcp_adapter.py`。输出混淆矩阵、准确率、加权 F1。
- 如新增 `model_adapter.py`，服务将优先加载该文件并替代 CDCP 适配器。要保留已有 CDCP 的样本推理、模态和设备切换，应同时保留 `SAMPLES`、`infer_sample`、`infer_features`、`MODALITIES`、`device_status` 和 `set_device`。仅需接入 CDCP 的视频预处理时，使用下方插件接口即可保留现有功能。

当前 IEMOCAP 文件无法读取存档目录，且未发现配套的 IEMOCAP 特征文件。该模型未启用。

## 直接输入同一段对话的多模态特征

`GET /api/status` 中的 `features: true` 表示已加载特征推理回调。用训练时相同的提取器和归一化方式准备以下数组，按发言先后对齐，T 代表实际发言数，范围为 1 到 64。无需填充。融合模式使用四个数组。单模态模式只需所选的 `text`、`audio` 或 `visual` 数组及 `speakers`，也接受完整四数组包并只读取所选模态和说话人。

| 字段 | 形状 | 内容 |
| --- | --- | --- |
| text | T × 1024 | 每句话的文本特征 |
| visual | T × 342 | 该句对应的视觉特征 |
| audio | T × 300 | 该句对应的音频特征 |
| speakers | T × 9 | 该句说话人的独热编码，每行恰有一个 1，同一说话人始终使用同一列 |

在提取脚本中将四个已对齐的有限数值数组写入文件。

```python
import numpy as np
np.savez_compressed("dialogue.npz", text=text, visual=visual, audio=audio, speakers=speakers)
```

网页“情绪分析”面板提供的[特征样例](web/samples/dialogue-features.npz)有三句话，可以直接导入。该文件来自 MELD 测试集特征。

向 `POST /api/features?modality=text` 等接口发送文件本身，类型为 `application/octet-stream`，不使用 multipart。不传 `modality` 时使用融合模式。压缩前后均限制为 8 MiB。服务在内存解析，独立处理该段对话并返回最后一句的七类概率、预测类别、模态、设备、对话轮数与推理耗时。聊天框里的文字和原始媒体不会改写文件中的特征。独立对话没有原测试批次中的其他对话和填充，因此同一句话的概率可能与样本列表中不同。

## 核验新提取的特征

[compare_features.py](compare_features.py) 可以将已对齐的 NPZ 与本机 MELD 数据集中对应的特征进行数值比较。它不加载模型权重，只应读取可信的本地数据集 pickle。下面用随附的特征样例验证工具。

```powershell
.\.venv-cuda\Scripts\python.exe compare_features.py web\samples\dialogue-features.npz --dialogue-key 1153
```

该样例来自同一段对话，三种特征的误差均为零，说话人编码一致。这次自比只验证工具和样例对齐。将来取得特征提取代码后，应使用相同的原始 MELD 对话生成 NPZ，再比较各模态的误差和余弦相似度。也可以用 `--sample dia0_utt0` 比较一条对应发言，或加 `--modality text`、`audio`、`visual` 比较单模态。零向量的余弦相似度无法定义。数值一致性本身不能证明模型在新素材上的准确率。

命令末尾加 `--predict` 会加载 CDCP 权重，分别以候选特征和参照特征作为独立对话输入，比较最后一句的类别和七类概率。输出记录模型实际运行设备及概率最大差异。该比较使用相同的独立对话上下文，不复现原测试集组批，也不能代替有标注样本的端到端评估。

## 为 CDCP 接入视频特征提取器

项目启动时会尝试读取同目录的 `feature_extractor.py`。[接口示例](feature_extractor.example.py)仅说明格式，不会启用识别。只加载可信的 Python 代码，插件可以执行任意本机操作。添加或修改插件后，需停止原项目服务并重新启动。启动脚本会复用既有服务，单独刷新页面不会重载 Python 代码。

插件声明 `SUPPORTED_MODALITIES`，并实现 `extract_features(video_path, *, modality, device)`。它接收临时视频路径、所选识别方式以及给提取器的设备请求，返回与前述 NPZ 格式相同的数组字典，可附带 `transcript`。视频中的对话分段、发言对齐和说话人编码由提取器负责。CDCP 使用返回的最后一句特征计算结果。上传视频之外的聊天文字、独立音频和图片当前不传给此插件。

桥接器检查数组形状、数值及说话人编码，并调用当前 CDCP 模型。`GET /api/status` 的 `videoModalities` 为插件声明的方式，`model: true` 表示视频回调已加载，并不证明特征兼容或准确。加载失败时 `extractorError` 提示检查服务日志。视频结果的 `device` 是 CDCP 实际运行设备，`extractorDeviceRequested` 是传给提取器的设备请求，提取器自身是否遵循该请求需要另行确认。`preprocessingValidated` 固定为 `false`，需对照已知样本并开展独立评估后才能判断效果。

## 远程 CDCP 客户端基础

[remote_cdcp_client.py](remote_cdcp_client.py) 提供 HTTPS 客户端，可以调用兼容当前接口的远程服务的状态、样本、特征和视频接口。它验证 TLS 证书，使用 Bearer 令牌，拒绝重定向并限制响应大小。远程服务需要实现对应接口并处理认证。客户端支持私有 CA 证书。

远程配置从启动本机服务的进程环境读取。下面的地址和令牌仅为占位示例，不要将真实令牌写入源代码或截图。

```powershell
$env:CDCP_REMOTE_ORIGIN = "https://your-cdcp-service.example"
$env:CDCP_REMOTE_TOKEN = "your-service-token"
# 使用私有 CA 时设置以下变量，公共证书无需设置
# $env:CDCP_REMOTE_CA = "D:\certs\trusted-ca.pem"
.\.venv-cuda\Scripts\python.exe -B server.py --port 8766
```

也可在设置环境变量后运行 `start.cmd`。如果目标端口已有项目服务，启动脚本会复用它，环境变量不会进入旧进程。配置后需确保新服务进程已启动。地址仅接受 HTTPS 站点来源，不包含路径或查询参数。令牌保留在本地服务进程中，不返回给网页。请使用可信 CA、限制服务令牌权限，并避免在共享环境中泄露环境变量。

网页默认使用本地模式。点击顶部“识别 · 本地”后可选择远程 API，确认连接后才读取远程状态。发送视频或特征文件时，每次调用前都需要确认，结果会标明远程来源。取消发送会保留该条消息并显示取消信息。聊天文字和其他附件不会随这些识别请求发送。视频发送后，接收方如何保存和使用素材取决于其配置和隐私政策。

当前已验证本地 HTTPS 测试服务和浏览器切换，尚未配置或验证真实远程 CDCP 服务。现有 `server.py` 只监听回环地址，自身未提供 TLS 或鉴权，不应直接暴露到公网。若需要远程部署，应通过经过配置的 HTTPS 网关提供认证、访问控制、限流和隐私保护，再验证接口及实际模型。远程服务能否识别原始视频取决于它是否实现并验证了特征提取流程。

## 接入独立的视频推理适配器

1. 使用可以运行推理脚本的 Python 环境。把 [示例](model_adapter.example.py) 另存为与 [服务](server.py) 同目录的 `model_adapter.py`。示例中的 `my_inference`、加载函数及字段名都是占位符，请替换为实际工程中的名称。
2. 实现 `predict(path)`。服务会传入上传视频的本机绝对路径字符串。函数负责调用你在实验中使用的预处理和模型推理流程，返回含 `label` 的字典。建议启动时加载一次模型，预测时复用。
3. 重启服务，打开 [状态接口](http://127.0.0.1:8765/api/status)。`model` 为 `true` 说明成功加载了识别函数。若为 `false`，请检查文件名和服务端的加载日志。
4. 用一段已知结果的视频分别跑原推理脚本和网页，对照预测类别、概率及类别顺序。状态接口只检查函数是否可调用，无法确认实际推理效果。

下面是返回值的格式示例，数值只用于说明字段。模型没有提供的可选字段可以省略。

```json
{
  "label": "开心",
  "probabilities": {"开心": 0.72, "平静": 0.23, "悲伤": 0.05},
  "transcript": "今天终于结束了。",
  "modalities": ["视觉", "语音", "文本"]
}
```

概率取值在 0 到 1 之间。请按实验时使用的类别映射和归一化方法处理原始分数，转为 Python 数字后返回。服务补充 `modelName` 和 `elapsedMs`，计时范围仅覆盖一次 `predict` 调用，包含其中的预处理，不含上传和排队。

## 让对话参考情绪

可以独立实现 `reply(messages, emotion)` 并返回一段字符串。`messages` 按时间排序，每条消息包含 `role` 和 `content`。用户发言的角色是 `user`，助手发言的角色是 `assistant`。`emotion` 为前端传回的识别结果或 `None`。建议让回复优先尊重用户自己描述的感受，将预测当作可以向用户确认的线索。接入后状态接口中的 `chat` 会变成 `true`。

## 本地接口

| 请求 | 输入 | 输出 |
| --- | --- | --- |
| `GET /api/status` | 无 | `model`、`chat`、`modelName` |
| `POST /api/device` | JSON，`device` 为 `auto`、`cpu` 或 `cuda` | 实际设备与可用状态 |
| `POST /api/features` | 对齐的四数组 NPZ 文件，上限 8 MiB | 最后一句的融合结果与计时 |
| `POST /api/analyze` | 视频二进制请求体，`Content-Type: video/*`，`X-Filename` 传入经 `encodeURIComponent` 编码的文件名，上限 200 MiB | 识别结果和计时 |
| `POST /api/chat` | `application/json`，包含 `messages` 和 `emotion`，上限 1 MiB | `{"reply":"回复文本"}` |

服务按块写入临时目录，预测结束或抛出异常后清理视频。Windows 下请在预测函数返回前关闭视频读取器及相关子进程。服务默认不向外部发送数据，不保存对话记录。自定义模型函数和浏览器各自负责管理自身数据。

接口出错时返回 `{"error":"说明"}`。未接入相应函数时返回 503，模型输出格式不合要求时返回 502，推理异常时返回 500。运行 `python -B -m unittest discover -s tests -v` 可在随机本机端口测试接口，测试只使用替身函数，无需权重。
