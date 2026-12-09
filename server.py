"""TRADE NOTE private read-only Korean stock calendar. No order endpoints or persistent account data."""
import calendar
import datetime as dt
import hmac
import json
import os
import re
import secrets
import threading
import time
from decimal import Decimal, InvalidOperation
from html import escape
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, parse_qs
from kis_probe import request

VERSION = "0.3.2"
KST = dt.timezone(dt.timedelta(hours=9))
LOCK = threading.Lock()
SESSION_LOCK = threading.Lock()
SESSIONS = {}
CACHE = None
CACHE_TIME = 0.0
TOKEN = None
TOKEN_UNTIL = 0.0
LAST_LOGIN = 0.0
CSS = """*{box-sizing:border-box}body{margin:0;background:#f3f5f8;color:#182b3d;font:15px system-ui,-apple-system,sans-serif}main{max-width:760px;margin:auto;padding:20px 12px 50px}h1{font-size:24px;letter-spacing:1px;margin:0}h2{font-size:18px;margin:0 0 12px}h3{font-size:15px}p{line-height:1.55}.sub,small{font-size:12px;color:#607185}section{border:1px solid #e1e7ed;background:#fff;border-radius:17px;margin:14px 0;padding:16px}.row{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap}.cal{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:3px}.day{min-height:64px;background:#f5f7fa;border-radius:7px;display:flex;flex-direction:column;align-items:center;padding:5px 1px;text-decoration:none;color:inherit;gap:4px;overflow-wrap:anywhere;min-width:0}.day small{font-size:10px;text-align:center}.dow{text-align:center;font-size:12px;padding:7px 0}.sun,.loss{color:#c23d45}.sat{color:#2365c0}.gain{color:#087653}.muted{opacity:.42}.amount{font-size:25px;font-weight:750}.line{padding:10px 0;border-bottom:1px solid #e7ebf0}.line:last-child{border:0}.warn{color:#97531c;font-size:13px}a{color:#235575}button,.btn,input{font:inherit;padding:12px;border:1px solid #ccd7e0;border-radius:10px;background:white;color:#182b3d}button,.btn{background:#193b52;color:white;text-decoration:none;cursor:pointer}input{width:100%;margin:8px 0 12px}footer{color:#657489;font-size:12px;line-height:1.7}"""
def e(value):
    return escape(str(value), quote=True)

def shell(body):
    return '<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"><meta name="apple-mobile-web-app-capable" content="yes"><title>TRADE NOTE</title><style>'+CSS+'</style><main><h1>TRADE NOTE</h1><p class="sub">국내주식 실현손익 달력 · v'+VERSION+'</p>'+body+'</main></html>'

def login_page(message=""):
    return shell('<section><h2>한국투자증권 계좌 연결</h2><p>기존 진단 비밀번호로 로그인하면 국내주식 체결내역과 실현손익을 자동 조회합니다.</p><form method="post" action="/login"><input type="text" name="username" value="trade-note" autocomplete="username" readonly style="position:absolute;left:-10000px;width:1px;height:1px" tabindex="-1" aria-hidden="true"><label>앱 연결 비밀번호<input type="password" name="password" required autocomplete="current-password"></label><button>내 거래내역 불러오기</button></form><p class="warn">'+e(message)+'</p><small>읽기 전용 · 주문 기능 없음 · 로그인 최대 12시간 유지 · Safari 암호 자동완성 사용 가능</small></section>')

def dec(value):
    if value is None or str(value).strip() == "":
        raise ValueError("missing numeric field")
    n = Decimal(str(value).strip())
    if not n.is_finite() or abs(n) > Decimal("1e18"):
        raise ValueError("invalid numeric field")
    return n

def optional_num(row, key):
    try:
        return dec(row.get(key))
    except (ValueError, InvalidOperation, TypeError):
        return None

def date_field(value):
    return dt.datetime.strptime(str(value), "%Y%m%d").date()

def money(n, signed=False):
    if n is None:
        return "—"
    return ("+" if signed and n > 0 else "") + format(n, ",.0f") + "원"

