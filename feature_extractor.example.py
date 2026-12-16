"""特征提取器接口示例，文件本身不会启用视频识别。

取得训练所用提取代码和权重后，将实现另存为 feature_extractor.py。
只安装来源可信的 Python 插件。提取过程和模型是否兼容需要单独核验。
"""

EXTRACTOR_NAME = "待接入的特征提取器"
SUPPORTED_MODALITIES = ("fusion", "text", "audio", "visual")


def extract_features(video_path, *, modality, device):
    """从视频生成对齐特征。

    video_path 是临时文件路径，函数返回前应关闭文件及子进程。
    device 是给提取器的设备请求，如 cpu 或 cuda，提取器负责自身设备管理。
    融合模式返回 text、visual、audio、speakers 四个数组。
    单模态返回所选模态及 speakers。所有数组的第一维是同一对话的
    发言数 T，范围 1 到 64。text、visual、audio 的维度分别是
    T×1024、T×342、T×300，speakers 为 T×9 的独热编码。
    字典可包含 transcript 字符串。模型预测对话中最后一句。
    """
    raise NotImplementedError("请接入训练时使用的特征提取流程。")
