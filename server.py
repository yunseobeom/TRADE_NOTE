"""Private, manual connectivity check. Does not expose transactions or credentials."""
import os
import json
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
FORM = """<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>TRADE NOTE | KIS diagnostic</title><body style="font:16px system-ui;max-width:560px;margin:40px auto;padding:16px"><h1>TRADE NOTE</h1><p>KIS 읽기 전용 연결 테스트 (실험용 · v0.1.4)</p><p>비밀번호 인증 후 최근 30일 조회 건수 (최대 3페이지)와 최대 10건의 후보 내역을 화면에서만 확인합니다. 거래내역을 저장하지 않으며 주문은 실행하지 않습니다.</p><form method="post" action="/probe"><label>진단 비밀번호 <input name="password" type="password" required autocomplete="off"></label><p><button>계좌 조회 테스트</button></p></form></body></html>"""

def render_result(status, summary):
    def e(value):
        return escape(str(value))
    head = """<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>TRADE NOTE 진단</title><body style="font:16px system-ui;max-width:640px;margin:32px auto;padding:16px"><h1>TRADE NOTE</h1><p>연동 진단 v0.1.4</p>"""
    html = head + "<pre>" + e(status) + "</pre>"
    if "QUERY_ACCEPTED" in status.splitlines() and isinstance(summary, dict) and "rows" in summary:
        html += "<p>조회 기간: " + e(summary.get("start")) + " ~ " + e(summary.get("end")) + "</p>"
        html += "<h2>조회된 응답 행 " + e(summary.get("rows")) + "건</h2>"
        html += "<p>체결수량 양수인 후보: " + e(summary.get("positive_qty_rows")) + "건</p>"
        html += "<p>인식된 후보 필드: " + e(", ".join(summary.get("fields", []))) + "</p>"
        html += "<p>연속조회 컨텍스트: " + ("있음" if summary.get("context_present") else "없음") + " (전체 건수는 아직 확정하지 않음)</p>"
        html += "<p>페이지별 응답 (행 수 / 연속조회 헤더):</p><ul>"
        for i, page in enumerate(summary.get("pages", []), 1):
            html += "<li>" + e(i) + "페이지: " + e(page.get("rows")) + "건 / " + e(page.get("flag")) + "</li>"
        html += "</ul><p>조회 종료 사유: " + e(summary.get("stop", "UNKNOWN")) + "</p>"
        html += "<p>헤더 F/M을 연속조회 후보 신호로 사용합니다. 컨텍스트 값 존재만으로 다음 페이지가 있다고 판단하지 않습니다. API 세부 규격은 공식 확인 전입니다.</p>"
        preview = summary.get("preview", [])
        if preview:
            html += "<h2>본인 확인용 후보 내역 (최대 10건)</h2><p>주문일 및 API 후보 필드 기준. 미니스탁 실제 내역과 대조하세요. 통화·수수료 및 필드 의미는 검증 전입니다.</p>"
            for row in preview[:10]:
                html += "<div style='border-bottom:1px solid #ddd;padding:12px 0'><strong>" + e(row.get("ticker")) + " · " + ("매도" if row.get("side") == "01" else "매수") + "</strong><br>주문일 " + e(row.get("date")) + " · 수량 " + e(row.get("qty")) + " · 가격 " + e(row.get("price")) + "</div>"
        else:
            html += "<p>표시 가능한 후보 내역이 없습니다. 빈 응답은 미니스탁 지원 또는 미지원의 확정 근거가 아닙니다.</p>"
    return html + "<p>응답 성공만으로 미니스탁 연동이 확정되지 않습니다. 개인 거래내역은 공유하지 마세요.</p><a href='/diagnostic'>돌아가기</a></body></html>"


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
                result = subprocess.run([sys.executable, "-B", "kis_probe.py", "--private-preview"], capture_output=True, text=True, timeout=60, check=False)
                allowed = {"CONFIG_REQUIRED", "AUTH_OK", "AUTH_REJECTED", "QUERY_REJECTED", "QUERY_RESPONSE_SCHEMA_UNCONFIRMED", "QUERY_ACCEPTED", "AUTH_HTTP_ERROR", "READ_ONLY_QUERY_HTTP_ERROR", "AUTH_FAILED", "READ_ONLY_QUERY_FAILED"}
                safe = [line.split(":")[0].split(" ")[0] for line in result.stdout.splitlines()]
                status = "\n".join(x for x in safe if x in allowed) or "DIAGNOSTIC_FAILED"
                summary = {}
                for line in result.stdout.splitlines():
                    if line.startswith("SUMMARY_JSON "):
                        summary = json.loads(line[len("SUMMARY_JSON "):])
            except Exception:
                status = "DIAGNOSTIC_FAILED"
                summary = {}
            self.reply(200, render_result(status, summary))
        finally:
            LOCK.release()