def qty(n):
    return format(n, ",f").rstrip("0").rstrip(".") if n % 1 else format(n, ",.0f")

def rate(n):
    return "—" if n is None else format(n, "+.2f")+"%"

def tone(n):
    return "gain" if n is not None and n > 0 else "loss" if n is not None and n < 0 else ""

def identity():
    key, secret, account, product = (os.getenv(k,"").strip() for k in ("KIS_APP_KEY","KIS_APP_SECRET","KIS_CANO","KIS_ACNT_PRDT_CD"))
    if not key or not secret or not re.fullmatch(r"[0-9]{8}",account) or not re.fullmatch(r"[0-9]{2}",product):
        raise ValueError("CONFIG_REQUIRED")
    return key, secret, account, product

def headers_for(key, secret):
    global TOKEN, TOKEN_UNTIL
    now = time.monotonic()
    if not TOKEN or now >= TOKEN_UNTIL:
        data = request("/oauth2/tokenP",{"Content-Type":"application/json"},payload={"grant_type":"client_credentials","appkey":key,"appsecret":secret})
        TOKEN = data.get("access_token")
        if not TOKEN:
            raise ValueError("AUTH_REJECTED")
        try:
            lifetime = min(3600, max(60, int(data.get("expires_in", 3600))-60))
        except (ValueError, TypeError):
            lifetime = 300
        TOKEN_UNTIL = now + lifetime
    return {"authorization":"Bearer "+TOKEN,"appkey":key,"appsecret":secret,"custtype":"P","Content-Type":"application/json"}

def fetch_pages(endpoint, tr_id, params, headers):
    rows, seen = [], set()
    params = dict(params)
    head = dict(headers, tr_id=tr_id, tr_cont="")
    for page in range(10):
        data, flag = request("/uapi/domestic-stock/v1/trading/"+endpoint, head, params=params, with_headers=True)
        if str(data.get("rt_cd")) != "0":
            return [], False
        batch = data.get("output1")
        if not isinstance(batch, list) or not all(isinstance(x,dict) for x in batch):
            return [], False
        rows.extend(batch)
        if flag in ("D","E"):
            return rows, True
        if flag not in ("F","M"):
            return rows, False
        nk = str(data.get("ctx_area_nk100") or "")
        fk = str(data.get("ctx_area_fk100") or "")
        if not (nk.strip() or fk.strip()) or (nk,fk) in seen:
            return rows, False
        seen.add((nk,fk))
        params.update(CTX_AREA_NK100=nk, CTX_AREA_FK100=fk)
        head["tr_cont"]="N"
        time.sleep(0.5)
    return rows, False

def load_snapshot():
    key,secret,account,product = identity()
    head = headers_for(key,secret)
    today = dt.datetime.now(KST).date()
    start = today-dt.timedelta(days=29)
    common = dict(CANO=account,ACNT_PRDT_CD=product,CTX_AREA_FK100="",CTX_AREA_NK100="")
    dates = dict(INQR_STRT_DT=start.strftime("%Y%m%d"),INQR_END_DT=today.strftime("%Y%m%d"))
    specs = {
      "trades": ("inquire-daily-ccld","TTTC0081R",dict(common,**dates,SLL_BUY_DVSN_CD="00",PDNO="",CCLD_DVSN="01",INQR_DVSN="00",INQR_DVSN_3="00",ORD_GNO_BRNO="",ODNO="",INQR_DVSN_1="",EXCG_ID_DVSN_CD="ALL")),
      "holdings": ("inquire-balance","TTTC8434R",dict(common,AFHR_FLPR_YN="N",OFL_YN="",INQR_DVSN="02",UNPR_DVSN="01",FUND_STTL_ICLD_YN="N",FNCG_AMT_AUTO_RDPT_YN="N",PRCS_DVSN="00")),
      "profits": ("inquire-period-trade-profit","TTTC8715R",dict(common,**dates,SORT_DVSN="02",CBLC_DVSN="00",PDNO="")),
      "daily": ("inquire-period-profit","TTTC8708R",dict(common,**dates,SORT_DVSN="00",INQR_DVSN="00",CBLC_DVSN="00",PDNO=""))
    }
    out = {"start":start,"end":today,"stamp":dt.datetime.now(KST),"ok":{}}
    for name,(endpoint,tr_id,params) in specs.items():
        try:
            out[name],out["ok"][name] = fetch_pages(endpoint,tr_id,params,head)
        except Exception:
            out[name],out["ok"][name] = [],False
        time.sleep(0.4)
    return normalize_snapshot(out)

