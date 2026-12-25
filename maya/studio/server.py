"""Maya Artifacts Studio: a preview page on this computer only."""
from __future__ import annotations

import json
import queue
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

VIEWER = Path(__file__).with_name("viewer.html")
_CDN = "https://unpkg.com https://cdnjs.cloudflare.com https://cdn.jsdelivr.net"
CSP = (f"default-src 'none'; script-src 'unsafe-inline' 'unsafe-eval' {_CDN}; style-src 'unsafe-inline' {_CDN}; "
       "img-src data: blob:; media-src data: blob:; font-src data:; connect-src 'self'; frame-src 'self'; "
       "form-action 'none'; base-uri 'none'")


class Studio:
    def __init__(self, store, port: int = 8765) -> None:
        self.store, self.port = store, port
        self.server: ThreadingHTTPServer | None = None
        self.subscribers: list[queue.Queue] = []
        self.lock = threading.Lock()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def start(self) -> str:
        with self.lock:
            if not self.server:
                handler = type("Handler", (_Handler,), {"studio": self})
                try:
                    self.server = ThreadingHTTPServer(("127.0.0.1", self.port), handler)
                except OSError:  # port busy: take any free one instead of crashing
                    self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
                self.server.daemon_threads = True
                self.port = self.server.server_address[1]
                threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self.url

    def publish(self, payload: dict, open_browser: bool = True) -> str:
        url = self.start()
        msg = json.dumps(payload, ensure_ascii=False)
        with self.lock:
            watching = bool(self.subscribers)
            for q in self.subscribers:
                if not q.full():
                    q.put_nowait(msg)
        if open_browser and not watching:  # don't open a new tab every time
            webbrowser.open(url)
        return url

    def stop(self) -> None:
        if self.server:
            self.server.shutdown()
            self.server.server_close()
            self.server = None


class _Handler(BaseHTTPRequestHandler):
    studio: Studio

    def log_message(self, *args) -> None:
        pass

    def _send(self, body: bytes, ctype: str, status: int = 200) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", CSP)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, status: int = 200) -> None:
        self._send(json.dumps(obj, ensure_ascii=False).encode(), "application/json; charset=utf-8", status)

    def do_GET(self) -> None:
        # Refuse other host names, so a website can't reach this server by DNS rebinding.
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
        if host not in ("127.0.0.1", "localhost"):
            return self._send(b"forbidden", "text/plain", 403)
        url = urlparse(self.path)
        path, store = unquote(url.path), self.studio.store
        if path == "/":
            return self._send(VIEWER.read_bytes(), "text/html; charset=utf-8")
        if path == "/latest":
            return self._json(store.latest())
        if path == "/artifacts":
            try:
                limit = int(parse_qs(url.query).get("limit", ["40"])[0])
            except ValueError:
                limit = 40
            return self._json(store.list(limit))
        if path.startswith("/artifact/"):
            item = store.read(path.removeprefix("/artifact/"))
            return self._json(item, 404 if "error" in item else 200)
        if path == "/events":
            return self._events()
        self._send(b"not found", "text/plain", 404)

    def _events(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        q: queue.Queue = queue.Queue(maxsize=32)
        with self.studio.lock:
            self.studio.subscribers.append(q)
        try:
            while True:
                try:
                    chunk = f"data: {q.get(timeout=15)}\n\n"
                except queue.Empty:
                    chunk = ": keepalive\n\n"
                self.wfile.write(chunk.encode())
                self.wfile.flush()
        except OSError:
            pass
        finally:
            with self.studio.lock:
                self.studio.subscribers.remove(q)
