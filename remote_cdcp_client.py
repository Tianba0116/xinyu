"""Client for a separately deployed CDCP-compatible HTTPS API.

This module never starts a server. The remote service must implement the
documented endpoints and provide its own authentication, TLS and controls.
The user explicitly configures the destination and secret. No requests are
made during construction.
"""
import http.client
import json
import re
import ssl
from pathlib import Path
from urllib.parse import quote, urlsplit

MAX_FEATURES = 8 * 1024 * 1024
MAX_VIDEO = 200 * 1024 * 1024
MAX_RESPONSE = 4 * 1024 * 1024
MODALITIES = frozenset(("fusion", "text", "audio", "visual"))


class RemoteError(Exception):
    """A remote transport, authentication or protocol error."""


class RemoteCDCPClient:
    def __init__(self, origin, token, *, timeout=300, ca_file=None):
        if not isinstance(origin, str) or any(ord(c) < 33 or ord(c) > 126 for c in origin):
            raise ValueError("远程地址无效。")
        try:
            url = urlsplit(origin)
            port = url.port
        except (TypeError, ValueError) as exc:
            raise ValueError("远程地址无效。") from exc
        if (url.scheme.lower() != "https" or not url.hostname or url.username is not None
                or url.password is not None or url.path not in ("", "/") or url.query or url.fragment
                or port == 0 or any(ord(c) < 33 or ord(c) > 126 for c in url.netloc)):
            raise ValueError("远程地址必须是 HTTPS 站点地址，不含路径、凭据或参数。")
        if not isinstance(token, str) or not re.fullmatch(r"[\x21-\x7e]{1,4096}", token):
            raise ValueError("API 令牌须为 1 至 4096 个可见 ASCII 字符。")
        if not isinstance(timeout, (int, float)) or isinstance(timeout, bool) or not 0 < timeout <= 3600:
            raise ValueError("超时时间须大于 0 且不超过 3600 秒。")
        self._host = url.hostname
        self._port = port or 443
        self._token = token
        self._timeout = timeout
        self._context = ssl.create_default_context(cafile=str(ca_file) if ca_file else None)

    def _request(self, method, path, body=None, content_type=None, filename=None):
        headers = {"Authorization": "Bearer " + self._token, "Accept": "application/json",
                   "Connection": "close"}
        if body is not None:
            headers["Content-Type"] = content_type
            if isinstance(body, bytes):
                headers["Content-Length"] = str(len(body))
            else:
                headers["Content-Length"] = str(body[1])
                body = body[0]
        if filename is not None:
            headers["X-Filename"] = quote(filename, safe="")
        conn = http.client.HTTPSConnection(self._host, self._port, timeout=self._timeout,
                                          context=self._context)
        try:
            conn.request(method, path, body=body, headers=headers)
            response = conn.getresponse()
            if 300 <= response.status < 400:
                raise RemoteError("远程服务尝试重定向，已停止请求以保护令牌和素材。")
            if response.headers.get_content_type() != "application/json":
                raise RemoteError("远程服务没有返回 JSON。")
            raw = response.read(MAX_RESPONSE + 1)
            if len(raw) > MAX_RESPONSE:
                raise RemoteError("远程服务响应过大。")
            try:
                result = json.loads(raw.decode("utf-8"))
            except (ValueError, UnicodeDecodeError) as exc:
                raise RemoteError("远程服务返回的 JSON 无效。") from exc
            if response.status != 200:
                # Do not display arbitrary remote text, which might contain sensitive data.
                raise RemoteError(f"远程服务返回 HTTP {response.status}。")
            if not isinstance(result, (dict, list)):
                raise RemoteError("远程服务返回的数据格式无效。")
            return result
        except (OSError, http.client.HTTPException) as exc:
            raise RemoteError("无法安全连接远程服务，请检查网络、证书及地址。") from exc
        finally:
            conn.close()

    @staticmethod
    def _modality(value):
        if not isinstance(value, str) or value not in MODALITIES:
            raise ValueError("不支持该识别模态。")
        return value

    def status(self):
        result = self._request("GET", "/api/status")
        if not isinstance(result, dict) or not all(key in result for key in ("model", "chat", "modelName")):
            raise RemoteError("远程状态数据不符合 CDCP 接口格式。")
        return result

    def samples(self):
        result = self._request("GET", "/api/samples")
        if not isinstance(result, list):
            raise RemoteError("远程样本列表格式无效。")
        return result

    def sample(self, sample_id, modality="fusion"):
        self._modality(modality)
        if not isinstance(sample_id, str) or not re.fullmatch(r"dia\d+_utt\d+", sample_id):
            raise ValueError("样本编号无效。")
        payload = json.dumps({"id": sample_id, "modality": modality}).encode("utf-8")
        return self._result(self._request("POST", "/api/sample", payload, "application/json"))

    def features(self, raw, modality="fusion"):
        self._modality(modality)
        if not isinstance(raw, bytes) or not 0 < len(raw) <= MAX_FEATURES:
            raise ValueError("特征数据须为非空字节且不超过 8 MiB。")
        return self._result(self._request("POST", "/api/features?modality=" + modality,
                                          raw, "application/octet-stream"))

    def video(self, path, modality="fusion", content_type="video/mp4"):
        self._modality(modality)
        if not isinstance(content_type, str) or not re.fullmatch(r"video/[A-Za-z0-9.+-]+", content_type):
            raise ValueError("视频类型无效。")
        path = Path(path)
        with path.open("rb") as stream:
            size = stream.seek(0, 2)
            stream.seek(0)
            if not 0 < size <= MAX_VIDEO:
                raise ValueError("视频须非空且不超过 200 MiB。")
            return self._result(self._request("POST", "/api/analyze?modality=" + modality,
                                              (stream, size), content_type, path.name))

    @staticmethod
    def _result(result):
        if not isinstance(result, dict) or not isinstance(result.get("label"), str) or not result["label"].strip():
            raise RemoteError("远程情绪识别结果格式无效。")
        probabilities = result.get("probabilities", {})
        modalities = result.get("modalities", [])
        if (not isinstance(probabilities, dict)
                or any(not isinstance(k, str) or not k.strip() or type(v) not in (int, float)
                       or not 0 <= v <= 1 for k, v in probabilities.items())
                or not isinstance(modalities, list)
                or any(not isinstance(m, str) or not m.strip() for m in modalities)):
            raise RemoteError("远程情绪概率或模态数据格式无效。")
        return result
