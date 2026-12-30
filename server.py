"""TRADE NOTE private read-only Korean stock calendar. No order endpoints or persistent account data."""
import calendar
import ipaddress
import base64
import hashlib
import uuid
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError
from urllib.parse import urlencode, unquote
import datetime as dt
import hmac
import json
import os
import re
import secrets
import struct
import zlib
import threading
import time
from decimal import Decimal, InvalidOperation
from html import escape
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, parse_qs
from kis_probe import request
import passkeys

VERSION = "0.8.30"
KST = dt.timezone(dt.timedelta(hours=9))
LOCK = threading.Lock()
SESSION_LOCK = threading.Lock()
SESSIONS = {}  # In-process logout revocations; never stores passwords.
SESSION_SECONDS = 12*60*60
REMEMBER_SECONDS = 7*24*60*60
MONTH_CACHE = {}
HOLDINGS_CACHE = None
HOLDINGS_TIME = 0.0
TOKEN = None
TOKEN_UNTIL = 0.0
LAST_LOGIN = 0.0
CSS = """:root{color-scheme:light;--bg:#f4f6fa;--ink:#17263a;--sub:#63748b;--line:#e4e9f0;--blue:#254b83;--gain:#087d59;--loss:#c13748}*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px -apple-system,BlinkMacSystemFont,system-ui,sans-serif;-webkit-text-size-adjust:100%}main{max-width:620px;margin:auto;padding:16px 14px calc(28px + env(safe-area-inset-bottom))}h1{font-size:21px;letter-spacing:1.6px;margin:0;font-weight:850}h2{font-size:17px;margin:0;font-weight:750}h3{font-size:15px;margin:0}p{line-height:1.55}.sub,small{font-size:12px;color:var(--sub)}section{border:1px solid var(--line);background:#fff;border-radius:20px;margin:12px 0;padding:15px;box-shadow:0 4px 18px #21395706}.row{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap}.top{margin-bottom:14px}.brand{display:flex;align-items:center;gap:10px}.mark{width:37px;height:37px;border-radius:12px;background:#1b3656;color:white;display:grid;place-items:center;font-size:23px;font-weight:800}.hero{background:#19334f;color:white;border:0;padding:19px 18px}.hero small,.hero .sub{color:#c3d2e4}.hero .amount{font-size:35px;font-weight:800;letter-spacing:-1.6px;margin:7px 0 15px}.hero .gain{color:#81e7ba}.hero .loss{color:#ffabb2}.metrics{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:7px;border-top:1px solid #ffffff24;padding-top:13px}.metric b{display:block;font-size:19px;margin-top:3px;font-variant-numeric:tabular-nums}.tabs{display:flex;border:1px solid var(--line);padding:4px;background:white;border-radius:13px;gap:4px;margin:12px 0}.tabs a{flex:1;text-align:center;padding:11px 3px;text-decoration:none;color:var(--sub);font-weight:650;font-size:13px;border-radius:9px}.tabs .active{background:#e8eef8;color:#234c85}.monthnav{display:grid;grid-template-columns:38px 1fr 38px;align-items:center;text-align:center;gap:8px;margin-bottom:12px}.arrow{display:grid;place-items:center;width:36px;height:36px;border:1px solid var(--line);border-radius:11px;text-decoration:none;color:var(--blue);font-size:23px}.arrow.off{opacity:.3}.cal{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:3px}.day{min-height:60px;background:#f6f8fb;border:1px solid transparent;border-radius:9px;display:flex;flex-direction:column;align-items:center;justify-content:flex-start;padding:6px 1px;text-decoration:none;color:inherit;gap:3px;min-width:0;font-variant-numeric:tabular-nums}.day small{font-size:10px;line-height:1.18;text-align:center;letter-spacing:-.4px;overflow-wrap:anywhere;max-width:100%}.day .pnl{font-weight:750}.day .count{font-size:9px;color:#6b7b90}.day.chosen{border-color:#315f9c;box-shadow:inset 0 0 0 1px #315f9c}.day.today>span:first-child{font-weight:850;text-decoration:underline;text-underline-offset:3px}.day.up{background:#ecf8f2}.day.down{background:#fff1f2}.dow{text-align:center;font-size:11px;font-weight:600;padding:6px 0;color:var(--sub)}.sun,.loss{color:var(--loss)}.sat{color:#2866bd}.gain{color:var(--gain)}.muted{opacity:.33}.amount{font-size:26px;font-weight:780;font-variant-numeric:tabular-nums}.line{padding:11px 0;border-bottom:1px solid var(--line)}.line:last-child{border:0}.tag{display:inline-block;font-size:11px;font-weight:700;padding:3px 7px;border-radius:7px;background:#edf1f7;color:#526780}.buy{background:#fcebed;color:#b33142}.sell{background:#eaf1ff;color:#2d5a9b}.warn{color:#97531c;font-size:13px}.stockname{font-weight:700;overflow-wrap:anywhere;max-width:100%}.detailhead{padding-bottom:10px;border-bottom:1px solid var(--line)}.detailpnl{font-size:24px;font-weight:780}.meta{display:flex;align-items:center;gap:7px;flex-wrap:wrap;margin-top:5px}.meta small{font-size:11px}.actions{display:flex;gap:8px;flex-wrap:wrap}.actions a{flex:1;text-align:center;min-width:100px}.statusdot{display:inline-block;width:7px;height:7px;background:var(--gain);border-radius:50%;margin-right:5px}.statusdot.partial{background:#c88735}a{color:var(--blue)}button,.btn,input{font:inherit;padding:12px;border:1px solid #d5deea;border-radius:12px;background:white;color:var(--ink)}button,.btn{background:#19334f;color:white;text-decoration:none;cursor:pointer;font-weight:650}.btn.light{background:#fff;color:var(--blue)}.btn.compact{font-size:12px;padding:8px 11px}input{width:100%;margin:8px 0 12px;font-size:16px}.monthpick{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:0 0 12px}.monthpick label{font-size:12px;color:var(--sub)}.monthpick select{flex:1;min-width:110px;border:1px solid var(--line);border-radius:10px;padding:8px;font:inherit;color:var(--ink);background:white}.monthpick button{min-height:36px}form.refreshform{margin:0}form.refreshform button{min-height:44px;min-width:100px}footer{color:var(--sub);font-size:11px;line-height:1.7;padding:8px 3px}details summary{font-weight:650;cursor:pointer}.summaryline{margin:8px 0 0}a:focus-visible,button:focus-visible,input:focus-visible{outline:2px solid #487bbd;outline-offset:2px}@media(max-width:375px){main{padding:12px 8px}section{padding:12px}.day{min-height:55px}.day small{font-size:9px}.hero .amount{font-size:30px}}"""
# Shared brand mark for the header, browser favicon and iOS home screen.
APP_ICON_SVG = "<svg xmlns=\"http://www.w3.org/2000/svg\" viewBox=\"0 0 180 180\" role=\"img\" aria-label=\"TRADE NOTE\"><defs><linearGradient id=\"tn-bg\" x1=\"0\" y1=\"0\" x2=\"1\" y2=\"1\"><stop stop-color=\"#213F60\"/><stop offset=\"1\" stop-color=\"#0C2138\"/></linearGradient></defs><rect width=\"180\" height=\"180\" rx=\"38\" fill=\"url(#tn-bg)\"/><path d=\"M53 39H125Q136 39 136 50V130Q136 141 125 141H53Q44 141 44 131V49Q44 39 53 39Z\" fill=\"none\" stroke=\"#E9F2FC\" stroke-width=\"8\"/><path d=\"M64 59H114M64 74H92\" fill=\"none\" stroke=\"#A8BED3\" stroke-width=\"6\" stroke-linecap=\"round\"/><path d=\"M64 115L84 95L102 104L123 82\" fill=\"none\" stroke=\"#79E3BA\" stroke-width=\"9\" stroke-linecap=\"round\" stroke-linejoin=\"round\"/><path d=\"M110 82H123V95\" fill=\"none\" stroke=\"#79E3BA\" stroke-width=\"7\" stroke-linecap=\"round\" stroke-linejoin=\"round\"/></svg>"
_APP_ICON_PNG = None

def apple_icon_png():
    # Generated icon, prepared as an opaque 180x180 PNG for iOS.
    raw=base64.b64decode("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",validate=True)
    if hashlib.sha256(raw).hexdigest()!="c7496507b49f8c44b194bfd5741d9f622647e7f08046aa186fb24371999ef798":
        raise ValueError("icon integrity")
    return raw

CSS += """
:root{--bg:#eef3f8;--ink:#15283e;--sub:#5b7088;--line:#dce5ef;--blue:#285888;--gain:#087d59;--loss:#bc3048}
body{background:linear-gradient(180deg,#e7eef6 0,#f3f6fa 320px,#f3f6fa 100%);font-size:15px}
main{max-width:620px;padding:calc(16px + env(safe-area-inset-top)) 14px calc(28px + env(safe-area-inset-bottom))}
.top{margin-bottom:18px}.brand{gap:12px}.brand h1{font-size:20px;letter-spacing:1.9px;line-height:1.15}.brand small{font-size:11px;letter-spacing:.15px;display:block;margin-top:5px}
.mark{width:44px;height:44px;border-radius:12px;overflow:hidden;background:none;box-shadow:0 4px 11px #0e29452b;flex-shrink:0}.mark img{display:block;width:100%;height:100%}
.quicklinks{gap:8px;margin:10px 0 14px}.quicklinks a{flex:1;display:flex;align-items:center;justify-content:center;gap:6px;min-height:42px;border:1px solid #d6e1ec;background:#ffffffb8;border-radius:12px;font-size:12px;font-weight:700;text-decoration:none}.quicklinks a span{font-size:18px;line-height:1;color:#37698f}
section{border-radius:18px;padding:16px;margin:12px 0;box-shadow:0 5px 16px #18354f08}
.tabs{gap:4px;padding:4px;border-radius:14px;margin:10px 0}.tabs a{min-width:0;min-height:42px;display:flex;align-items:center;justify-content:center;font-size:13px;font-weight:700;padding:8px 2px;white-space:nowrap}
.account-tabs{background:#dce6f1;border:0;padding:4px}.account-tabs a{color:#405b76}.account-tabs .active{color:#fff;background:#1a3856;box-shadow:0 2px 6px #142b4820}
.section-tabs{background:white;border-color:#dbe5ef}.section-tabs .active{color:#204c7d;background:#e8eff8}
.strategy-tabs{background:transparent;border:0;gap:5px;padding:0}.strategy-tabs a{border:1px solid #dbe5ef;background:#fff;min-height:38px;font-size:12px;border-radius:10px}.strategy-tabs .active{border-color:#b4d7cd;background:#e2f3ed;color:#08664c}
.hero{background:linear-gradient(125deg,#203f60,#122d48 65%,#10273e);border:0;border-radius:20px;padding:20px 18px;box-shadow:0 10px 24px #172f4a1f}.hero .amount{font-size:clamp(28px,8.5vw,39px);line-height:1.2;letter-spacing:-1.6px;margin:10px 0 15px;overflow-wrap:anywhere}.hero small,.hero .sub{color:#c6d6e6;font-size:12px}.hero .gain{color:#83e5bb}.hero .loss{color:#ffb0bd}
.hero-rate{display:flex;align-items:center;justify-content:space-between;gap:8px;margin:-5px 0 14px;font-size:12px;color:#c6d6e6}.hero-rate strong{font-size:19px;font-variant-numeric:tabular-nums}.metrics{gap:8px;padding-top:13px}.metric+.metric{border-left:1px solid #ffffff20;padding-left:9px}.metric b{font-size:20px}
.monthpick{gap:7px}.monthpick label{font-size:11px}.monthpick select{min-width:0;font-size:14px;padding:9px 8px}.monthnav{margin:8px 0 12px}.monthnav h2{font-size:20px;letter-spacing:-.6px}.arrow{width:36px;height:36px;border-color:#dbe5ef;background:#f8fafc}
.cal{gap:3px}.day{min-height:70px;padding:7px 0;gap:4px;border-radius:8px;background:#f2f5f9}.day>span:first-child{font-size:15px;font-weight:600}.day small{font-size:10px;letter-spacing:-.5px;line-height:1.15}.day .pnl{font-size:clamp(8px,2.4vw,11px);white-space:nowrap;overflow-wrap:normal;font-weight:800;letter-spacing:-.55px;max-width:none}.day .partialmark{font-size:8px;line-height:1;color:#8a5d24}.day .count{font-size:10px;color:#64788d}.day.up{background:#e5f5ee}.day.down{background:#fcebf0}.day.chosen{border-color:#315f9c;box-shadow:inset 0 0 0 1px #315f9c}.day.today>span:first-child{text-decoration:none;border-radius:50%;background:#d9e7f6;min-width:23px;padding:2px}.dow{font-size:11px;padding:7px 0}
.detailhead{padding-bottom:13px}.detailpnl{font-size:29px;letter-spacing:-.8px;margin-top:5px}.line{padding:13px 0}.tag{border-radius:6px}.btn.light,button.btn.light{border-color:#d3dfea;background:#fff}.refreshform .btn{min-height:44px;font-size:12px}.sub{line-height:1.6}.warn{line-height:1.55}.statusdot{box-shadow:0 0 0 3px #087d5914}.statusdot.partial{box-shadow:0 0 0 3px #c8873514}
@media(max-width:375px){main{padding-left:9px;padding-right:9px}section{padding:12px}.cal{gap:2px}.day{min-height:64px}.day .pnl{font-size:8px;letter-spacing:-.55px}.tabs a{font-size:12px}.hero{padding:18px 14px}.hero .amount{font-size:30px}}
@media(prefers-reduced-motion:no-preference){a,button{transition:background .12s,border-color .12s}button:active,.btn:active{opacity:.82}}
"""

def e(value):
    return escape(str(value), quote=True)

def shell(body):
    return '<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"><meta name="apple-mobile-web-app-capable" content="yes"><meta name="theme-color" content="#eef3f8"><meta name="apple-mobile-web-app-title" content="TRADE NOTE"><link rel="icon" type="image/png" href="/apple-touch-icon.png?v=23"><link rel="apple-touch-icon" sizes="180x180" href="/apple-touch-icon.png?v=23"><title>TRADE NOTE</title><style>'+CSS+'</style><main><header class="top"><div class="brand"><div class="mark" aria-hidden="true"><img src="/apple-touch-icon.png?v=23" alt="" width="44" height="44"></div><div><h1>TRADE NOTE</h1><small>나의 투자 기록 · v'+VERSION+'</small></div></div></header>'+body+'</main><script src="/navigation.js" defer></script><script src="/archive.js" defer></script></html>'

def login_page(message="", registered=False):
    quick = ('<button type="button" id="tn-passkey-login" style="width:100%;margin:4px 0 10px">Face ID / 기기 인증으로 로그인</button><p class="sub" id="tn-passkey-status" role="status"></p><button type="button" id="tn-passkey-remove" class="btn light" style="margin:0 0 12px">이 기기 간편 로그인 해제</button>' if registered and passkeys.webauthn else '')
    enroll = ('<label style="display:flex;align-items:center;gap:8px;margin:0 0 14px"><input type="checkbox" name="enroll" value="1" style="width:auto;margin:0">이 기기에서 Face ID 간편 로그인 등록</label>' if passkeys.webauthn and not registered else '')
    return shell('<section><h2>안전하게 내 거래내역 열기</h2><p class="sub">한국투자증권 · 읽기 전용</p>'+quick+'<form method="post" action="/login"><input type="text" name="username" value="trade-note" autocomplete="username" readonly style="position:absolute;left:-10000px;width:1px;height:1px" tabindex="-1" aria-hidden="true"><label>앱 연결 비밀번호<input type="password" name="password" required autocomplete="current-password"></label>'+enroll+'<label style="display:flex;align-items:center;gap:8px;margin:0 0 14px"><input type="checkbox" name="remember" value="1" style="width:auto;margin:0">이 개인 기기에서 7일간 로그인 유지</label><button style="width:100%">비밀번호로 로그인</button></form><p class="warn">'+e(message)+'</p><small>읽기 전용 · 주문 기능 없음 · 기본 12시간 · 개인 기기 선택 시 7일 유지 · 공용 기기에서는 선택하지 마세요.</small></section><script src="/passkey.js" defer></script>')

def passkey_setup_page():
    return shell('<section><h2>Face ID 간편 로그인</h2><p>등록하면 다음 로그인부터 기기 인증으로 열 수 있습니다. 생체정보와 비밀번호는 앱에 저장되지 않습니다.</p><button type="button" id="tn-register" style="width:100%">이 기기에 간편 로그인 등록</button><p id="tn-passkey-status" role="status" class="warn"></p><p><a href="/app">나중에 등록하기</a></p><small>Safari에서 사이트 데이터를 지우면 다시 등록해야 합니다. 기기 인증에는 기기 암호가 사용될 수도 있습니다.</small></section><script src="/passkey.js" defer></script>')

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

def calendar_pnl(n,partial=False):
    # Full precision is retained in the detail view. Only the tiny cell is compact.
    rounded=format(n,",.0f")
    if abs(n)<100000:
        label=("+" if n>0 else "")+rounded
    else:
        label="≈"+("+" if n>0 else "-")+format(abs(n)/Decimal(10000),".1f").rstrip("0").rstrip(".")+"만"
        if abs(n)>=100000000:
            label="≈"+("+" if n>0 else "-")+format(abs(n)/Decimal(100000000),".1f").rstrip("0").rstrip(".")+"억"
    exact=money(n,True)+(" · 일부 매도 제외" if partial else "")
    return '<small class="pnl '+tone(n)+'" title="'+e(exact)+'" aria-label="'+e(exact)+'">'+e(label)+('</small><small class="partialmark" aria-label="일부 매도 제외">일부</small>' if partial else '</small>')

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

def month_shift(d,delta):
    n=d.year*12+d.month-1+delta
    y,m=divmod(n,12)
    return dt.date(y,m+1,min(d.day,calendar.monthrange(y,m+1)[1]))

def available_months(today=None):
    today=today or dt.datetime.now(KST).date()
    return [month_shift(today.replace(day=1),i).strftime("%Y-%m") for i in range(-11,1)]

def resolve_month(month,today=None):
    choices=available_months(today)
    return month if month in choices else choices[-1]

def load_snapshot(month=None,force=False):
    global HOLDINGS_CACHE,HOLDINGS_TIME
    key,secret,account,product = identity()
    head = headers_for(key,secret)
    today = dt.datetime.now(KST).date()
    month=resolve_month(month,today)
    y,m=map(int,month.split("-"))
    start=dt.date(y,m,1)
    end=min(today,dt.date(y,m,calendar.monthrange(y,m)[1]))
    cutoff=month_shift(today,-3)
    common=dict(CANO=account,ACNT_PRDT_CD=product,CTX_AREA_FK100="",CTX_AREA_NK100="")
    def dates(a,b):
        return dict(INQR_STRT_DT=a.strftime("%Y%m%d"),INQR_END_DT=b.strftime("%Y%m%d"))
    def get(endpoint,tr_id,params):
        try:
            return fetch_pages(endpoint,tr_id,params,head)
        except Exception:
            return [],False
        finally:
            time.sleep(0.35)
    order=dict(common,SLL_BUY_DVSN_CD="00",PDNO="",CCLD_DVSN="01",INQR_DVSN="00",INQR_DVSN_3="00",ORD_GNO_BRNO="",ODNO="",INQR_DVSN_1="",EXCG_ID_DVSN_CD="ALL")
    # Use non-overlapping date windows on both sides of the three-calendar-month boundary.
    ranges=[]
    if start<cutoff:
        ranges.append((start,min(end,cutoff-dt.timedelta(days=1)),"CTSC9215R"))
    if end>=cutoff:
        ranges.append((max(start,cutoff),end,"TTTC0081R"))
    out={"start":start,"end":end,"stamp":dt.datetime.now(KST),"ok":{},"trades":[]}
    out["ok"]["trades"]=True
    for a,b,tr_id in ranges:
        rows,complete=get("inquire-daily-ccld",tr_id,dict(order,**dates(a,b)))
        out["trades"].extend(rows)
        out["ok"]["trades"] &= complete
    now=time.monotonic()
    if force or HOLDINGS_CACHE is None or now-HOLDINGS_TIME>=120:
        result=get("inquire-balance","TTTC8434R",dict(common,AFHR_FLPR_YN="N",OFL_YN="",INQR_DVSN="02",UNPR_DVSN="01",FUND_STTL_ICLD_YN="N",FNCG_AMT_AUTO_RDPT_YN="N",PRCS_DVSN="00"))
        HOLDINGS_CACHE=result
        HOLDINGS_TIME=time.monotonic()
    out["holdings"],out["ok"]["holdings"]=HOLDINGS_CACHE
    out["profits"],out["ok"]["profits"]=get("inquire-period-trade-profit","TTTC8715R",dict(common,**dates(start,end),SORT_DVSN="02",CBLC_DVSN="00",PDNO=""))
    out["daily"],out["ok"]["daily"]=get("inquire-period-profit","TTTC8708R",dict(common,**dates(start,end),SORT_DVSN="00",INQR_DVSN="00",CBLC_DVSN="00",PDNO=""))
    out["stamp"]=dt.datetime.now(KST)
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