def normalize_snapshot(data):
    start,end=data["start"],data["end"]
    trades,holdings,profits,daily=[],[],[],{}
    all_profit_rows=[]
    seen={}
    def date(r,key):
        d=date_field(r.get(key))
        if not start<=d<=end:
            raise ValueError("outside requested range")
        return d
    def ticker(r):
        value=str(r.get("pdno","")).strip()
        if not re.fullmatch(r"[A-Za-z0-9]{6,12}",value):
            raise ValueError("invalid product")
        return value
    def name(r):
        return str(r.get("prdt_name") or r.get("pdno") or "")[:100]
    for r in data["trades"]:
        try:
            q=dec(r.get("tot_ccld_qty"))
            if q==0: continue
            d=date(r,"ord_dt")
            side=str(r.get("sll_buy_dvsn_cd"))
            p=dec(r.get("avg_prvs"))
            if q<0 or p<=0 or side not in ("01","02"): raise ValueError()
            item=dict(day=d,ticker=ticker(r),name=name(r),side=side,q=q,p=p,t=str(r.get("ord_tmd") or "")[:6])
            ident=(d,str(r.get("ord_gno_brno") or ""),str(r.get("odno") or ""))
            if not ident[2]: raise ValueError()
            if ident in seen:
                if seen[ident]!=item: data["ok"]["trades"]=False
                continue
            seen[ident]=item
            trades.append(item)
        except (ValueError,InvalidOperation,TypeError):
            data["ok"]["trades"]=False
    for r in data["holdings"]:
        try:
            q=dec(r.get("hldg_qty"))
            if q==0: continue
            if q<0: raise ValueError()
            holdings.append(dict(ticker=ticker(r),name=name(r),q=q,avg=optional_num(r,"pchs_avg_pric"),current=optional_num(r,"prpr"),pnl=optional_num(r,"evlu_pfls_amt"),rate=optional_num(r,"evlu_pfls_rt")))
        except (ValueError,InvalidOperation,TypeError):
            data["ok"]["holdings"]=False
    for r in data["profits"]:
        try:
            q=dec(r.get("sll_qty"))
            if q<0: raise ValueError()
            item=dict(day=date(r,"trad_dt"),ticker=ticker(r),name=name(r),q=q,avg=optional_num(r,"pchs_unpr"),sell=optional_num(r,"sll_pric"),pnl=dec(r.get("rlzt_pfls")),rate=optional_num(r,"pfls_rt"),buy_qty=optional_num(r,"buy_qty"),buy_amt=optional_num(r,"buy_amt"),sell_amt=optional_num(r,"sll_amt"),fee=optional_num(r,"fee"),tax=optional_num(r,"tl_tax"),interest=optional_num(r,"loan_int"))
            all_profit_rows.append(item)
            if q>0: profits.append(item)
        except (ValueError,InvalidOperation,TypeError):
            data["ok"]["profits"]=False
    for r in data["daily"]:
        try:
            d=date(r,"trad_dt")
            item=dict(pnl=dec(r.get("rlzt_pfls")),rate=optional_num(r,"pfls_rt"),fee=optional_num(r,"fee"),tax=optional_num(r,"tl_tax"),interest=optional_num(r,"loan_int"),buy_amt=optional_num(r,"buy_amt"),sell_amt=optional_num(r,"sll_amt"))
            if d in daily:
                # The API is date-aggregated: duplicate dates are not summed.
                data["ok"]["daily"]=False
                continue
            daily[d]=item
        except (ValueError,InvalidOperation,TypeError):
            data["ok"]["daily"]=False
    return dict(start=start,end=end,stamp=data["stamp"],ok=data["ok"],trades=trades,holdings=holdings,profits=profits,daily=daily,all_profit_rows=all_profit_rows)

