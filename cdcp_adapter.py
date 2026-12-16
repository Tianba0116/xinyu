"""Local CDCP inference on the MELD test features used by the original evaluator."""
import argparse
import logging
import os
import pickle
import sys
from pathlib import Path

import numpy as np
import torch
from torch.nn.utils.rnn import pad_sequence
from cdcp_modes import _head_forward_group

ROOT = Path(__file__).resolve().parent
SOURCE = Path(os.environ.get("CDCP_HOME", ROOT.parent / "CDCP")).resolve()
FEATURES = SOURCE / "data" / "meld_multimodal_features.pkl"
MODEL_NAME = "CDCP · MELD"
# Cross-checked ID by ID against the 2,610 test labels of the MELD split.
LABELS = ("中性", "惊讶", "恐惧", "悲伤", "喜悦", "厌恶", "愤怒")
MODALITIES = ["fusion", "text", "audio", "visual"]
MODALITY_NAMES = {"fusion": ["文本", "视觉", "音频"], "text": ["文本"],
                  "audio": ["音频"], "visual": ["视觉"]}
MODALITY_INDEX = {"text": 0, "visual": 1, "audio": 2}
# Training split identifiers are intentionally separate from MELD test IDs,
# which use the same dia/utt spelling and refer to different material.
VIDEO_SAMPLE_KEYS = {"dia0_utt0": (0, 0), "dia0_utt3": (0, 3),
                     "dia159_utt1": (159, 1), "dia722_utt5": (722, 5),
                     "dia682_utt6": (682, 6)}


class FeatureReader(pickle.Unpickler):
    """Read the local dataset. No pickle file is accepted over HTTP."""
    def find_class(self, module, name):
        allowed = {
            ("builtins", "set"): set,
            ("numpy", "dtype"): np.dtype,
            ("numpy", "ndarray"): np.ndarray,
            ("numpy.core._multiarray_umath", "_reconstruct"): np.core.multiarray._reconstruct,
            ("numpy.core.multiarray", "_reconstruct"): np.core.multiarray._reconstruct,
            ("numpy.core.multiarray", "scalar"): np.core.multiarray.scalar,
        }
        if (module, name) not in allowed:
            raise pickle.UnpicklingError(f"Unexpected dataset object {module}.{name}")
        return allowed[module, name]


def load_model(device="cpu"):
    paths = list((ROOT / "model").rglob("best_meld.pt"))
    if len(paths) != 1 or not (SOURCE / "model.py").is_file():
        raise FileNotFoundError("Expected exactly one best_meld.pt and CDCP_HOME/model.py")
    sys.path.insert(0, str(SOURCE))
    try:
        from model import CDCP
    finally:
        sys.path.pop(0)
    torch.set_num_threads(min(4, torch.get_num_threads()))
    with torch.serialization.safe_globals([argparse.Namespace, np.core.multiarray.scalar,
                                           np.dtype, type(np.dtype(np.float64))]):
        ckpt = torch.load(paths[0], map_location="cpu", weights_only=True, mmap=True)
    a = ckpt["args"]
    if a.Dataset != "MELD" or a.batch_size < 1:
        raise ValueError("Wrong CDCP checkpoint")
    with torch.device("meta"):
        net = CDCP(a, a.Dataset, a.temp, 1024, 342, 300, a.n_head,
                   n_classes=7, hidden_dim=a.hidden_dim, n_speakers=9, dropout=a.dropout)
    net.load_state_dict(ckpt["model_state_dict"], strict=True, assign=True)
    net = net.eval().to(device)
    return net, a.batch_size


def load_features():
    with FEATURES.open("rb") as stream:
        data = FeatureReader(stream).load()
    ids, speakers, targets, text, _, _, _, audio, visual, sentences, train, test, _ = data
    # Preserve eval.py's ordering. CDCP computes a threshold across the batch.
    keys = list(test)
    if len(keys) != 280 or min(keys) != 1153 or max(keys) != 1432:
        raise ValueError("Unrecognized MELD split")
    vectors, index, samples, references = [], {}, {}, []
    for i, key in enumerate(keys):
        n = len(ids[key])
        arrays = []
        for column, width in ((text, 1024), (visual, 342), (audio, 300), (speakers, 9)):
            arr = np.asarray(column[key], dtype=np.float32)
            if arr.shape != (n, width) or not np.isfinite(arr).all():
                raise ValueError(f"Invalid features for dialogue {key}")
            arrays.append(torch.from_numpy(arr))
        vectors.append(tuple(arrays))
        for pos, uid in enumerate(ids[key]):
            name = f"dia{key - 1153}_utt{uid}"
            index[name] = (i, pos)
            samples[name] = str(sentences[key][pos]).translate({145: 8216, 146: 8217, 147: 8220, 148: 8221})
        references.append(targets[key])
    if len(samples) != 2610:
        raise ValueError("Incomplete MELD test set")
    video_samples = {}
    for name, (key, utterance_id) in VIDEO_SAMPLE_KEYS.items():
        if key not in train or key in test or key not in ids:
            raise ValueError(f"Invalid training sample dialogue {key}")
        matches = [i for i, value in enumerate(ids[key]) if value == utterance_id]
        if len(matches) != 1:
            raise ValueError(f"Missing or ambiguous training sample {name}")
        arrays = []
        for column, width in ((text, 1024), (visual, 342), (audio, 300), (speakers, 9)):
            arr = np.asarray(column[key], dtype=np.float32)
            if arr.shape != (len(ids[key]), width) or not np.isfinite(arr).all():
                raise ValueError(f"Invalid features for training sample {name}")
            arrays.append(arr[matches[0]:matches[0] + 1].copy())
        if not (np.all((arrays[3] == 0) | (arrays[3] == 1)) and arrays[3].sum() == 1):
            raise ValueError(f"Invalid speaker for training sample {name}")
        video_samples[name] = tuple(arrays)
    return vectors, index, samples, references, video_samples


