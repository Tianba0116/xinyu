"""Open the local prototype, avoiding stale or unrelated listening services."""
import http.client
import json
import webbrowser

from server import SERVICE_REVISION, Server, load_adapter


def running(port):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
    try:
        conn.request("GET", "/api/status")
        data = json.loads(conn.getresponse().read())
        return isinstance(data, dict) and data.get("serviceRevision") == SERVICE_REVISION
    except (OSError, ValueError, http.client.HTTPException):
        return False
    finally:
        conn.close()


def main():
    ports = range(8765, 8776)
    for port in ports:
        if running(port):
            print(f"使用已运行的项目服务 http://127.0.0.1:{port}/", flush=True)
            webbrowser.open(f"http://127.0.0.1:{port}/")
            return
    http = None
    adapter = load_adapter()
    for port in ports:
        try:
            http = Server(port, adapter)
            break
        except OSError as exc:
            # Windows uses 10048, Unix uses 98 for an occupied address.
            if exc.errno not in (98, 10048) and getattr(exc, "winerror", None) != 10048:
                raise
    if http is None:
        raise OSError("端口 8765 到 8775 均被占用，请关闭不需要的服务后重试。")
    url = f"http://127.0.0.1:{port}/"
    with http:
        print(f"心屿已启动 {url}  按 Ctrl+C 停止。", flush=True)
        webbrowser.open(url)
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