def snapshot():
    global CACHE,CACHE_TIME
    with LOCK:
        now=time.monotonic()
        if CACHE is not None and now-CACHE_TIME<120:
            return CACHE
        CACHE=load_snapshot()
        CACHE_TIME=time.monotonic()
        return CACHE

def diagnostic_report(data):
    """Reviewable snapshot; no account identifiers, credentials, or stock names/codes."""
    aliases = {}
    def normalize(row):
        code = row["ticker"]
        if code not in aliases:
            aliases[code] = "STOCK_%03d" % (len(aliases) + 1)
        return {k:v for k,v in row.items() if k not in ("ticker","name","t")} | {"stock":aliases[code]}
    trades = [normalize(t) for t in data["trades"]]
    holdings = [normalize(t) for t in data["holdings"]]
    profits = [normalize(t) for t in data["profits"]]
    all_items = [normalize(t) for t in data["all_profit_rows"]]
    dates = sorted({t["day"] for t in trades} | set(data["daily"]) | {p["day"] for p in all_items})
    per_day = []
    for day in dates:
        ts = [t for t in trades if t["day"] == day]
        ps = [p for p in profits if p["day"] == day]
        reported = data["daily"].get(day, {})
        pnl = reported.get("pnl")
        details = sum((p["pnl"] for p in ps), Decimal(0))
        delta = pnl-details if pnl is not None and data["ok"]["daily"] and data["ok"]["profits"] else None
        full = [p for p in all_items if p["day"]==day]
        non_sales = [p for p in full if p["q"]==0]
        all_total = sum((p["pnl"] for p in full),Decimal(0)) if data["ok"]["profits"] else None
        all_delta = pnl-all_total if pnl is not None and all_total is not None and data["ok"]["daily"] else None
        def total_field(rows,key):
            return sum((p[key] for p in rows),Decimal(0)) if all(p.get(key) is not None for p in rows) else None
        non_sale_fee = total_field(non_sales,"fee")
        non_sale_pnl = total_field(non_sales,"pnl")
        fee_only_match = bool(non_sales) and non_sale_fee is not None and non_sale_pnl == -non_sale_fee and all_delta == 0 and all(p.get("buy_qty") is not None and p["buy_qty"]>0 for p in non_sales)
        per_day.append(dict(date=day, buys=sum(t["side"]=="02" for t in ts), sells=sum(t["side"]=="01" for t in ts),
                            broker_realized_pnl=pnl, broker_rate=reported.get("rate"),
                            item_realized_pnl=details if data["ok"]["profits"] else None,
                            difference=delta, matches=delta==0 if delta is not None else None,
                            all_item_realized_pnl=all_total, all_item_difference=all_delta, all_items_match=all_delta==0 if all_delta is not None else None,
                            non_sale_rows=len(non_sales), non_sale_pnl=non_sale_pnl, non_sale_fee=non_sale_fee, non_sale_fee_only_match=fee_only_match,
                            daily_fee=reported.get("fee"), daily_tax=reported.get("tax"), daily_interest=reported.get("interest"), item_fee=total_field(full,"fee"), item_tax=total_field(full,"tax")))
    monthly = []
    for month in sorted({d.strftime("%Y-%m") for d in dates}):
        rows = [r for r in per_day if r["date"].strftime("%Y-%m") == month and r["broker_realized_pnl"] is not None]
        total = sum((r["broker_realized_pnl"] for r in rows), Decimal(0)) if rows and data["ok"]["daily"] else None
        monthly.append(dict(month=month, broker_realized_pnl=total, daily_profit_rows=len(rows)))
    return dict(schema="trade-note-diagnostic-2", version=VERSION, currency="KRW",
                privacy="Stock names and codes are replaced with report-local aliases; financial amounts and dates remain sensitive.",
                source="KIS domestic read-only API", start=data["start"], end=data["end"], fetched_at=data["stamp"],
                complete=data["ok"], counts=dict(trades=len(trades), buys=sum(t["side"]=="02" for t in trades),
                sells=sum(t["side"]=="01" for t in trades), holdings=len(holdings), realized_profit_rows=len(profits), daily_rows=len(data["daily"])),
                monthly=monthly, daily=per_day, trades=trades, holdings=holdings, realized_profit=profits,all_profit_rows=all_items)

