"""Compare trusted M3Net and CDCP local MELD pickle arrays, without model loading.

Only use downloaded data from trusted sources. The restricted reader is not a
sandbox for arbitrary pickle files. Outputs exact equality by dialogue.
"""
import argparse
import hashlib
import json
import pickle
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from compare_features import FeatureReader


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read(path):
    with path.open("rb") as file:
        return FeatureReader(file).load()


def compare_dict(a, b, numeric=False):
    keys_a, keys_b = set(a), set(b)
    common = keys_a & keys_b
    different = []
    max_error = 0.0
    for key in common:
        x, y = np.asarray(a[key]), np.asarray(b[key])
        if x.shape != y.shape or not np.array_equal(x, y):
            different.append(key)
        if numeric and x.shape == y.shape and x.size:
            max_error = max(max_error, float(np.max(np.abs(x.astype(np.float64) - y.astype(np.float64)))))
    output = {"local_keys": len(keys_a), "upstream_keys": len(keys_b),
              "common_keys": len(common), "matching_dialogues": len(common) - len(different),
              "different_dialogues": len(different), "local_only": len(keys_a - keys_b),
              "upstream_only": len(keys_b - keys_a)}
    if numeric:
        output["maximum_absolute_difference"] = max_error
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cdcp", type=Path)
    parser.add_argument("m3net_raw", type=Path)
    parser.add_argument("m3net_roberta", type=Path)
    args = parser.parse_args()
    paths = (args.cdcp, args.m3net_raw, args.m3net_roberta)
    try:
        local, raw, text = (read(path) for path in paths)
        if len(local) != 13 or len(raw) != 10 or len(text) != 11:
            raise ValueError("Unexpected dataset structure")
        fields = [("ids", 0, raw, 0, False), ("speakers", 1, raw, 1, False),
                  ("labels", 2, raw, 2, False), ("audio", 7, raw, 4, True),
                  ("visual", 8, raw, 5, True), ("sentences", 9, raw, 6, False)]
        fields += [("roberta_" + str(i + 1), 3 + i, text, 3 + i, True) for i in range(4)]
        result = {name: compare_dict(local[li], src[ri], numeric) for name, li, src, ri, numeric in fields}
        result["split_sets"] = {"train_equal": set(local[10]) == set(raw[7]),
                                "test_equal": set(local[11]) == set(raw[8])}
        print(json.dumps({"sha256": {p.name: sha256(p) for p in paths}, "comparison": result,
                          "note": "Matching precomputed arrays does not reproduce or validate raw-media extraction."},
                         ensure_ascii=False, indent=2, allow_nan=False))
    except (OSError, ValueError, KeyError, pickle.UnpicklingError, EOFError) as exc:
        parser.exit(2, f"Comparison failed: {exc}\n")


if __name__ == "__main__":
    main()
