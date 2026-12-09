"""Read-only KIS probe. Never emits account numbers or secrets. Private preview is opt-in."""
import datetime as dt
import json
import os
import re
import sys
import urllib.request
import urllib.parse
import urllib.error

BASE = "https://openapi.koreainvestment.com:9443"
def request(path, headers, params=None, payload=None):
    url = BASE + path
    if params is not None:
        url += "?" + urllib.parse.urlencode(params)
    body = None if payload is None else json.dumps(payload).encode()
    req = urllib.request.Request(url, data=body, headers=headers,
                                 method="POST" if body is not None else "GET")
    with urllib.request.urlopen(req, timeout=25) as response:
        return json.load(response)

def safe_code(value):
    value = str(value or "")
    return value if re.fullmatch(r"[A-Z]{2,6}[0-9]{2,8}", value) else "UNAVAILABLE"

def summarize_rows(rows, result, start, today):
    """Allowlist only candidate execution fields; no account or credential data."""
    items = []
    filled = 0
    fields = set()
    allowed = ("ord_dt", "pdno", "sll_buy_dvsn_cd", "ft_ccld_qty", "ft_ccld_unpr3")
    for raw in rows:
        if not isinstance(raw, dict):
            continue
        row = {str(k).lower(): v for k, v in raw.items()}
        fields.update(k for k in allowed if k in row)
        def field(name, pattern):
            value = str(row.get(name, "")).strip()
            return value if re.fullmatch(pattern, value) else ""
        ticker = field("pdno", r"[A-Za-z0-9.\-]{1,24}")
        date = field("ord_dt", r"[0-9]{8}")
        side = field("sll_buy_dvsn_cd", r"0[12]")
        qty = field("ft_ccld_qty", r"[0-9]{1,16}(?:\.[0-9]{1,12})?")
        price = field("ft_ccld_unpr3", r"[0-9]{1,16}(?:\.[0-9]{1,12})?")
        if qty and any(c in "123456789" for c in qty):
            filled += 1
        if ticker and date and side and qty and price and any(c in "123456789" for c in qty) and len(items) < 10:
            items.append({"date": date, "ticker": ticker, "side": side, "qty": qty, "price": price})
    return {"start": start.isoformat(), "end": today.isoformat(), "rows": len(rows),
            "positive_qty_rows": filled, "fields": sorted(fields),
            "context_present": bool(str(result.get("ctx_area_nk200") or "").strip() or
                                    str(result.get("ctx_area_fk200") or "").strip()),
            "preview": items}


def run():
    key = os.getenv("KIS_APP_KEY", "").strip()
    secret = os.getenv("KIS_APP_SECRET", "").strip()
    account = os.getenv("KIS_CANO", "").strip()
    product = os.getenv("KIS_ACNT_PRDT_CD", "").strip()
    if not key or not secret or not re.fullmatch(r"[0-9]{8}", account) or not re.fullmatch(r"[0-9]{2}", product):
        print("CONFIG_REQUIRED: set app key, secret, 8-digit CANO, 2-digit account product code")
        return 2
    stage = "AUTH"
    try:
        auth = request("/oauth2/tokenP", {"Content-Type": "application/json"},
                       payload={"grant_type": "client_credentials", "appkey": key, "appsecret": secret})
        token = auth.get("access_token")
        if not token:
            print("AUTH_REJECTED", safe_code(auth.get("error_code")))
            return 3
        print("AUTH_OK")
        stage = "READ_ONLY_QUERY"
        today = dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).date()
        start = today - dt.timedelta(days=6)
        result = request("/uapi/overseas-stock/v1/trading/inquire-ccnl",
                         {"authorization": "Bearer " + token, "appkey": key,
                          "appsecret": secret, "tr_id": "TTTS3035R", "custtype": "P",
                          "Content-Type": "application/json"},
                         params={"CANO": account, "ACNT_PRDT_CD": product, "PDNO": "%",
                                 "ORD_STRT_DT": start.strftime("%Y%m%d"),
                                 "ORD_END_DT": today.strftime("%Y%m%d"),
                                 "SLL_BUY_DVSN": "00", "CCLD_NCCS_DVSN": "01",
                                 "OVRS_EXCG_CD": "%", "SORT_SQN": "DS",
                                 "ORD_DT": "", "ORD_GNO_BRNO": "", "ODNO": "",
                                 "CTX_AREA_NK200": "", "CTX_AREA_FK200": ""})
        if str(result.get("rt_cd")) != "0":
            print("QUERY_REJECTED", safe_code(result.get("msg_cd")))
            return 4
        if not isinstance(result.get("output"), list):
            print("QUERY_RESPONSE_SCHEMA_UNCONFIRMED")
            return 5
        print("QUERY_ACCEPTED: response received; account and returned trades not independently verified")
        summary = summarize_rows(result["output"], result, start, today)
        if "--private-preview" not in sys.argv:
            summary.pop("preview", None)
        print("SUMMARY_JSON " + json.dumps(summary, ensure_ascii=True))
        return 0
    except urllib.error.HTTPError as error:
        print(stage + "_HTTP_ERROR", error.code)
        return 6
    except Exception as error:
        print(stage + "_FAILED", type(error).__name__)
        return 7

if __name__ == "__main__":
    sys.exit(run())