def report_json(data):
    def serialize(value):
        if isinstance(value, Decimal): return str(value)
        if isinstance(value, (dt.date,dt.datetime)): return value.isoformat()
        raise TypeError("unsupported type")
    return json.dumps(diagnostic_report(data),default=serialize,ensure_ascii=False,indent=2,allow_nan=False)

def render(data):
    start,end=data["start"],data["end"]
    ok=data["ok"]
    body='<div class="row"><small>조회 기준 '+e(data["stamp"].strftime("%Y-%m-%d %H:%M KST"))+'</small><div><a class="btn" href="/app">새로고침</a> <a href="/logout">로그아웃</a></div></div>'
    body+='<div class="row"><a class="btn" href="/report.json">JSON 검증 파일 저장</a><small>종목명·계좌정보 제외, 실제 손익 포함</small></div>'
    body+='<p class="sub">최근 30일 '+e(start)+' ~ '+e(end)+' · 실제 증권사 조회 기준 · 최대 2분 캐시</p>'
    if not all(ok.values()):
        labels={"trades":"체결","holdings":"보유잔고","profits":"종목별 손익","daily":"일별 손익"}
        body+='<p class="warn">일부 조회가 불완전합니다: '+e(", ".join(labels[k] for k,v in ok.items() if not v))+'. 확인되지 않은 값은 확정 손익으로 표시하지 않습니다.</p>'
    months=sorted({(start.year,start.month),(end.year,end.month)},reverse=True)
    for y,m in months:
        body+='<section><h2>'+str(y)+'년 '+str(m)+'월</h2>'
        ds=[v["pnl"] for d,v in data["daily"].items() if (d.year,d.month)==(y,m)]
        month_pnl=sum(ds,Decimal(0)) if ok["daily"] and ds else None
        body+='<small>조회기간 내 실현손익 합계</small><div class="amount '+tone(month_pnl)+'">'+money(month_pnl,True)+'</div>'
        body+='<div class="cal">'+''.join('<div class="dow '+("sun" if i==0 else "sat" if i==6 else "")+'">'+v+'</div>' for i,v in enumerate("일월화수목금토"))
        for week in calendar.Calendar(firstweekday=6).monthdatescalendar(y,m):
            for d in week:
                if d.month!=m:
                    body+='<div></div>'; continue
                count=sum(t["day"]==d for t in data["trades"])
                pnl=data["daily"].get(d,{}).get("pnl") if ok["daily"] else None
                color="sun" if d.weekday()==6 else "sat" if d.weekday()==5 else ""
                body+='<a class="day '+("muted" if not start<=d<=end else "")+'" href="#d'+d.isoformat()+'"><span class="'+color+'">'+str(d.day)+'</span>'
                if pnl is not None: body+='<small class="'+tone(pnl)+'">'+money(pnl,True)+'</small>'
                if count: body+='<small>'+str(count)+'건</small>'
                body+='</a>'
        body+='</div></section>'
    body+='<section><h2>날짜별 매매내역</h2>'
    dates=sorted({t["day"] for t in data["trades"]}|set(data["daily"])|{t["day"] for t in data["profits"]},reverse=True)
    if not dates: body+='<p class="sub">조회된 기록이 없습니다.</p>'
    reconciled={row["date"]:row for row in diagnostic_report(data)["daily"]}
    for d in dates:
        day=data["daily"].get(d,{}) if ok["daily"] else {}
        p=day.get("pnl")
        body+='<div class="line" id="d'+d.isoformat()+'"><div class="row"><strong>'+e(d)+'</strong><strong class="'+tone(p)+'">'+money(p,True)+' · '+rate(day.get("rate"))+'</strong></div>'
        for t in sorted((t for t in data["trades"] if t["day"]==d),key=lambda t:t["t"]):
            body+='<div class="row"><span>'+e(t["name"])+' · '+("매수" if t["side"]=="02" else "매도")+'</span><small>'+qty(t["q"])+'주 × '+money(t["p"])+'</small></div>'
        audit=reconciled.get(d,{})
        if audit.get("non_sale_fee_only_match"):
            body+='<p class="sub">당일 매수 수수료 '+money(audit["non_sale_fee"])+' · 일별 손익에 반영됨</p>'
        elif audit.get("all_items_match") and audit.get("non_sale_pnl") not in (None,Decimal(0)):
            body+='<p class="sub">매도 외 종목 손익 '+money(audit["non_sale_pnl"],True)+' · 일별 손익에 반영됨</p>'
        elif audit.get("all_item_difference") not in (None,Decimal(0)):
            body+='<p class="warn">증권사 일별 손익과 종목별 합계 차이 '+money(audit["all_item_difference"],True)+' (확인 필요)</p>'
        for t in (t for t in data["profits"] if t["day"]==d):
            body+='<p><strong>'+e(t["name"])+' 실현손익</strong> <span class="'+tone(t["pnl"])+'">'+money(t["pnl"],True)+' · '+rate(t["rate"])+'</span><br><small>매입단가 '+money(t["avg"])+' → 매도가 '+money(t["sell"])+' · '+qty(t["q"])+'주</small></p>'
        body+='</div>'
    body+='</section><section><h2>보유 종목</h2>'
    if not data["holdings"]: body+='<p class="sub">조회된 보유 종목이 없습니다.</p>'
    for h in data["holdings"]:
        body+='<div class="line"><div class="row"><strong>'+e(h["name"])+'</strong><strong class="'+tone(h["pnl"])+'">'+money(h["pnl"],True)+' · '+rate(h["rate"])+'</strong></div><small>'+qty(h["q"])+'주 · 평균 매입가 '+money(h["avg"])+' · 현재가 '+money(h["current"])+'</small></div>'
    body+='</section><footer>실현손익과 수익률은 증권사 제공값이며 평가손익과 구분합니다. 월간 합계는 최근 30일 조회 범위에 한정됩니다. 거래내역은 주문별 누적 체결행이며 개별 체결 횟수와 다를 수 있습니다. 같은 계좌의 다른 채널 거래도 포함될 수 있습니다. 앱 진입 시 조회하고 최대 2분 캐시합니다. 백그라운드 예약 조회는 아직 제공하지 않습니다. 비밀번호·거래내역을 브라우저 저장소 또는 파일에 저장하지 않습니다.</footer>'
    return shell(body)

