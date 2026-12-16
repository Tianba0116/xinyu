import io
import json
import os
import pickle
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

import compare_features as tool

ROOT = Path(__file__).resolve().parent.parent


def dataset():
    ids = {1153: [0, 1]}
    speakers = {1153: np.eye(9, dtype=np.float32)[:2]}
    arrays = [None, None, None]
    text = {1153: np.ones((2, 1024), dtype=np.float32)}
    audio = {1153: np.full((2, 300), 2, dtype=np.float32)}
    visual = {1153: np.zeros((2, 342), dtype=np.float32)}
    return (ids, speakers, {}, text, *arrays, audio, visual, {}, set(), {1153}, set())


class CompareTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.path = self.root / "data.pkl"
        with self.path.open("wb") as stream:
            pickle.dump(dataset(), stream, protocol=4)

    def test_single_utterance_and_errors(self):
        reference = tool.read_reference(self.path, 1153, 1, True)
        self.assertEqual(reference["text"].shape, (1, 1024))
        result = tool.compare(reference, reference)
        self.assertEqual(result["text"]["root_mean_square_error"], 0)
        self.assertEqual(result["text"]["mean_cosine_similarity"], 1)
        self.assertIsNone(result["visual"]["mean_cosine_similarity"])
        self.assertEqual(result["visual"]["undefined_cosine_rows_zero_based"], [0])
        self.assertTrue(result["speakers"]["matching"])
        changed = dict(reference)
        changed["speakers"] = np.eye(9, dtype=np.float32)[0:1]
        self.assertEqual(tool.compare(changed, reference)["speakers"]["mismatched_rows_zero_based"], [0])
        changed["text"] = np.zeros((2, 1024), dtype=np.float32)
        with self.assertRaisesRegex(ValueError, "shape mismatch"):
            tool.compare(changed, reference)
        with self.assertRaisesRegex(ValueError, "missing or ambiguous"):
            tool.read_reference(self.path, 1153, 5)

    def test_cli_single_and_dialogue(self):
        reference = tool.read_reference(self.path, 1153)
        packet = self.root / "packet.npz"
        np.savez_compressed(packet, **reference)
        command = [sys.executable, str(ROOT / "compare_features.py"), str(packet), "--dataset", str(self.path)]
        result = subprocess.run(command + ["--dialogue-key", "1153"], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["comparison"]["audio"]["max_absolute_error"], 0)
        self.assertIn("does not establish model accuracy", report["note"])
        result = subprocess.run(command + ["--sample", "dia0_utt0"], capture_output=True, text=True, encoding="utf-8")
        self.assertNotEqual(result.returncode, 0)
        np.savez_compressed(packet, **{name: array[:1] for name, array in reference.items()})
        result = subprocess.run(command + ["--sample", "dia0_utt0"], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["utterance_id"], 0)

    def test_single_modality_and_environment(self):
        reference = tool.read_reference(self.path, 1153)
        packet = self.root / "text.npz"
        np.savez_compressed(packet, text=reference["text"], speakers=reference["speakers"])
        source = self.root / "home" / "data"
        source.mkdir(parents=True)
        (source / "meld_multimodal_features.pkl").write_bytes(self.path.read_bytes())
        env = dict(os.environ, CDCP_HOME=str(source.parent))
        result = subprocess.run([sys.executable, str(ROOT / "compare_features.py"), str(packet), "--dialogue-key", "1153", "--modality", "text"], capture_output=True, text=True, encoding="utf-8", env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(set(json.loads(result.stdout)["comparison"]), {"text", "speakers"})

    def test_reject_unexpected_pickle_global(self):
        with self.assertRaises(pickle.UnpicklingError):
            tool.FeatureReader(io.BytesIO(pickle.dumps(os.system))).load()

    def test_prediction_comparison_keeps_inputs_and_modality_distinct(self):
        candidate, reference = ("candidate",), ("reference",)
        calls = []
        def infer(values, *, modality):
            calls.append((values, modality))
            p = .6 if values is candidate else .4
            return {"label": "joy" if p > .5 else "neutral", "device": "cpu",
                    "probabilities": {"joy": p, "neutral": 1-p}}
        report = tool.compare_predictions(infer, candidate, reference, "audio")
        self.assertEqual(calls, [(candidate, "audio"), (reference, "audio")])
        self.assertEqual(report["candidate_label"], "joy")
        self.assertEqual(report["reference_label"], "neutral")
        self.assertAlmostEqual(report["max_absolute_probability_difference"], .2)
        self.assertIn("standalone dialogue", report["note"])
        with self.assertRaises(ValueError):
            tool.compare_predictions(lambda values, modality: {"probabilities": {"a": float("nan")}}, candidate, reference, "text")


if __name__ == "__main__":
    unittest.main()
