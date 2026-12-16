"""Exercise the HTTP boundary without needing a GPU or model weights."""

import io
import json
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import quote

import server


class ServiceTest(unittest.TestCase):
    def setUp(self):
        self.http = server.Server(0, SimpleNamespace(MODEL_NAME="单元测试"))
        self.thread = threading.Thread(
            target=self.http.serve_forever, kwargs={"poll_interval": .01})
        self.thread.start()
        self.addCleanup(self.http.server_close)
        self.addCleanup(self.thread.join)
        self.addCleanup(self.http.shutdown)

    def request(self, path, data=None, mime="video/mp4"):
        if isinstance(data, dict):
            data = json.dumps(data).encode()
            mime = "application/json"
        conn = HTTPConnection(*self.http.server_address, timeout=5)
        self.addCleanup(conn.close)
        conn.request("GET" if data is None else "POST", path, body=data,
                     headers={"Content-Type": mime, "X-Filename": quote("样本.MP4")})
        response = conn.getresponse()
        body = response.read()
        if response.headers.get_content_type() == "application/json":
            body = json.loads(body)
        return response.status, body

    def test_video_to_reply(self):
        received = []
        sample = b"x" * (1024 * 1024 + 1)

        def predict(path):
            received.append(Path(path))
            self.assertEqual(Path(path).suffix, ".mp4")
            self.assertEqual(Path(path).read_bytes(), sample)
            return {"label": "开心", "probabilities": {"开心": .9, "平静": .1},
                    "transcript": "结束了", "modalities": ["视觉", "语音"]}

        self.http.predict = predict
        self.http.reply = lambda messages, emotion: messages[-1]["content"] + emotion["label"]
        self.assertEqual(self.request("/api/status"), (200, {
            "serviceRevision": server.SERVICE_REVISION,
            "model": True, "chat": True, "modelName": "单元测试"}))
        status, result = self.request("/api/analyze", sample)
        self.assertEqual(status, 200)
        self.assertFalse(received[0].exists())
        self.assertEqual(result["modelName"], "单元测试")
        self.assertGreaterEqual(result["elapsedMs"], 0)
        self.assertEqual(result["probabilities"]["开心"], .9)
        self.assertEqual(result["transcript"], "结束了")
        status, reply = self.request("/api/chat", {
            "messages": [{"role": "user", "content": "今天"}], "emotion": result})
        self.assertEqual((status, reply), (200, {"reply": "今天开心"}))

    def test_video_modality_and_provenance(self):
        calls = []
        self.http.video_modalities = ["fusion", "audio"]

        def predict(path, *, modality):
            calls.append((Path(path).read_bytes(), modality))
            return {"label": "中性", "probabilities": {"中性": 1.0},
                    "modalities": ["音频"], "modality": modality, "device": "cuda",
                    "source": "raw_media_experimental", "extractorName": "test",
                    "extractorDeviceRequested": "cuda", "preprocessingValidated": False}

        self.http.predict = predict
        self.assertEqual(self.request("/api/status")[1]["videoModalities"], ["fusion", "audio"])
        code, result = self.request("/api/analyze?modality=audio", b"video")
        self.assertEqual(code, 200)
        self.assertEqual(calls, [(b"video", "audio")])
        self.assertFalse(result["preprocessingValidated"])
        self.assertEqual(result["extractorName"], "test")
        self.assertEqual(self.request("/api/analyze?modality=text", b"video")[0], 400)
        self.assertEqual(self.request("/api/analyze?modality=audio&modality=fusion", b"video")[0], 400)
        self.http.predict = lambda *args, **kwargs: (_ for _ in ()).throw(ValueError("无法提取特征"))
        self.assertEqual(self.request("/api/analyze?modality=audio", b"video"), (422, {"error": "无法提取特征"}))

    def test_remote_proxy_is_explicit_and_keeps_local_mode(self):
        calls = []
        class Remote:
            def status(self):
                calls.append("status")
                return {"model": True, "chat": False, "modelName": "remote", "features": True}
            def samples(self):
                calls.append("samples")
                return [{"id": "dia0_utt0", "text": "hello"}]
            def sample(self, key, modality):
                calls.append(("sample", key, modality))
                return {"label": "中性", "probabilities": {"中性": 1}, "modalities": ["文本"]}
            def features(self, raw, modality):
                calls.append(("features", raw, modality))
                return {"label": "中性", "probabilities": {"中性": 1}, "modalities": ["文本"]}
            def video(self, path, modality, content_type):
                calls.append(("video", Path(path).read_bytes(), modality, content_type))
                return {"label": "中性", "probabilities": {"中性": 1}, "modalities": ["视觉"]}
        self.http.remote_client = Remote()
        self.http.remote_origin = "https://example.org"
        self.assertEqual(self.request("/api/status")[1]["remoteOrigin"], "https://example.org")
        self.assertEqual(calls, [])
        self.assertEqual(self.request("/api/remote/status")[0], 403)

        def remote_request(path, data=None, mime="application/json", origin=None, host=None, site=None):
            conn = HTTPConnection(*self.http.server_address, timeout=5)
            self.addCleanup(conn.close)
            headers = {"X-CDCP-Remote": "1", "Content-Type": mime}
            if origin:
                headers["Origin"] = origin
            if host:
                headers["Host"] = host
            if site:
                headers["Sec-Fetch-Site"] = site
            conn.request("GET" if data is None else "POST", path, body=data, headers=headers)
            response = conn.getresponse()
            return response.status, json.loads(response.read())
        self.assertEqual(remote_request("/api/remote/status", origin="https://evil.example")[0], 403)
        self.assertEqual(remote_request("/api/remote/status", host=f"evil.example:{self.http.server_port}")[0], 403)
        self.assertEqual(remote_request("/api/remote/status", site="cross-site")[0], 403)
        self.assertEqual(calls, [])
        self.assertEqual(remote_request("/api/remote/status")[1]["modelName"], "remote")
        self.assertEqual(remote_request("/api/remote/samples")[1][0]["id"], "dia0_utt0")
        payload = json.dumps({"id": "dia0_utt0", "modality": "text"}).encode()
        self.assertEqual(remote_request("/api/remote/sample", payload)[1]["deployment"], "remote")
        import numpy as np
        packet = io.BytesIO()
        np.savez_compressed(packet, text=np.ones((1, 1024)), speakers=np.eye(9)[:1])
        self.assertEqual(remote_request("/api/remote/features?modality=text", packet.getvalue(), "application/octet-stream")[0], 200)
        self.assertEqual(remote_request("/api/remote/features?modality=text", b"bad", "application/octet-stream")[0], 400)
        self.assertEqual(remote_request("/api/remote/analyze?modality=visual", b"video", "video/mp4")[1]["deployment"], "remote")
        self.assertEqual(calls[-1], ("video", b"video", "visual", "video/mp4"))

    def test_missing_model_does_not_return_predictions(self):
        status = self.request("/api/status")[1]
        self.assertFalse(status["model"])
        self.assertEqual(status["serviceRevision"], server.SERVICE_REVISION)
        self.assertEqual(self.request("/api/analyze", b"x")[0], 503)
        self.assertEqual(self.request("/api/chat", {})[0], 503)

    def test_device_selection(self):
        self.assertEqual(self.request("/api/device", {"device": "cpu"})[0], 503)
        current = {"requested": "auto", "actual": "cpu", "cudaAvailable": False,
                   "cudaReason": "当前 PyTorch 为 CPU 版本", "name": "CPU",
                   "torchVersion": "test"}
        self.http.device_status = lambda: dict(current)

        def choose(value):
            if value == "cuda":
                raise ValueError("当前 PyTorch 为 CPU 版本")
            current["requested"] = value
            return dict(current)

        self.http.set_device = choose
        self.assertEqual(self.request("/api/status")[1]["device"], current)
        self.assertEqual(self.request("/api/device", {"device": "other"})[0], 400)
        self.assertEqual(self.request("/api/device", {"device": []})[0], 400)
        before = dict(current)
        code, error = self.request("/api/device", {"device": "cuda"})
        self.assertEqual(code, 409)
        self.assertIn("CPU", error["error"])
        self.assertEqual(current, before)
        status, result = self.request("/api/device", {"device": "cpu"})
        self.assertEqual(status, 200)
        self.assertEqual(result["device"]["requested"], "cpu")
        self.assertEqual(result["device"]["actual"], "cpu")
        self.assertEqual(self.request("/api/device", {"device": "auto"})[1]["device"]["requested"], "auto")

    def test_sample_is_distinct_from_uploaded_video(self):
        self.http.samples = {"dia1_utt2": "hello"}
        self.http.infer_sample = lambda key: {"label": "中性", "probabilities": {"中性": 1.0}}
        self.assertFalse(self.request("/api/status")[1]["model"])
        self.assertEqual(self.request("/api/status")[1]["sampleCount"], 1)
        self.assertEqual(self.request("/api/sample", {"id": "dia1_utt2"})[1]["label"], "中性")
        self.assertEqual(self.request("/api/sample", {"id": "not-a-sample"})[0], 404)
        self.assertEqual(self.request("/api/analyze", b"unrelated", "video/mp4")[0], 503)

    def test_training_video_sample_inference_is_separate(self):
        self.assertNotIn("videoSamples", self.request("/api/status")[1])
        self.assertEqual(self.request("/api/video-sample", {"id": "dia0_utt0"})[0], 503)
        self.http.video_samples = {"dia0_utt0": object()}
        self.http.modalities = ["fusion", "audio"]
        self.http.samples = {"dia0_utt0": "different test split sample"}
        self.http.infer_sample = lambda key: {"label": "惊讶", "probabilities": {"惊讶": 1}}
        seen = []
        def infer(key, modality):
            seen.append((key, modality))
            return {"label": "中性", "probabilities": {"中性": 1.0},
                    "modalities": ["音频"], "device": "cuda", "dialogueLength": 1}
        self.http.infer_video_sample = infer
        self.assertTrue(self.request("/api/status")[1]["videoSamples"])
        code, result = self.request("/api/video-sample", {"id": "dia0_utt0", "modality": "audio"})
        self.assertEqual(code, 200)
        self.assertEqual(seen, [("dia0_utt0", "audio")])
        self.assertEqual(result["source"], "train_precomputed")
        self.assertEqual(result["sampleId"], "dia0_utt0")
        self.assertEqual(result["device"], "cuda")
        self.assertEqual(result["dialogueLength"], 1)
        self.assertNotIn("groundTruth", result)
        self.assertEqual(self.request("/api/sample", {"id": "dia0_utt0"})[1]["label"], "惊讶")
        self.assertEqual(self.request("/api/video-sample", {"id": "../../outside"})[0], 404)
        self.assertEqual(self.request("/api/video-sample", {"id": "dia0_utt0", "modality": "visual"})[0], 400)
        self.assertEqual(self.request("/api/video-sample", b"{", "application/json")[0], 400)

    def test_feature_packets(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("NumPy required for feature packets")
        mime = "application/octet-stream"

        def pack(**changes):
            values = dict(text=np.ones((2, 1024)), visual=np.zeros((2, 342)),
                          audio=np.ones((2, 300)), speakers=np.eye(9)[:2])
            stream = io.BytesIO()
            np.savez_compressed(stream, **{**values, **changes})
            return stream.getvalue()

        self.assertNotIn("features", self.request("/api/status")[1])
        self.assertEqual(self.request("/api/features", pack(), mime)[0], 503)
        received = []

        def predict(arrays):
            received.append(arrays)
            return {"label": "中性", "probabilities": {"中性": 1.0}, "dialogueLength": len(arrays[0])}

        self.http.infer_features = predict
        self.assertTrue(self.request("/api/status")[1]["features"])
        code, result = self.request("/api/features", pack(), mime)
        self.assertEqual((code, result["dialogueLength"]), (200, 2))
        self.assertEqual([a.shape for a in received[0]], [(2, 1024), (2, 342), (2, 300), (2, 9)])
        for bad in (b"bad input", pack(text=np.zeros((65, 1024))), pack(visual=np.ones((1, 342))),
                    pack(audio=np.full((2, 300), np.nan)), pack(speakers=np.ones((2, 9))),
                    pack(speakers=np.eye(9, dtype=object)[:2]), pack(extra=1)):
            self.assertEqual(self.request("/api/features", bad, mime)[0], 400)
        with patch.object(server, "MAX_FEATURES", 32):
            self.assertEqual(self.request("/api/features", pack(), mime)[0], 413)
        self.assertEqual(len(received), 1)

    def test_selectable_modalities(self):
        import numpy as np
        self.http.modalities = ["fusion", "text", "audio", "visual"]
        self.http.samples = {"dia0_utt0": "sample"}
        self.http.infer_sample = lambda key, modality="fusion": {
            "label": "中性", "probabilities": {"中性": 1.0}, "modality": modality}
        observed = []
        self.http.infer_features = lambda arrays, modality="fusion": (
            observed.append((modality, [x.shape for x in arrays])) or
            {"label": "中性", "probabilities": {"中性": 1.0}, "modality": modality})
        self.assertEqual(self.request("/api/status")[1]["modalities"], self.http.modalities)
        for name, width in (("text", 1024), ("audio", 300), ("visual", 342)):
            buffer = io.BytesIO()
            np.savez_compressed(buffer, **{name: np.zeros((2, width)), "speakers": np.eye(9)[:2]})
            status, result = self.request("/api/features?modality=" + name, buffer.getvalue(), "application/octet-stream")
            self.assertEqual((status, result["modality"]), (200, name))
            self.assertEqual(observed[-1], (name, [(2, width), (2, 9)]))
            status, result = self.request("/api/sample", {"id": "dia0_utt0", "modality": name})
            self.assertEqual((status, result["modality"]), (200, name))
        self.assertEqual(self.request("/api/sample", {"id": "dia0_utt0", "modality": "unsupported"})[0], 400)
        self.assertEqual(self.request("/api/features?modality=text&modality=audio", b"x", "application/octet-stream")[0], 400)

    def test_upload_limits(self):
        self.assertEqual(self.request("/api/analyze", b"")[0], 400)
        self.assertEqual(self.request("/api/analyze", b"x", "text/plain")[0], 415)
        with patch.object(server, "MAX_VIDEO", 1):
            self.assertEqual(self.request("/api/analyze", b"xx")[0], 413)

    def test_invalid_prediction_and_chat(self):
        self.http.predict = lambda path: {"label": "开心", "probabilities": {"开心": 90}}
        self.http.reply = lambda *_: "hello"
        self.assertEqual(self.request("/api/analyze", b"x")[0], 502)
        self.assertEqual(self.request("/api/chat", {"messages": []})[0], 400)
        self.assertEqual(self.request("/api/chat", b"{", "application/json")[0], 400)

    def test_inference_error_removes_file(self):
        received = []

        def fail(path):
            received.append(Path(path))
            raise ConnectionError("local model unavailable")

        self.http.predict = fail
        with self.assertLogs(level="ERROR"):
            status, result = self.request("/api/analyze", b"x")
        self.assertEqual(status, 500)
        self.assertIn("error", result)
        self.assertFalse(received[0].exists())

    def test_serves_web_directory_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            web = root / "web"
            web.mkdir()
            (web / "index.html").write_text("home")
            (root / "server.py").write_text("outside")
            with patch.object(server, "WEB", web):
                self.assertEqual(self.request("/"), (200, b"home"))
                self.assertEqual(self.request("/server.py")[0], 404)


if __name__ == "__main__":
    unittest.main()
