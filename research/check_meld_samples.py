"""Run CDCP on existing features corresponding to local MELD training clips.

This does not extract features from video. Training samples are not a test set.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from compare_features import read_reference
from cdcp_adapter import FEATURES, FeatureReader, LABELS, infer_features

PAIRS = ((0, 0), (0, 3), (159, 1), (722, 5), (682, 6))


def main():
    with FEATURES.open("rb") as stream:
        dataset = FeatureReader(stream).load()
    results = []
    for key, utterance in PAIRS:
        arrays = read_reference(FEATURES, key, utterance)
        features = tuple(arrays[name] for name in ("text", "visual", "audio", "speakers"))
        result = infer_features(features, modality="fusion")
        position = list(dataset[0][key]).index(utterance)
        results.append({"sample": f"train/dia{key}_utt{utterance}",
                        "prediction": result["label"], "probabilities": result["probabilities"],
                        "reference_label": LABELS[int(dataset[2][key][position])],
                        "device": result["device"]})
    print(json.dumps({"source": "precomputed_train_features", "context": "single utterance",
                      "note": "Video is not processed. Training data cannot establish independent accuracy.",
                      "results": results}, indent=2, ensure_ascii=True, allow_nan=False))


if __name__ == "__main__":
    main()