def valid_session(cookie_header):
    try:
        jar=SimpleCookie();jar.load(cookie_header or "")
        token=jar["tn_session"].value
        with SESSION_LOCK:
            expiry=SESSIONS.get(token,0)
            return token if expiry>time.monotonic() else None
    except Exception:
        return None

def create_session():
    with SESSION_LOCK:
        now=time.monotonic()
        for k in list(SESSIONS):
            if SESSIONS[k]<=now: SESSIONS.pop(k,None)
        if len(SESSIONS)>=10: SESSIONS.pop(next(iter(SESSIONS)))
        token=secrets.token_urlsafe(32)
        SESSIONS[token]=now+43200
        return token

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def reply(self,status,content="",cookie=None,location=None,mime="text/html; charset=utf-8",filename=None):
        raw=content.encode()
        self.send_response(status)
        self.send_header("Content-Type",mime)
        self.send_header("Content-Length",str(len(raw)))
        self.send_header("Cache-Control","no-store, private")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Content-Security-Policy","default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.send_header("Strict-Transport-Security","max-age=31536000")
        if filename: self.send_header("Content-Disposition",'attachment; filename="'+filename+'"')
        if cookie: self.send_header("Set-Cookie",cookie)
        if location: self.send_header("Location",location)
        self.end_headers()
        if raw: self.wfile.write(raw)
    def do_GET(self):
        path=urlsplit(self.path).path.rstrip("/") or "/"
        if path=="/health":
            self.reply(200,"OK",mime="text/plain");return
        token=valid_session(self.headers.get("Cookie"))
        if path=="/logout":
            with SESSION_LOCK:
                if token: SESSIONS.pop(token,None)
            self.reply(303,cookie="tn_session=; Max-Age=0; Path=/; Secure; HttpOnly; SameSite=Strict",location="/");return
        if path=="/report.json":
            if not token:
                self.reply(303,location="/");return
            try:
                data=snapshot()
                self.reply(200,report_json(data),mime="application/json; charset=utf-8",filename="TRADE_NOTE_"+VERSION+"_"+data["end"].isoformat()+".json")
            except Exception:
                self.reply(503,shell('<section><p>JSON 생성 실패. 다시 조회하세요.</p><a href="/app">돌아가기</a></section>'))
            return
        if path not in ("/","/app","/diagnostic","/index.html"):
            self.reply(404,"Not found",mime="text/plain");return
        if not token:
            self.reply(200,login_page());return
        try:
            self.reply(200,render(snapshot()))
        except Exception:
            self.reply(503,shell('<section><p>조회 실패. 잠시 후 다시 조회하세요.</p><a href="/app">다시 조회</a></section>'))
    def do_POST(self):
        global LAST_LOGIN
        if urlsplit(self.path).path.rstrip("/") not in ("/login","/probe"):
            self.reply(404,"Not found");return
        try: n=int(self.headers.get("Content-Length","0"))
        except ValueError: n=0
        if not 0<n<=2048:
            self.reply(400,login_page("잘못된 요청"));return
        p=parse_qs(self.rfile.read(n).decode("utf-8",errors="replace")).get("password",[""])[0]
        expected=os.getenv("TRADE_NOTE_DIAG_KEY","")
        with SESSION_LOCK:
            now=time.monotonic()
            if LAST_LOGIN and now-LAST_LOGIN<2:
                self.reply(429,login_page("잠시 후 다시 시도하세요."));return
            LAST_LOGIN=now
        if len(expected)<24 or not hmac.compare_digest(p.encode(),expected.encode()):
            self.reply(403,login_page("비밀번호를 확인하세요."));return
        token=create_session()
        self.reply(303,cookie="tn_session="+token+"; Max-Age=43200; Path=/; Secure; HttpOnly; SameSite=Strict",location="/app")

