"""Local-only video emotion and conversation service. Run with python server.py."""

import argparse
import importlib.util
import json
import logging
import os
import tempfile
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit


ROOT = Path(__file__).resolve().parent
WEB = (ROOT / "web").resolve()
SERVICE_REVISION = "2026-12-16-1"
MAX_VIDEO = 200 * 1024 * 1024
MAX_CHAT = 1024 * 1024
MAX_FEATURES = 8 * 1024 * 1024
VIDEO_EXTENSIONS = {".mp4", ".mov", ".webm", ".mkv", ".m4v", ".avi", ".mpeg", ".mpg", ".ogv"}


def load_adapter():
    source = ROOT / "model_adapter.py"
    if not source.is_file():
        source = ROOT / "cdcp_adapter.py"
        if not source.is_file() or not (ROOT / "model").is_dir():
            return None
    try:
        spec = importlib.util.spec_from_file_location("model_adapter", source)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    except Exception:
        logging.exception("加载 model_adapter.py 失败，请检查模型环境并重启服务。")
        return None


class ApiError(Exception):
    def __init__(self, status, message):
        self.status = status
        super().__init__(message)


def has_text(value):
    return isinstance(value, str) and bool(value.strip())


def valid_result(data):
    if not isinstance(data, dict) or not has_text(data.get("label")):
        return False
    probabilities = data.get("probabilities", {})
    modalities = data.get("modalities", [])
    return (
        isinstance(probabilities, dict)
        and all(has_text(k) and type(v) in (float, int) and 0 <= v <= 1
                for k, v in probabilities.items())
        and isinstance(modalities, list)
        and all(has_text(m) for m in modalities)
        and isinstance(data.get("transcript", ""), str)
    )


class Server(ThreadingHTTPServer):
    # Wait for active callbacks to finish and temporary files to be removed on exit.
    daemon_threads = False

    def __init__(self, port, adapter, remote_client=None):
        super().__init__(("127.0.0.1", port), Handler)
        self.predict = getattr(adapter, "predict", None)
        self.reply = getattr(adapter, "reply", None)
        self.name = getattr(adapter, "MODEL_NAME", "") or ("本地模型" if callable(self.predict) else "")
        self.model_lock = threading.Lock()
        self.samples = getattr(adapter, "SAMPLES", {})
        self.infer_sample = getattr(adapter, "infer_sample", None)
        self.video_samples = getattr(adapter, "VIDEO_SAMPLES", {})
        self.infer_video_sample = getattr(adapter, "infer_video_sample", None)
        self.infer_features = getattr(adapter, "infer_features", None)
        self.modalities = getattr(adapter, "MODALITIES", None)
        self.video_modalities = getattr(adapter, "VIDEO_MODALITIES", None)
        self.extractor_error = getattr(adapter, "VIDEO_EXTRACTOR_ERROR", "")
        self.device_status = getattr(adapter, "device_status", None)
        self.set_device = getattr(adapter, "set_device", None)
        self.remote_client = remote_client
        self.remote_origin = ""
        if self.remote_client is None and os.environ.get("CDCP_REMOTE_ORIGIN"):
            try:
                from remote_cdcp_client import RemoteCDCPClient
                origin = os.environ["CDCP_REMOTE_ORIGIN"]
                self.remote_client = RemoteCDCPClient(origin, os.environ.get("CDCP_REMOTE_TOKEN", ""),
                                                       ca_file=os.environ.get("CDCP_REMOTE_CA") or None)
                self.remote_origin = origin.rstrip("/")
            except (ValueError, OSError):
                logging.error("远程 CDCP 配置无效，请检查地址、令牌及证书。")


