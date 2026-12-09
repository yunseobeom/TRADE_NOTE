"""Private, manual connectivity check. Does not expose transactions or credentials."""
import os
import hmac
import time
import threading
import subprocess
import sys
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from html import escape

LOCK = threading.Lock()
last_attempt = 0.0
FORM = """<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>TRADE NOTE | KIS diagnostic</title><body style="font:16px system-ui;max-width:560px;margin:40px auto;padding:16px"><h1>TRADE NOTE</h1><p>KIS 읽기 전용 연결 테스트 (실험용 · v0.1.1)</p><p>실제 거래내역은 표시하거나 저장하지 않습니다. 주문은 실행하지 않습니다.</p><form method="post" action="/probe"><label>진단 비밀번호 <input name="password" type="password" required autocomplete="off"></label><p><button>계좌 조회 테스트</button></p></form></body></html>"""

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass
    def reply(self, status, content, mime="text/html; charset=utf-8"):
        data = content.encode()
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(data)
    def do_GET(self):
        path = urllib.parse.urlsplit(self.path).path.rstrip("/") or "/"
        if path == "/health":
            self.reply(200, "OK", "text/plain")
        elif path in ("/", "/diagnostic", "/index.html"):
            self.reply(200, FORM)
        else:
            self.reply(404, "Not found", "text/plain")
    def do_POST(self):
        global last_attempt
        if urllib.parse.urlsplit(self.path).path.rstrip("/") != "/probe":
            self.reply(404, "Not found", "text/plain")
            return
        try:
            n = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            n = -1
        if not 0 < n <= 2048:
            self.reply(400, "Invalid request", "text/plain")
            return
        password = urllib.parse.parse_qs(self.rfile.read(n).decode("utf-8", errors="replace")).get("password", [""])[0]
        expected = os.getenv("TRADE_NOTE_DIAG_KEY", "")
        if len(expected) < 24 or not hmac.compare_digest(password.encode(), expected.encode()):
            self.reply(403, "Forbidden", "text/plain")
            return
        if not LOCK.acquire(blocking=False):
            self.reply(429, "A test is already running", "text/plain")
            return
        try:
            now = time.monotonic()
            if last_attempt and now - last_attempt < 120:
                self.reply(429, "Diagnostic rate limit: 120 seconds", "text/plain")
                return
            last_attempt = now
            try:
                result = subprocess.run([sys.executable, "-B", "kis_probe.py"], capture_output=True, text=True, timeout=60, check=False)
                allowed = {"CONFIG_REQUIRED", "AUTH_OK", "AUTH_REJECTED", "QUERY_REJECTED", "QUERY_RESPONSE_SCHEMA_UNCONFIRMED", "QUERY_ACCEPTED", "AUTH_HTTP_ERROR", "READ_ONLY_QUERY_HTTP_ERROR", "AUTH_FAILED", "READ_ONLY_QUERY_FAILED"}
                safe = [line.split(":")[0].split(" ")[0] for line in result.stdout.splitlines()]
                status = "\n".join(x for x in safe if x in allowed) or "DIAGNOSTIC_FAILED"
            except Exception:
                status = "DIAGNOSTIC_FAILED"
            self.reply(200, "<h1>TRADE NOTE diagnostic</h1><pre>" + escape(status) + "</pre><p>Successful response does not yet establish ministock coverage.</p><a href='/'>Back</a>")
        finally:
            LOCK.release()

if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", int(os.getenv("PORT", "10000"))), Handler).serve_forever()