def snapshot(month=None):
    month=resolve_month(month)
    with LOCK:
        now=time.monotonic()
        old=MONTH_CACHE.get(month)
        # Past months are fetched on demand; keep a successful result for up to 6h.
        ttl=120 if month==available_months()[-1] else 21600
        if old is not None and now-old[1]<(ttl if (all(old[0]["ok"].values()) or (month!=available_months()[-1] and all(old[0]["ok"].get(k) for k in ("trades","profits","holdings")))) else 30):
            return old[0]
        fresh=load_snapshot(month)
        MONTH_CACHE[month]=(fresh,time.monotonic())
        for k in list(MONTH_CACHE):
            if k not in available_months(): MONTH_CACHE.pop(k,None)
        return fresh

def refresh_snapshot(month=None):
    month=resolve_month(month)
    with LOCK:
        now=time.monotonic()
        old=MONTH_CACHE.get(month)
        if old is not None and now-old[1]<10:
            return old[0],"cooldown"
        try:
            fresh=load_snapshot(month,force=True)
        except Exception:
            if old is not None: return old[0],"stale"
            raise
        if old is not None and all(old[0]["ok"].values()) and not all(fresh["ok"].values()):
            return old[0],"stale"
        MONTH_CACHE[month]=(fresh,time.monotonic())
        return fresh,"fresh" if all(fresh["ok"].values()) else "partial"

def displayed_profit(data):
    """Prefer broker daily results. Never present an unverified fallback as a reconciled total."""
    if data["ok"]["daily"]:
        values={d:dict(v,source="broker_daily") for d,v in data["daily"].items()}
        return dict(values=values,total=sum((v["pnl"] for v in values.values()),Decimal(0)),source="broker_daily",coverage=None)
    if not data["ok"]["profits"]:
        return dict(values={},total=None,source="unavailable",coverage=False)
    values={}
    for row in data["all_profit_rows"]:
        day=row["day"]
        entry=values.setdefault(day,dict(pnl=Decimal(0),rate=None,source="item_sum_unreconciled"))
        entry["pnl"]+=row["pnl"]
    actual={}
    reported={}
    for t in data["trades"]:
        if t["side"]=="01":
            k=(t["day"],t["ticker"])
            actual[k]=actual.get(k,Decimal(0))+t["q"]
    for p in data["profits"]:
        k=(p["day"],p["ticker"])
        reported[k]=reported.get(k,Decimal(0))+p["q"]
    coverage=bool(data["ok"]["trades"] and all(t["day"] in values for t in data["trades"]) and actual==reported)
    total=sum((v["pnl"] for v in values.values()),Decimal(0)) if values or coverage else None
    return dict(values=values,total=total,source="item_sum_unreconciled",coverage=coverage)

def stock_realized_returns(data):
    # Broker sale-only realized P&L divided by sold quantity times reported purchase unit price.
    # Do not use daily purchase turnover, which may contain unsold shares.
    if not (data["ok"]["trades"] and data["ok"]["profits"]):
        return dict(rate=None,days={})
    sold={}; reported={}; daily={}; invalid=set()
    for t in data["trades"]:
        if t["side"]=="01":
            k=(t["day"],t["ticker"])
            sold[k]=sold.get(k,Decimal(0))+t["q"]
    for p in data["profits"]:
        d=p["day"];k=(d,p["ticker"])
        reported[k]=reported.get(k,Decimal(0))+p["q"]
        q=p["q"];avg=p.get("avg");pnl=p.get("pnl")
        if q<=0 or avg is None or avg<=0 or pnl is None:
            invalid.add(d);continue
        row=daily.setdefault(d,dict(cost=Decimal(0),pnl=Decimal(0)))
        row["cost"]+=q*avg
        row["pnl"]+=pnl
    for k in set(sold)|set(reported):
        if sold.get(k)!=reported.get(k): invalid.add(k[0])
    days={d:v["pnl"]*100/v["cost"] for d,v in daily.items() if d not in invalid and v["cost"]>0}
    cost=sum((v["cost"] for v in daily.values()),Decimal(0))
    total=sum((v["pnl"] for v in daily.values()),Decimal(0))
    return dict(rate=total*100/cost if cost>0 and not invalid and sold==reported else None,days=days)

def performance_summary(data):
    """Date/product sale groups, not individual round-trip trades. No inferred cost basis."""
    ok=data["ok"]
    sold={}
    reported={}
    grouped={}
    for t in data["trades"]:
        if t["side"]=="01":
            k=(t["day"],t["ticker"])
            sold[k]=sold.get(k,Decimal(0))+t["q"]
    for p in data["profits"]:
        k=(p["day"],p["ticker"])
        reported[k]=reported.get(k,Decimal(0))+p["q"]
        grouped[k]=grouped.get(k,Decimal(0))+p["pnl"]
    sale_coverage=bool(ok["trades"] and ok["profits"] and sold==reported)
    by_day={}
    for p in data["all_profit_rows"]:
        d=p["day"]
        by_day[d]=by_day.get(d,Decimal(0))+p["pnl"]
    trade_days={t["day"] for t in data["trades"]}
    daily=data["daily"]
    days=set(daily)|set(by_day)|trade_days
    mismatches=[d for d in sorted(days) if d not in daily or d not in by_day or daily[d]["pnl"]!=by_day[d]]
    verified=bool(ok["daily"] and sale_coverage and not mismatches)
    # A missing or unverified period never becomes a zero-profit series.
    wins=[v for v in grouped.values() if v>0]
    losses=[v for v in grouped.values() if v<0]
    n=len(grouped)
    result=dict(verified=verified,sale_coverage=sale_coverage,daily_mismatch_days=len(mismatches) if ok["daily"] and ok["profits"] else None,
                sale_groups=n if sale_coverage else None,wins=len(wins) if sale_coverage else None,
                losses=len(losses) if sale_coverage else None,flat=n-len(wins)-len(losses) if sale_coverage else None,
                win_rate=Decimal(100)*len(wins)/n if sale_coverage and n else None,
                avg_win=sum(wins,Decimal(0))/len(wins) if sale_coverage and wins else None,
                avg_loss=sum(losses,Decimal(0))/len(losses) if sale_coverage and losses else None,
                realized_total=None,series=[])
    if verified:
        running=Decimal(0)
        d=data["start"]
        result["series"].append(dict(day=d-dt.timedelta(days=1),pnl=running))
        while d<=data["end"]:
            running+=daily.get(d,{}).get("pnl",Decimal(0))
            result["series"].append(dict(day=d,pnl=running))
            d+=dt.timedelta(days=1)
        result["realized_total"]=running
    return result

def performance_chart(summary):
    points=summary["series"]
    if not points:
        return '<p class="warn">일별·종목별 손익 및 매도 수량 대조가 완료되면 누적 그래프를 표시합니다.</p>'
    values=[p["pnl"] for p in points]
    low=min(values+[Decimal(0)])
    high=max(values+[Decimal(0)])
    span=high-low or Decimal(1)
    def x(i): return 12+296*i/max(1,len(points)-1)
    def y(v): return 12+104*float((high-v)/span)
    coords=" ".join(f"{x(i):.2f},{y(v):.2f}" for i,v in enumerate(values))
    zero=y(Decimal(0))
    return ('<svg viewBox="0 0 320 128" width="100%" role="img" aria-label="월별 누적 매도 확정 손익 그래프" xmlns="http://www.w3.org/2000/svg">'
            f'<line x1="12" x2="308" y1="{zero:.2f}" y2="{zero:.2f}" stroke="#b8c5d5" stroke-dasharray="4 4"/>'
            f'<polyline points="{coords}" fill="none" stroke="#315f9c" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round"/>'
            f'<circle cx="{x(len(values)-1):.2f}" cy="{y(values[-1]):.2f}" r="3.5" fill="#315f9c"/></svg>'
            '<div class="row"><small>월초 0원 기준</small><small>'+e(points[-1]["day"].strftime("%m/%d"))+' 기준</small></div>'
            '<div class="row"><small>최저 '+money(low,True)+'</small><small>최고 '+money(high,True)+'</small></div>')

def render_performance(data,months,month):
    a=performance_summary(data)
    body='<section><form class="monthpick" method="get" action="/app"><input type="hidden" name="view" value="performance"><label for="perfmonth">분석할 월</label><select id="perfmonth" name="month">'+''.join('<option value="'+e(mon)+'"'+(' selected' if mon==month else '')+'>'+e(mon[:4]+'년 '+str(int(mon[5:]))+'월')+'</option>' for mon in reversed(months))+'</select><button class="btn light compact" type="submit">이동</button></form></section>'
    body+='<section class="hero"><small>'+e(month)+' · 검증된 월간 매도 확정 손익</small><div class="amount '+tone(a["realized_total"])+'">'+money(a["realized_total"],True)+'</div><small>'+("일별 손익·종목별 손익·매도 수량 대조 일치" if a["verified"] else "대조 미완료 · 확정 손익 표시 보류")+'</small></section>'
    body+='<section><h2>월간 누적 손익</h2>'+performance_chart(a)+'</section>'
    body+='<section><h2>매도 성과 분석</h2><p class="sub">같은 날짜·종목의 매도 손익을 합친 1건 기준입니다. 개별 매매 완료 건수와 다를 수 있습니다.</p>'
    if not a["sale_coverage"]:
        body+='<p class="warn">매도 체결 수량과 종목별 손익 자료를 모두 확인하지 못했습니다. 승률 및 평균 손익을 표시하지 않습니다.</p>'
    else:
        if not a["verified"]: body+='<p class="warn">매도 수량 대조는 일치하지만 일별 손익 대조가 완료되지 않은 잠정 분석입니다.</p>'
        body+='<div class="row"><span>매도 손익 승률</span><strong class="amount">'+rate(a["win_rate"]).lstrip("+")+'</strong></div>'
        body+='<p class="sub">수익 '+str(a["wins"])+'건 · 손실 '+str(a["losses"])+'건 · 본전 '+str(a["flat"])+'건 (총 '+str(a["sale_groups"])+'건)</p>'
        if a["sale_groups"]:
            n=a["sale_groups"]
            body+='<div role="img" aria-label="수익 손실 본전 비율" style="height:10px;display:flex;overflow:hidden;border-radius:8px;background:#edf1f7">'+''.join('<span style="background:'+c+';width:'+str(100*a[k]/n)+'%"></span>' for k,c in (("wins","#087d59"),("losses","#c13748"),("flat","#aab8ca")))+'</div>'
        body+='<div class="line row"><span>평균 수익금</span><strong class="gain">'+money(a["avg_win"],True)+'</strong></div><div class="line row"><span>평균 손실금</span><strong class="loss">'+money(a["avg_loss"],True)+'</strong></div>'
    body+='<p class="sub">매도 수량이 없는 수수료 등은 승률에는 포함하지 않으며, 월간 누적 매도 확정 손익에는 증권사 일별 손익으로 반영됩니다. 현재 보유종목의 보유 중 손익은 별도입니다.</p></section>'
    return body

