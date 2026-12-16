import tempfile
import unittest
from pathlib import Path

from research.prepare_media import find_ffmpeg, prepare

ROOT = Path(__file__).resolve().parent.parent


class MediaPreparationTests(unittest.TestCase):
    def test_real_meld_clip_when_available(self):
        source = ROOT / "samples" / "meld" / "train" / "dia722_utt5.mp4"
        if not source.is_file():
            self.skipTest("MELD research clip unavailable")
        try:
            executable = find_ffmpeg()
        except RuntimeError:
            self.skipTest("FFmpeg unavailable")
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "prepared"
            report = prepare(source, output, executable)
            self.assertEqual(report["input_sha256"], "1544a733e6308248b626c10c0ecf3939c19b6496243b728ef94b1ac05ecc36ba")
            self.assertEqual(report["audio"]["sample_rate"], 16000)
            self.assertEqual(report["audio"]["channels"], 1)
            self.assertGreater(report["frames"]["count"], 0)
            self.assertIn("not verified", report["note"])
            self.assertTrue((output / "manifest.json").is_file())
            with self.assertRaises(FileExistsError):
                prepare(source, output, executable)

    def test_missing_video_fails(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaisesRegex(ValueError, "does not exist"):
                prepare(Path(folder) / "missing.mp4", Path(folder) / "output")
            self.assertFalse((Path(folder) / "output").exists())


if __name__ == "__main__":
    unittest.main()
