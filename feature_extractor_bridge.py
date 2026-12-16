"""Bridge a trusted local video feature extractor to CDCP feature inference.

The extractor is optional. Installing this bridge alone does not extract video
features or establish compatibility with a checkpoint's training pipeline.
"""

import importlib.util
from pathlib import Path

import numpy as np

from feature_packet import WIDTHS


MODALITIES = ("fusion", "text", "audio", "visual")


def _validated_arrays(result, modality):
    if not isinstance(result, dict):
        raise ValueError("特征提取器必须返回字典。")
    if modality not in MODALITIES:
        raise ValueError("不支持该识别模态。")
    names = ("text", "visual", "audio", "speakers") if modality == "fusion" else (modality, "speakers")
    arrays = []
    for name in names:
        if name not in result:
            raise ValueError(f"特征提取器缺少 {name}。")
        try:
            array = np.asarray(result[name])
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{name} 不是有效的数值数组。") from exc
        if array.ndim != 2 or not 1 <= array.shape[0] <= 64 or array.shape[1] != WIDTHS[name]:
            raise ValueError(f"{name} 必须为 T × {WIDTHS[name]}，T 为 1 到 64。")
        if array.dtype.kind not in "fiub":
            raise ValueError(f"{name} 必须为数值数组。")
        if name == "speakers" and not (np.all((array == 0) | (array == 1)) and np.all(array.sum(axis=1) == 1)):
            raise ValueError("speakers 每行必须恰有一个 1，其余均为 0。")
        with np.errstate(over="ignore", invalid="ignore"):
            array = array.astype(np.float32)
        if not np.isfinite(array).all():
            raise ValueError(f"{name} 含非有限值或超出 float32 范围。")
        arrays.append(array)
    if len({len(a) for a in arrays}) != 1:
        raise ValueError("所选模态和说话人数组必须有相同的发言数 T。")
    return tuple(arrays)


class FeatureExtractorBridge:
    def __init__(self, module, name):
        extractor = getattr(module, "extract_features", None)
        modalities = getattr(module, "SUPPORTED_MODALITIES", None)
        if not callable(extractor):
            raise ValueError("特征提取器必须提供 extract_features 函数。")
        if (not isinstance(modalities, (list, tuple, set, frozenset)) or not modalities
                or any(not isinstance(x, str) or x not in MODALITIES for x in modalities)):
            raise ValueError("SUPPORTED_MODALITIES 必须包含有效的识别模态。")
        self.supported_modalities = tuple(mode for mode in MODALITIES if mode in modalities)
        label = getattr(module, "EXTRACTOR_NAME", name)
        if not isinstance(label, str) or not label.strip():
            raise ValueError("EXTRACTOR_NAME 必须为非空文本。")
        self.name = label.strip()
        self._extract = extractor

    def predict(self, video_path, *, modality, device, infer_features):
        if modality not in self.supported_modalities:
            raise ValueError("特征提取器不支持该识别模态。")
        if not callable(infer_features):
            raise ValueError("情绪模型推理函数不可用。")
        features = self._extract(str(video_path), modality=modality, device=device)
        arrays = _validated_arrays(features, modality)
        transcript = features.get("transcript")
        if transcript is not None and not isinstance(transcript, str):
            raise ValueError("transcript 必须为文本。")
        output = infer_features(arrays, modality=modality)
        if not isinstance(output, dict):
            raise ValueError("模型推理必须返回字典。")
        output = {**output, "source": "raw_media_experimental", "modality": modality,
                  "extractorName": self.name, "extractorDeviceRequested": device,
                  "preprocessingValidated": False}
        if transcript is not None:
            output["transcript"] = transcript
        return output


def load_extractor(path):
    """Load trusted Python code from path, or return None when absent."""
    path = Path(path)
    if not path.is_file():
        return None
    spec = importlib.util.spec_from_file_location("local_feature_extractor", path)
    if spec is None or spec.loader is None:
        raise ValueError("无法加载特征提取器。")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return FeatureExtractorBridge(module, path.stem)
