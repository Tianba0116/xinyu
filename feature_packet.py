"""Parse a bounded, numeric, four-array CDCP dialogue archive in memory."""
import io
import zipfile
import zlib

import numpy as np

WIDTHS = {"text": 1024, "visual": 342, "audio": 300, "speakers": 9}
MAX_UNPACKED = 8 * 1024 * 1024


def _read_array(data, key, width):
    # Validate the NPY header before allocating an array. Never deserialize objects.
    stream = io.BytesIO(data)
    version = np.lib.format.read_magic(stream)
    if version == (1, 0):
        header = np.lib.format.read_array_header_1_0
    elif version == (2, 0):
        header = np.lib.format.read_array_header_2_0
    else:
        raise ValueError("请使用 NumPy 标准数值数组。")
    shape, fortran, dtype = header(stream)
    if len(shape) != 2 or not 1 <= shape[0] <= 64 or shape[1] != width:
        raise ValueError(f"{key} 必须为 T × {width}，T 为 1 到 64。")
    if dtype.kind not in "fiub" or len(data) - stream.tell() != dtype.itemsize * shape[0] * width:
        raise ValueError(f"{key} 必须为完整的数值数组。")
    array = np.frombuffer(data, dtype=dtype, offset=stream.tell()).reshape(shape, order="F" if fortran else "C")
    if key == "speakers" and not (np.all((array == 0) | (array == 1)) and np.all(array.sum(axis=1) == 1)):
        raise ValueError("speakers 每行必须恰有一个 1，其余均为 0。")
    with np.errstate(over="ignore", invalid="ignore"):
        result = array.astype(np.float32)
    if not np.isfinite(result).all():
        raise ValueError(f"{key} 含非有限值或超出 float32 范围。")
    return result


def read_features(raw, modality="fusion"):
    if modality == "fusion":
        keys = ("text", "visual", "audio", "speakers")
    elif modality in ("text", "audio", "visual"):
        keys = (modality, "speakers")
    else:
        raise ValueError("不支持的输入模态。")
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            members = archive.infolist()
            names = archive.namelist()
            required = {k + ".npy" for k in keys}
            all_names = {k + ".npy" for k in WIDTHS}
            if len(names) != len(set(names)) or set(names) not in (required, all_names):
                raise ValueError("特征文件需要包含所选模态和 speakers，或完整四个数组。")
            if sum(m.file_size for m in members) > MAX_UNPACKED:
                raise ValueError("特征文件解压后不能超过 8 MiB。")
            if any(m.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED) for m in members):
                raise ValueError("请使用 np.savez 或 np.savez_compressed 保存。")
            arrays = tuple(_read_array(archive.read(key + ".npy"), key, WIDTHS[key])
                           for key in keys)
    except (zipfile.BadZipFile, EOFError, RuntimeError, zlib.error, TypeError, OverflowError) as exc:
        raise ValueError("请上传完整的 .npz 多模态特征文件。") from exc
    if len({len(a) for a in arrays}) != 1:
        raise ValueError("所选模态和说话人数组必须有相同的发言数 T。")
    return arrays