def run_authorized_startup_diagnostic():
    """Short-lived opt-in diagnostic. Logs only aggregate counts, never records."""
    import datetime as dt
    import hashlib
    deadline = os.getenv("TRADE_NOTE_DIAG_RUN_UNTIL", "")
    try:
        until = dt.datetime.fromisoformat(deadline)
        seconds = (until - dt.datetime.now(dt.timezone.utc)).total_seconds()
        if not 0 < seconds <= 900:
            return
    except (ValueError, TypeError):
        return
    marker = "/tmp/trade-note-diag-" + hashlib.sha256(deadline.encode()).hexdigest()[:20]
    try:
        fd = os.open(marker, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(fd)
    except OSError:
        return
    global last_attempt
    with LOCK:
        last_attempt = time.monotonic()
        print("TRADE_NOTE_AGGREGATE_DIAG START", flush=True)
        try:
            result = subprocess.run([sys.executable, "-B", "kis_probe.py"],
                                    capture_output=True, text=True, timeout=60, check=False)
            allowed = {"CONFIG_REQUIRED", "AUTH_OK", "AUTH_REJECTED", "QUERY_REJECTED",
                       "QUERY_RESPONSE_SCHEMA_UNCONFIRMED", "QUERY_ACCEPTED", "AUTH_HTTP_ERROR",
                       "READ_ONLY_QUERY_HTTP_ERROR", "AUTH_FAILED", "READ_ONLY_QUERY_FAILED"}
            statuses = []
            aggregate = {}
            for line in result.stdout.splitlines():
                status = line.split(":")[0].split(" ")[0]
                if status in allowed:
                    statuses.append(status)
                if line.startswith("SUMMARY_JSON "):
                    data = json.loads(line[len("SUMMARY_JSON "):])
                    aggregate = {"rows": int(data["rows"]),
                                 "positive_qty_rows": int(data["positive_qty_rows"]),
                                 "pages": [{"rows": int(x["rows"]), "flag": x["flag"] if x["flag"] in ("F", "M", "D", "E") else "ABSENT_OR_OTHER"}
                                           for x in data.get("pages", [])[:3]],
                                 "stop": data.get("stop") if data.get("stop") in ("END_FLAG", "NO_RECOGNIZED_CONTINUATION_FLAG", "CURSOR_MISSING_OR_REPEATED", "PAGE_LIMIT", "CONTINUATION_REQUEST_FAILED", "CONTINUATION_REJECTED", "CONTINUATION_SCHEMA_UNKNOWN") else "UNKNOWN"}
            print("TRADE_NOTE_AGGREGATE_DIAG RESULT " + json.dumps({"statuses": statuses, "exit": result.returncode, "aggregate": aggregate}), flush=True)
        except Exception:
            print("TRADE_NOTE_AGGREGATE_DIAG FAILED", flush=True)


if __name__ == "__main__":
    server = ThreadingHTTPServer(("0.0.0.0", int(os.getenv("PORT", "10000"))), Handler)
    threading.Thread(target=run_authorized_startup_diagnostic, daemon=True).start()
    server.serve_forever()
