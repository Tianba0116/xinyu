import json
import http.client
import shutil
import ssl
import subprocess
import tempfile
import threading
import unittest
from types import SimpleNamespace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from remote_cdcp_client import RemoteCDCPClient, RemoteError

TOKEN = "a" * 32


class RemoteClientTests(unittest.TestCase):
    def test_configuration_and_input_validation(self):
        for origin in ("http://example.com", "https://user:pass@example.com", "https://example.com/a",
                       "https://example.com?token=a", "https://example.com/#fragment", "https://example.com:0"):
            with self.subTest(origin=origin), self.assertRaises(ValueError):
                RemoteCDCPClient(origin, TOKEN)
        for token in ("", "a" * 31 + "\n", "a" * 31 + " "):
            with self.subTest(token=token), self.assertRaises(ValueError):
                RemoteCDCPClient("https://example.com", token)
        client = RemoteCDCPClient("https://example.com", TOKEN)
        with self.assertRaises(ValueError):
            client.sample("../bad")
        with self.assertRaises(ValueError):
            client.features(b"", "text")
        with self.assertRaises(ValueError):
            client.sample("dia0_utt0", "other")
        with self.assertRaises(RemoteError):
            client._result({"label": "x", "probabilities": {"x": float("nan")}})

    def test_redirect_is_never_followed(self):
        client = RemoteCDCPClient("https://example.com", TOKEN)
        with patch("remote_cdcp_client.http.client.HTTPSConnection") as connection:
            response = connection.return_value.getresponse.return_value
            response.status = 302
            response.getheader.return_value = "https://attacker.example/"
            with self.assertRaisesRegex(RemoteError, "重定向"):
                client.status()
            self.assertEqual(connection.call_count, 1)
            connection.return_value.close.assert_called_once()

    def test_https_transport_and_certificate_verification(self):
        openssl = shutil.which("openssl")
        if not openssl:
            candidate = Path("D:/Git/mingw64/bin/openssl.exe")
            openssl = str(candidate) if candidate.is_file() else None
        if not openssl:
            self.skipTest("OpenSSL unavailable for temporary test certificate")
        received = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def respond(self):
                body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
                received.append((self.command, self.path, self.headers.get("Authorization"),
                                 self.headers.get("Content-Type"), self.headers.get("X-Filename"), body))
                result = {"model": False, "chat": False, "modelName": "CDCP"} if self.path == "/api/status" else {
                    "label": "中性", "probabilities": {"中性": 1}, "modalities": ["音频"], "device": "cuda"}
                payload = json.dumps(result, ensure_ascii=False).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            do_GET = respond
            do_POST = respond

        with tempfile.TemporaryDirectory() as folder:
            cert, key = Path(folder) / "cert.pem", Path(folder) / "key.pem"
            subprocess.run([openssl, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(key),
                            "-out", str(cert), "-days", "1", "-subj", "/CN=127.0.0.1",
                            "-addext", "subjectAltName=IP:127.0.0.1"], check=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(cert, key)
            server.socket = context.wrap_socket(server.socket, server_side=True)
            thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": .01})
            thread.start()
            try:
                origin = f"https://127.0.0.1:{server.server_port}"
                with self.assertRaises(RemoteError):
                    RemoteCDCPClient(origin, TOKEN, timeout=2).status()
                client = RemoteCDCPClient(origin, TOKEN, timeout=2, ca_file=cert)
                self.assertEqual(client.status()["modelName"], "CDCP")
                self.assertEqual(client.sample("dia0_utt0", "text")["label"], "中性")
                self.assertEqual(client.features(b"features", "audio")["device"], "cuda")
                video = Path(folder) / "视频.mp4"
                video.write_bytes(b"video-content")
                self.assertEqual(client.video(video, "audio")["label"], "中性")
                self.assertEqual(received[2][1], "/api/features?modality=audio")
                self.assertEqual(received[3][1], "/api/analyze?modality=audio")
                self.assertEqual(received[3][-1], b"video-content")
                self.assertIn("%E8%A7%86", received[3][-2])
                self.assertTrue(all(row[2] == "Bearer " + TOKEN for row in received))

                # Exercise the browser-facing loopback proxy and HTTPS client together.
                from server import Server
                proxy = Server(0, SimpleNamespace(), remote_client=client)
                proxy_thread = threading.Thread(target=proxy.serve_forever, kwargs={"poll_interval": .01})
                proxy_thread.start()
                try:
                    conn = http.client.HTTPConnection(*proxy.server_address, timeout=5)
                    conn.request("POST", "/api/remote/analyze?modality=audio", b"full-proxy-video",
                                 {"Content-Type": "video/mp4", "X-CDCP-Remote": "1"})
                    response = conn.getresponse()
                    result = json.loads(response.read())
                    conn.close()
                    self.assertEqual(response.status, 200)
                    self.assertEqual(result["deployment"], "remote")
                    self.assertEqual(received[-1][-1], b"full-proxy-video")
                    self.assertEqual(received[-1][2], "Bearer " + TOKEN)
                finally:
                    proxy.shutdown()
                    proxy_thread.join()
                    proxy.server_close()
            finally:
                server.shutdown()
                thread.join()
                server.server_close()


if __name__ == "__main__":
    unittest.main()