NET, BATCH = load_model()
VECTORS, INDEX, SAMPLES, REFERENCES, VIDEO_SAMPLES = load_features()
ACTIVE_DEVICE = "cpu"
REQUESTED_DEVICE = "auto"
DEVICE_REASON = ""


@torch.inference_mode()
def forward_group(group, net=None, device=None):
    net = NET if net is None else net
    device = ACTIVE_DEVICE if device is None else device
    lengths = [len(item[0]) for item in group]
    t, v, a, speaker = (pad_sequence(col) for col in zip(*group))
    mask = pad_sequence([torch.ones(n) for n in lengths], batch_first=True)
    t, v, a, speaker, mask = (x.to(device) for x in (t, v, a, speaker, mask))
    prob = net(t, v, a, mask, speaker.permute(1, 0, 2), lengths)[4]
    if not torch.isfinite(prob).all() or not torch.allclose(prob.sum(-1), torch.ones_like(mask), atol=1e-5):
        raise ValueError("Invalid CDCP probability distribution")
    return prob.cpu()


def cuda_support():
    """Check the runtime and compiled GPU architecture without moving the model."""
    if torch.version.cuda is None:
        return False, "当前 PyTorch 是 CPU 版本，尚未安装支持 CUDA 的版本。", ""
    try:
        if not torch.cuda.is_available():
            return False, "PyTorch 无法使用 CUDA，请检查显卡、驱动和运行环境。", ""
        name = torch.cuda.get_device_name(0)
        major, minor = torch.cuda.get_device_capability(0)
        arch = f"sm_{major}{minor}"
        supported = torch.cuda.get_arch_list()
        if arch not in supported:
            return False, f"当前 PyTorch 不支持显卡架构 {arch}，请安装兼容版本。", name
        return True, "", name
    except Exception as exc:
        return False, f"无法检查 CUDA 设备：{exc}", ""


def device_status():
    available, reason, name = cuda_support()
    if DEVICE_REASON:
        reason = DEVICE_REASON
    if ACTIVE_DEVICE == "cpu":
        actual_name = "CPU"
    else:
        actual_name = name or "CUDA GPU"
    status = {"requested": REQUESTED_DEVICE, "actual": ACTIVE_DEVICE,
              "cudaAvailable": available, "cudaReason": reason,
              "name": actual_name, "torchVersion": str(torch.__version__)}
    if ACTIVE_DEVICE == "cuda":
        try:
            free, total = torch.cuda.mem_get_info(0)
            status["memory"] = {"allocatedMiB": round(torch.cuda.memory_allocated(0) / 1048576),
                                "reservedMiB": round(torch.cuda.memory_reserved(0) / 1048576),
                                "freeMiB": round(free / 1048576),
                                "totalMiB": round(total / 1048576)}
        except Exception:
            # Device accounting is informational and must not hide a usable model.
            pass
    return status


def set_device(requested):
    """Switch only after a fresh target model completes a forward pass.

    The HTTP service serializes this operation with inference using model_lock.
    On error, the original model and device stay intact.
    """
    global NET, BATCH, ACTIVE_DEVICE, REQUESTED_DEVICE, DEVICE_REASON
    if requested not in ("auto", "cpu", "cuda"):
        raise ValueError("设备只能选择 auto、cpu 或 cuda。")
    available, reason, _ = cuda_support()
    if requested == "cuda" and not available:
        raise ValueError(reason)
    target = "cuda" if available and requested in ("auto", "cuda") else "cpu"
    if target != ACTIVE_DEVICE:
        candidate = None
        try:
            candidate, batch = load_model(target)
            # A successful device transfer alone does not prove the kernels work.
            forward_group([VECTORS[0]], candidate, target)
        except Exception as exc:
            del candidate
            if target == "cuda":
                torch.cuda.empty_cache()
            message = f"无法切换到 {target.upper()}，原设备保持不变：{exc}"
            if requested == "auto" and ACTIVE_DEVICE == "cpu":
                REQUESTED_DEVICE = "auto"
                DEVICE_REASON = message
                return device_status()
            raise RuntimeError(message) from exc
        old = NET
        NET, BATCH = candidate, batch
        ACTIVE_DEVICE = target
        del old
        if target == "cpu" and torch.version.cuda is not None:
            torch.cuda.empty_cache()
    REQUESTED_DEVICE = requested
    DEVICE_REASON = reason if requested == "auto" and target == "cpu" else ""
    return device_status()