class Handler(SimpleHTTPRequestHandler):
    timeout = 30
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".js": "text/javascript",
                      ".mjs": "text/javascript", ".svg": "image/svg+xml", ".css": "text/css"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(WEB), **kwargs)

    def send_json(self, status, data):
        payload = json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(payload)

    def send_head(self):
        route = self.path.partition("?")[0]
        if route == "/api/status":
            result = {
                "serviceRevision": SERVICE_REVISION,
                "model": callable(self.server.predict),
                "chat": callable(self.server.reply),
                "modelName": self.server.name,
                **({"features": True} if callable(self.server.infer_features) else {}),
                **({"videoSamples": True} if self.server.video_samples and
                   callable(self.server.infer_video_sample) else {}),
                **({"sampleModel": self.server.name, "sampleCount": len(self.server.samples)}
                   if self.server.samples else {}),
                **({"modalities": self.server.modalities} if self.server.modalities else {}),
                **({"videoModalities": self.server.video_modalities}
                   if callable(self.server.predict) and self.server.video_modalities else {}),
                **({"extractorError": self.server.extractor_error} if self.server.extractor_error else {}),
                **({"remoteConfigured": True, "remoteOrigin": self.server.remote_origin}
                   if self.server.remote_client else {}),
            }
            if callable(self.server.device_status):
                with self.server.model_lock:
                    result["device"] = self.server.device_status()
            return self.send_json(200, result)
        if route == "/api/samples":
            return self.send_json(200, [{"id": key, "text": sentence}
                                        for key, sentence in self.server.samples.items()])
        if route in ("/api/remote/status", "/api/remote/samples"):
            try:
                client = self.remote()
                result = client.status() if route.endswith("/status") else client.samples()
                if route.endswith("/samples") and not all(
                        isinstance(row, dict) and has_text(row.get("id")) and isinstance(row.get("text"), str)
                        for row in result):
                    raise ApiError(502, "远程样本数据无效。")
                return self.send_json(200, result)
            except ApiError as exc:
                return self.send_json(exc.status, {"error": str(exc)})
            except Exception:
                return self.send_json(502, {"error": "远程服务连接失败，请检查地址、证书和接口。"})
        if route.startswith("/api/"):
            return self.send_json(404, {"error": "接口不存在或请求方式错误。"})
        target = Path(self.translate_path(self.path)).resolve()
        if target.is_dir():
            target = (target / "index.html").resolve()
        if not target.is_relative_to(WEB) or not target.is_file():
            return self.send_error(404)
        return super().send_head()

    def do_POST(self):
        try:
            route = self.path.partition("?")[0]
            if route == "/api/analyze":
                result = self.analyze()
            elif route == "/api/sample":
                result = self.sample()
            elif route == "/api/video-sample":
                result = self.video_sample()
            elif route == "/api/features":
                result = self.features()
            elif route == "/api/device":
                result = self.device()
            elif route == "/api/chat":
                result = self.chat()
            elif route in ("/api/remote/sample", "/api/remote/features", "/api/remote/analyze"):
                result = self.remote_infer(route)
            else:
                raise ApiError(404, "接口不存在。")
            status = 200
        except ApiError as exc:
            status, result = exc.status, {"error": str(exc)}
        except Exception:
            logging.exception("本地处理失败")
            status, result = 500, {"error": "本地处理失败，请检查服务端日志。"}
        try:
            self.send_json(status, result)
        except ConnectionError:
            pass  # The browser cancelled the request.

    def content_length(self, limit):
        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            raise ApiError(400, "请求长度无效。")
        if size <= 0:
            raise ApiError(400, "请提供非空数据。")
        if size > limit:
            raise ApiError(413, f"数据超过 {limit // (1024 * 1024)} MiB 限制。")
        return size

    def remote(self):
        # A non-simple header prevents cross-origin web pages from using this
        # loopback proxy through an ordinary form or a no-CORS request.
        if self.headers.get("X-CDCP-Remote") != "1":
            raise ApiError(403, "请从本机页面选择远程模式。")
        origin = self.headers.get("Origin")
        allowed = {f"http://127.0.0.1:{self.server.server_port}", f"http://localhost:{self.server.server_port}"}
        hosts = {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}
        if (self.headers.get("Host", "").lower() not in hosts or (origin and origin not in allowed)
                or self.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none")):
            raise ApiError(403, "请求来源无效。")
        if not self.server.remote_client:
            raise ApiError(503, "尚未配置远程 CDCP 服务。")
        return self.server.remote_client

    def remote_infer(self, route):
        client = self.remote()
        try:
            if route.endswith("/sample"):
                if self.headers.get_content_type() != "application/json":
                    raise ApiError(415, "请选择有效的样本。")
                try:
                    data = json.loads(self.rfile.read(self.content_length(4096)))
                except (ValueError, UnicodeDecodeError):
                    raise ApiError(400, "无法解析样本请求。")
                if not isinstance(data, dict):
                    raise ApiError(400, "无法解析样本请求。")
                result = client.sample(data.get("id"), data.get("modality", "fusion"))
            else:
                params = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
                modes = params.get("modality", ["fusion"])
                if len(modes) != 1 or modes[0] not in ("fusion", "text", "audio", "visual"):
                    raise ApiError(400, "不支持该输入模态。")
                modality = modes[0]
                if route.endswith("/features"):
                    if self.headers.get_content_type() not in ("application/octet-stream", "application/zip", "application/x-npz", "application/npz"):
                        raise ApiError(415, "请直接上传 .npz 特征文件。")
                    size = self.content_length(MAX_FEATURES)
                    raw = self.rfile.read(size)
                    if len(raw) != size:
                        raise ApiError(400, "特征文件上传不完整。")
                    from feature_packet import read_features
                    read_features(raw, modality)
                    result = client.features(raw, modality)
                else:
                    if self.headers.get_content_maintype() != "video":
                        raise ApiError(415, "请上传视频文件。")
                    remaining = self.content_length(MAX_VIDEO)
                    suffix = Path(unquote(self.headers.get("X-Filename", ""))).suffix.lower()
                    if suffix not in VIDEO_EXTENSIONS:
                        suffix = ".mp4"
                    with tempfile.TemporaryDirectory(prefix="emotion-remote-") as folder:
                        path = Path(folder) / ("sample" + suffix)
                        with path.open("wb") as output:
                            while remaining:
                                chunk = self.rfile.read(min(remaining, 1024 * 1024))
                                if not chunk:
                                    raise ApiError(400, "视频上传不完整。")
                                output.write(chunk)
                                remaining -= len(chunk)
                        result = client.video(path, modality, self.headers.get_content_type())
        except ValueError as exc:
            raise ApiError(400, str(exc)) from exc
        except ApiError:
            raise
        except Exception as exc:
            raise ApiError(502, "远程识别失败，请检查远程服务及接口。") from exc
        if not valid_result(result):
            raise ApiError(502, "远程模型输出无效。")
        return {**result, "deployment": "remote"}

    def sample(self):
        if not callable(self.server.infer_sample):
            raise ApiError(503, "尚未加载样本模型。")
        if self.headers.get_content_type() != "application/json":
            raise ApiError(415, "请选择有效的样本。")
        try:
            data = json.loads(self.rfile.read(self.content_length(4096)))
        except ValueError:
            raise ApiError(400, "无法解析样本请求。")
        key = data.get("id") if isinstance(data, dict) else None
        if not isinstance(key, str) or key not in self.server.samples:
            raise ApiError(404, "样本不存在，请重新选择。")
        modality = data.get("modality", "fusion")
        if not isinstance(modality, str) or modality not in (self.server.modalities or ["fusion"]):
            raise ApiError(400, "不支持该输入模态。")
        with self.server.model_lock:
            start = time.perf_counter()
            result = (self.server.infer_sample(key) if modality == "fusion" else
                      self.server.infer_sample(key, modality=modality))
            elapsed = round((time.perf_counter() - start) * 1000)
        if not valid_result(result):
            raise ApiError(502, "样本模型输出无效。")
        return {**result, "modality": modality, "sampleId": key,
                "modelName": self.server.name, "elapsedMs": elapsed}

    def video_sample(self):
        if not callable(self.server.infer_video_sample) or not self.server.video_samples:
            raise ApiError(503, "尚未加载视频样例对应的特征。")
        if self.headers.get_content_type() != "application/json":
            raise ApiError(415, "请选择有效的视频样例。")
        try:
            data = json.loads(self.rfile.read(self.content_length(4096)))
        except (ValueError, UnicodeDecodeError):
            raise ApiError(400, "无法解析视频样例请求。")
        key = data.get("id") if isinstance(data, dict) else None
        if not isinstance(key, str) or key not in self.server.video_samples:
            raise ApiError(404, "视频样例不存在。")
        modality = data.get("modality", "fusion")
        if not isinstance(modality, str) or modality not in (self.server.modalities or ["fusion"]):
            raise ApiError(400, "不支持该识别方式。")
        with self.server.model_lock:
            start = time.perf_counter()
            result = self.server.infer_video_sample(key, modality=modality)
            elapsed = round((time.perf_counter() - start) * 1000)
        if not valid_result(result):
            raise ApiError(502, "视频样例模型输出无效。")
        return {**result, "source": "train_precomputed", "modality": modality,
                "sampleId": key, "modelName": self.server.name, "elapsedMs": elapsed}

    def device(self):
        if not callable(self.server.set_device):
            raise ApiError(503, "当前模型不支持切换运行设备。")
        if self.headers.get_content_type() != "application/json":
            raise ApiError(415, "设备请求需要 JSON 数据。")
        try:
            data = json.loads(self.rfile.read(self.content_length(4096)))
        except (ValueError, UnicodeDecodeError):
            raise ApiError(400, "设备请求不是有效的 JSON。")
        requested = data.get("device") if isinstance(data, dict) else None
        if not isinstance(requested, str) or requested not in ("auto", "cpu", "cuda"):
            raise ApiError(400, "设备只能选择 auto、cpu 或 cuda。")
        try:
            with self.server.model_lock:
                status = self.server.set_device(requested)
        except (ValueError, RuntimeError) as exc:
            raise ApiError(409, str(exc)) from exc
        return {"device": status}

    def features(self):
        if not callable(self.server.infer_features):
            raise ApiError(503, "尚未加载多模态特征模型。")
        params = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
        modes = params.get("modality", ["fusion"])
        if len(modes) != 1 or modes[0] not in (self.server.modalities or ["fusion"]):
            raise ApiError(400, "不支持该输入模态。")
        modality = modes[0]
        size = self.content_length(MAX_FEATURES)
        if self.headers.get_content_type() not in (
            "application/octet-stream", "application/zip", "application/x-npz", "application/npz"
        ):
            raise ApiError(415, "请直接上传 .npz 特征文件。")
        raw = self.rfile.read(size)
        if len(raw) != size:
            raise ApiError(400, "特征文件上传不完整。")
        from feature_packet import read_features
        try:
            features = read_features(raw, modality)
        except ValueError as exc:
            raise ApiError(400, str(exc)) from exc
        with self.server.model_lock:
            start = time.perf_counter()
            result = (self.server.infer_features(features) if modality == "fusion" else
                      self.server.infer_features(features, modality=modality))
            elapsed = round((time.perf_counter() - start) * 1000)
        if not valid_result(result):
            raise ApiError(502, "多模态特征模型输出无效。")
        return {**result, "modality": modality, "modelName": self.server.name, "elapsedMs": elapsed}

    def analyze(self):
        remaining = self.content_length(MAX_VIDEO)
        if self.headers.get_content_maintype() != "video":
            raise ApiError(415, "请上传视频文件。")
        if not callable(self.server.predict):
            raise ApiError(503, "尚未接入情绪识别模型。")
        modes = parse_qs(urlsplit(self.path).query, keep_blank_values=True).get("modality", ["fusion"])
        allowed = self.server.video_modalities or ["fusion"]
        if len(modes) != 1 or modes[0] not in allowed:
            raise ApiError(400, "当前视频处理器不支持该识别方式。")
        modality = modes[0]
        suffix = Path(unquote(self.headers.get("X-Filename", ""))).suffix.lower()
        if suffix not in VIDEO_EXTENSIONS:
            suffix = {"video/webm": ".webm", "video/quicktime": ".mov"}.get(
                self.headers.get_content_type(), ".mp4")

        with tempfile.TemporaryDirectory(prefix="emotion-") as folder:
            path = Path(folder) / ("sample" + suffix)
            with path.open("wb") as output:
                while remaining:
                    chunk = self.rfile.read(min(remaining, 1024 * 1024))
                    if not chunk:
                        raise ApiError(400, "视频上传不完整，请重试。")
                    output.write(chunk)
                    remaining -= len(chunk)
            with self.server.model_lock:
                start = time.perf_counter()
                try:
                    prediction = (self.server.predict(str(path), modality=modality)
                                  if self.server.video_modalities else self.server.predict(str(path)))
                except ValueError as exc:
                    raise ApiError(422, str(exc)) from exc
                elapsed = round((time.perf_counter() - start) * 1000)
        if not valid_result(prediction):
            raise ApiError(502, "模型输出格式有误，请检查 predict 返回值。")
        keys = ("label", "probabilities", "transcript", "modalities", "device",
                "modality", "dialogueLength", "source", "extractorName",
                "extractorDeviceRequested", "preprocessingValidated")
        result = {k: prediction[k] for k in keys if k in prediction}
        return {**result, "elapsedMs": elapsed, "modelName": self.server.name}

    def chat(self):
        size = self.content_length(MAX_CHAT)
        if self.headers.get_content_type() != "application/json":
            raise ApiError(415, "对话请求需要 JSON 数据。")
        if not callable(self.server.reply):
            raise ApiError(503, "尚未接入对话模型。")
        try:
            data = json.loads(self.rfile.read(size))
        except ValueError:
            raise ApiError(400, "对话数据不是有效的 JSON。")
        messages = data.get("messages") if isinstance(data, dict) else None
        if not isinstance(messages, list) or not messages or not all(
            isinstance(m, dict) and m.get("role") in ("user", "assistant")
            and has_text(m.get("content")) for m in messages
        ):
            raise ApiError(400, "请提供有效的对话消息。")
        emotion = data.get("emotion")
        if emotion is not None and not valid_result(emotion):
            raise ApiError(400, "情绪数据格式有误。")
        with self.server.model_lock:
            reply = self.server.reply(messages, emotion)
        if not has_text(reply):
            raise ApiError(502, "对话模型没有返回有效文本。")
        return {"reply": reply.strip()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    with Server(args.port, load_adapter()) as server:
        print(f"打开 http://127.0.0.1:{server.server_port}/ ，按 Ctrl+C 停止。", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
