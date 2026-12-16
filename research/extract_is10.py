"""Extract research-only IS10 functionals from prepared WAV files.

The output is not a CDCP feature packet. The original 300-dimensional
selection and normalization are unknown.
"""
import argparse
import json
from pathlib import Path

import numpy as np
import opensmile


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new NPZ output path")
    parser.add_argument("audio", type=Path, nargs="+", help="WAV files in desired order")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Output already exists; choose a new path.")
    smile = opensmile.Smile(feature_set=opensmile.FeatureSet.IS10,
                            feature_level=opensmile.FeatureLevel.Functionals)
    records = []
    names = None
    for path in args.audio:
        vector = smile.process_file(str(path))
        if len(vector) != 1 or (names is not None and names != list(vector.columns)):
            raise ValueError("Unexpected IS10 output shape or feature ordering")
        names = list(vector.columns)
        values = vector.to_numpy(dtype=np.float32)[0]
        if not np.isfinite(values).all():
            raise ValueError(f"Non-finite IS10 features for {path}")
        records.append(values)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    # Exclusive open avoids overwriting an existing file.
    with args.output.open("xb") as stream:
        np.savez_compressed(stream, features=np.stack(records), names=np.asarray(names, dtype=str),
                            inputs=np.asarray([str(p) for p in args.audio], dtype=str))
    print(json.dumps({"opensmile_version": opensmile.__version__, "feature_set": "IS10",
                      "feature_level": "Functionals", "shape": [len(records), len(names)],
                      "output": str(args.output),
                      "note": "Unverified research output. The 300-dimensional CDCP mapping is unknown."},
                     ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
