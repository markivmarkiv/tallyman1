"""Live monitor: a real-time view of what the agent is doing and why.

Stdlib HTTP server. Streams every audit event over Server-Sent Events to a
single page showing the current step, tool calls, decisions, policy denials,
firewall hits, tokens and cost so far, and a STOP button wired to the kill
switch. Binds to 127.0.0.1 by default.
"""

from __future__ import annotations

import json
import queue
import threading
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from tallyman.killswitch import KillSwitch

HERE = Path(__file__).parent


def theme_file(name: str) -> Path:
    """monitor.html is the classic theme; monitor_<name>.html are the others."""
    p = HERE / f"monitor_{name}.html"
    return p if name and name != "classic" and p.exists() else HERE / "monitor.html"


def themes() -> list[str]:
    return ["classic"] + [p.stem[len("monitor_"):] for p in sorted(HERE.glob("monitor_*.html"))]


class Monitor:
    def __init__(self, kill: KillSwitch, host: str = "127.0.0.1", port: int = 8787, theme: str = "classic"):
        self.kill = kill
        self.theme = theme
        self.host, self.port = host, port
        self.history: deque[dict[str, Any]] = deque(maxlen=800)
        self.clients: list[queue.Queue] = []
        self.lock = threading.Lock()
        self.httpd: ThreadingHTTPServer | None = None

    def publish(self, record: dict[str, Any]) -> None:
        with self.lock:
            self.history.append(record)
            for q in list(self.clients):
                try:
                    q.put_nowait(record)
                except queue.Full:
                    pass

    def status(self) -> dict[str, Any]:
        return {"stopped": self.kill.tripped, "reason": self.kill.reason}

    def start(self) -> None:
        mon = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):  # keep the terminal clean
                pass

            def _send(self, code: int, body: bytes, ctype: str) -> None:
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                from urllib.parse import parse_qs, urlparse

                url = urlparse(self.path)
                if url.path in ("/", "/index.html"):
                    name = (parse_qs(url.query).get("theme") or [mon.theme])[0]
                    self._send(200, theme_file(name).read_bytes(), "text/html; charset=utf-8")
                elif url.path == "/api/themes":
                    self._send(200, json.dumps({"default": mon.theme, "themes": themes()}).encode(), "application/json")
                elif self.path == "/api/status":
                    self._send(200, json.dumps(mon.status()).encode(), "application/json")
                elif self.path == "/api/events":
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    q: queue.Queue = queue.Queue(maxsize=2000)
                    with mon.lock:
                        backlog = list(mon.history)
                        mon.clients.append(q)
                    try:
                        for rec in backlog:
                            self.wfile.write(f"data: {json.dumps(rec)}\n\n".encode())
                        self.wfile.write(f"event: status\ndata: {json.dumps(mon.status())}\n\n".encode())
                        self.wfile.flush()
                        while True:
                            try:
                                rec = q.get(timeout=10)
                                self.wfile.write(f"data: {json.dumps(rec)}\n\n".encode())
                            except queue.Empty:
                                self.wfile.write(f"event: status\ndata: {json.dumps(mon.status())}\n\n".encode())
                            self.wfile.flush()
                    except (BrokenPipeError, ConnectionResetError):
                        pass
                    finally:
                        with mon.lock:
                            if q in mon.clients:
                                mon.clients.remove(q)
                else:
                    self._send(404, b"not found", "text/plain")

            def do_POST(self):
                if self.path == "/api/stop":
                    mon.kill.trip("STOP button on the live monitor")
                    self._send(200, json.dumps(mon.status()).encode(), "application/json")
                else:
                    self._send(404, b"not found", "text/plain")

        self.httpd = ThreadingHTTPServer((self.host, self.port), H)
        self.httpd.daemon_threads = True
        threading.Thread(target=self.httpd.serve_forever, daemon=True, name="tallyman-monitor").start()