def initialize_device():
    global REQUESTED_DEVICE, DEVICE_REASON
    requested = os.environ.get("CDCP_DEVICE", "auto").strip().lower()
    if requested not in ("auto", "cpu", "cuda"):
        raise ValueError("CDCP_DEVICE must be auto, cpu, or cuda")
    try:
        set_device(requested)
    except (ValueError, RuntimeError) as exc:
        # The CPU model is already loaded and remains usable. Surface fallback.
        REQUESTED_DEVICE = requested
        DEVICE_REASON = str(exc)


initialize_device()


def forward(start):
    return forward_group(VECTORS[start:start+BATCH])


def infer_features(features, modality="fusion"):
    inputs = tuple(torch.from_numpy(array) for array in features)
    if modality == "fusion":
        scores = forward_group([inputs])[0, -1]
    elif modality in MODALITY_INDEX:
        scores = _head_forward_group(NET, modality, [inputs], ACTIVE_DEVICE)[0, -1].cpu()
    else:
        raise ValueError("不支持的输入模态。")
    return {
        "label": LABELS[int(scores.argmax())],
        "probabilities": dict(zip(LABELS, scores.tolist())),
        "modalities": MODALITY_NAMES[modality],
        "modality": modality,
        "dialogueLength": len(inputs[0]),
        "source": "uploaded_features",
        "device": ACTIVE_DEVICE,
    }


def infer_sample(key, modality="fusion"):
    row, pos = INDEX[key]
    batch_id, local = divmod(row, BATCH)
    start = batch_id * BATCH
    if modality == "fusion":
        scores = forward(start)[local, pos]
    elif modality in MODALITY_INDEX:
        offset = MODALITY_INDEX[modality]
        group = [(item[offset], item[3]) for item in VECTORS[start:start+BATCH]]
        scores = _head_forward_group(NET, modality, group, ACTIVE_DEVICE)[local, pos].cpu()
    else:
        raise ValueError("不支持的输入模态。")
    return {
        "label": LABELS[int(scores.argmax())],
        "probabilities": dict(zip(LABELS, scores.tolist())),
        "transcript": SAMPLES[key],
        "modalities": MODALITY_NAMES[modality],
        "modality": modality,
        "dialogueLength": len(VECTORS[row][0]),
        "batchSize": min(BATCH, len(VECTORS) - batch_id * BATCH),
        "source": "meld_features",
        "device": ACTIVE_DEVICE,
    }


def infer_video_sample(key, modality="fusion"):
    """Infer one selected training utterance from its existing features."""
    if key not in VIDEO_SAMPLES or modality not in MODALITIES:
        raise ValueError("视频样例或识别方式无效。")
    group = VIDEO_SAMPLES[key]
    selected = group if modality == "fusion" else (group[MODALITY_INDEX[modality]], group[3])
    result = infer_features(selected, modality=modality)
    return {**result, "source": "train_precomputed"}


# The optional extractor is separate from the CDCP adapter so that adding a
# preprocessing pipeline does not remove feature inference or device controls.
VIDEO_EXTRACTOR_ERROR = ""
try:
    from feature_extractor_bridge import load_extractor
    VIDEO_EXTRACTOR = load_extractor(ROOT / "feature_extractor.py")
except Exception:
    logging.exception("视频特征提取器加载失败")
    VIDEO_EXTRACTOR = None
    VIDEO_EXTRACTOR_ERROR = "视频特征提取器加载失败，请检查服务日志。"

if VIDEO_EXTRACTOR is not None:
    VIDEO_MODALITIES = list(VIDEO_EXTRACTOR.supported_modalities)

    def predict(path, *, modality="fusion"):
        return VIDEO_EXTRACTOR.predict(path, modality=modality, device=ACTIVE_DEVICE,
                                       infer_features=infer_features)


if __name__ == "__main__":
    matrix = np.zeros((7, 7), dtype=int)
    for start in range(0, len(VECTORS), BATCH):
        predictions = forward(start).argmax(-1)
        for seq, truth in zip(predictions, REFERENCES[start:start+BATCH]):
            for pred, actual in zip(seq.tolist(), truth):
                matrix[actual, pred] += 1
        print(f"evaluated {matrix.sum()} utterances", flush=True)
    right = matrix.diagonal()
    recall_count = matrix.sum(axis=1)
    f1 = 2 * right / (recall_count + matrix.sum(axis=0))
    print(matrix)
    print(f"Acc={right.sum()/matrix.sum():.2%} WF1={np.average(f1, weights=recall_count):.2%}")