def test_performance():
    day=dt.date(2026,1,1)
    next_day=day+dt.timedelta(days=1)
    d=dict(start=day,end=next_day,ok=dict(trades=True,profits=True,daily=True,holdings=True),
           trades=[dict(day=day,ticker="TEST01",side="01",q=Decimal(2)),dict(day=next_day,ticker="TEST02",side="01",q=Decimal(1))],
           profits=[dict(day=day,ticker="TEST01",q=Decimal(2),pnl=Decimal(100)),dict(day=next_day,ticker="TEST02",q=Decimal(1),pnl=Decimal(-20))],
           daily={day:dict(pnl=Decimal(97)),next_day:dict(pnl=Decimal(-20))})
    d["all_profit_rows"]=d["profits"]+[dict(day=day,ticker="TEST03",q=Decimal(0),pnl=Decimal(-3))]
    a=performance_summary(d)
    assert a["verified"] and a["win_rate"]==50 and a["realized_total"]==77 and a["avg_loss"]==-20 and a["avg_win"]==100
    assert len(a["series"])==3 and "<polyline" in performance_chart(a)
    d["daily"].pop(day)
    a=performance_summary(d)
    assert not a["verified"] and a["realized_total"] is None and a["sale_coverage"] and not a["series"]
    d["trades"].pop()
    assert not performance_summary(d)["sale_coverage"] and performance_summary(d)["win_rate"] is None
    d["trades"]=[];d["profits"]=[];d["all_profit_rows"]=[];d["daily"]={}
    a=performance_summary(d)
    assert a["verified"] and a["win_rate"] is None and a["realized_total"]==0
    d["ok"]["daily"]=False
    assert performance_summary(d)["realized_total"] is None
    fixture=dict(ok=dict(trades=True,profits=True),trades=[dict(day=day,ticker="TEST01",side="01",q=Decimal(2)),dict(day=next_day,ticker="TEST02",side="01",q=Decimal(1))],profits=[dict(day=day,ticker="TEST01",q=Decimal(2),avg=Decimal(500000),pnl=Decimal(100000)),dict(day=next_day,ticker="TEST02",q=Decimal(1),avg=Decimal(500000),pnl=Decimal(-25000))])
    ret=stock_realized_returns(fixture)
    assert ret["rate"]==5 and ret["days"][day]==10 and ret["days"][next_day]==-5
    fixture["trades"].append(dict(day=day,ticker="TEST03",side="02",q=Decimal(9)))
    assert stock_realized_returns(fixture)["rate"]==5
    fixture["profits"][0]["avg"]=None
    assert stock_realized_returns(fixture)["rate"] is None and day not in stock_realized_returns(fixture)["days"]
    fixture["profits"][0]["avg"]=Decimal(500000)
    fixture["trades"][0]["q"]=Decimal(3)
    assert stock_realized_returns(fixture)["rate"] is None
    print("TRADE_NOTE_PERFORMANCE_SELFTEST OK "+VERSION,flush=True)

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
    shown=displayed_profit(data)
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
        displayed=shown["values"].get(day,{})
        per_day.append(dict(display_realized_pnl=displayed.get("pnl"), display_source=displayed.get("source","unavailable"), date=day, buys=sum(t["side"]=="02" for t in ts), sells=sum(t["side"]=="01" for t in ts),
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
                display_summary=dict(month=data["start"].strftime("%Y-%m"), realized_pnl=shown["total"], source=shown["source"], trade_coverage_check=shown["coverage"]),
                monthly=monthly, daily=per_day, trades=trades, holdings=holdings, realized_profit=profits,all_profit_rows=all_items,performance=performance_summary(data))

def report_json(data):
    def serialize(value):
        if isinstance(value, Decimal): return str(value)
        if isinstance(value, (dt.date,dt.datetime)): return value.isoformat()
        raise TypeError("unsupported type")
    return json.dumps(diagnostic_report(data),default=serialize,ensure_ascii=False,indent=2,allow_nan=False)

def render(data, month=None, selected=None, view="calendar", refresh_status=None, csrf=""):
    start,end=data["start"],data["end"]
    ok=data["ok"]
    if view not in ("calendar","holdings","performance","settings"): view="calendar"
    months=available_months()
    month=start.strftime("%Y-%m")
    y,m=map(int,month.split("-"))
    def in_month(d): return d.year==y and d.month==m
    ts=[t for t in data["trades"] if in_month(t["day"])]
    shown=displayed_profit(data)
    ds=[v["pnl"] for d,v in shown["values"].items() if in_month(d)]
    month_pnl=shown["total"]
    realized=stock_realized_returns(data) if view=="calendar" else dict(rate=None,days={})
    pnl_label="조회기간 내 매도 확정 손익" if shown["source"]=="broker_daily" else "종목별 조회 손익 합계" if shown["source"]=="item_sum_unreconciled" else "손익 조회 미완료"
    if shown["source"]=="item_sum_unreconciled" and not shown["coverage"]: pnl_label+=" (부분 자료)"
    buys=sum(t["side"]=="02" for t in ts)
    sells=sum(t["side"]=="01" for t in ts)
    count=lambda n,complete: str(n) if complete else str(n)+"+"
    dates=sorted({t["day"] for t in data["trades"]}|set(shown["values"])|{t["day"] for t in data["profits"]},reverse=True)
    visible_dates=[d for d in dates if in_month(d)]
    try:
        chosen=dt.date.fromisoformat(selected) if selected else None
    except (ValueError,TypeError):
        chosen=None
    if chosen is None or not in_month(chosen) or not start<=chosen<=end:
        chosen=visible_dates[0] if visible_dates else min(end,dt.date(y,m,calendar.monthrange(y,m)[1]))
    def url(v="calendar",mon=month,day=None):
        value="/app?view="+v+"&month="+mon
        if day is not None: value+="&day="+day.isoformat()
        return e(value)
    body='<div class="row"><small><span class="statusdot '+('' if all(ok.values()) else 'partial')+'"></span>'+('조회 정상' if all(ok.values()) else '일부 조회 미완료')+' · '+e(data["stamp"].strftime("%m/%d %H:%M:%S"))+'</small><form method="post" action="/refresh" class="refreshform"><input type="hidden" name="csrf" value="'+e(csrf)+'"><input type="hidden" name="view" value="'+e(view)+'"><input type="hidden" name="month" value="'+e(month)+'"><input type="hidden" name="day" value="'+e(chosen.isoformat())+'"><button class="btn light compact" type="submit">↻ 새로고침</button></form></div>'
    messages={"fresh":"증권사 최신 데이터 조회 완료","cooldown":"방금 조회한 데이터입니다. 10초 후 다시 조회할 수 있습니다.","stale":"새 조회에 실패했습니다. 마지막 정상 조회 데이터를 표시합니다.","partial":"재조회 완료. 일부 항목을 확인하지 못했습니다."}
    if refresh_status in messages:
        body+='<p role="status" class="'+("warn" if refresh_status in ("stale","partial") else "sub")+'">'+e(messages[refresh_status])+'</p>'
    body+='<nav class="tabs section-tabs" aria-label="메뉴">'+''.join('<a class="'+('active' if view==key else '')+'" href="'+url(key)+'"'+(' aria-current="page"' if view==key else '')+'>'+label+'</a>' for key,label in (("calendar","손익 달력"),("holdings","보유 종목"),("performance","성과 분석"),("settings","관리")))+'</nav>'
    if not all(ok.values()):
        labels={"trades":"체결","holdings":"보유잔고","profits":"종목별 손익","daily":"일별 손익"}
        body+='<p class="warn">일부 조회가 불완전합니다: '+e(", ".join(labels[k] for k,v in ok.items() if not v))+'. 확인되지 않은 값을 확정 손익으로 표시하지 않습니다.</p>'
    if view=="calendar":
        body+='<section class="hero"><small>'+str(y)+'년 '+str(m)+'월 · '+e(pnl_label)+'</small><div class="amount '+tone(month_pnl)+'">'+money(month_pnl,True)+short_return_inline(realized["rate"],monthly=True)+'</div><div class="metrics"><div class="metric"><small>매수</small><b>'+count(buys,ok["trades"])+'건</b></div><div class="metric"><small>매도</small><b>'+count(sells,ok["trades"])+'건</b></div><div class="metric"><small>전체 손익일</small><b>'+count(len(ds),ok["daily"] or shown["coverage"])+'일</b></div></div></section>'
        body+='<p class="sub">'+("월 목표 +3% · "+("목표 달성" if realized["rate"]>=Decimal(3) else "목표 미달") if realized["rate"] is not None else "매도 완료 및 원가 확인 후 수익률 표시")+' · 수익률은 매도 확정 종목 손익 ÷ 매도수량×매입단가의 합계 (추정 원가) 기준. 위 손익금에는 매수만 한 날의 수수료 등이 포함될 수 있습니다.</p>'
        if shown["source"]=="item_sum_unreconciled":
            body+='<p class="warn">과거 월의 일별 손익 조회가 불완전하여 증권사 종목별 손익을 합산해 표시합니다. 일별 API와 대조하지 못한 값입니다.'+(' 매매내역과 손익 행의 대응도 일부 확인되지 않았습니다.' if not shown["coverage"] else '')+'</p>'
        ix=months.index(month)
        body+='<section><form class="monthpick" method="get" action="/app"><input type="hidden" name="view" value="calendar"><label for="monthpicker">최근 12개월</label><select id="monthpicker" name="month">'+''.join('<option value="'+e(mon)+'"'+(' selected' if mon==month else '')+'>'+e(mon[:4]+'년 '+str(int(mon[5:]))+'월')+'</option>' for mon in reversed(months))+'</select><button class="btn light compact" type="submit">이동</button></form><div class="monthnav">'
        body+=('<a class="arrow" aria-label="이전 달" href="'+url(mon=months[ix-1])+'">‹</a>' if ix>0 else '<span class="arrow off" aria-hidden="true">‹</span>')
        body+='<h2>'+str(y)+'년 '+str(m)+'월</h2>'
        body+=('<a class="arrow" aria-label="다음 달" href="'+url(mon=months[ix+1])+'">›</a>' if ix<len(months)-1 else '<span class="arrow off" aria-hidden="true">›</span>')
        body+='</div><div class="cal">'+''.join('<div class="dow '+("sun" if i==0 else "sat" if i==6 else "")+'">'+v+'</div>' for i,v in enumerate("일월화수목금토"))
        for week in calendar.Calendar(firstweekday=6).monthdatescalendar(y,m):
            for d in week:
                if d.month!=m:
                    body+='<div></div>'; continue
                total=sum(t["day"]==d for t in ts)
                pnl=shown["values"].get(d,{}).get("pnl")
                color="sun" if d.weekday()==6 else "sat" if d.weekday()==5 else ""
                active=start<=d<=end
                classes="day"+(" muted" if not active else "")+(" chosen" if d==chosen else "")+(" today" if d==end else "")+(" up" if pnl is not None and pnl>0 else " down" if pnl is not None and pnl<0 else "")
                body+=('<a class="'+classes+'" href="'+url(day=d)+'"'+(' aria-current="date"' if d==chosen else '')+'>' if active else '<div class="'+classes+'">')+'<span class="'+color+'">'+str(d.day)+'</span>'
                if pnl is not None: body+=calendar_pnl(pnl)
                if pnl is not None and d in realized["days"]: body+=short_return_inline(realized["days"][d])
                if total: body+='<small class="count">'+count(total,ok["trades"])+'건</small>'
                body+='</a>' if active else '</div>'
        body+='</div><p class="sub summaryline">단위 원 · 초록 수익 · 빨강 손실 · ≈ 축약 금액 · 괄호: 매도 확정 거래 수익률 (추정 원가) · 날짜를 누르면 정확한 금액 표시</p></section>'
        day=shown["values"].get(chosen,{})
        p=day.get("pnl")
        body+='<section id="detail"><div class="detailhead"><div class="row"><h2>'+e(chosen.strftime("%m월 %d일"))+' 매매 내역</h2><span class="tag">선택 날짜</span></div><div class="detailpnl '+tone(p)+'">'+money(p,True)+'</div><small>'+("종목별 손익 합산 · 일별 대조 미완료" if shown["source"]=="item_sum_unreconciled" else "일별 매도 확정 손익 · "+rate(day.get("rate")))+'</small></div>'
        entries=sorted((t for t in ts if t["day"]==chosen),key=lambda t:t["t"])
        for t in entries:
            buy=t["side"]=="02"
            body+='<div class="line"><div class="row"><span class="stockname">'+e(t["name"])+'</span><span class="tag '+("buy" if buy else "sell")+'">'+("매수" if buy else "매도")+'</span></div><div class="meta"><small>'+qty(t["q"])+'주 × '+money(t["p"])+'</small><strong>'+money(t["q"]*t["p"])+'</strong></div></div>'
        if not entries: body+='<p class="sub">선택 날짜에 조회된 체결내역이 없습니다.</p>'
        audit=next((r for r in diagnostic_report(data)["daily"] if r["date"]==chosen),{})
        if audit.get("non_sale_fee_only_match"):
            body+='<p class="sub">당일 매수 수수료 '+money(audit["non_sale_fee"])+' · 일별 손익에 반영됨</p>'
        elif audit.get("all_items_match") and audit.get("non_sale_pnl") not in (None,Decimal(0)):
            body+='<p class="sub">매도 외 종목 손익 '+money(audit["non_sale_pnl"],True)+' · 일별 손익에 반영됨</p>'
        elif audit.get("all_item_difference") not in (None,Decimal(0)):
            body+='<p class="warn">증권사 일별 손익과 종목별 합계 차이 '+money(audit["all_item_difference"],True)+' (확인 필요)</p>'
        for t in (t for t in data["profits"] if t["day"]==chosen):
            body+='<div class="line"><div class="row"><strong>'+e(t["name"])+' 매도 확정 손익</strong><strong class="'+tone(t["pnl"])+'">'+money(t["pnl"],True)+'</strong></div><small>매입 '+money(t["avg"])+' → 매도 '+money(t["sell"])+' · '+qty(t["q"])+'주 · '+rate(t["rate"])+'</small></div>'
        body+='</section>'
    elif view=="performance":
        body+=render_performance(data,months,month)
    elif view=="holdings":
        hs=data["holdings"]
        total=sum((h["pnl"] for h in hs),Decimal(0)) if ok["holdings"] and hs and all(h["pnl"] is not None for h in hs) else None
        body+='<section class="hero"><small>현재 보유종목 보유 중 손익 합계</small><div class="amount '+tone(total)+'">'+money(total,True)+'</div><small>보유잔고 '+count(len(hs),ok["holdings"])+'건 · 미매도 확정 손익</small></section><section><div class="row"><h2>보유 종목</h2><span class="tag">'+count(len(hs),ok["holdings"])+'건</span></div>'
        if not hs: body+='<p class="sub">조회된 보유종목이 없습니다.</p>'
        for h in hs:
            body+='<div class="line"><div class="row"><strong class="stockname">'+e(h["name"])+'</strong><strong class="'+tone(h["pnl"])+'">'+money(h["pnl"],True)+'</strong></div><div class="row"><small>'+qty(h["q"])+'주 · 평균 '+money(h["avg"])+' · 현재 '+money(h["current"])+'</small><strong class="'+tone(h["pnl"])+'">'+rate(h["rate"])+'</strong></div></div>'
        body+='</section>'
    else:
        body+='<section><h2>데이터 관리</h2><p class="sub">조회 기간: '+e(start)+' ~ '+e(end)+'<br>선택 월 조회 · 과거 월 최대 6시간 캐시 · 읽기 전용</p><div class="actions"><a class="btn" href="/report.json?month='+e(month)+'">JSON 검증 파일 저장</a><a class="btn light" href="/logout">로그아웃</a></div><p><a class="btn light" href="/egress">서버 발신 IP 확인</a></p><p class="sub">JSON에 계좌번호와 종목명은 포함하지 않습니다. 실제 거래 금액은 포함됩니다.</p></section>'
    body+='<footer>선택 월 조회 범위: '+e(start)+' ~ '+e(end)+'. 월간 손익은 해당 범위 내 증권사 일별 손익 또는 명시된 종목별 조회 손익 합산이며 보유 중 손익과 구분합니다. 건수는 주문별 누적 체결행 기준입니다. 같은 계좌의 다른 채널 거래도 포함될 수 있습니다. 최근 12개월을 월별로 조회합니다. 과거 월은 선택 시 조회하고 새로고침으로 갱신할 수 있습니다. 누적 보관 메뉴에서 이 기기의 저장 기록과 백업을 관리합니다. 앱을 닫으면 자동 수집하지 않습니다.</footer>'
    return shell(account_nav("stock")+body+archive_html("stock",data))

EXCHANGES={"upbit":("업비트","https://api.upbit.com","UPBIT")}
EXCHANGE_CACHE={}
EXCHANGE_LOCK=threading.Lock()
COIN_HISTORY={}
COIN_HISTORY_LOCK=threading.Lock()

class NoExchangeRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None

# Public-IP echo probe: no account identifiers, credentials, or trade data are sent.
EGRESS_LOCK=threading.Lock()
EGRESS_RESULT=None

def egress_probe(force=False):
    global EGRESS_RESULT
    with EGRESS_LOCK:
        if EGRESS_RESULT and time.time()-EGRESS_RESULT["timestamp"]<60:
            return EGRESS_RESULT
        samples=[]; failed=0
        for _ in range(3):
            try:
                req=Request("https://api.ipify.org",headers={"Accept":"text/plain","Connection":"close","User-Agent":"TRADE-NOTE-IP-check"},method="GET")
                with build_opener(NoExchangeRedirect()).open(req,timeout=4) as response:
                    raw=response.read(65)
                ip=ipaddress.IPv4Address(raw.decode("ascii").strip())
                if not ip.is_global: raise ValueError("not public")
                samples.append(str(ip))
            except Exception:
                failed+=1
        EGRESS_RESULT={"timestamp":time.time(),"observed":sorted(set(samples)),"samples":len(samples),"failed":failed}
        print("TRADE_NOTE_EGRESS_CHECK "+json.dumps(EGRESS_RESULT),flush=True)
        return EGRESS_RESULT

def egress_page(token):
    result=EGRESS_RESULT
    body='<section><h2>서버 발신 IP 진단</h2><p class="sub">외부 IP 확인 서비스(api.ipify.org)에 서버 IP 확인 요청만 전송합니다. 계좌 정보와 API 키는 전송하지 않습니다.</p>'
    if result:
        body+='<p>측정 시각: '+e(dt.datetime.fromtimestamp(result["timestamp"],KST).strftime("%Y-%m-%d %H:%M:%S KST"))+'</p><p>성공 '+str(result["samples"])+'/3회</p>'
        for ip in result["observed"]: body+='<div class="line"><strong>'+e(ip)+'</strong></div>'
        if not result["observed"]: body+='<p class="warn">IP 확인 실패</p>'
    else: body+='<p>아직 측정 결과가 없습니다.</p>'
    body+='<p class="warn">관측된 IP는 고정 IP가 아닙니다. 재시작 또는 요청 대상에 따라 달라질 수 있으며 업비트 연결을 보장하지 않습니다.</p><form method="post" action="/egress"><input type="hidden" name="csrf" value="'+e(refresh_csrf(token))+'"><button class="btn" type="submit">IP 다시 확인</button></form><p><a href="/app">돌아가기</a></p></section>'
    return shell(body)

def exchange_jwt(access,secret,params=None,bithumb=False):
    payload=dict(access_key=access,nonce=str(uuid.uuid4()))
    if bithumb: payload["timestamp"]=int(time.time()*1000)
    if params:
        payload["query_hash"]=hashlib.sha512(unquote(urlencode(params,doseq=True)).encode()).hexdigest()
        payload["query_hash_alg"]="SHA512"
    def b64(raw): return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")
    def part(obj): return b64(json.dumps(obj,separators=(",",":")).encode())
    msg=part({"alg":"HS256","typ":"JWT"})+"."+part(payload)
    return msg+"."+b64(hmac.new(secret.encode(),msg.encode(),hashlib.sha256).digest())

def exchange_get(source,path,params=None,auth=False):
    _,base,prefix=EXCHANGES[source]
    query=urlencode(params or {},doseq=True)
    headers={"Accept":"application/json","User-Agent":"TRADE-NOTE/0.7"}
    if auth:
        access=os.getenv(prefix+"_ACCESS_KEY","")
        secret=os.getenv(prefix+"_SECRET_KEY","")
        if not access or not secret: raise ValueError("unconfigured")
        headers["Authorization"]="Bearer "+exchange_jwt(access,secret,params,source=="bithumb")
    # Only explicit read-only endpoints on fixed hosts. Never follow redirects with credentials.
    if path not in ("/v1/accounts","/v1/ticker","/v1/market/all","/v1/orders/closed","/v1/orders","/v1/order"):
        raise ValueError("unsupported endpoint")
    req=Request(base+path+("?"+query if query else ""),headers=headers,method="GET")
    with build_opener(NoExchangeRedirect()).open(req,timeout=8) as response:
        raw=response.read(2_000_001)
        if len(raw)>2_000_000: raise ValueError("response too large")
        return json.loads(raw)

def resolve_coin_prices(rows, quotes):
    # Prefer the exchange's own KRW market; cross rates are explicitly estimates.
    prices={}; origins={}
    for row in rows:
        if not isinstance(row,dict): continue
        c=str(row.get("currency",""))
        if c=="KRW" or not re.fullmatch(r"[A-Z0-9]{1,20}",c): continue
        direct=quotes.get("KRW-"+c)
        if direct is not None and direct>0:
            prices["KRW-"+c]=direct; origins[c]="KRW"
            continue
        for base in ("BTC","USDT"):
            p=quotes.get(base+"-"+c); fx=quotes.get("KRW-"+base)
            if p is not None and p>0 and fx is not None and fx>0:
                prices["KRW-"+c]=p*fx; origins[c]=base
                break
    return prices,origins

def exchange_coin_prices(source,rows):
    wanted={str(r.get("currency","")) for r in rows if isinstance(r,dict)}
    wanted={c for c in wanted if c!="KRW" and re.fullmatch(r"[A-Z0-9]{1,20}",c)}
    candidates={"KRW-"+c for c in wanted|{"BTC","USDT"}}
    if source=="upbit":
        candidates|={base+"-"+c for base in ("BTC","USDT") for c in wanted if base!=c}
    try:
        markets=exchange_get(source,"/v1/market/all")
        if not isinstance(markets,list): raise ValueError("invalid markets")
        pairs=sorted({r["market"] for r in markets if isinstance(r,dict) and r.get("market") in candidates})
    except Exception:
        pairs=[]
    quotes={}
    def collect(batch):
        try:
            result=exchange_get(source,"/v1/ticker",{"markets":",".join(batch)})
            if not isinstance(result,list): raise ValueError("invalid ticker")
            for r in result:
                if not isinstance(r,dict) or r.get("market") not in batch: continue
                p=optional_num(r,"trade_price")
                if p is not None and p>0: quotes[r["market"]]=p
        except Exception:
            # One failed batch must not discard successful prices.
            if len(batch)>1:
                mid=len(batch)//2
                collect(batch[:mid]); collect(batch[mid:])
    for i in range(0,len(pairs),30): collect(pairs[i:i+30])
    return resolve_coin_prices(rows,quotes)

def normalize_coin_balances(rows,prices,origins=None):
    origins=origins or {}
    if not isinstance(rows,list): raise ValueError("invalid balances")
    holdings=[]; cash=Decimal(0); complete=True; cash_complete=True
    seen=set()
    for row in rows:
        try:
            currency=str(row["currency"])
            if not re.fullmatch(r"[A-Z0-9]{1,20}",currency) or currency in seen: raise ValueError("currency")
            seen.add(currency)
            balance=dec(row["balance"]); locked=dec(row["locked"])
            if balance<0 or locked<0: raise ValueError("balance")
            q=balance+locked
            if currency=="KRW":
                cash=q
                continue
            if not q: continue
            current=prices.get("KRW-"+currency)
            if current is not None and current<=0: current=None
            avg=optional_num(row,"avg_buy_price")
            if row.get("unit_currency")!="KRW" or avg is None or avg<=0: avg=None
            value=q*current if current is not None else None
            pnl=q*(current-avg) if current is not None and avg is not None else None
            holdings.append(dict(currency=currency,q=q,current=current,avg=avg,avg_modified=str(row.get("avg_buy_price_modified","")).lower()=="true",value=value,pnl=pnl,cost=q*avg if avg is not None else None,rate=(current-avg)*100/avg if current is not None and avg is not None else None,price_source=origins.get(currency,"KRW") if current is not None else None))
        except (KeyError,ValueError,TypeError,InvalidOperation):
            complete=False;cash_complete=False
    value=sum((h["value"] for h in holdings),Decimal(0)) if complete and all(h["value"] is not None for h in holdings) else None
    pnl=sum((h["pnl"] for h in holdings),Decimal(0)) if complete and all(h["pnl"] is not None for h in holdings) else None
    cost=sum((h["cost"] for h in holdings),Decimal(0)) if complete and all(h["cost"] is not None for h in holdings) else None
    valued=[h for h in holdings if h["value"] is not None]
    comparable=[h for h in valued if h["pnl"] is not None]
    known_value=sum((h["value"] for h in valued),Decimal(0)) if valued else None
    known_pnl=sum((h["pnl"] for h in comparable),Decimal(0)) if comparable else None
    known_cost=sum((h["cost"] for h in comparable),Decimal(0))
    return dict(holdings=holdings,cash=cash if cash_complete else None,value=value,pnl=pnl,complete=complete,cost=cost,rate=pnl*100/cost if pnl is not None and cost else None,known_value=known_value,known_pnl=known_pnl,known_rate=known_pnl*100/known_cost if known_pnl is not None and known_cost else None,missing=[h["currency"] for h in holdings if h["value"] is None],estimated=[h["currency"] for h in holdings if h["price_source"] in ("BTC","USDT")])

def order_month_bounds(month, today=None):
    today=today or dt.datetime.now(KST)
    choices=available_months(today.date())
    if month not in choices: raise ValueError("month")
    start=dt.datetime.fromisoformat(month+"-01").replace(tzinfo=KST)
    end=min(today,dt.datetime.combine(month_shift(start.date(),1),dt.time(),KST))
    return start,end

def executed_order_amount(row,volume):
    # Never use the requested limit price or requested order total as fill proceeds.
    funds=optional_num(row,"executed_funds")
    if funds is not None and funds>0: return funds,"reported"
    trades=row.get("trades")
    if isinstance(trades,list) and trades:
        try:
            q=sum((dec(t["volume"]) for t in trades),Decimal(0))
            amounts=[dec(t["funds"]) for t in trades]
            if q==volume and all(v>0 for v in amounts): return sum(amounts,Decimal(0)),"fills"
        except (KeyError,ValueError,TypeError,InvalidOperation): pass
    avg=optional_num(row,"avg_price")
    if avg is not None and avg>0: return avg*volume,"average"
    return None,"unavailable"

def coin_amount_summary(orders,side):
    selected=[r for r in orders if r["side"]==side]
    krw=[r for r in selected if r["market"].startswith("KRW-") and r.get("amount") is not None]
    total=sum((r["amount"] for r in krw),Decimal(0))
    return dict(total=total if krw or not selected else None,missing=len(selected)-len(krw),estimated=any(r.get("amount_source")=="average" for r in krw))

def coin_amount_label(summary):
    return money(summary["total"])+(" (확인분)" if summary["missing"] else "")+(" (추정)" if summary["estimated"] else "")

def order_amount_label(r):
    amount=r.get("amount")
    if amount is None: return "체결금액 미확인"
    currency=r["market"].split("-",1)[0]
    return (money(amount) if currency=="KRW" else qty(amount)+" "+currency)+(" (평균 체결가 환산)" if r.get("amount_source")=="average" else "")

def recent_exchange_orders(source,month=None):
    # Bounded, read-only monthly queries. API retention is not guaranteed.
    month=month or available_months()[-1]
    start,end=order_month_bounds(month)
    result=[];seen=set();partial=False; errors=set(); successes=0; raw_count=0; newest=None
    def note_error(exc):
        if isinstance(exc,HTTPError): errors.add("HTTP_"+str(exc.code))
        elif isinstance(exc,TimeoutError): errors.add("TIMEOUT")
        else: errors.add("REQUEST_OR_FORMAT")
    def add(rows):
        nonlocal partial,newest
        for row in rows:
            try:
                ident=str(row["uuid"])
                if not ident or ident in seen: continue
                market=str(row["market"]);side=str(row["side"])
                if not re.fullmatch(r"[A-Z0-9]{1,20}-[A-Z0-9]{1,20}",market) or side not in ("ask","bid"): raise ValueError("order")
                volume=dec(row["executed_volume"])
                if volume<=0: continue
                created=dt.datetime.fromisoformat(str(row["created_at"]).replace("Z","+00:00"))
                if created.tzinfo is None: raise ValueError("time")
                created=created.astimezone(KST)
                if newest is None or created>newest: newest=created
                if not start<=created<end: continue
                seen.add(ident)
                amount,amount_source=executed_order_amount(row,volume)
                result.append(dict(id=hashlib.sha256((source+":"+ident).encode()).hexdigest(),_uuid=ident,market=market,side=side,q=volume,created=created,fee=optional_num(row,"paid_fee"),amount=amount,amount_source=amount_source))
            except (KeyError,ValueError,TypeError,InvalidOperation): partial=True
    calls=0
    def request_rows(path,params):
        nonlocal calls,successes,raw_count
        if calls>=12: raise ValueError("request budget")
        calls+=1
        rows=exchange_get(source,path,params,True)
        if not isinstance(rows,list): raise ValueError("invalid orders")
        successes+=1;raw_count+=len(rows)
        return rows
    if source=="upbit":
        def window(lo,hi):
            nonlocal partial
            if lo>=hi: return
            try:
                # Upbit documents ISO-8601 and Unix milliseconds. Prefer UTC
                # timestamps without timezone "+"; retry numeric milliseconds on 400.
                stop=hi-dt.timedelta(milliseconds=1)
                params={"limit":100,"order_by":"desc","start_time":lo.astimezone(dt.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00","Z"),"end_time":stop.astimezone(dt.timezone.utc).isoformat(timespec="milliseconds").replace("+00:00","Z")}
                try:
                    rows=request_rows("/v1/orders/closed",params)
                except HTTPError as exc:
                    if exc.code!=400: raise
                    params["start_time"]=int(lo.timestamp()*1000)
                    params["end_time"]=int(stop.timestamp()*1000)
                    rows=request_rows("/v1/orders/closed",params)
                add(rows)
                if len(rows)>=100:
                    if hi-lo>dt.timedelta(minutes=1) and calls<10:
                        mid=lo+(hi-lo)/2
                        window(lo,mid);window(mid,hi)
                    else: partial=True
            except Exception as exc:
                note_error(exc);partial=True
        lo=start
        while lo<end and calls<11:
            hi=min(end,lo+dt.timedelta(days=6))
            window(lo,hi);lo=hi
            if errors.intersection({"HTTP_401","HTTP_403","HTTP_429"}): break
        if lo<end: partial=True
        # The default recent-orders query independently checks current history.
        # It cannot establish full monthly coverage.
        if not result and not errors.intersection({"HTTP_401","HTTP_403","HTTP_429"}) and calls<12:
            try: add(request_rows("/v1/orders/closed",{"limit":100,"order_by":"desc"}))
            except Exception as exc: note_error(exc)
            if result: partial=True
    else:
        page=1; reached=False; previous=None
        while page<=12:
            try:
                rows=request_rows("/v1/orders",{"state":"done","limit":100,"page":page,"order_by":"desc"})
                ids=tuple(str(r.get("uuid","")) for r in rows if isinstance(r,dict))
                if ids and ids==previous: partial=True;break
                previous=ids
                add(rows)
                times=[]
                for r in rows:
                    t=dt.datetime.fromisoformat(str(r["created_at"]).replace("Z","+00:00"))
                    if t.tzinfo is None: raise ValueError("time")
                    times.append(t)
                if len(rows)<100 or (times and min(times)<start):
                    reached=True;break
                page+=1
            except Exception as exc: note_error(exc);partial=True;break
        if not reached: partial=True
    diagnostic=dict(calls=calls,successes=successes,errors=sorted(errors),raw_count=raw_count,newest_month=newest.strftime("%Y-%m") if newest else None)
    print("TRADE_NOTE_ORDER_CHECK "+json.dumps(dict(source=source,month=month,matched=len(result),complete=not partial,calls=calls,successes=successes,errors=sorted(errors)),ensure_ascii=True),flush=True)
    return sorted(result,key=lambda r:r["created"],reverse=True),not partial,diagnostic

def exchange_snapshot(source,force=False,month=None):
    month=month or available_months()[-1]
    if month not in available_months(): month=available_months()[-1]
    cache_key=(source,month)
    _,_,prefix=EXCHANGES[source]
    if not os.getenv(prefix+"_ACCESS_KEY") or not os.getenv(prefix+"_SECRET_KEY"):
        return dict(status="unconfigured")
    with EXCHANGE_LOCK:
        old=EXCHANGE_CACHE.get(cache_key); now=time.monotonic()
        if old and now-old[1]<(10 if force else 120): return old[0]
        try:
            rows=exchange_get(source,"/v1/accounts",auth=True)
            if not isinstance(rows,list): raise ValueError("invalid accounts")
        except Exception:
            return dict(status="failed")
        try:
            prices,origins=exchange_coin_prices(source,rows)
            result=normalize_coin_balances(rows,prices,origins)
        except Exception:
            return dict(status="failed")
        try:
            result["orders"],result["orders_ok"],result["order_diagnostic"]=recent_exchange_orders(source,month)
        except Exception:
            result["orders"]=[];result["orders_ok"]=False;result["order_diagnostic"]={"successes":0,"errors":["REQUEST_OR_FORMAT"]}
        result.update(status="connected",stamp=dt.datetime.now(KST),orders_month=month)
        EXCHANGE_CACHE[cache_key]=(result,time.monotonic())
        if result["orders_ok"] and result["complete"]:
            with COIN_HISTORY_LOCK:
                previous=COIN_HISTORY.get(cache_key)
                if previous:
                    prior={r["id"]:r for r in previous[0]["orders"]}
                    for r in result["orders"]:
                        p=prior.get(r["id"])
                        if p and p["q"]==r["q"]:
                            if r.get("amount") is None and p.get("amount") is not None:
                                r.update(amount=p["amount"],amount_source=p["amount_source"])
                            if r.get("fee") is None and p.get("fee") is not None: r["fee"]=p["fee"]
                COIN_HISTORY[cache_key]=(result,time.monotonic())
        return result

def prepare_coin_history(source,month):
    # Explicit user-triggered read-only scan, one month per request.
    with COIN_HISTORY_LOCK:
        cached=COIN_HISTORY.get((source,month))
    if month!=available_months()[-1] and cached and time.monotonic()-cached[1]<21600 and cached[0].get("orders_ok") and cached[0].get("complete") and all(r.get("amount") is not None and r.get("fee") is not None for r in cached[0]["orders"]): return True
    if month==available_months()[-1]:
        if cached and time.monotonic()-cached[1]<600 and cached[0].get("orders_ok") and cached[0].get("complete") and all(r.get("amount") is not None and r.get("fee") is not None for r in cached[0]["orders"]): return True
        a=exchange_snapshot(source,force=True,month=month)
        if a.get("status")!="connected": return False
    else:
        # Past months need only order history; current balances are anchored once.
        if cached and time.monotonic()-cached[1]<21600 and cached[0].get("orders_ok"):
            a=cached[0]
        else:
            orders,ok,diag=recent_exchange_orders(source,month)
            if not ok: return False
            a=dict(status="connected",orders=orders,orders_ok=ok,complete=True,order_diagnostic=diag,stamp=dt.datetime.now(KST),orders_month=month)
    orders=[dict(r) for r in a["orders"]]
    budget=24
    for r in orders:
        if r.get("amount") is not None and r.get("fee") is not None: continue
        if not r.get("_uuid") or budget<=0: continue
        budget-=1
        try:
            row=exchange_get(source,"/v1/order",{"uuid":r["_uuid"]},True)
            if not isinstance(row,dict) or row.get("uuid")!=r["_uuid"] or dec(row.get("executed_volume"))!=r["q"]: continue
            if row.get("market")!=r["market"] or row.get("side")!=r["side"]: continue
            amount,origin=executed_order_amount(row,r["q"])
            if amount is not None: r.update(amount=amount,amount_source=origin)
            fee=optional_num(row,"paid_fee")
            if fee is not None and fee>=0: r["fee"]=fee
        except Exception: pass
    with COIN_HISTORY_LOCK:
        for k in list(COIN_HISTORY):
            if k[1] not in available_months(): COIN_HISTORY.pop(k,None)
        COIN_HISTORY[(source,month)]=(dict(a,orders=orders),time.monotonic())
    return bool(a["orders_ok"] and a["complete"])

def reverse_coin_basis(rs,holding):
    # Approximation using the exchange-reported current average entry price.
    # Average cost assumed unchanged by sales, excluding historical buy fees.
    # Transfers/rewards/edited averages or fill ordering can invalidate estimates.
    if not holding or holding.get("avg_modified"): return {}
    q=holding.get("q",Decimal(0));avg=holding.get("avg")
    if q<=0 or avg is None or avg<=0: return {}
    cost=q*avg
    result={}
    for r in reversed(rs):
        n=r["q"];amount=r.get("amount");fee=r.get("fee")
        if n<=0: break
        if r["side"]=="ask":
            if q<=0 or cost<=0: break
            basis=cost*n/q
            if amount is not None and amount>0 and fee is not None and fee>=0:
                pnl=amount-fee-basis
                result[r["id"]]=dict(pnl=pnl,basis=basis,rate=pnl*100/basis,method="reverse_avg")
            q+=n;cost+=basis
        else:
            if amount is None or amount<=0 or n>=q or amount>=cost: break
            q-=n;cost-=amount
    return result

def estimate_coin_history(history,month):
    # Conditional order-date moving-average estimate, NOT exchange-confirmed P&L.
    # Anchor inventory backwards to current balances. Transfers, staking and
    # actual fill timestamps are not independently verified.
    target=[r for r in history.get(month,{}).get("orders",[]) if r["side"]=="ask"]
    empty=dict(total=None,rate=None,days={},sales={},known=0,missing=len(target),ready=False)
    months=sorted(history)
    if not months or month not in history or not all(a.get("orders_ok") for a in history.values()): return empty
    last=history[months[-1]]
    if not last.get("complete"): return empty
    holdings={h["currency"]:h for h in last["holdings"]}
    balances={coin:h["q"] for coin,h in holdings.items()}
    rows=[r for m in months for r in history[m]["orders"]]
    if len({r["id"] for r in rows})!=len(rows): return empty
    bad=set(); markets={}
    for r in rows:
        quote,coin=r["market"].split("-",1)
        if quote!="KRW":
            bad.update((quote,coin));continue
        markets.setdefault(coin,[]).append(r)
    sales={}
    for coin,rs in markets.items():
        if coin in bad: continue
        rs.sort(key=lambda r:r["created"])
        if len({r["created"] for r in rs})!=len(rs): continue
        opening=balances.get(coin,Decimal(0))-sum((r["q"] if r["side"]=="bid" else -r["q"] for r in rs),Decimal(0))
        if opening<0: continue
        q=opening; cost=Decimal(0) if q==0 else None; local={}
        valid_path=True
        for r in rs:
            n=r["q"]; amount=r.get("amount"); fee=r.get("fee")
            valid=amount is not None and amount>0 and fee is not None and fee>=0
            if r["side"]=="bid":
                q+=n
                cost=cost+amount+fee if cost is not None and valid else None
            else:
                if n>q:
                    valid_path=False;break
                if cost is not None and valid:
                    basis=cost*n/q
                    pnl=amount-fee-basis
                    local[r["id"]]=dict(pnl=pnl,basis=basis,rate=pnl*100/basis if basis>0 else None,method="forward_avg")
                    cost-=basis
                else: cost=None
                q-=n
                if q==0: cost=Decimal(0)
        else:
            if valid_path and q==balances.get(coin,Decimal(0)):
                inferred=reverse_coin_basis(rs,holdings.get(coin))
                inferred.update(local) # prefer observed purchase history
                sales.update(inferred)
    days={}
    for r in target:
        day=r["created"].astimezone(KST).date()
        d=days.setdefault(day,dict(total=Decimal(0),basis=Decimal(0),known=0,missing=0))
        s=sales.get(r["id"])
        if s is None: d["missing"]+=1
        else:
            d["total"]+=s["pnl"];d["basis"]+=s["basis"];d["known"]+=1
    for d in days.values():
        d["total"]=d["total"] if d["known"] else None
        d["rate"]=d["total"]*100/d["basis"] if d["known"] and not d["missing"] and d["basis"]>0 else None
    known=sum(d["known"] for d in days.values())
    missing=len(target)-known
    total=sum((d["total"] for d in days.values() if d["known"]),Decimal(0)) if known or not target else None
    basis=sum((d["basis"] for d in days.values()),Decimal(0))
    return dict(total=total,rate=total*100/basis if total is not None and not missing and basis>0 else None,days=days,sales={r["id"]:sales[r["id"]] for r in target if r["id"] in sales},known=known,missing=missing,ready=True,reverse_count=sum(sales.get(r["id"],{}).get("method")=="reverse_avg" for r in target))

def coin_estimate(source,a,month):
    months=available_months()
    now=time.monotonic()
    with COIN_HISTORY_LOCK:
        cached={m:COIN_HISTORY.get((source,m)) for m in months}
    def signature(orders): return sorted((r["id"],r["q"]) for r in orders)
    history={}
    for m in reversed(months):
        v=cached[m]
        if v is None or now-v[1]>(600 if m==months[-1] else 21600) or not v[0].get("orders_ok") or not v[0].get("complete"):
            break
        history[m]=v[0]
    empty=dict(total=None,rate=None,days={},sales={},known=0,missing=sum(r["side"]=="ask" for r in a.get("orders",[])),ready=False)
    if a.get("orders_ok") and not any(r["side"]=="ask" for r in a.get("orders",[])):
        return dict(empty,total=Decimal(0),ready=True)
    if month not in history or not a["orders_ok"]: return dict(empty,scan_needed=True,coverage_months=len(history))
    old=history[month]
    if signature(a["orders"])!=signature(old["orders"]) or {h["currency"]:h["q"] for h in a["holdings"]}!={h["currency"]:h["q"] for h in history[months[-1]]["holdings"]}: return dict(empty,scan_needed=True,coverage_months=len(history))
    estimate=estimate_coin_history(history,month)
    estimate["enriched_orders"]=old["orders"]
    estimate["coverage_months"]=len(history)
    estimate["scan_needed"]=len(history)<len(months) and estimate["missing"]>0
    return estimate

SHORT_TOLERANCE=Decimal("0.01")
SHORT_DAYS=30

def short_months(month,today=None):
    choices=available_months(today)
    i=choices.index(month)
    return choices[max(0,i-2):i+1]

def estimate_short_orders(rows,month):
    # Strategy attribution only: no exchange lot IDs or user intention supplied.
    # A unique near-equal buy since the preceding sale, within 30 days.
    sales={}; pending={}; review={}; days={}
    target=[r for r in rows if r["side"]=="ask" and r["created"].astimezone(KST).strftime("%Y-%m")==month]
    if len({r["id"] for r in rows})!=len(rows):
        return dict(total=None,rate=None,days={},sales={},known=0,missing=len(target),ready=False,review={},strategy="short")
    for r in sorted(rows,key=lambda x:x["created"]):
        market=r["market"]; now=r["created"]
        candidates=pending.setdefault(market,[])
        candidates[:]=[b for b in candidates if dt.timedelta(0)<=now-b["created"]<=dt.timedelta(days=SHORT_DAYS)]
        if r["side"]=="bid":
            candidates.append(r); continue
        n=r["q"]
        possible=[b for b in candidates if b["q"]>0 and n>0 and abs(n-b["q"])<=b["q"]*SHORT_TOLERANCE and b["created"]<now]
        # Fallback: consecutive buys since the last sale can form one round trip.
        # Preserve existing single-order matches. Never reuse consumed buys.
        if not possible and n>0 and 1<len(candidates)<=100:
            groups=[]
            for i in range(len(candidates)):
                q=Decimal(0)
                for j in range(i,len(candidates)):
                    b=candidates[j]
                    if b["q"]<=0 or b["created"]>=now: break
                    q+=b["q"]
                    if j>i and abs(n-q)<=q*SHORT_TOLERANCE:
                        groups.append(candidates[i:j+1])
                    if q>n/(1-SHORT_TOLERANCE): break
            for group in groups:
                valid=all(b.get("amount") is not None and b["amount"]>0 and b.get("fee") is not None and b["fee"]>=0 for b in group)
                possible.append(dict(id="+".join(b["id"] for b in group),q=sum((b["q"] for b in group),Decimal(0)),amount=sum((b["amount"] for b in group),Decimal(0)) if valid else None,fee=sum((b["fee"] for b in group),Decimal(0)) if valid else None,created=group[0]["created"],buy_count=len(group)))
        if len(possible)!=1 or not market.startswith("KRW-") or any(b["created"]==now for b in candidates):
            if not market.startswith("KRW-"):
                reason="원화 거래 아님"
            elif any(b["created"]==now for b in candidates):
                reason="동일 주문 시각 · 거래 순서 불명확"
            elif len(possible)>1:
                reason="복수 매수 후보 "+str(len(possible))+"건 · 자동 확정 보류"
            elif not candidates:
                reason="최근 30일 내 연결 가능한 동일 코인 매수 없음"
                if any(b["side"]=="bid" and b["market"]!=market and b["created"].astimezone(KST).date()==now.astimezone(KST).date() for b in rows):
                    reason+=" · 같은 날 다른 코인 매수는 제외"
            elif n<=0 or not any(b["q"]>0 for b in candidates):
                reason="체결수량 미확인"
            else:
                nearest=min((b for b in candidates if b["q"]>0),key=lambda b:abs(n-b["q"])/b["q"])
                diff=abs(n-nearest["q"])*100/nearest["q"]
                reason="수량 오차 "+format(diff,".4f")+"% · 허용 ±1% 초과 · 매수 "+qty(nearest["q"])+" / 매도 "+qty(n)
            review[r["id"]]=reason
        else:
            b=possible[0]
            valid=all(x.get("amount") is not None and x["amount"]>0 and x.get("fee") is not None and x["fee"]>=0 for x in (b,r))
            if valid:
                matched=min(n,b["q"])
                basis=(b["amount"]+b["fee"])*matched/b["q"]
                proceeds=(r["amount"]-r["fee"])*matched/n
                pnl=proceeds-basis
                sales[r["id"]]=dict(pnl=pnl,basis=basis,rate=pnl*100/basis,method="short_pair",buy_day=b["created"].astimezone(KST).date().isoformat(),buy_id=b["id"],buy_count=b.get("buy_count",1),buy_q=b["q"],sell_q=n,matched_q=matched,buy_left=b["q"]-matched,sell_left=n-matched,proceeds=proceeds)
                if n>matched: review[r["id"]]="초과 매도 수량 미분류"
            else: review[r["id"]]="체결금액 또는 수수료 미확인"
        candidates.clear()
    target_sales={r["id"]:sales[r["id"]] for r in target if r["id"] in sales}
    target_review={r["id"]:review[r["id"]] for r in target if r["id"] in review}
    for r in target:
        day=r["created"].astimezone(KST).date()
        d=days.setdefault(day,dict(total=Decimal(0),basis=Decimal(0),known=0,missing=0))
        sale=target_sales.get(r["id"])
        if sale:
            d["total"]+=sale["pnl"];d["basis"]+=sale["basis"];d["known"]+=1
        if not sale or r["id"] in target_review: d["missing"]+=1
    for d in days.values():
        d["total"]=d["total"] if d["known"] else None
        d["rate"]=d["total"]*100/d["basis"] if d["known"] and d["basis"]>0 else None
    basis=sum((x["basis"] for x in target_sales.values()),Decimal(0))
    total=sum((x["pnl"] for x in target_sales.values()),Decimal(0)) if target_sales or not target else None
    return dict(total=total,rate=total*100/basis if total is not None and basis>0 else None,days=days,sales=target_sales,known=len(target_sales),missing=sum(d["missing"] for d in days.values()),ready=True,review=target_review,strategy="short")

def short_estimate(source,a,month):
    needed=short_months(month)
    now=time.monotonic()
    with COIN_HISTORY_LOCK:
        cached={m:COIN_HISTORY.get((source,m)) for m in needed}
    empty=dict(total=None,rate=None,days={},sales={},known=0,missing=sum(r["side"]=="ask" for r in a.get("orders",[])),ready=False,review={},strategy="short",scan_months=needed)
    history={}
    for m in needed:
        v=cached[m]
        if v and now-v[1]<(600 if m==available_months()[-1] else 21600) and v[0].get("orders_ok"):
            history[m]=v[0]["orders"]
    if a.get("orders_ok"):
        old=history.get(month)
        if old is None or sorted((r["id"],r["q"]) for r in old)!=sorted((r["id"],r["q"]) for r in a["orders"]):
            history[month]=a["orders"]
    else: return empty
    if not any(r["side"]=="ask" for r in a["orders"]):
        return dict(empty,total=Decimal(0),ready=True)
    if len(history)!=len(needed): return dict(empty,coverage_months=len(history),scan_needed=True)
    est=estimate_short_orders([r for m in needed for r in history[m]],month)
    est.update(scan_months=needed,coverage_months=len(history),enriched_orders=history[month])
    return est

def coin_strategy_tabs(source,month,selected,mode):
    return '<nav class="tabs strategy-tabs" aria-label="투자 유형">'+''.join('<a class="'+('active' if mode==key else '')+'" href="'+e("/app?"+urlencode(dict(view="accounts",source=source,month=month,coin_view=key,**({"day":selected} if selected else {}))))+'"'+(' aria-current="page"' if mode==key else '')+'>'+label+'</a>' for key,label in (("calendar","전체투자"),("long","장기투자"),("short","단기투자")))+'</nav>'

LONG_BASELINE_JS = "(()=>{\"use strict\";const box=document.getElementById(\"long-baseline\");if(!box)return;const key=\"tn-long-baseline-v1:\"+box.dataset.scope, rows=[...box.querySelectorAll(\"[data-coin]\")], msg=document.getElementById(\"long-status\"), date=document.getElementById(\"long-date\");const say=t=>msg.textContent=t;const valid=v=>typeof v===\"string\"&&/^\\d{1,19}(\\.\\d{1,18})?$/.test(v);function units(v){const [a,b=\"\"]=v.split(\".\");return BigInt(a)*10n**18n+BigInt(b.padEnd(18,\"0\"))}function format(v){const neg=v<0n;if(neg)v=-v;const a=v/10n**18n,b=(v%10n**18n).toString().padStart(18,\"0\").replace(/0+$/,\"\");return(neg?\"-\":\"\")+a.toString()+(b?\".\"+b:\"\")}let data={date:\"\",quantities:{}};try{const raw=localStorage.getItem(key);if(raw){const p=JSON.parse(raw);if(p&&typeof p.date===\"string\"&&p.quantities&&typeof p.quantities===\"object\")data=p}}catch(e){say(\"이 기기의 저장 데이터를 읽지 못했습니다.\")}date.value=data.date||\"\";function update(){for(const row of rows){const input=row.querySelector(\"input\"),out=row.querySelector(\"output\"),v=input.value.trim(),current=row.dataset.current;if(!v){out.textContent=\"미설정\";continue}if(!valid(v)||!valid(current)){out.textContent=\"수량 확인 필요\";continue}const diff=units(current)-units(v);out.textContent=diff<0n?\"기준 대비 부족 \"+format(-diff)+\"개\":diff===0n?\"장기 기준수량 유지\":\"기준 초과 \"+format(diff)+\"개 (단기·미분류 후보)\"}}for(const row of rows){const input=row.querySelector(\"input\"),v=data.quantities[row.dataset.coin];if(valid(v))input.value=v;input.addEventListener(\"input\",update);row.querySelector(\"button\").onclick=()=>{input.value=row.dataset.current;update()}}update();document.getElementById(\"long-save\").onclick=()=>{if(!date.value){say(\"기준일을 선택하세요.\");return}if(date.value>box.dataset.today){say(\"미래 날짜는 기준일로 저장할 수 없습니다.\");return}const next=Object.assign(Object.create(null),data.quantities);for(const row of rows){const v=row.querySelector(\"input\").value.trim();if(v&&!valid(v)){say(row.dataset.coin+\" 수량을 확인하세요.\");return}if(v)next[row.dataset.coin]=v;else delete next[row.dataset.coin]}try{localStorage.setItem(key,JSON.stringify({date:date.value,quantities:next}));data={date:date.value,quantities:next};say(\"이 기기에 장기 기준수량을 저장했습니다.\")}catch(e){say(\"저장 실패 · Safari 저장소 설정을 확인하세요.\")}}})();"

def infer_long_quantities(holdings,rows):
    # Observed-period minimum inventory, conditional on no external transfers.
    # This is not a classification of the investor's actual intention.
    if len({r["id"] for r in rows})!=len(rows): return {}
    bad=set(); markets={}
    for r in rows:
        quote,coin=r["market"].split("-",1)
        if quote!="KRW": bad.update((quote,coin));continue
        markets.setdefault(coin,[]).append(r)
    result={}
    for h in holdings:
        coin=h["currency"]; rs=sorted(markets.get(coin,[]),key=lambda r:r["created"])
        if coin in bad or len({r["created"] for r in rs})!=len(rs): continue
        opening=h["q"]-sum((r["q"] if r["side"]=="bid" else -r["q"] for r in rs),Decimal(0))
        q=opening;floor=q
        if q<0: continue
        for r in rs:
            q+=r["q"] if r["side"]=="bid" else -r["q"]
            floor=min(floor,q)
        if floor<0 or q!=h["q"]: continue
        result[coin]=dict(opening=opening,long_candidate=floor,unclassified=q-floor)
    return result

def render_long_review(source,a):
    # Always anchor to current account balances; selected historic calendar month
    # does not change the observation window.
    month=available_months()[-1]; needed=short_months(month)
    now=time.monotonic()
    with COIN_HISTORY_LOCK:
        cached={m:COIN_HISTORY.get((source,m)) for m in needed}
    hist={}
    for m in needed:
        v=cached[m]
        if v and now-v[1]<(120 if m==month else 21600) and v[0].get("orders_ok"): hist[m]=v[0]
    latest=hist.get(month)
    ready=bool(latest and latest.get("complete") and "holdings" in latest and len(hist)==len(needed) and a.get("complete") and {h["currency"]:h["q"] for h in a["holdings"]}=={h["currency"]:h["q"] for h in latest["holdings"]})
    data=infer_long_quantities(a["holdings"],[r for m in needed for r in hist[m]["orders"]]) if ready else {}
    body='<section class="hero"><small>장기투자 · 자동 보유수량 분석</small><div class="amount">'+(str(len(data))+'종목' if ready else "—")+'</div><small>'+("장기 유지 수량 후보 · 현재 잔고 기준" if ready else "거래 이력 자동 조회 필요")+'</small></section><p id="coin-progress" class="sub" role="status">'+("최근 "+str(len(needed))+"개월 주문으로 자동 추정" if ready else "조회 "+str(len(hist))+"/"+str(len(needed))+"개월")+'</p><section><h2>장기 유지 수량 후보</h2><p class="sub">조회 시작 '+e(needed[0])+' 이후 주문과 현재 잔고로 기간 중 최소 보유수량을 역산합니다. 새 코인 매수·매도와 기존 보유 코인의 추가 매수·매도를 구분하기 위한 참고 수량이며, 사용자 투자 의도·입출금·보상·실제 체결 순서는 확인되지 않았습니다. 기준수량 입력은 필요하지 않습니다.</p>'
    for h in a["holdings"]:
        row=data.get(h["currency"])
        body+='<div class="line"><div class="row"><strong>'+e(h["currency"])+'</strong><span>현재 '+qty(h["q"])+'개</span></div>'
        if row:
            body+='<div class="row"><small>장기 유지 후보</small><strong>'+qty(row["long_candidate"])+'개</strong></div><div class="row"><small>추가 보유 · 미분류</small><strong>'+qty(row["unclassified"])+'개</strong></div><small>조회 시작 잔고 추정 '+qty(row["opening"])+'개</small>'
        else: body+='<p class="sub">수량 추정 보류 · 이력 또는 잔고 확인 필요</p>'
        body+='</div>'
    body+='<p class="sub">장기 원가와 손익은 아직 별도로 확정하지 않습니다. 이 화면은 주문이나 실제 보유수량을 변경하지 않습니다.</p></section>'
    est=dict(strategy="long",known=0,missing=0,ready=ready,scan_months=needed,coverage_months=len(hist))
    return body+coin_scan_button(source,month,est,"long")

def coin_scan_button(source,month,estimate,coin_view="calendar"):
    short=estimate.get("strategy")=="short"
    long=estimate.get("strategy")=="long"
    note="동일 코인 · 30일 이내 · 수량 ±1% · 유일 후보만 자동 매칭 (분할 매수 합계 포함). 주문 생성 순서 기준 전략 추정치." if short else "최근 12개월 주문과 현재 수량을 대조합니다. 입출금·보상·실제 체결 시각은 미검증이므로 손익은 조건부 추정치입니다."
    if long: note="현재 잔고와 최근 3개월 거래 이력으로 장기 유지 수량 자동 추정"
    else: note+=" · 계산 "+str(estimate["known"])+"건 / 원가 미확인 "+str(estimate["missing"])+"건"
    if estimate.get("coverage_months") is not None: note+=" · 연속 조회 "+str(estimate["coverage_months"])+"개월"
    if estimate.get("reverse_count"): note+=" · 현재 평균 매수가 역산 "+str(estimate["reverse_count"])+"건 (과거 매수 수수료 미반영 가능)"
    auto=not estimate["ready"] or estimate.get("scan_needed",False)
    return '<section><div class="row"><h2>손익 계산</h2><button class="btn light compact" type="button" id="coin-scan" data-source="'+e(source)+'" data-month="'+e(month)+'" data-view="'+e(coin_view)+'" data-auto="'+("1" if auto else "0")+'" data-months="'+e(json.dumps(estimate.get("scan_months",available_months())))+'">'+("보유수량 자동 분석" if long else "단기 거래 조회" if short else "12개월 원가 조회")+'</button></div><p class="sub">'+e(note)+'</p><p id="coin-scan-status" role="status" class="sub"></p></section><script src="/coin-scan.js" defer></script>'

COIN_SCAN_JS = """(()=>{const b=document.getElementById("coin-scan");if(!b)return;const s=document.getElementById("coin-scan-status"),top=document.getElementById("coin-progress");let running=false;function say(t){s.textContent=t;if(top)top.textContent=t}async function scan(){if(running)return;running=true;b.disabled=true;let done=0,failed=0;try{const months=JSON.parse(b.dataset.months).reverse();for(const month of months){say("손익 원가 조회 "+(done+failed+1)+"/"+months.length+" · "+month);let ok=false;for(let attempt=0;attempt<2&&!ok;attempt++){try{const r=await fetch("/coin-history.json?"+new URLSearchParams({source:b.dataset.source,month}),{credentials:"same-origin",cache:"no-store"});if(r.status===401){say("로그인 만료 · 다시 로그인해 주세요");return}ok=r.ok&&!!(await r.json()).ok}catch(e){}if(!ok&&attempt===0)await new Promise(r=>setTimeout(r,700))}if(ok)done++;else failed++;}say("조회 "+done+"개월 · 미완료 "+failed+"개월");if(done){location.replace("/app?"+new URLSearchParams({view:"accounts",source:b.dataset.source,month:b.dataset.month,coin_view:b.dataset.view,scan:"done"}))}}finally{running=false;b.disabled=false}}b.onclick=scan;if(b.dataset.auto==="1"&&!new URLSearchParams(location.search).has("scan"))scan();})();"""

def account_nav(source="stock"):
    links=(("all","전체"),("stock","미니스탁"),("upbit","업비트"))
    return '<div class="row quicklinks"><a href="/app?view=archive"><span aria-hidden="true">▤</span> 누적 보관</a></div><nav class="tabs account-tabs" aria-label="계좌 선택">'+''.join('<a class="'+("active" if source==key else "")+'" href="'+("/app" if key=="stock" else "/app?view=accounts&amp;source="+key)+'"'+(' aria-current="page"' if key==source else '')+'>'+label+'</a>' for key,label in links)+'</nav>'

def stock_account_summary(data):
    if data is None or not data["ok"]["holdings"]: return dict(status="failed")
    hs=data["holdings"]
    value=sum((h["q"]*h["current"] for h in hs),Decimal(0)) if all(h["current"] is not None for h in hs) else None
    pnl=sum((h["pnl"] for h in hs),Decimal(0)) if all(h["pnl"] is not None for h in hs) else None
    return dict(status="connected",value=value,pnl=pnl,cash=None,stamp=data["stamp"])

def combined_metric(accounts,key):
    if all(a.get("status")=="connected" and a.get(key) is not None for a in accounts):
        return sum((a[key] for a in accounts),Decimal(0))
    return None

CSS += """
.hero .return-inline{display:inline-block;font-size:clamp(14px,4vw,20px);letter-spacing:-.4px;margin-left:8px;white-space:nowrap;vertical-align:baseline;font-weight:750}
.day .return-inline{display:block;font-size:clamp(8px,2.2vw,10px);white-space:nowrap;letter-spacing:-.4px;line-height:1.1;font-weight:700}
.day:has(.return-inline){min-height:84px}
@media(max-width:375px){.hero .return-inline{font-size:14px;margin-left:5px}.day .return-inline{font-size:8px}}
"""

def short_return_inline(value,partial=False,monthly=False):
    if value is None: return ""
    label=rate(value)
    if monthly:
        label+=(" · 매칭분" if partial else " 달성" if value>0 else " 손실" if value<0 else "")
    return '<span class="return-inline '+tone(value)+'" aria-label="'+e("실현수익률 "+label)+'">('+e(label)+')</span>'

def short_goal_note(est,partial):
    value=est.get("rate")
    if value is None: return "월 목표 +3% · 매도 완료 후 계산"
    if partial or est.get("missing") or not est.get("ready"):
        return "월 목표 +3% · 일부 거래 미확인, 최종 판단 보류"
    return "월 목표 +3% · "+("목표 달성" if value>=Decimal(3) else "목표 미달")

def render_coin_calendar(source,a,month,selected=None,today=None,mode="calendar"):
    today=today or dt.datetime.now(KST).date()
    months=available_months(today)
    month=month if month in months else months[-1]
    y,m=map(int,month.split("-"))
    start=dt.date(y,m,1)
    end=min(today,dt.date(y,m,calendar.monthrange(y,m)[1]))
    grouped={}
    for r in a.get("orders",[]):
        d=r["created"].astimezone(KST).date()
        if start<=d<=end: grouped.setdefault(d,[]).append(r)
    try: chosen=dt.date.fromisoformat(selected) if selected else None
    except (ValueError,TypeError): chosen=None
    if chosen is None or not start<=chosen<=end:
        chosen=max(grouped,default=end)
    partial=not a.get("orders_ok")
    est=a.get("estimate",dict(total=None,rate=None,days={},sales={},known=0,missing=0,ready=False))
    short=mode=="short"
    buys=sum(r["side"]=="bid" for rs in grouped.values() for r in rs)
    sells=sum(r["side"]=="ask" for rs in grouped.values() for r in rs)
    def url(mon=month,day=None):
        return e("/app?"+urlencode(dict(view="accounts",source=source,month=mon,coin_view=mode,**({"day":day.isoformat()} if day else {}))))
    ix=months.index(month)
    all_orders=[r for rs in grouped.values() for r in rs]
    buy_amount=coin_amount_summary(all_orders,"bid")
    sell_amount=coin_amount_summary(all_orders,"ask")
    hero_pnl=est["total"]
    hero_label="매도 손익 (추정"+(" · 확인분" if est["missing"] and est["known"] else "")+")"
    hero_note="매도 원가 대비 수익률 "+rate(est["rate"]) if est["rate"] is not None else "매도 없음" if not sells and not partial else "원가 미확인 "+str(sells-est["known"])+"건"
    hero_value=money(hero_pnl,True)
    if hero_pnl is None: hero_note="매도 원가 조회 필요" if not est["ready"] else "원가 미확인 "+str(sells-est["known"])+"건"
    if est["missing"] and est["known"]: hero_note+=" · 일부 매도 제외"
    if est.get("reverse_count"): hero_note+=" · 현재 평균 매수가 역산 포함"
    if not est["ready"] and est.get("coverage_months") is not None: hero_note+=" · "+str(est["coverage_months"])+"/"+str(len(est.get("scan_months",months)))+"개월 조회"
    if short:
        hero_label="단기투자 손익 (자동 매칭 추정"+(" · 확인분" if est["missing"] and est["known"] else "")+")"
        hero_note=short_goal_note(est,partial)
        if est["missing"]: hero_note+=" · 확인 필요 "+str(est["missing"])+"건"
        if not est["ready"]: hero_note+=" · 단기 매수·매도 이력 조회 필요"
    body='<section class="hero"><small>'+str(y)+'년 '+str(m)+'월 · '+e(hero_label)+'</small><div class="amount '+tone(hero_pnl)+'">'+e(hero_value)+(short_return_inline(est["rate"],partial or bool(est["missing"]) or not est["ready"],True) if short else '')+'</div>'+('<div class="hero-rate"><span>매도 원가 대비 수익률</span><strong class="'+tone(est["rate"])+'">'+rate(est["rate"])+'</strong></div>' if not short and est["rate"] is not None else '')+'<div class="metrics"><div class="metric"><small>매수</small><b>'+str(buys)+("+" if partial else "")+'건</b></div><div class="metric"><small>매도</small><b>'+str(sells)+("+" if partial else "")+'건</b></div><div class="metric"><small>전체 손익일</small><b>'+str(sum(d.get("total") is not None for d in est["days"].values()))+("+" if partial else "")+'일</b></div></div></section>'
    if short:
        body+='<p class="sub">자동 매칭된 매도 손익 합계 ÷ 해당 매수원가 합계 × 100 · 매수·매도 수수료 반영 · 미매도분과 장기 보유 원가 제외 · 자동 매칭 '+str(est["known"])+'건 · 공식 계좌 수익률과 다름</p>'
    body+='<p id="coin-progress" class="sub" role="status">'+e(hero_note)+'</p>'
    monthly_amounts='<section><h2>월별 거래금액 (원화 거래)</h2><div class="line row"><span>매수 체결금액</span><strong>'+e(coin_amount_label(buy_amount))+'</strong></div><div class="row"><span>매도 체결금액</span><strong>'+e(coin_amount_label(sell_amount))+'</strong></div><p class="sub">매매금액은 손익이 아닙니다. 수수료 제외 · 비원화 거래와 금액 미확인 주문은 합계 제외'+(" · 일부 조회" if partial else "")+'</p></section>'
    body+='<section><form class="monthpick" method="get" action="/app"><input type="hidden" name="view" value="accounts"><input type="hidden" name="source" value="'+e(source)+'"><input type="hidden" name="coin_view" value="'+e(mode)+'"><label>최근 12개월</label><select name="month">'+''.join('<option value="'+mon+'"'+(' selected' if mon==month else '')+'>'+mon[:4]+'년 '+str(int(mon[5:]))+'월</option>' for mon in reversed(months))+'</select><button class="btn light compact">이동</button></form><div class="monthnav">'
    body+=('<a class="arrow" aria-label="이전 달" href="'+url(months[ix-1])+'">‹</a>' if ix>0 else '<span class="arrow off">‹</span>')
    body+='<h2>'+str(y)+'년 '+str(m)+'월</h2>'
    body+=('<a class="arrow" aria-label="다음 달" href="'+url(months[ix+1])+'">›</a>' if ix<len(months)-1 else '<span class="arrow off">›</span>')
    body+='</div><div class="cal">'+''.join('<div class="dow '+("sun" if i==0 else "sat" if i==6 else "")+'">'+v+'</div>' for i,v in enumerate("일월화수목금토"))
    for week in calendar.Calendar(firstweekday=6).monthdatescalendar(y,m):
        for d in week:
            if d.month!=m:
                body+='<div></div>';continue
            active=start<=d<=end
            rs=grouped.get(d,[])
            n_buy=sum(r["side"]=="bid" for r in rs)
            n_sell=len(rs)-n_buy
            color="sun" if d.weekday()==6 else "sat" if d.weekday()==5 else ""
            daily=est["days"].get(d,{})
            pnl=daily.get("total")
            fully_known=pnl is not None and not daily.get("missing")
            cls="day"+(" muted" if not active else "")+(" chosen" if d==chosen else "")+(" today" if d==today else "")+(" up" if fully_known and pnl>0 else " down" if fully_known and pnl<0 else "")
            body+=('<a class="'+cls+'" href="'+url(day=d)+'#coin-detail"'+(' aria-current="date"' if d==chosen else '')+'>' if active else '<div class="'+cls+'">')+'<span class="'+color+'">'+str(d.day)+'</span>'
            if pnl is not None:
                body+=calendar_pnl(pnl,bool(daily.get("missing")))
                if short and daily.get("rate") is not None: body+=short_return_inline(daily["rate"])
            elif n_sell: body+='<small class="count">'+("확인 필요" if short else "손익 미확인")+'</small>'
            if rs: body+='<small class="count">'+str(len(rs))+("+" if partial else "")+'건</small>'
            body+='</a>' if active else '</div>'
    body+='</div><p class="sub">단위 원 · 초록 수익 · 빨강 손실 (추정) · ≈ 축약 금액 · 일부 = 미확인 매도 제외 · 날짜 선택 시 정확한 금액'+(' · 괄호: 매도 원가 대비 실현수익률' if short else '')+'</p>'
    diagnostic=a.get("order_diagnostic",{})
    if partial: body+='<p class="warn">일부 또는 전체 주문 조회 미완료 · 빈 날짜는 거래가 없음을 보장하지 않습니다.</p>'
    elif not grouped: body+='<p class="sub">선택 월에 조회된 체결 주문이 없습니다. 이전 달도 선택할 수 있습니다.</p>'
    if diagnostic.get("errors"):
        messages={"HTTP_401":"API 인증 또는 주문조회 권한/IP 확인 필요","HTTP_403":"주문조회 권한 또는 접근 제한 확인 필요","HTTP_400":"주문 조회 요청 규격 확인 필요","HTTP_429":"거래소 조회 제한 · 잠시 후 재조회","TIMEOUT":"거래소 응답 시간 초과"}
        body+='<p class="warn">'+e(" · ".join(messages.get(code,"거래소 주문 응답 확인 필요") for code in diagnostic["errors"]))+'</p>'
    latest=diagnostic.get("newest_month")
    if latest and latest!=month and latest in months:
        body+='<p><a class="btn light compact" href="'+url(latest)+'">조회된 최근 거래 월 '+e(latest)+' 이동</a></p>'
    chosen_pnl=est["days"].get(chosen,{})
    body+='</section>'+coin_scan_button(source,month,est,mode)+'<section id="coin-detail"><div class="detailhead"><div class="row"><h2>'+chosen.strftime("%m월 %d일")+' 매매 내역</h2><span class="tag">선택 날짜</span></div><div class="detailpnl '+tone(chosen_pnl.get("total"))+'">'+money(chosen_pnl.get("total"),True)+'</div><small>매도 손익 (추정) · '+rate(chosen_pnl.get("rate"))+'</small></div>'
    rs=grouped.get(chosen,[])
    if not rs: body+='<p class="sub">조회된 주문 없음'+(' · 조회 미완료' if partial else '')+'</p>'
    else:
        body+='<div class="line row"><span>매수 체결금액</span><strong>'+e(coin_amount_label(coin_amount_summary(rs,"bid")))+'</strong></div><div class="line row"><span>매도 체결금액</span><strong>'+e(coin_amount_label(coin_amount_summary(rs,"ask")))+'</strong></div>'
    for r in sorted(rs,key=lambda r:r["created"],reverse=True):
        body+='<div class="line"><div class="row"><strong>'+e(r["market"])+'</strong><span class="tag '+("buy" if r["side"]=="bid" else "sell")+'">'+("매수" if r["side"]=="bid" else "매도")+'</span></div><div class="row"><small>'+e(r["created"].strftime("%H:%M"))+' · 주문 생성 시각</small><span>체결수량 '+qty(r["q"])+'</span></div><div class="row"><small>체결금액 (수수료 제외)</small><strong>'+e(order_amount_label(r))+'</strong></div></div>'
        if r['id'] in est['sales']:
            sale=est['sales'][r['id']]
            body+='<div class="row"><small>매도 손익 (추정)</small><strong class="'+tone(sale['pnl'])+'">'+money(sale['pnl'],True)+' / '+rate(sale['rate'])+'</strong></div>'
            if short and sale.get("method")=="short_pair":
                body+='<p class="sub">매칭 매수일 '+e(sale["buy_day"])+' · 매수 '+qty(sale["buy_q"])+' ('+str(sale.get("buy_count",1))+'건) / 매도 '+qty(sale["sell_q"])+' · 계산 수량 '+qty(sale["matched_q"])+' · 매수원가 '+money(sale["basis"])+' (수수료 포함)</p>'
                if sale["buy_left"] or sale["sell_left"]: body+='<p class="warn">미분류 잔량: 매수 '+qty(sale["buy_left"])+' / 매도 '+qty(sale["sell_left"])+' · 장기 보유 원가에 임의 반영하지 않음</p>'
            if sale.get("method")=="reverse_avg": body+='<p class="sub">현재 평균 매수가 역산 · 매도 수수료 반영 · 과거 매수 수수료 미반영 가능</p>'
        if short and r["id"] in est.get("review",{}): body+='<p class="warn">'+e(est["review"][r["id"]])+'</p>'
    if short:
        body+='<p class="sub">거래 건수·체결금액은 선택 월 전체 주문 기준. 손익은 자동 매칭분만 포함합니다.</p>'
        reviews=est.get("review",{})
        if reviews:
            body+='<h2>이번 달 확인 필요 내역</h2>'
            for r in sorted(all_orders,key=lambda r:r["created"]):
                if r["id"] in reviews:
                    d=r["created"].astimezone(KST).date()
                    body+='<div class="line"><a href="'+url(day=d)+'#coin-detail">'+e(d.strftime("%m/%d")+" "+r["market"])+'</a><p class="sub">매도 '+qty(r["q"])+'개 · '+e(reviews[r["id"]])+'</p></div>'
            body+='<p class="sub">확인 전에는 미매칭 거래를 손익으로 합산하지 않습니다. 일부 매칭된 초과 수량도 별도 표시합니다.</p>'
    return body+'</section>'+monthly_amounts

def coin_tabs(source,month,selected,coin_view):
    return '<nav class="tabs section-tabs" aria-label="메뉴">'+''.join('<a class="'+('active' if coin_view==key or (key=="calendar" and coin_view in ("short","long")) else '')+'" href="'+e("/app?"+urlencode(dict(view="accounts",source=source,month=month,coin_view=key,**({"day":selected} if selected else {}))))+'"'+(' aria-current="page"' if coin_view==key else '')+'>'+label+'</a>' for key,label in (("calendar","손익 달력"),("holdings","보유 종목"),("performance","성과 분석"),("settings","관리")))+'</nav>'

def coin_performance(source,a,month):
    orders=a.get("orders",[])
    est=a.get("estimate",dict(total=None,rate=None,days={},sales={},known=0,missing=0,ready=False))
    options=''.join('<option value="'+m+'"'+(' selected' if m==month else '')+'>'+m[:4]+'년 '+str(int(m[5:]))+'월</option>' for m in reversed(available_months()))
    body='<section><form class="monthpick" method="get" action="/app"><input type="hidden" name="view" value="accounts"><input type="hidden" name="source" value="'+e(source)+'"><input type="hidden" name="coin_view" value="performance"><label>분석할 월</label><select name="month">'+options+'</select><button class="btn light compact">이동</button></form></section>'
    body+='<section class="hero"><small>'+e(month)+' · 월간 매도 손익 (추정)</small><div class="amount '+tone(est["total"])+'">'+money(est["total"],True)+'</div><small>매도 원가 대비 수익률 '+rate(est["rate"])+'</small></section><section><h2>월간 거래 분석</h2>'
    for side,label in (("bid","매수"),("ask","매도")):
        n=sum(r["side"]==side for r in orders)
        body+='<div class="line row"><span>'+label+' 건수</span><strong>'+str(n)+("+" if not a.get("orders_ok") else "")+'건</strong></div><div class="line row"><span>'+label+' 체결금액 (원화)</span><strong>'+e(coin_amount_label(coin_amount_summary(orders,side)))+'</strong></div>'
    body+='<p class="sub">체결금액은 손익이 아닙니다. 수수료 제외 · 비원화 및 금액 미확인 주문 제외.</p>'
    if not a.get("orders_ok"): body+='<p class="warn">일부 거래 조회 미완료</p>'
    return body+'</section><section><h2>월간 누적 손익 / 수익률</h2><p class="sub">매도 원가 대비 수익률 '+rate(est["rate"])+' · 전체 계좌 투자 수익률과 다릅니다. 원가 미확인 '+str(est["missing"])+'건</p></section>'+coin_scan_button(source,month,est,"performance")

def render_accounts(source,csrf,force=False,month=None,selected=None,coin_view="calendar"):
    month=resolve_month(month)
    if source not in ("all","upbit"): source="all"
    body=account_nav(source)
    archive_parts=[]
    if coin_view not in ("calendar","holdings","performance","settings","short","long"): coin_view="calendar"
    if coin_view=="long": month=available_months()[-1]
    a=exchange_snapshot(source,force,month) if source in EXCHANGES else None
    status_line="조회 전용 · 주문 및 출금 기능 없음"
    if a is not None:
        status=a.get("status")
        complete=status=="connected" and a.get("orders_ok") and a.get("complete")
        label="조회 정상" if complete else "일부 조회 미완료" if status=="connected" else "API 미연동" if status=="unconfigured" else "조회 실패"
        status_line='<span class="statusdot '+('' if complete else 'partial')+'"></span>'+label+(' · '+e(a["stamp"].strftime("%m/%d %H:%M:%S")) if a.get("stamp") else '')
    body+='<div class="row"><small>'+status_line+'</small><form method="post" action="/refresh" class="refreshform"><input type="hidden" name="csrf" value="'+e(csrf)+'"><input type="hidden" name="view" value="accounts"><input type="hidden" name="source" value="'+e(source)+'"><input type="hidden" name="coin_view" value="'+e(coin_view)+'"><input type="hidden" name="month" value="'+e(month)+'"><input type="hidden" name="day" value="'+e(selected or "")+'"><button class="btn light compact" type="submit">↻ 새로고침</button></form></div>'
    if source=="all":
        try:
            data=refresh_snapshot()[0] if force else snapshot()
        except Exception: data=None
        stock=stock_account_summary(data)
        accounts=[("미니스탁 (한국투자증권)",stock),("업비트",exchange_snapshot("upbit",force))]
        if data is not None: archive_parts.append(archive_html("stock",data))
        archive_parts.append(archive_html("upbit",accounts[1][1]))
        value=combined_metric([a for _,a in accounts],"value")
        pnl=combined_metric([a for _,a in accounts],"pnl")
        body+='<section class="hero"><small>두 계좌 보유 주식·코인 평가금액 (현금 제외)</small><div class="amount">'+money(value)+'</div><small>보유 중 손익 합계</small><div class="amount '+tone(pnl)+'">'+money(pnl,True)+'</div><small>'+("모든 계좌에서 확인된 값" if value is not None else "미연동 또는 평가금액 미확인 계좌 있음 · 합산 보류")+'</small></section>'
        for label,a in accounts:
            status={"connected":"잔고 조회 성공","unconfigured":"API 미연동","failed":"조회 실패"}.get(a["status"],"조회 미완료")
            body+='<section><div class="row"><h2>'+e(label)+'</h2><span class="tag">'+e(status)+'</span></div><div class="line row"><span>보유자산 평가금액</span><strong>'+money(a.get("value"))+'</strong></div><div class="row"><span>보유 중 손익</span><strong class="'+tone(a.get("pnl"))+'">'+money(a.get("pnl"),True)+'</strong></div>'
            if a.get("stamp"): body+='<p class="sub">조회 '+e(a["stamp"].strftime("%m/%d %H:%M:%S"))+'</p>'
            body+='</section>'
        body+='<p class="sub">국내주식과 코인 평가금액만 비교합니다. 현금·예수금 및 매도 확정 손익 통합은 아직 제공하지 않습니다. 코인의 평균 매입가 및 보유 중 손익은 거래소 제공 매입가 기준이며 수수료 등은 다를 수 있습니다.</p>'
    else:
        label,_,prefix=EXCHANGES[source]
        if a["status"]=="connected" and coin_view in ("calendar","performance"):
            estimate=coin_estimate(source,a,month)
            a=dict(a,estimate=estimate,orders=estimate.get("enriched_orders",a["orders"]))
        if a["status"]=="connected" and coin_view=="short":
            estimate=short_estimate(source,a,month)
            a=dict(a,estimate=estimate,orders=estimate.get("enriched_orders",a["orders"]))
        archive_parts.append(archive_html(source,a))
        body+=coin_tabs(source,month,selected,coin_view)
        if coin_view in ("calendar","short","long"): body+=coin_strategy_tabs(source,month,selected,coin_view)
        if a["status"]=="connected":
            if coin_view=="long":
                return shell(body+render_long_review(source,a)+"".join(archive_parts))
            if coin_view in ("calendar","short"):
                return shell(body+render_coin_calendar(source,a,month,selected,mode=coin_view)+'<footer>조회 전용 · 주문 및 출금 기능 없음 · 보유자산은 보유 종목 메뉴에서 확인하세요.</footer>'+"".join(archive_parts))
            if coin_view=="performance":
                return shell(body+coin_performance(source,a,month)+'<footer>조회 전용 · 주문 및 출금 기능 없음</footer>'+"".join(archive_parts))
            if coin_view=="settings":
                return shell(body+'<section><h2>데이터 관리</h2><p class="sub">조회 전용 · 최근 12개월 월별 조회 · 누적 보관은 이 기기에 저장</p><div class="actions"><a class="btn" href="/app?view=archive">누적 보관 / 백업</a><a class="btn light" href="/logout">로그아웃</a></div><p><a class="btn light" href="/egress">서버 발신 IP 확인</a></p><p class="sub">API 키는 서버 환경변수에서만 관리하며 앱에 표시하지 않습니다.</p></section>'+"".join(archive_parts))
            body+='<section class="hero"><small>현재 보유종목 보유 중 손익 합계</small><div class="amount '+tone(a["pnl"])+'">'+money(a["pnl"],True)+'</div><small>보유 종목 '+str(len(a["holdings"]))+'건 · 미매도 손익 (수수료 제외 추정)</small></section>'
        body+='<section><h2>'+label+' 계좌</h2>'
        if a["status"]=="unconfigured":
            body+='<p class="warn">API 미연동 · 아직 계좌 정보를 조회할 수 없습니다.</p><p class="sub">거래소에서 조회 전용 API 키를 발급하고 Render 환경변수에 '+prefix+'_ACCESS_KEY 및 '+prefix+'_SECRET_KEY를 설정하세요. 주문·출금 권한은 부여하지 마세요. 허용 IP 등록이 필요할 수 있습니다.</p>'
        elif a["status"]=="failed":
            body+='<p class="warn">잔고 조회 실패. API 설정, 조회 권한 및 허용 IP를 확인하세요. 확인되지 않은 잔고는 0원으로 표시하지 않습니다.</p>'
        else:
            body+='<p class="sub">잔고 조회 '+e(a["stamp"].strftime("%m/%d %H:%M:%S"))+'</p><div class="line row"><span>총 매수금액 (보유분)</span><strong>'+money(a["cost"])+'</strong></div><div class="line row"><span>코인 평가금액'+(" (환산 포함)" if a["estimated"] else "")+'</span><strong>'+money(a["value"])+'</strong></div><div class="line row"><span>보유 중 손익 (수수료 제외 추정)</span><strong class="'+tone(a["pnl"])+'">'+money(a["pnl"],True)+'</strong></div><div class="line row"><span>보유 중 수익률</span><strong class="'+tone(a["rate"])+'">'+rate(a["rate"])+'</strong></div><div class="line row"><span>원화 잔고 (주문 잠금 포함)</span><strong>'+money(a["cash"])+'</strong></div><div class="row"><span>총 보유자산 (원화 포함)</span><strong>'+money(a["value"]+a["cash"] if a["value"] is not None and a["cash"] is not None else None)+'</strong></div>'
            if a["value"] is None or a["pnl"] is None:
                body+='<p class="warn">일부 시세 또는 매수단가 미확인 · 전체 합계 미확정</p><div class="line row"><span>시세 확인분 평가금액</span><strong>'+money(a["known_value"])+'</strong></div><div class="row"><span>원가·시세 확인분 손익 / 수익률</span><strong>'+money(a["known_pnl"],True)+' / '+rate(a["known_rate"])+'</strong></div>'
            if a["missing"]: body+='<p class="warn">시세 미확인: '+e(", ".join(a["missing"]))+'</p>'
            if a["estimated"]: body+='<p class="sub">BTC/USDT 거래쌍의 원화 환산 추정치: '+e(", ".join(a["estimated"]))+' · 거래소 앱의 평가 기준과 다를 수 있습니다.</p>'
        body+='</section>'
        if a["status"]=="connected":
            body+='<section><div class="row"><h2>보유 종목</h2><span class="tag">'+str(len(a["holdings"]))+'건</span></div>'
            if not a["holdings"]: body+='<p class="sub">'+("보유 코인 없음" if a["complete"] else "확인된 보유 코인 없음 · 일부 조회 미완료")+'</p>'
            for h in a["holdings"]:
                body+='<div class="line"><div class="row"><strong>'+e(h["currency"])+'</strong><strong>'+money(h["value"])+'</strong></div><div class="row"><small>수량 '+qty(h["q"])+' · 평균 '+money(h["avg"])+' · 현재 '+money(h["current"])+'</small><strong class="'+tone(h["pnl"])+'">'+money(h["pnl"],True)+' / '+rate(h["rate"])+'</strong></div><small>매수금액 '+money(h["cost"])+' · '+e({"KRW":"원화 시세","BTC":"BTC 원화 환산 추정","USDT":"USDT 원화 환산 추정"}.get(h["price_source"],"시세 미확인"))+'</small></div>'
            body+='</section>'
    body+='<footer><a href="/app">주식 손익 달력 및 성과 분석</a> · <a href="/logout">로그아웃</a><p>거래소 API 규격과 실제 계좌 조회는 연결 후 검증해야 합니다. 매도 확정 손익은 원가 및 체결 이력 검증 후 제공할 예정입니다. 누적 보관에는 조회된 주문만 저장합니다.</p></footer>'
    return shell(body+"".join(archive_parts))

def test_exchange():
    assert executed_order_amount({"price":"1000"},Decimal(2))==(None,"unavailable")
    assert executed_order_amount({"executed_funds":"1200"},Decimal(2))==(Decimal(1200),"reported")
    assert executed_order_amount({"avg_price":"600"},Decimal(2))==(Decimal(1200),"average")
    assert executed_order_amount({"trades":[{"volume":"2","funds":"1200"}]},Decimal(2))==(Decimal(1200),"fills")
    sample=dict(orders=[dict(id="sample",created=dt.datetime(2026,12,5,12,tzinfo=KST),side="bid",market="KRW-BTC",q=Decimal(1),amount=Decimal(1200),amount_source="reported")],orders_ok=False)
    page=render_coin_calendar("upbit",sample,"2026-12","2026-12-05",dt.date(2026,12,11))
    assert "1,200원" in page and "KRW-BTC" in page and "1+건" in page and "조회 미완료" in page and "coin-detail" in page
    lo,hi=order_month_bounds("2026-02",dt.datetime(2026,12,11,tzinfo=KST))
    assert lo.day==1 and lo.month==2 and hi.month==3 and (hi-lo).days==28
    token=exchange_jwt("test","secret",{"market":"KRW-BTC"},True)
    msg,sig=token.rsplit(".",1)
    assert hmac.compare_digest(base64.urlsafe_b64decode(sig+"="*(-len(sig)%4)),hmac.new(b"secret",msg.encode(),hashlib.sha256).digest())
    rows=[dict(currency="KRW",balance="100",locked="20"),dict(currency="BTC",balance="2",locked="1",avg_buy_price="10",unit_currency="KRW")]
    a=normalize_coin_balances(rows,{"KRW-BTC":Decimal(12)})
    assert a["value"]==36 and a["pnl"]==6 and a["cash"]==120
    assert normalize_coin_balances(rows,{})["value"] is None
    alt=rows+[dict(currency="XEM",balance="10",locked="0",avg_buy_price="20",unit_currency="KRW")]
    prices,origins=resolve_coin_prices(alt,{"KRW-BTC":Decimal(100),"BTC-XEM":Decimal("0.3")})
    cross=normalize_coin_balances(alt,prices,origins)
    assert cross["value"]==600 and cross["cost"]==230 and cross["estimated"]==["XEM"]
    partial=normalize_coin_balances(alt,{"KRW-BTC":Decimal(12)})
    assert partial["value"] is None and partial["known_value"]==36 and partial["known_pnl"]==6 and partial["missing"]==["XEM"]
    direct,origin=resolve_coin_prices(alt,{"KRW-XEM":Decimal(8),"BTC-XEM":Decimal(1),"KRW-BTC":Decimal(100)})
    assert direct["KRW-XEM"]==8 and origin["XEM"]=="KRW"
    assert combined_metric([dict(status="connected",value=Decimal(1)),dict(status="unconfigured")],"value") is None
    assert combined_metric([dict(status="connected",value=Decimal(1)),dict(status="connected",value=Decimal(2))],"value")==3
    assert all(x in account_nav("all") for x in ("전체","미니스탁","업비트"))
    assert "빗썸" not in account_nav("all") and set(EXCHANGES)=={"upbit"}
    tabs=coin_tabs("upbit","2026-03","2026-03-13","holdings")
    assert all(x in tabs for x in ("손익 달력","보유 종목","성과 분석","관리","coin_view=holdings","2026-03-13"))
    assert 'aria-current="page">보유 종목' in tabs
    assert "선택 날짜" in page and page.index("coin-detail")<page.index("월별 거래금액") and "12개월 원가 조회" in page
    assert "월간 누적 손익 / 수익률" in coin_performance("upbit",sample,"2026-12")
    buy=dict(id="b",market="KRW-BTC",side="bid",q=Decimal(2),amount=Decimal(200),fee=Decimal(2),created=dt.datetime(2026,3,1,tzinfo=KST))
    sell=dict(id="s",market="KRW-BTC",side="ask",q=Decimal(1),amount=Decimal(150),fee=Decimal(1),created=dt.datetime(2026,3,2,tzinfo=KST))
    hist={"2026-03":dict(orders=[buy,sell],orders_ok=True,complete=True,holdings=[dict(currency="BTC",q=Decimal(1))])}
    est=estimate_coin_history(hist,"2026-03")
    assert est["total"]==48 and est["known"]==1 and est["missing"]==0 and est["rate"]==Decimal(4800)/101
    hist["2026-03"]["holdings"][0]["q"]=Decimal(2)
    assert estimate_coin_history(hist,"2026-03")["total"] is None
    hist["2026-03"]["holdings"][0]["avg"]=Decimal(100)
    inferred=estimate_coin_history(hist,"2026-03")
    assert inferred["total"]==49 and inferred["reverse_count"]==1 and inferred["sales"]["s"]["method"]=="reverse_avg"
    hist["2026-03"]["holdings"][0]["avg_modified"]=True
    assert estimate_coin_history(hist,"2026-03")["total"] is None
    assert reverse_coin_basis([sell],dict(q=Decimal(0),avg=Decimal(100)))=={}
    hist["2026-03"]["orders_ok"]=False
    assert not estimate_coin_history(hist,"2026-03")["ready"]
    assert 'data-month="2026-03"' in coin_scan_button("upbit","2026-03",est)
    assert 'data-view="performance"' in coin_scan_button("upbit","2026-03",est,"performance")
    assert 'location.replace("/app?"' in COIN_SCAN_JS
    assert "매수액" not in page and "매수 체결금액 (손익 아님)" not in page
    assert "coin-progress" in page and "전체 손익일" in page
    # Positive and negative estimates use the same calendar colors as stocks.
    good=dict(total=Decimal(48),rate=Decimal(10),days={dt.date(2026,12,5):dict(total=Decimal(48),missing=0)},sales={},known=1,missing=0,ready=True)
    good_page=render_coin_calendar("upbit",dict(sample,estimate=good),"2026-12","2026-12-05",dt.date(2026,12,11))
    assert "+48원" in good_page and 'chosen up' in good_page
    good["days"][dt.date(2026,12,5)]["total"]=Decimal(-48)
    good["total"]=Decimal(-48)
    loss_page=render_coin_calendar("upbit",dict(sample,estimate=good),"2026-12","2026-12-05",dt.date(2026,12,11))
    assert "-48원" in loss_page and 'chosen down' in loss_page
    assert 'data-auto="0"' in coin_scan_button("upbit","2026-03",est)
    assert 'data-auto="1"' in coin_scan_button("upbit","2026-03",dict(est,ready=False))
    assert 'data-auto="1"' in coin_scan_button("upbit","2026-03",dict(est,scan_needed=True))
    assert "sessionStorage" not in COIN_SCAN_JS
    assert 'scan:"done"' in COIN_SCAN_JS
    sb=dict(id="sb",market="KRW-XRP",side="bid",q=Decimal(70),amount=Decimal(1000000),fee=Decimal(500),created=dt.datetime(2026,3,31,12,tzinfo=KST))
    ss=dict(id="ss",market="KRW-XRP",side="ask",q=Decimal(70),amount=Decimal(1500000),fee=Decimal(750),created=dt.datetime(2026,4,1,12,tzinfo=KST))
    se=estimate_short_orders([sb,ss],"2026-04")
    assert se["total"]==Decimal(498750) and se["known"]==1 and se["missing"]==0
    close=estimate_short_orders([sb,dict(ss,q=Decimal("69.98"))],"2026-04")
    assert close["sales"]["ss"]["buy_left"]==Decimal("0.02")
    excess=estimate_short_orders([sb,dict(ss,q=Decimal("70.02"))],"2026-04")
    assert excess["sales"]["ss"]["sell_left"]==Decimal("0.02") and excess["missing"]==1
    mismatch=estimate_short_orders([sb,dict(ss,q=Decimal(50))],"2026-04")
    assert mismatch["total"] is None and "수량 오차" in mismatch["review"]["ss"]
    cross=estimate_short_orders([dict(sb,market="KRW-SHIB",created=ss["created"]),ss],"2026-04")
    assert cross["known"]==0 and "다른 코인" in cross["review"]["ss"]
    # Existing long holdings + round trip vs a new coin round trip.
    long=infer_long_quantities([dict(currency="XRP",q=Decimal(2000))],[sb,ss])
    assert long["XRP"]["long_candidate"]==2000 and long["XRP"]["unclassified"]==0
    new=infer_long_quantities([dict(currency="XRP",q=Decimal(0))],[sb,ss])
    assert new["XRP"]["long_candidate"]==0
    open_trade=infer_long_quantities([dict(currency="XRP",q=Decimal(2070))],[sb])
    assert open_trade["XRP"]["long_candidate"]==2000 and open_trade["XRP"]["unclassified"]==70
    split=estimate_short_orders([dict(sb,q=Decimal(30),amount=Decimal(400000),fee=Decimal(200)),dict(sb,id="sb2",q=Decimal(40),amount=Decimal(600000),fee=Decimal(300),created=sb["created"]+dt.timedelta(minutes=1)),ss],"2026-04")
    assert split["total"]==Decimal(498750) and split["sales"]["ss"]["buy_count"]==2
    assert estimate_short_orders([sb,dict(sb,id="sb2",created=sb["created"]+dt.timedelta(minutes=1)),ss],"2026-04")["known"]==0
    assert estimate_short_orders([sb,ss,dict(ss,id="ss2",created=ss["created"]+dt.timedelta(minutes=1))],"2026-04")["known"]==1
    assert estimate_short_orders([dict(sb,created=sb["created"]-dt.timedelta(days=40)),ss],"2026-04")["known"]==0
    assert estimate_short_orders([dict(sb,fee=None),ss],"2026-04")["known"]==0
    assert '단기투자 손익' in render_coin_calendar("upbit",dict(orders=[ss],orders_ok=True,estimate=se),"2026-04","2026-04-01",dt.date(2026,12,11),mode="short")
    assert "장기투자" in coin_strategy_tabs("upbit","2026-04",None,"short")
    assert "/apple-touch-icon.png?v=23" in shell("")
    assert "viewBox" in APP_ICON_SVG and apple_icon_png().startswith(b"\x89PNG\r\n\x1a\n")
    assert struct.unpack(">II",apple_icon_png()[16:24])==(180,180)
    assert "+19,691" in calendar_pnl(Decimal(19691)) and "19,691원" in calendar_pnl(Decimal(19691))
    assert "≈+150만" in calendar_pnl(Decimal(1500000))
    assert "일부" in calendar_pnl(Decimal(1234),True)
    assert "달성" in short_return_inline(Decimal("1.8"),monthly=True)
    assert "매칭분" in short_return_inline(Decimal("3.2"),True,True)
    assert short_return_inline(None)==""
    assert "목표 달성" in short_goal_note(dict(rate=Decimal(3),missing=0,ready=True),False)
    assert "목표 미달" in short_goal_note(dict(rate=Decimal("2.999"),missing=0,ready=True),False)
    assert "최종 판단 보류" in short_goal_note(excess,False)
    assert "매도 완료 후 계산" in short_goal_note(dict(rate=None),False)
    sb2=dict(sb,id="rb",amount=Decimal(500000),fee=Decimal(0),created=ss["created"]+dt.timedelta(days=1))
    ss2=dict(ss,id="rs",amount=Decimal(510000),fee=Decimal(0),created=ss["created"]+dt.timedelta(days=2))
    reuse=estimate_short_orders([sb,ss,sb2,ss2],"2026-04")
    assert reuse["known"]==2 and reuse["rate"]==Decimal(508750)*100/Decimal(1500500)
    short_page=render_coin_calendar("upbit",dict(orders=[ss],orders_ok=True,estimate=se),"2026-04","2026-04-01",dt.date(2026,12,11),mode="short")
    assert "return-inline" in short_page and "(+49.85% 달성)" in short_page and "(+49.85%)" in short_page
    assert 'id="short-goal"' not in short_page
    assert "view=monthly" not in account_nav("stock") and "누적 보관" in account_nav("stock")
    print("TRADE_NOTE_EXCHANGE_SELFTEST OK "+VERSION,flush=True)

ARCHIVE_JS = "(()=>{\n\"use strict\";\nconst $=id=>document.getElementById(id);\nconst status=$(\"archive-status\");\nconst labels={stock:\"미니스탁\",upbit:\"업비트\",bithumb:\"빗썸 (이전 보관 기록)\"};\nfunction say(t){if(status)status.textContent=t;else if(document.querySelector(\".tn-archive-payload\")){let el=$(\"tn-save-status\");if(!el){el=document.createElement(\"p\");el.id=\"tn-save-status\";el.className=\"sub\";document.querySelector(\"main\").append(el)}el.textContent=t}}\nfunction db(){return new Promise((resolve,reject)=>{const r=indexedDB.open(\"trade-note-archive-v1\",1);r.onupgradeneeded=()=>r.result.createObjectStore(\"records\",{keyPath:\"key\"});r.onsuccess=()=>resolve(r.result);r.onerror=()=>reject(r.error)})}\nfunction read(d){return new Promise((resolve,reject)=>{const tx=d.transaction(\"records\",\"readonly\"),r=tx.objectStore(\"records\").getAll();r.onsuccess=()=>resolve(r.result);r.onerror=()=>reject(r.error)})}\nfunction valid(p){return p&&p.schema===1&&Object.hasOwn(labels,p.source)&&/^[a-f0-9]{64}$/.test(p.scope)&&Number.isFinite(Date.parse(p.stamp))&&Array.isArray(p.orders)&&p.orders.length<=100000&&p.orders.every(o=>o&&typeof o.name===\"string\"&&typeof o.q===\"string\"&&/^\\d{4}-\\d{2}-\\d{2}$/.test(o.day)&&typeof o.side===\"string\")&&(p.source===\"stock\"?/^\\d{4}-\\d{2}$/.test(p.month)&&Array.isArray(p.daily)&&p.orders.every(o=>o.day.startsWith(p.month)):p.orders.every(o=>/^[a-f0-9]{64}$/.test(o.id)))}\nfunction rows(p){if(!valid(p))throw Error(\"invalid\");const base=p.source+\":\"+p.scope+\":\";\nif(p.source===\"stock\")return [{...p,key:base+p.month}];\nreturn p.orders.map(o=>({schema:1,source:p.source,scope:p.scope,stamp:p.stamp,orders:[o],key:base+o.id}))}\nfunction write(d,rs){return new Promise((resolve,reject)=>{const tx=d.transaction(\"records\",\"readwrite\"),store=tx.objectStore(\"records\");tx.oncomplete=resolve;tx.onerror=()=>reject(tx.error);tx.onabort=()=>reject(tx.error);for(const r of rs){const req=store.get(r.key);req.onsuccess=()=>{const old=req.result;if(!old||Date.parse(r.stamp)>=Date.parse(old.stamp)){if(old&&r.source===\"stock\"&&old.pnl_status===\"verified\"&&r.pnl_status!==\"verified\"){if(old.end===r.end){r.pnl=old.pnl;r.pnl_status=old.pnl_status;r.daily=old.daily}else{r.previous_verified=old.previous_verified||{end:old.end,pnl:old.pnl,daily:old.daily}}}store.put(r)}}}})}\nfunction text(tag,t,parent){const n=document.createElement(tag);n.textContent=t;parent.append(n);return n}\nasync function show(d){if(!$(\"archive-list\"))return;const el=$(\"archive-list\");el.replaceChildren();let all=await read(d), filter=$(\"archive-source\").value;let rs=all.filter(r=>filter===\"all\"||r.source===filter);text(\"p\",\"저장된 매매/주문 \"+rs.reduce((n,r)=>n+r.orders.length,0)+\"건 · 주식 월별 기록 \"+rs.filter(r=>r.source===\"stock\").length+\"개월\",el);\nconst groups=new Map();for(const r of rs){const month=r.source===\"stock\"?r.month:r.orders[0]?.day.slice(0,7);if(!month)continue;const k=r.source+\" \"+month+\" \"+r.scope;let g=groups.get(k);if(!g){g={source:r.source,month,orders:[],pnl:null,verified:false};groups.set(k,g)}g.orders.push(...r.orders);if(r.source===\"stock\"){g.pnl=r.pnl;g.verified=r.pnl_status===\"verified\"}}\nfor(const g of [...groups.values()].sort((a,b)=>b.month.localeCompare(a.month)||a.source.localeCompare(b.source))){const det=document.createElement(\"details\");det.className=\"line\";el.append(det);text(\"summary\",labels[g.source]+\" · \"+g.month+\" · \"+g.orders.length+\"건\"+(g.pnl!==null?\" · \"+(g.verified?\"\":\"미검증 \")+g.pnl+\"원\":\"\"),det);for(const o of g.orders.sort((a,b)=>b.day.localeCompare(a.day))){text(\"p\",o.day+\" · \"+o.name+\" · \"+([\"02\",\"bid\"].includes(o.side)?\"매수\":\"매도\")+\" \"+o.q+(o.p?\" × \"+o.p+\"원\":\"\"),det)}}\n}\nasync function fetchP(source,month){const q=new URLSearchParams({source});if(month)q.set(\"month\",month);const r=await fetch(\"/archive.json?\"+q,{credentials:\"same-origin\",cache:\"no-store\"});if(!r.ok)throw Error(\"조회 실패\");return (await r.json()).payload}\nasync function sync(d){const btn=$(\"archive-sync\");btn.disabled=true;let done=0,miss=0;try{const now=new Date();const parts=new Intl.DateTimeFormat(\"en-CA\",{timeZone:\"Asia/Seoul\",year:\"numeric\",month:\"2-digit\"}).formatToParts(now);const y=Number(parts.find(p=>p.type===\"year\").value),m=Number(parts.find(p=>p.type===\"month\").value);const targets=[];for(let i=11;i>=0;i--){const a=new Date(Date.UTC(y,m-1-i,1));for(const src of [\"stock\",\"upbit\"])targets.push([src,a.toISOString().slice(0,7)])}for(const [src,mon] of targets){say(\"동기화 \"+(done+miss+1)+\"/\"+targets.length+\" · \"+labels[src]+\" \"+(mon||\"\"));try{const p=await fetchP(src,mon);if(!p){miss++;continue}await write(d,rows(p));if(p.partial)miss++;else done++}catch(e){miss++}}say(\"동기화 완료: \"+done+\"개 조회 저장 · \"+miss+\"개 미연동/미완료\");await show(d)}finally{btn.disabled=false}}\nasync function main(){if(!status&&!document.querySelector(\".tn-archive-payload\"))return;let d;try{d=await db();for(const el of document.querySelectorAll(\".tn-archive-payload\"))await write(d,rows(JSON.parse(el.dataset.payload)));say(\"기기 보관 저장 완료\");if(!status){d.close();return}await show(d);$(\"archive-source\").onchange=()=>show(d).catch(()=>say(\"저장 조회 실패\"));$(\"archive-sync\").onclick=()=>sync(d).catch(()=>say(\"동기화 중 오류\"));$(\"archive-export\").onclick=async()=>{try{const records=await read(d);const blob=new Blob([JSON.stringify({schema:\"trade-note-device-archive-1\",records},null,2)],{type:\"application/json\"});const url=URL.createObjectURL(blob),a=document.createElement(\"a\");a.href=url;a.download=\"TRADE_NOTE_backup_\"+new Date().toISOString().slice(0,10)+\".json\";a.click();setTimeout(()=>URL.revokeObjectURL(url),60000);say(\"백업 파일 저장을 시작했습니다. 파일 앱에서 확인하세요.\")}catch(e){say(\"백업 실패\")}};$(\"archive-import\").onchange=async e=>{try{const f=e.target.files[0];if(!f)return;if(f.size>50*1024*1024)throw Error(\"size\");const b=JSON.parse(await f.text());if(b.schema!==\"trade-note-device-archive-1\"||!Array.isArray(b.records)||b.records.length>100000||!b.records.every(valid))throw Error(\"format\");if(!confirm(\"백업의 거래정보를 이 기기에 병합할까요?\"))return;await write(d,b.records.flatMap(rows));await show(d);say(\"백업 병합 완료\")}catch(e){say(\"백업 복원 실패: 파일 형식을 확인하세요.\")}finally{e.target.value=\"\"}}}catch(e){say(\"이 기기의 저장소에 접근하지 못했습니다. Safari 설정을 확인하세요.\")}}\nmain();\n})();"

def archive_scope(source):
    # Stable per configured account, not an account number or an API credential.
    if source=="stock":
        _,_,account,product=identity()
        identifier=account+":"+product
    else:
        prefix=EXCHANGES[source][2]
        identifier=os.getenv(prefix+"_ACCESS_KEY","")
        if not identifier: raise ValueError("unconfigured")
    secret=os.getenv("TRADE_NOTE_DIAG_KEY","")
    return hmac.new(secret.encode(),("archive:"+source+":"+identifier).encode(),hashlib.sha256).hexdigest()

def archive_payload(source,data):
    if source=="stock":
        if not data["ok"]["trades"]: return None
        shown=displayed_profit(data)
        a=performance_summary(data)
        month=data["start"].strftime("%Y-%m")
        return dict(schema=1,source=source,scope=archive_scope(source),month=month,stamp=data["stamp"].isoformat(),
                    start=data["start"].isoformat(),end=data["end"].isoformat(),
                    orders=[dict(day=t["day"].isoformat(),name=t["name"],ticker=t["ticker"],side=t["side"],q=str(t["q"]),p=str(t["p"])) for t in data["trades"]],
                    pnl=str(shown["total"]) if shown["total"] is not None else None,
                    pnl_status="verified" if a["verified"] else "unverified",
                    daily=[dict(day=d.isoformat(),pnl=str(v["pnl"])) for d,v in sorted(shown["values"].items())])
    if data["status"]!="connected" or (not data["orders_ok"] and not data["orders"]): return None
    return dict(schema=1,source=source,scope=archive_scope(source),stamp=data["stamp"].isoformat(),partial=not data["orders_ok"],
                orders=[dict(id=r["id"],day=r["created"].date().isoformat(),name=r["market"],side=r["side"],q=str(r["q"]),fee=str(r["fee"]) if r["fee"] is not None else None,amount=str(r["amount"]) if r.get("amount") is not None else None,amount_source=r.get("amount_source","unavailable")) for r in data["orders"]])

def archive_html(source,data):
    try:
        p=archive_payload(source,data)
        if p is None: return ''
        return '<div hidden class="tn-archive-payload" data-payload="'+e(json.dumps(p,ensure_ascii=False))+'"></div>'
    except Exception: return ''

def archive_page():
    return shell(account_nav("all")+'<section><h2>내 기기 누적 보관</h2><p class="sub">아이폰의 웹앱 저장소에만 저장합니다. 앱을 열어 조회한 기록만 추가되며 앱을 닫으면 수집하지 않습니다. Safari와 홈 화면 앱의 보관함은 서로 다를 수 있습니다.</p><div id="archive-status" role="status">저장소 확인 중</div><div class="actions"><button id="archive-sync" type="button">초기 / 전체 동기화</button><button id="archive-export" type="button" class="btn light">백업 파일 저장</button></div><p class="sub">최초 동기화는 미니스탁·업비트의 최근 12개월을 월 단위로 순차 조회합니다. 이전에 보관한 빗썸 기록이 있다면 삭제하지 않으며 백업에 유지합니다. 코인 주문은 거래소 제공 범위 및 요청 한도에 따라 일부만 조회될 수 있습니다. 백업 파일에는 실제 거래정보가 있으므로 안전한 파일 위치에 보관하세요.</p><label>백업 복원<input id="archive-import" type="file" accept=".json,application/json"></label></section><section><h2>저장된 기록</h2><label>계좌<select id="archive-source"><option value="all">전체</option><option value="stock">미니스탁</option><option value="upbit">업비트</option></select></label><div id="archive-list"></div></section><p class="warn">웹사이트 데이터 삭제, 앱 제거 또는 기기 교체 시 기록이 유실될 수 있습니다. 파일 백업을 정기적으로 저장하세요.</p>')

MONTHLY_JS = "(()=>{\n\"use strict\";\nconst $=id=>document.getElementById(id);\nconst form=$(\"monthly-form\");if(!form)return;\nconst key=\"trade-note-monthly-v1\";\nconst money=n=>new Intl.NumberFormat(\"ko-KR\",{maximumFractionDigits:0}).format(n)+\"원\";\nconst rate=n=>n===null?\"산출 불가\":(n>=0?\"+\":\"\")+n.toFixed(2)+\"%\";\nconst day=s=>{if(!/^\\d{4}-\\d{2}-\\d{2}$/.test(s))throw Error(\"날짜를 확인하세요.\");const d=new Date(s+\"T00:00:00Z\");if(!Number.isFinite(+d)||d.toISOString().slice(0,10)!==s)throw Error(\"날짜를 확인하세요.\");return +d/86400000};\nconst now=new Intl.DateTimeFormat(\"sv-SE\",{timeZone:\"Asia/Seoul\",year:\"numeric\",month:\"2-digit\",day:\"2-digit\"}).format(new Date());\nlet records={};try{records=JSON.parse(localStorage.getItem(key)||\"{}\")||{}}catch(e){}\nfunction selected(){return $(\"mp-source\").value+\":\"+$(\"mp-month\").value}\nfunction load(){const r=records[selected()];$(\"mp-start\").value=r?.start??\"\";$(\"mp-end\").value=r?.end??\"\";$(\"mp-flows\").value=r?.flows??\"\";$(\"mp-result\").textContent=r?\"저장된 입력값 · \"+money(r.pnl)+\" / \"+rate(r.returnRate):\"\";history()}\nfunction history(){const el=$(\"mp-history\");el.replaceChildren();for(const op of $(\"mp-month\").options){const r=records[$(\"mp-source\").value+\":\"+op.value];const p=document.createElement(\"p\");p.className=\"line\";p.textContent=op.value+\" · \"+(r?money(r.pnl)+\" / \"+rate(r.returnRate)+\" (직접 입력, \"+r.endDate+\" 기준)\":\"미확인\");el.append(p)}}\nform.addEventListener(\"submit\",ev=>{ev.preventDefault();try{const month=$(\"mp-month\").value,startText=month+\"-01\",startDay=day(startText),next=new Date((startDay+32)*86400000);next.setUTCDate(1);const nextDay=+next/86400000;const endDay=month===now.slice(0,7)?Math.min(nextDay,day(now)+1):nextDay;const duration=endDay-startDay;if(duration<=0)throw Error(\"기간을 확인하세요.\");const start=Number($(\"mp-start\").value),end=Number($(\"mp-end\").value),flows=$(\"mp-flows\").value.trim();if(!Number.isFinite(start)||!Number.isFinite(end)||start<0||end<0)throw Error(\"자산금액을 확인하세요.\");let net=0,weighted=0;for(const line of flows.split(/\\n/).filter(x=>x.trim())){const parts=line.split(\",\");if(parts.length!==2||!parts[1].trim())throw Error(\"입출금은 날짜,금액 형식입니다.\");const d=day(parts[0].trim()),v=Number(parts[1].trim());if(!Number.isFinite(v)||d<startDay||d>=endDay)throw Error(\"입출금 날짜와 금액을 확인하세요.\");net+=v;weighted+=v*(endDay-d)/duration}const pnl=end-start-net,base=start+weighted;if(!Number.isFinite(pnl)||!Number.isFinite(base))throw Error(\"금액 범위를 확인하세요.\");const returnRate=base>0?100*pnl/base:null;const r={start,end,flows,pnl,returnRate,endDate:new Date((endDay-1)*86400000).toISOString().slice(0,10)};records[selected()]=r;localStorage.setItem(key,JSON.stringify(records));$(\"mp-result\").textContent=\"월별 전체 손익 \"+money(pnl)+\" · 수익률 \"+rate(returnRate);history()}catch(e){$(\"mp-result\").textContent=e.message||\"계산 실패\"}});\n$(\"mp-source\").addEventListener(\"change\",load);$(\"mp-month\").addEventListener(\"change\",load);load();\n})();"

def monthly_page():
    months=list(reversed(available_months()))
    options=''.join('<option value="'+m+'">'+m+'</option>' for m in months)
    body=account_nav("all")+'<section><h2>월별 투자 성과</h2><p class="sub">월초·월말 전체 자산과 외부 입출금으로 계산합니다. 이번 달은 현재까지의 성과입니다. 자동 잔액 이력 및 입출금 수집은 아직 미지원입니다. 기존 전체 합산 기록은 보존하고 두 계좌 합산은 별도 기록으로 관리합니다.</p><form id="monthly-form"><label>계좌<select id="mp-source"><option value="all2">전체 (미니스탁 + 업비트)</option><option value="stock">미니스탁</option><option value="upbit">업비트</option></select></label><label>월<select id="mp-month">'+options+'</select></label><label>기간 시작 전체 자산 (원, 현금 포함)<input required type="number" min="0" step="any" id="mp-start"></label><label>기간 종료 전체 자산 (원, 현금 포함)<input required type="number" min="0" step="any" id="mp-end"></label><label>외부 입출금 (날짜, 금액 / 입금 +, 출금 -)<textarea id="mp-flows" rows="4" placeholder="2026-12-05,500000&#10;2026-12-08,-100000" style="width:100%;font:inherit"></textarea></label><p class="sub">입출금 없음이면 비워 두세요. 계좌 내부 매매는 입출금이 아닙니다. 전체 계좌 합산 시 계좌 간 이체는 제외합니다.</p><button type="submit">계산 및 이 기기에 저장</button></form><div id="mp-result" aria-live="polite"></div></section><section><h2>최근 12개월 기록</h2><div id="mp-history"></div><p class="sub">직접 입력한 값 기반의 추정 수익률이며 시간 가중 입출금 방식(Modified Dietz)을 사용합니다. 입력하지 않은 월은 미확인입니다. 저장은 이 기기 브라우저에만 이루어집니다.</p></section><script src="/monthly.js" defer></script>'
    return shell(body)

def session_key():
    password=os.getenv("TRADE_NOTE_DIAG_KEY","")
    if len(password)<24: raise ValueError("unconfigured")
    return hmac.new(password.encode(),b"TRADE_NOTE_SESSION_V2",hashlib.sha256).digest()

def signed_session(key,ttl,now=None):
    if ttl not in (SESSION_SECONDS,REMEMBER_SECONDS): raise ValueError("ttl")
    issued=int(time.time() if now is None else now)
    payload=str(issued)+"."+str(issued+ttl)+"."+secrets.token_urlsafe(32)
    return payload+"."+hmac.new(key,payload.encode("ascii"),hashlib.sha256).hexdigest()

def verified_session_expiry(token,key,now=None):
    if not isinstance(token,str) or not re.fullmatch(r"[0-9]{1,12}\.[0-9]{1,12}\.[A-Za-z0-9_-]{43}\.[a-f0-9]{64}",token):
        return None
    payload,signature=token.rsplit(".",1)
    if not hmac.compare_digest(signature,hmac.new(key,payload.encode("ascii"),hashlib.sha256).hexdigest()):
        return None
    issued,expiry=map(int,payload.split(".")[:2])
    now=int(time.time() if now is None else now)
    if issued>now or expiry<=now or expiry-issued not in (SESSION_SECONDS,REMEMBER_SECONDS): return None
    return expiry

def valid_session(cookie_header):
    try:
        jar=SimpleCookie();jar.load(cookie_header or "")
        token=jar["tn_session"].value
        expiry=verified_session_expiry(token,session_key())
        if expiry is None: return None
        with SESSION_LOCK:
            if token in SESSIONS: return None
        return token
    except Exception:
        return None

def revoke_session(token):
    if not token: return
    try: expiry=verified_session_expiry(token,session_key())
    except Exception: return
    with SESSION_LOCK:
        now=time.time()
        for k in list(SESSIONS):
            if SESSIONS[k]<=now: SESSIONS.pop(k,None)
        if expiry is not None: SESSIONS[token]=expiry

def refresh_csrf(token):
    return hmac.new(token.encode("ascii"),b"TRADE_NOTE_REFRESH_V1","sha256").hexdigest()

def valid_refresh_csrf(token,value):
    return bool(token and isinstance(value,str) and len(value)==64 and hmac.compare_digest(refresh_csrf(token).encode("ascii"),value.encode("utf-8")))

def create_session(remember=False):
    return signed_session(session_key(),REMEMBER_SECONDS if remember else SESSION_SECONDS)

NAVIGATION_JS = """(()=>{if(location.pathname.replace(/\\/$/,"")!=="/refresh")return;const f=document.querySelector('form.refreshform');if(!f)return;const data=new FormData(f),q=new URLSearchParams();for(const k of ["view","source","coin_view","month","day"]){const v=data.get(k);if(v)q.set(k,v)}history.replaceState(null,"","/app?"+q.toString())})();"""

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def reply(self,status,content="",cookie=None,location=None,mime="text/html; charset=utf-8",filename=None):
        raw=content if isinstance(content,bytes) else content.encode()
        self.send_response(status)
        self.send_header("Content-Type",mime)
        self.send_header("Content-Length",str(len(raw)))
        self.send_header("Cache-Control","no-store, private")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Content-Security-Policy","default-src 'none'; script-src 'self'; connect-src 'self'; img-src 'self'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
        self.send_header("Strict-Transport-Security","max-age=31536000")
        if filename: self.send_header("Content-Disposition",'attachment; filename="'+filename+'"')
        if cookie:
            for value in (cookie if isinstance(cookie,list) else [cookie]): self.send_header("Set-Cookie",value)
        if location: self.send_header("Location",location)
        self.end_headers()
        if raw: self.wfile.write(raw)
    def do_GET(self):
        path=urlsplit(self.path).path.rstrip("/") or "/"
        if path=="/health":
            self.reply(200,"OK",mime="text/plain");return
        if path=="/icon.svg":
            self.reply(200,APP_ICON_SVG,mime="image/svg+xml");return
        if path=="/apple-touch-icon.png":
            self.reply(200,apple_icon_png(),mime="image/png");return
        token=valid_session(self.headers.get("Cookie"))
        if path=="/passkey.js":
            from pathlib import Path
            self.reply(200,Path(__file__).with_name("passkey.js").read_text(),mime="application/javascript; charset=utf-8");return
        if path=="/passkey/setup":
            if token and passkeys.webauthn and passkeys.enrollment_allowed(token): self.reply(200,passkey_setup_page())
            else: self.reply(303,location="/app")
            return
        if path=="/logout":
            revoke_session(token)
            self.reply(303,cookie="tn_session=; Max-Age=0; Path=/; Secure; HttpOnly; SameSite=Strict",location="/");return
        if path=="/refresh":
            self.reply(303,location="/app");return
        if path=="/navigation.js":
            self.reply(200,NAVIGATION_JS,mime="application/javascript; charset=utf-8");return
        if path=="/long-baseline.js":
            self.reply(200,LONG_BASELINE_JS,mime="application/javascript; charset=utf-8");return
        if path=="/coin-scan.js":
            self.reply(200,COIN_SCAN_JS,mime="application/javascript; charset=utf-8");return
        if path=="/coin-history.json":
            if not token:
                self.reply(401,"{}",mime="application/json");return
            try:
                q=parse_qs(urlsplit(self.path).query)
                source=q.get("source",[""])[0];month=q.get("month",[""])[0]
                if source not in EXCHANGES or month not in available_months(): raise ValueError("invalid")
                ok=prepare_coin_history(source,month)
                self.reply(200,json.dumps(dict(ok=ok)),mime="application/json")
            except (BrokenPipeError,ConnectionResetError):
                return
            except Exception: self.reply(503,"{}",mime="application/json")
            return
        if path=="/monthly.js":
            self.reply(404,"Not found",mime="text/plain");return
        if path=="/archive.js":
            self.reply(200,ARCHIVE_JS,mime="application/javascript; charset=utf-8");return
        if path=="/archive.json":
            if not token:
                self.reply(401,"{}",mime="application/json");return
            try:
                q=parse_qs(urlsplit(self.path).query)
                source=q.get("source",["stock"])[0]
                if source=="stock":
                    month=q.get("month",[None])[0]
                    if month not in available_months(): raise ValueError("month")
                    data=snapshot(month)
                elif source in EXCHANGES:
                    month=q.get("month",[available_months()[-1]])[0]
                    if month not in available_months(): raise ValueError("month")
                    data=exchange_snapshot(source,month=month)
                else: raise ValueError("source")
                p=archive_payload(source,data)
                self.reply(200,json.dumps(dict(payload=p),ensure_ascii=False),mime="application/json; charset=utf-8")
            except Exception:
                self.reply(503,"{}",mime="application/json");return
            return
        if path=="/egress":
            if not token:
                self.reply(303,location="/");return
            self.reply(200,egress_page(token));return
        if path=="/report.json":
            if not token:
                self.reply(303,location="/");return
            try:
                query=parse_qs(urlsplit(self.path).query)
                data=snapshot(query.get("month",[None])[0])
                self.reply(200,report_json(data),mime="application/json; charset=utf-8",filename="TRADE_NOTE_"+VERSION+"_"+data["end"].isoformat()+".json")
            except Exception:
                self.reply(503,shell('<section><p>JSON 생성 실패. 다시 조회하세요.</p><a href="/app">돌아가기</a></section>'))
            return
        if path not in ("/","/app","/diagnostic","/index.html"):
            self.reply(404,"Not found",mime="text/plain");return
        if not token:
            try: registered=bool(passkeys.read(session_key(),self.headers.get("Cookie")))
            except ValueError: registered=False
            self.reply(200,login_page(registered=registered));return
        try:
            query=parse_qs(urlsplit(self.path).query)
            view=query.get("view",["calendar"])[0]
            if view=="monthly":
                self.reply(303,location="/app");return
            if view=="archive":
                self.reply(200,archive_page());return
            if view=="accounts":
                self.reply(200,render_accounts(query.get("source",["all"])[0],refresh_csrf(token),month=query.get("month",[None])[0],selected=query.get("day",[None])[0],coin_view=query.get("coin_view",["calendar"])[0]));return
            requested=None if view=="holdings" else query.get("month",[None])[0]
            self.reply(200,render(snapshot(requested),query.get("month",[None])[0],query.get("day",[None])[0],query.get("view",["calendar"])[0],csrf=refresh_csrf(token)))
        except Exception:
            self.reply(503,shell('<section><p>조회 실패. 잠시 후 다시 조회하세요.</p><a href="/app">다시 조회</a></section>'))
    def do_POST(self):
        global LAST_LOGIN
        path=urlsplit(self.path).path.rstrip("/")
        if path.startswith("/passkey/"):
            try:
                if not passkeys.webauthn or self.headers.get("Origin")!=passkeys.ORIGIN: raise ValueError("origin")
                n=int(self.headers.get("Content-Length","0"))
                if not 0<n<=32768 or self.headers.get("Content-Type","").split(";")[0]!="application/json": raise ValueError("body")
                req=json.loads(self.rfile.read(n))
                if path=="/passkey/remove":
                    self.reply(200,'{"ok":true}',cookie=passkeys.cookie("",0),mime="application/json");return
                _,_,mode,step=path.split("/")
                key=session_key(); token=valid_session(self.headers.get("Cookie")); rec=passkeys.read(key,self.headers.get("Cookie"))
                binding=token if mode=="register" else (rec or {}).get("binding") if mode=="login" else None
                if not binding: raise ValueError("binding")
                if step=="begin":
                    self.reply(200,json.dumps(passkeys.begin(mode,key,binding,rec)),mime="application/json");return
                if step=="finish":
                    ticket=passkeys.finish(mode,key,binding,req["nonce"],req["credential"],rec)
                    cookies=[passkeys.cookie(ticket)]
                    if mode=="login":
                        cookies.append("tn_session="+create_session()+"; Max-Age="+str(SESSION_SECONDS)+"; Path=/; Secure; HttpOnly; SameSite=Strict")
                    self.reply(200,'{"ok":true}',cookie=cookies,mime="application/json");return
                raise ValueError("path")
            except Exception:
                self.reply(403,'{"ok":false}',mime="application/json");return
        if path=="/egress":
            token=valid_session(self.headers.get("Cookie"))
            if not token:
                self.reply(303,location="/");return
            try: n=int(self.headers.get("Content-Length","0"))
            except ValueError: n=0
            if not 0<n<=2048:
                self.reply(400,"Invalid request",mime="text/plain");return
            q=parse_qs(self.rfile.read(n).decode("utf-8",errors="replace"))
            if not valid_refresh_csrf(token,q.get("csrf",[""])[0]):
                self.reply(403,"Invalid request",mime="text/plain");return
            egress_probe();self.reply(303,location="/egress");return
        if path=="/refresh":
            token=valid_session(self.headers.get("Cookie"))
            if not token:
                self.reply(303,location="/");return
            # A session-bound CSRF token works even when privacy browsers send Origin: null.
            # Keep the existing Secure, HttpOnly, SameSite=Strict cookie.
            try: n=int(self.headers.get("Content-Length","0"))
            except ValueError: n=0
            if not 0<n<=2048:
                self.reply(400,"Invalid request",mime="text/plain");return
            query=parse_qs(self.rfile.read(n).decode("utf-8",errors="replace"))
            if not valid_refresh_csrf(token,query.get("csrf",[""])[0]):
                self.reply(403,shell('<section><h2>화면을 다시 열어 주세요</h2><p>이전 화면의 보안 인증이 만료되었습니다.</p><a class="btn" href="/app">TRADE NOTE 다시 열기</a></section>'));return
            try:
                if query.get("view",["calendar"])[0]=="accounts":
                    self.reply(200,render_accounts(query.get("source",["all"])[0],refresh_csrf(token),True,query.get("month",[None])[0],query.get("day",[None])[0],query.get("coin_view",["calendar"])[0]));return
                data,status=refresh_snapshot(None if query.get("view",["calendar"])[0]=="holdings" else query.get("month",[None])[0])
                self.reply(200,render(data,query.get("month",[None])[0],query.get("day",[None])[0],query.get("view",["calendar"])[0],status,csrf=refresh_csrf(token)))
            except Exception:
                self.reply(503,shell('<section><p>새로고침 실패. 다시 시도하세요.</p><a href="/app">돌아가기</a></section>'))
            return
        if path not in ("/login","/probe"):
            self.reply(404,"Not found");return
        try: n=int(self.headers.get("Content-Length","0"))
        except ValueError: n=0
        if not 0<n<=2048:
            self.reply(400,login_page("잘못된 요청"));return
        login=parse_qs(self.rfile.read(n).decode("utf-8",errors="replace"))
        p=login.get("password",[""])[0]
        remember=login.get("remember",[""])[0]=="1"
        expected=os.getenv("TRADE_NOTE_DIAG_KEY","")
        with SESSION_LOCK:
            now=time.monotonic()
            if LAST_LOGIN and now-LAST_LOGIN<2:
                self.reply(429,login_page("잠시 후 다시 시도하세요."));return
            LAST_LOGIN=now
        if len(expected)<24 or not hmac.compare_digest(p.encode(),expected.encode()):
            self.reply(403,login_page("비밀번호를 확인하세요."));return
        token=create_session(remember)
        ttl=REMEMBER_SECONDS if remember else SESSION_SECONDS
        location="/app"
        if passkeys.webauthn and login.get("enroll",[""])[0]=="1":
            try: passkeys.authorize_enrollment(token); location="/passkey/setup"
            except ValueError: pass
        self.reply(303,cookie="tn_session="+token+"; Max-Age="+str(ttl)+"; Path=/; Secure; HttpOnly; SameSite=Strict",location=location)

def test_order_history():
    global exchange_get
    original=exchange_get
    try:
        # Deterministic API fixture: one fill in the selected month.
        month=available_months()[-2]
        stamp=month+"-03T12:00:00+09:00"
        def mock(source,path,params=None,auth=False):
            assert source=="upbit" and path=="/v1/orders/closed" and auth
            return [dict(uuid="fixture",market="KRW-BTC",side="bid",executed_volume="1",created_at=stamp,paid_fee="10")]
        exchange_get=mock
        orders,ok,diag=recent_exchange_orders("upbit",month)
        assert len(orders)==1 and ok and diag["successes"]>0
        def fail(*args,**kwargs):
            raise HTTPError("https://api.upbit.com/v1/orders/closed",401,"",{},None)
        exchange_get=fail
        orders,ok,diag=recent_exchange_orders("upbit",month)
        assert not orders and not ok and diag["errors"]==["HTTP_401"]
    finally:
        exchange_get=original
    print("TRADE_NOTE_ORDER_SELFTEST OK "+VERSION,flush=True)

def startup_order_check():
    # One read-only current-month check on startup, no keys or account values in logs.
    if not os.getenv("UPBIT_ACCESS_KEY") or not os.getenv("UPBIT_SECRET_KEY"): return
    try:
        month=available_months()[-1]
        orders,ok,diagnostic=recent_exchange_orders("upbit",month)
        if not orders and ok:
            recent_exchange_orders("upbit",available_months()[-2])
    except Exception:
        print("TRADE_NOTE_ORDER_STARTUP_CHECK FAILED",flush=True)

def test_session_tokens():
    key=b"test-only-key"
    now=1800000000
    for ttl in (SESSION_SECONDS,REMEMBER_SECONDS):
        token=signed_session(key,ttl,now)
        assert verified_session_expiry(token,key,now)==now+ttl
        assert verified_session_expiry(token,key,now+ttl-1)==now+ttl
        assert verified_session_expiry(token,key,now+ttl) is None
        assert verified_session_expiry(token,key,now-1) is None
        assert verified_session_expiry(token,b"rotated-key",now) is None
        assert verified_session_expiry(token[:-1]+("1" if token[-1]!="1" else "0"),key,now) is None
        assert verified_session_expiry("invalid",key,now) is None
    print("TRADE_NOTE_SESSION_SELFTEST OK "+VERSION,flush=True)

def test_refresh_http():
    # Exercise the actual handler through its loopback HTTP listener; no secrets or payloads are logged.
    import http.client
    from urllib.parse import urlencode
    token=create_session()
    csrf=refresh_csrf(token)
    def post(value,origin,authenticated=True):
        headers={"Content-Type":"application/x-www-form-urlencoded","Origin":origin}
        if authenticated: headers["Cookie"]="tn_session="+token
        connection=http.client.HTTPConnection("127.0.0.1",int(os.getenv("PORT","10000")),timeout=60)
        try:
            connection.request("POST","/refresh",urlencode({"csrf":value,"view":"holdings"}),headers)
            response=connection.getresponse()
            body=response.read().decode("utf-8")
            return response.status,body
        finally:
            connection.close()
    try:
        # Validate the browser-style null Origin as well as a forged request.
        status,body=post(csrf,"null")
        assert status==200 and "보유 종목" in body and ('name="csrf" value="'+csrf+'"') in body
        assert post("bad","https://invalid.example")[0]==403
        assert post(csrf,"null",False)[0]==303
        return True
    finally:
        revoke_session(token)

def startup_check():
    try:
        deadline=dt.datetime.fromisoformat(os.getenv("TRADE_NOTE_DIAG_RUN_UNTIL",""))
        if not 0<(deadline-dt.datetime.now(dt.timezone.utc)).total_seconds()<=900: return
        marker="/tmp/tn-startup-"+str(int(deadline.timestamp()))
        fd=os.open(marker,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600);os.close(fd)
    except (OSError,ValueError,TypeError): return
    try:
        data,refresh_result=refresh_snapshot()
        assert refresh_result in ("fresh","cooldown","partial","stale")
        _,repeat_result=refresh_snapshot()
        assert repeat_result=="cooldown" or refresh_result=="stale"
        html=render(data,refresh_status=refresh_result)
        assert 'method="post" action="/refresh"' in html and "새로고침" in html
        assert "손익 달력" in html and "선택 날짜" in html
        assert "보유 종목" in render(data,view="holdings")
        assert "JSON 검증 파일 저장" in render(data,view="settings")
        assert "매도 성과 분석" in render(data,view="performance")
        assert "최근 12개월" in html and len(available_months())==12
        assert test_refresh_http()
        exported=json.loads(report_json(data))
        assert exported["counts"]["trades"]==len(data["trades"])
        assert "ticker" not in exported["trades"][0] if exported["trades"] else True
        print("TRADE_NOTE_APP_CHECK "+json.dumps({"version":VERSION,"ok":data["ok"],"trades":len(data["trades"]),"holdings":len(data["holdings"]),"profits":len(data["profits"]),"daily":len(data["daily"]),"render_ok":len(html)>1000,"refresh_form_ok":True,"refresh_http_null_origin_ok":True,"csrf_rejection_ok":True,"refresh_result":refresh_result,"refresh_repeat_result":repeat_result,"report_ok":exported["schema"]=="trade-note-diagnostic-2","report_daily_matches":sum(row["matches"] is True for row in exported["daily"]),"report_daily_differences":sum(row["matches"] is False for row in exported["daily"]),"all_item_rows":len(exported["all_profit_rows"]),"all_item_matches":sum(row["all_items_match"] is True for row in exported["daily"]),"all_item_differences":sum(row["all_items_match"] is False for row in exported["daily"]),"buy_fee_only_days":sum(row["non_sale_fee_only_match"] for row in exported["daily"])}),flush=True)
        # Verify each historical month separately; log only counts and completeness.
        for mon in reversed(available_months()[:-1]):
            try:
                historical=snapshot(mon)
                audit=diagnostic_report(historical)
                print("TRADE_NOTE_HISTORY_CHECK "+json.dumps({"month":mon,"ok":historical["ok"],"trades":len(historical["trades"]),"profit_rows":len(historical["profits"]),"daily_rows":len(historical["daily"]),"daily_mismatches":sum(r["all_items_match"] is False for r in audit["daily"]),"render_ok":mon in render(historical),"display_source":audit["display_summary"]["source"],"display_total_available":audit["display_summary"]["realized_pnl"] is not None,"display_coverage":audit["display_summary"]["trade_coverage_check"]}),flush=True)
            except Exception:
                print("TRADE_NOTE_HISTORY_CHECK "+json.dumps({"month":mon,"failed":True}),flush=True)
    except Exception:
        print("TRADE_NOTE_APP_CHECK FAILED",flush=True)

if __name__=="__main__":
    test_performance()
    test_exchange()
    test_session_tokens()
    test_order_history()
    server=ThreadingHTTPServer(("0.0.0.0",int(os.getenv("PORT","10000"))),Handler)
    threading.Thread(target=startup_check,daemon=True).start()
    threading.Thread(target=egress_probe,daemon=True).start()
    threading.Thread(target=startup_order_check,daemon=True).start()
    server.serve_forever()
