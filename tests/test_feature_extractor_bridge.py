import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from feature_extractor_bridge import FeatureExtractorBridge, load_extractor


def packet(n=2):
    return {"text": np.ones((n, 1024)), "visual": np.ones((n, 342)),
            "audio": np.ones((n, 300)), "speakers": np.eye(9)[:n],
            "transcript": "known test text"}


class BridgeTests(unittest.TestCase):
    def make_bridge(self, output=None, modes=("fusion", "text", "audio", "visual")):
        calls = []
        def extract(path, *, modality, device):
            calls.append((path, modality, device))
            return packet() if output is None else output
        return FeatureExtractorBridge(SimpleNamespace(
            extract_features=extract, SUPPORTED_MODALITIES=modes, EXTRACTOR_NAME="test"), "local"), calls

    def test_real_extractor_contract_and_modes(self):
        bridge, calls = self.make_bridge()
        seen = []
        def infer(arrays, *, modality):
            seen.append((modality, [x.shape for x in arrays], [x.dtype for x in arrays]))
            return {"label": "中性", "device": "cuda", "probabilities": {"中性": 1.0}}
        for modality, shapes in (("fusion", [(2, 1024), (2, 342), (2, 300), (2, 9)]),
                                 ("text", [(2, 1024), (2, 9)]),
                                 ("audio", [(2, 300), (2, 9)]),
                                 ("visual", [(2, 342), (2, 9)])):
            result = bridge.predict("a.mp4", modality=modality, device="cuda", infer_features=infer)
            self.assertEqual(seen[-1][0:2], (modality, shapes))
            self.assertTrue(all(t == np.float32 for t in seen[-1][2]))
            self.assertEqual(result["device"], "cuda")
            self.assertEqual(result["extractorDeviceRequested"], "cuda")
            self.assertEqual(result["source"], "raw_media_experimental")
            self.assertFalse(result["preprocessingValidated"])
            self.assertEqual(result["transcript"], "known test text")
        self.assertEqual(calls[0], ("a.mp4", "fusion", "cuda"))

    def test_invalid_extractor_and_bad_features(self):
        with self.assertRaises(ValueError):
            FeatureExtractorBridge(SimpleNamespace(SUPPORTED_MODALITIES=("fusion",)), "bad")
        with self.assertRaises(ValueError):
            FeatureExtractorBridge(SimpleNamespace(extract_features=lambda *a: None,
                                                   SUPPORTED_MODALITIES=("unknown",)), "bad")
        for change in ({"text": np.zeros((2, 1023))}, {"text": np.ones((2, 1024), dtype=object)},
                       {"text": np.full((2, 1024), np.nan)}, {"speakers": np.ones((2, 9))},
                       {"audio": np.zeros((1, 300))}, {"transcript": 4}):
            bridge, _ = self.make_bridge({**packet(), **change})
            with self.assertRaises(ValueError):
                bridge.predict("a.mp4", modality="fusion", device="cpu", infer_features=lambda *a, **k: {})
        bridge, _ = self.make_bridge(modes=("text",))
        with self.assertRaises(ValueError):
            bridge.predict("a.mp4", modality="audio", device="cpu", infer_features=lambda *a, **k: {})

    def test_load_is_optional_and_uses_trusted_module(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "feature_extractor.py"
            self.assertIsNone(load_extractor(path))
            path.write_text('SUPPORTED_MODALITIES = ("text",)\ndef extract_features(path, *, modality, device):\n    return {}\n', encoding="utf-8")
            bridge = load_extractor(path)
            self.assertEqual(bridge.name, "feature_extractor")
            self.assertEqual(bridge.supported_modalities, ("text",))


if __name__ == "__main__":
    unittest.main()
