"""Compare a CDCP feature packet with the locally stored MELD features.

Only read a trusted local dataset pickle. A restricted unpickler reduces the
available object types but is not a general sandbox for untrusted files.
"""
import argparse
import json
import os
import pickle
import re
from pathlib import Path

import numpy as np

from feature_packet import MAX_UNPACKED, WIDTHS, read_features


class FeatureReader(pickle.Unpickler):
    """Allow the NumPy objects used by the existing local MELD dataset."""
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


def read_reference(path, dialogue_key, utterance=None, test_only=False):
    with Path(path).open("rb") as stream:
        data = FeatureReader(stream).load()
    if not isinstance(data, (list, tuple)) or len(data) != 13:
        raise ValueError("Unrecognized MELD dataset format")
    ids, speakers, _, text, _, _, _, audio, visual, _, _, test, _ = data
    if test_only and dialogue_key not in test:
        raise ValueError("Sample is not present in the MELD test split")
    if dialogue_key not in ids:
        raise ValueError(f"Dialogue key {dialogue_key} not found")
    utterance_ids = list(ids[dialogue_key])
    selected = slice(None)
    if utterance is not None:
        indices = [index for index, value in enumerate(utterance_ids) if value == utterance]
        if len(indices) != 1:
            raise ValueError(f"Utterance {utterance} is missing or ambiguous")
        selected = slice(indices[0], indices[0] + 1)
    arrays = {}
    for name, source in (("text", text), ("visual", visual), ("audio", audio), ("speakers", speakers)):
        array = np.asarray(source[dialogue_key], dtype=np.float32)
        if array.shape != (len(utterance_ids), WIDTHS[name]) or not np.isfinite(array).all():
            raise ValueError(f"Invalid reference array for {name}")
        arrays[name] = array[selected]
    return arrays


def compare(candidate, reference):
    """Compare aligned arrays. Cosine is undefined for either zero vector."""
    result = {}
    for name, values in candidate.items():
        original = reference[name]
        if values.shape != original.shape:
            raise ValueError(f"{name} shape mismatch: packet {values.shape}, reference {original.shape}")
        if name == "speakers":
            mismatch = np.flatnonzero(np.any(values != original, axis=1)).tolist()
            result[name] = {"matching": not mismatch, "mismatched_rows_zero_based": mismatch}
            continue
        a, b = values.astype(np.float64), original.astype(np.float64)
        difference = a - b
        norms = np.linalg.norm(a, axis=1) * np.linalg.norm(b, axis=1)
        valid = norms > 0
        cosine = np.sum(a[valid] * b[valid], axis=1) / norms[valid]
        cosine = np.clip(cosine, -1.0, 1.0)
        result[name] = {
            "shape": list(values.shape),
            "mean_absolute_error": float(np.mean(np.abs(difference))),
            "root_mean_square_error": float(np.sqrt(np.mean(difference ** 2))),
            "max_absolute_error": float(np.max(np.abs(difference))),
            "mean_cosine_similarity": float(np.mean(cosine)) if len(cosine) else None,
            "min_cosine_similarity": float(np.min(cosine)) if len(cosine) else None,
            "undefined_cosine_rows_zero_based": np.flatnonzero(~valid).tolist(),
        }
    return result


def compare_predictions(infer, candidate, reference, modality):
    """Run the same standalone dialogue through CDCP for both feature sets."""
    first = infer(candidate, modality=modality)
    second = infer(reference, modality=modality)
    a, b = first.get("probabilities"), second.get("probabilities")
    if not isinstance(a, dict) or not isinstance(b, dict) or not a or set(a) != set(b):
        raise ValueError("Incompatible model probability outputs")
    delta = {label: float(a[label]) - float(b[label]) for label in a}
    if not all(np.isfinite(value) for value in delta.values()):
        raise ValueError("Non-finite model probability output")
    return {
        "candidate_label": first.get("label"), "reference_label": second.get("label"),
        "candidate_probabilities": a, "reference_probabilities": b,
        "probability_difference": delta,
        "max_absolute_probability_difference": max(abs(value) for value in delta.values()),
        "model_device": first.get("device"),
        "note": "Both inputs are independently evaluated as one standalone dialogue. "
                "The original evaluation batch and unseen-data accuracy are not reproduced here.",
    }


def main(argv=None):
    default = Path(os.environ.get("CDCP_HOME", Path(__file__).resolve().parent.parent / "CDCP")) / "data" / "meld_multimodal_features.pkl"
    parser = argparse.ArgumentParser(description="Compare a numeric NPZ packet against trusted local MELD features without loading model weights.")
    parser.add_argument("packet", type=Path, help="NPZ file in the feature_packet format")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--dialogue-key", type=int, help="Original MELD feature dataset dialogue key")
    group.add_argument("--sample", help="MELD test sample ID such as dia0_utt0")
    parser.add_argument("--utterance", type=int, help="Utterance ID within --dialogue-key, otherwise compare the entire dialogue")
    parser.add_argument("--modality", choices=("fusion", "text", "visual", "audio"), default="fusion")
    parser.add_argument("--dataset", type=Path, default=default, help="Trusted local pickle, defaults to CDCP_HOME/data/meld_multimodal_features.pkl")
    parser.add_argument("--predict", action="store_true", help="Also compare actual CDCP outputs for the packet and reference")
    args = parser.parse_args(argv)
    if args.sample:
        if args.utterance is not None:
            parser.error("--utterance cannot be combined with --sample")
        match = re.fullmatch(r"dia(\d+)_utt(\d+)", args.sample)
        if not match:
            parser.error("--sample must look like dia0_utt0")
        key, utterance = int(match[1]) + 1153, int(match[2])
    else:
        key, utterance = args.dialogue_key, args.utterance
    try:
        if args.packet.stat().st_size > MAX_UNPACKED:
            raise ValueError("NPZ file exceeds 8 MiB")
        arrays = read_features(args.packet.read_bytes(), args.modality)
        names = ("text", "visual", "audio", "speakers") if args.modality == "fusion" else (args.modality, "speakers")
        reference = read_reference(args.dataset, key, utterance, bool(args.sample))
        output = {"dialogue_key": key, "utterance_id": utterance, "modality": args.modality,
                  "comparison": compare(dict(zip(names, arrays)), reference),
                  "note": "Numerical similarity alone does not establish model accuracy or validate the complete preprocessing pipeline."}
        if args.predict:
            # CDCP is loaded only for this optional check, preserving the lightweight default.
            from cdcp_adapter import infer_features
            original = tuple(reference[name] for name in names)
            output["prediction_comparison"] = compare_predictions(infer_features, arrays, original, args.modality)
    except (OSError, ValueError, KeyError, pickle.UnpicklingError, EOFError) as exc:
        parser.exit(2, f"Error: {exc}\n")
    # ASCII JSON is portable through Windows console encodings and PowerShell pipes.
    print(json.dumps(output, ensure_ascii=True, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