def startup_check():
    try:
        deadline=dt.datetime.fromisoformat(os.getenv("TRADE_NOTE_DIAG_RUN_UNTIL",""))
        if not 0<(deadline-dt.datetime.now(dt.timezone.utc)).total_seconds()<=900: return
        marker="/tmp/tn-startup-"+str(int(deadline.timestamp()))
        fd=os.open(marker,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600);os.close(fd)
    except (OSError,ValueError,TypeError): return
    try:
        data=snapshot()
        html=render(data)
        exported=json.loads(report_json(data))
        assert exported["counts"]["trades"]==len(data["trades"])
        assert "ticker" not in exported["trades"][0] if exported["trades"] else True
        print("TRADE_NOTE_APP_CHECK "+json.dumps({"version":VERSION,"ok":data["ok"],"trades":len(data["trades"]),"holdings":len(data["holdings"]),"profits":len(data["profits"]),"daily":len(data["daily"]),"render_ok":len(html)>1000,"report_ok":exported["schema"]=="trade-note-diagnostic-2","report_daily_matches":sum(row["matches"] is True for row in exported["daily"]),"report_daily_differences":sum(row["matches"] is False for row in exported["daily"]),"all_item_rows":len(exported["all_profit_rows"]),"all_item_matches":sum(row["all_items_match"] is True for row in exported["daily"]),"all_item_differences":sum(row["all_items_match"] is False for row in exported["daily"]),"buy_fee_only_days":sum(row["non_sale_fee_only_match"] for row in exported["daily"])}),flush=True)
    except Exception:
        print("TRADE_NOTE_APP_CHECK FAILED",flush=True)

if __name__=="__main__":
    server=ThreadingHTTPServer(("0.0.0.0",int(os.getenv("PORT","10000"))),Handler)
    threading.Thread(target=startup_check,daemon=True).start()
    server.serve_forever()
