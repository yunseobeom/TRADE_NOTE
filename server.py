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
FORM = """<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>TRADE NOTE | KIS diagnostic</title><body style="font:16px system-ui;max-width:560px;margin:40px auto;padding:16px"><h1>TRADE NOTE</h1><p>KIS 읽기 전용 연결 테스트 (실험용 · v0.1.9)</p><p>비밀번호 인증 후 최근 30일 조회 건수 (최대 3페이지)와 최대 10건의 후보 내역을 화면에서만 확인합니다. 거래내역을 저장하지 않으며 주문은 실행하지 않습니다.</p><form method="post" action="/probe"><label>진단 비밀번호 <input name="password" type="password" required autocomplete="off"></label><p><button>계좌 조회 테스트</button></p></form></body></html>"""

def render_result(status, summary):
    def e(value):
        return escape(str(value))
    head = """<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>TRADE NOTE 진단</title><body style="font:16px system-ui;max-width:640px;margin:32px auto;padding:16px"><h1>TRADE NOTE</h1><p>연동 진단 v0.1.9</p>"""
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

def compare_readonly_queries():
    import datetime as dt
    import re
    import urllib.error
    from kis_probe import request
    key, secret, account, product = (os.getenv(k, "").strip() for k in
        ("KIS_APP_KEY", "KIS_APP_SECRET", "KIS_CANO", "KIS_ACNT_PRDT_CD"))
    if not key or not secret or not re.fullmatch(r"[0-9]{8}", account) or not re.fullmatch(r"[0-9]{2}", product):
        return {"auth": "CONFIG_REQUIRED", "tests": []}
    try:
        auth = request("/oauth2/tokenP", {"Content-Type": "application/json"},
                       payload={"grant_type": "client_credentials", "appkey": key, "appsecret": secret})
        token = auth.get("access_token")
        if not token:
            return {"auth": "REJECTED", "tests": []}
    except Exception:
        return {"auth": "FAILED", "tests": []}
    today = dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).date()
    common = {"CANO": account, "ACNT_PRDT_CD": product}
    order = dict(common, PDNO="%", ORD_STRT_DT=(today-dt.timedelta(days=29)).strftime("%Y%m%d"),
                 ORD_END_DT=today.strftime("%Y%m%d"), SLL_BUY_DVSN="00", CCLD_NCCS_DVSN="00",
                 OVRS_EXCG_CD="%", SORT_SQN="DS", ORD_DT="", ORD_GNO_BRNO="", ODNO="",
                 CTX_AREA_NK200="", CTX_AREA_FK200="")
    path = "/uapi/overseas-stock/v1/trading/"
    period = dict(common, OVRS_EXCG_CD="", PDNO="", INQR_STRT_DT=order["ORD_STRT_DT"],
                  INQR_END_DT=order["ORD_END_DT"], WCRC_FRCR_DVSN_CD="01",
                  CTX_AREA_FK100="", CTX_AREA_NK100="", CTX_AREA_FK200="", CTX_AREA_NK200="")
    present = dict(common, WCRC_FRCR_DVSN_CD="02", NATN_CD="000", TR_MKET_CD="00", INQR_DVSN_CD="00")
    # Parameter names verified against koreainvestment/open-trading-api examples_llm.
    period = dict(common, ERLM_STRT_DT=order["ORD_STRT_DT"], ERLM_END_DT=order["ORD_END_DT"],
                  OVRS_EXCG_CD="NAS", PDNO="", SLL_BUY_DVSN_CD="00", LOAN_DVSN_CD="",
                  CTX_AREA_FK100="", CTX_AREA_NK100="")
    present = dict(common, WCRC_FRCR_DVSN_CD="01", NATN_CD="000", TR_MKET_CD="00", INQR_DVSN_CD="02")
    settlement = dict(common, BASS_DT=today.strftime("%Y%m%d"), WCRC_FRCR_DVSN_CD="01", INQR_DVSN_CD="02")
    profit = dict(common, OVRS_EXCG_CD="NASD", NATN_CD="", CRCY_CD="USD", PDNO="",
                  INQR_STRT_DT=order["ORD_STRT_DT"], INQR_END_DT=order["ORD_END_DT"],
                  WCRC_FRCR_DVSN_CD="02", CTX_AREA_FK200="", CTX_AREA_NK200="")
    # KIS order_resv_list documents 02 as ministock, but its chk example
    # describes it differently. Compare both documented filters without assuming fills.
    reserved = dict(common, INQR_STRT_DT=order["ORD_STRT_DT"], INQR_END_DT=order["ORD_END_DT"],
                    INQR_DVSN_CD="02", OVRS_EXCG_CD="NASD", PRDT_TYPE_CD="",
                    CTX_AREA_FK200="", CTX_AREA_NK200="")
    tests = [
        ("reservation_one_day", "order-resv-list", "TTTT3039R", dict(reserved, INQR_STRT_DT=(today-dt.timedelta(days=1)).strftime("%Y%m%d"), INQR_END_DT=(today-dt.timedelta(days=1)).strftime("%Y%m%d")), "output"),
        ("reservation_seven_days", "order-resv-list", "TTTT3039R", dict(reserved, INQR_STRT_DT=(today-dt.timedelta(days=7)).strftime("%Y%m%d"), INQR_END_DT=(today-dt.timedelta(days=1)).strftime("%Y%m%d")), "output"),
        ("settlement_yesterday_summary", "inquire-paymt-stdr-balance", "CTRP6010R", dict(settlement, BASS_DT=(today-dt.timedelta(days=1)).strftime("%Y%m%d")), "output1"),
        ("settlement_week_ago_summary", "inquire-paymt-stdr-balance", "CTRP6010R", dict(settlement, BASS_DT=(today-dt.timedelta(days=7)).strftime("%Y%m%d")), "output1"),
        ("settlement_two_weeks_ago_summary", "inquire-paymt-stdr-balance", "CTRP6010R", dict(settlement, BASS_DT=(today-dt.timedelta(days=14)).strftime("%Y%m%d")), "output1"),
    ]
    outcomes = []
    for label, endpoint, tr_id, params, field in tests:
        outcome = {"test": label}
        try:
            headers = {"authorization": "Bearer " + token, "appkey": key, "appsecret": secret,
                       "tr_id": tr_id, "custtype": "P", "Content-Type": "application/json", "tr_cont": ""}
            data, flag = request(path+endpoint, headers, params=params, with_headers=True)
            outcome["status"] = "ACCEPTED" if str(data.get("rt_cd")) == "0" else "REJECTED"
            code = str(data.get("msg_cd") or "")
            if re.fullmatch(r"[A-Z]{2,6}[0-9]{2,8}", code):
                outcome["code"] = code
            # Error diagnostics are derived from fixed terms only; never log raw messages.
            msg = str(data.get("msg1") or "").replace(" ", "")
            groups = {
                "DATE_RANGE": ("조회기간", "조회일자", "시작일", "종료일", "기간초과", "일자"),
                "MARKET": ("거래소", "거래시장", "국가코드"),
                "SERVICE_REGISTRATION": ("거래신청", "서비스신청", "해외증권", "미신청", "등록"),
                "ACCOUNT_OR_PERMISSION": ("계좌", "권한", "접근", "거래불가"),
                "PRODUCT_TYPE": ("상품유형", "상품코드", "상품구분"),
                "INPUT_VALUE": ("입력", "필수", "파라미터", "구분코드"),
                "NO_DATA": ("내역없", "데이터없", "조회자료없", "조회내역이없"),
                "RESERVATION": ("예약주문", "예약매매"),
            }
            if outcome["status"] == "REJECTED":
                outcome["error_categories"] = [name for name, terms in groups.items() if any(term in msg for term in terms)]
            if outcome["status"] == "ACCEPTED":
                rows = data.get(field)
                outcome["rows"] = len(rows) if isinstance(rows, list) else None
                outcome["list_counts"] = {name: len(data[name]) for name in ("output", "output1", "output2", "output3") if isinstance(data.get(name), list)}
                outcome["object_fields"] = [name for name in ("output", "output1", "output2", "output3") if isinstance(data.get(name), dict) and data[name]]
                # No values are returned to logs: only whether recognized summary fields are populated.
                if label.endswith("_summary"):
                    from decimal import Decimal, InvalidOperation
                    raw = data.get("output3")
                    fields = ("pchs_amt_smtl_amt", "evlu_amt_smtl_amt", "tot_evlu_pfls_amt",
                              "tot_dncl_amt", "tot_asst_amt", "tot_asst_amt2",
                              "wcrc_evlu_amt_smtl", "tot_frcr_cblc_smtl")
                    states = {}
                    for name in fields:
                        if not isinstance(raw, dict) or name not in raw:
                            continue
                        try:
                            number = Decimal(str(raw[name]).strip())
                            states[name] = ("NONZERO" if number != 0 else "ZERO") if number.is_finite() else "UNAVAILABLE"
                        except (InvalidOperation, ValueError):
                            states[name] = "UNAVAILABLE"
                    outcome["summary_field_states"] = states
                if label.startswith("reservation_") and isinstance(rows, list):
                    from decimal import Decimal, InvalidOperation
                    positive = 0
                    for row in rows:
                        try:
                            if isinstance(row, dict) and Decimal(str(row.get("ft_ccld_qty", "0"))) > 0:
                                positive += 1
                        except (InvalidOperation, ValueError):
                            pass
                    outcome["positive_fill_quantity_rows"] = positive
                outcome["continuation"] = flag if flag in ("F", "M", "D", "E") else "OTHER"
        except urllib.error.HTTPError as error:
            outcome.update(status="HTTP_ERROR", http=error.code)
        except Exception:
            outcome["status"] = "FAILED"
        outcomes.append(outcome)
        time.sleep(0.6)
    return {"auth": "OK", "tests": outcomes}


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
            report = compare_readonly_queries()
            print("TRADE_NOTE_COMPARE_DIAG RESULT " + json.dumps(report), flush=True)
        except Exception:
            print("TRADE_NOTE_AGGREGATE_DIAG FAILED", flush=True)


if __name__ == "__main__":
    server = ThreadingHTTPServer(("0.0.0.0", int(os.getenv("PORT", "10000"))), Handler)
    threading.Thread(target=run_authorized_startup_diagnostic, daemon=True).start()
    server.serve_forever()
