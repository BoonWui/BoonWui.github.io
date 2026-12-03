"""Build data/palm_notes.json for the Palm Daily Notes page (a daily palm-oil sales-note layout, free data only).

Fresh each weekday evening:
  - every listed BMD FCPO contract month (Sina Finance GlobalFutures, incl. open interest) -> contract table,
    total open interest, forward curve today vs a month ago
  - Dalian palm olein contract months (Sina, settlement prices) -> contract table, olein-minus-FCPO spread in CNY
  - global futures, dollar index and currencies (Yahoo Finance via yfinance)
Read from files other daily/weekly jobs already keep fresh:
  - data/bmd_fcpo.json (third-month history, soybean oil, FX) -> technicals, spread statistics
  - data/mpob_malaysia.csv (MPOB), data/cftc_managed_money.json (CFTC/ICE), data/import_margins.json,
    data/sea_daily_prices.csv (SEA of India physical prices)
The commentary is generated from the numbers by fixed rules; nothing is copied from any broker's report.
"""
import csv
import json
import math
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "palm_notes.json"          # plain copy: local only (git-ignored), never published
ENC = ROOT / "data" / "palm_notes.enc.json"      # what the website gets: AES-256-GCM, key from the password (PBKDF2-SHA256)
KDF_ITER = 310000


def encrypt(plain: bytes, password: str) -> dict:
    """Password-encrypt the notes for the page; the browser decrypts with WebCrypto using the same parameters."""
    import base64
    import os
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    salt, iv = os.urandom(16), os.urandom(12)
    key = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=KDF_ITER).derive(password.encode("utf-8"))
    ct = AESGCM(key).encrypt(iv, plain, None)
    b = lambda x: base64.b64encode(x).decode()
    return {"v": 1, "kdf": "PBKDF2-SHA256", "iter": KDF_ITER, "salt": b(salt), "iv": b(iv), "ct": b(ct)}
H = {"Referer": "https://finance.sina.com.cn/", "User-Agent": "Mozilla/5.0 (compatible; boonwui-research/1.0)"}
GLOBAL = "https://stock2.finance.sina.com.cn/futures/api/jsonp.php/var%20x=/GlobalFuturesService.getGlobalFuturesDailyKLine"
INNER = "https://stock2.finance.sina.com.cn/futures/api/jsonp.php/var%20x=/InnerFuturesNewService.getDailyKLine"
S = requests.Session()
S.headers.update(H)
MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def jsonp(url, symbol, tries=3):
    for k in range(tries):
        try:
            t = S.get(url, params={"symbol": symbol}, timeout=40).text
            m = re.search(r"\((\[.*\]|null)\)", t, re.S)
            return (json.loads(m.group(1)) or []) if m else []
        except Exception:
            time.sleep(6 * (k + 1))
    return []


def months(n, start=0):
    now = datetime.now(timezone.utc)
    y, m = now.year, now.month + start
    while m > 12:
        y, m = y + 1, m - 12
    out = []
    for _ in range(n):
        out.append((y, m))
        m += 1
        if m > 12:
            y, m = y + 1, 1
    return out


def label(y, m):
    return f"{MON[m - 1]}{y % 100:02d}"


# ---------------- BMD FCPO contract months ----------------
def fcpo_contracts():
    bench = jsonp(GLOBAL, "FCPO")
    rows, empty = [], []
    for y, m in months(26):
        sym = f"FCPO{y % 100:02d}{m:02d}"
        b = jsonp(GLOBAL, sym)
        time.sleep(1.5)
        if not b:
            empty.append((y, m))
        rows.append([(y, m), b])
    # Sina serves the benchmark third month as "FCPO" and leaves its own month code empty
    if bench:
        for i, ((y, m), b) in enumerate(rows[:5]):
            if not b and i >= 1:
                rows[i][1] = bench
                break
    out, vol_by_day, hist = [], {}, {}
    myt = datetime.now(timezone(timedelta(hours=8)))
    today = myt.strftime("%Y-%m-%d")
    for (y, m), b in rows:
        # only finished day sessions: Bursa's day session ends 18:00 Malaysia time
        b = [x for x in b if float(x.get("close") or 0) > 0 and not (x["date"] == today and myt.hour * 60 + myt.minute < 18 * 60 + 30)]
        if not b:
            continue
        last, prev = b[-1], (b[-2] if len(b) > 1 else None)
        c = float(last["close"]); pc = float(prev["close"]) if prev else None
        out.append({"m": label(y, m), "ym": f"{y}-{m:02d}", "d": last["date"], "o": round(float(last["open"])), "h": round(float(last["high"])),
                    "l": round(float(last["low"])), "c": round(c), "chg": round(c - pc) if pc else None,
                    "v": int(float(last.get("volume") or 0))})
        for x in b[-60:]:
            vol_by_day[x["date"]] = vol_by_day.get(x["date"], 0) + int(float(x.get("volume") or 0))
        hist[label(y, m)] = {x["date"]: round(float(x["close"])) for x in b[-45:]}
    last_day = max((r["d"] for r in out), default=None)
    out = [r for r in out if r["d"] == last_day]          # drop months that didn't trade on the latest day
    days = sorted(d for d in vol_by_day if d <= (last_day or ""))
    vol_hist = [[d, vol_by_day[d]] for d in days[-21:]]
    # forward curve a month ago: each listed month's close on the session nearest 30 days back
    ago = None
    if last_day:
        target = (datetime.fromisoformat(last_day) - timedelta(days=30)).strftime("%Y-%m-%d")
        cands = sorted({d for h in hist.values() for d in h if d <= target})
        ago = cands[-1] if cands else None
    curve = [{"m": r["m"], "now": r["c"], "ago": hist.get(r["m"], {}).get(ago)} for r in out]
    return {"date": last_day, "rows": out, "vol": vol_hist, "curve": curve, "curveAgo": ago}


# ---------------- Dalian palm olein ----------------
def dce_contracts():
    bars = {}
    now8 = datetime.now(timezone(timedelta(hours=8)))
    for y, m in months(13, 0):
        sym = f"P{y % 100:02d}{m:02d}"
        b = []
        for _ in range(2):   # Sina sometimes returns an empty or stale series; try once more
            b = [x for x in jsonp(INNER, sym) if float(x.get("c") or 0) > 0 and not (x["d"] == now8.strftime("%Y-%m-%d") and now8.hour < 15)]
            time.sleep(1.5)
            if len(b) >= 2:
                break
        if len(b) >= 2:
            bars[(y, m)] = b
    if not bars:
        return []
    # use the day the main contract (largest open interest) has reached; Sina updates months at different times
    main = max(bars.values(), key=lambda b: float(b[-1].get("p") or 0))
    day = main[-1]["d"]
    out = []
    for (y, m), b in bars.items():
        idx = [i for i, x in enumerate(b) if x["d"] <= day]
        if len(idx) < 2 or b[idx[-1]]["d"] != day:
            continue
        a, p = b[idx[-1]], b[idx[-2]]
        s, ps = float(a.get("s") or a["c"]), float(p.get("s") or p["c"])
        out.append({"m": label(y, m), "ym": f"{y}-{m:02d}", "d": a["d"], "o": round(float(a["o"])), "h": round(float(a["h"])), "l": round(float(a["l"])),
                    "s": round(s), "chg": round(s - ps), "v": int(float(a["v"])), "oi": int(float(a["p"])), "oichg": int(float(a["p"])) - int(float(p["p"]))})
    return out


GLOBALS = [  # (key, label, yahoo symbol, group)
    ("zl", "CBOT soybean oil (US¢/lb)", "ZL=F", "Futures"), ("zs", "CBOT soybeans (US¢/bu)", "ZS=F", "Futures"),
    ("cl", "NYMEX WTI crude (US$/bbl)", "CL=F", "Futures"), ("bz", "ICE Brent crude (US$/bbl)", "BZ=F", "Futures"),
    ("ho", "NYMEX heating oil (US$/gal)", "HO=F", "Futures"), ("gc", "COMEX gold (US$/oz)", "GC=F", "Futures"),
    ("dxy", "US dollar index", "DX-Y.NYB", "Indices"), ("spx", "S&P 500", "^GSPC", "Indices"),
    ("myr", "Malaysian ringgit (per US$)", "MYR=X", "Currencies"), ("idr", "Indonesian rupiah (per US$)", "IDR=X", "Currencies"),
    ("eur", "Euro (US$ per €)", "EURUSD=X", "Currencies"), ("cny", "Chinese yuan (per US$)", "CNY=X", "Currencies"),
    ("inr", "Indian rupee (per US$)", "INR=X", "Currencies"),
]


def globals_():
    import yfinance as yf
    out, series, raw = [], {}, {}
    for key, name, sym, grp in GLOBALS:
        try:
            h = yf.Ticker(sym).history(period="4y", auto_adjust=False)
        except Exception as e:
            print("yahoo failed", sym, e)
            continue
        raw[key] = h.dropna(subset=["Close"])
    # line everything up on the last finished US cash session (futures and FX keep trading in Asian hours)
    last_us = raw["spx"].index[-1].strftime("%Y-%m-%d") if "spx" in raw and len(raw["spx"]) else None
    for key, name, sym, grp in GLOBALS:
        if key not in raw:
            continue
        h = raw[key]
        if last_us:
            h = h[[d.strftime("%Y-%m-%d") <= last_us for d in h.index]]
        if len(h) < 3:
            continue
        c = h["Close"].clip(lower=h["Low"], upper=h["High"])   # Yahoo sometimes prints a close outside the day's range (bad tick)
        y0 = c[[d.year < c.index[-1].year for d in c.index]]
        base = float(y0.iloc[-1]) if len(y0) else None
        out.append({"k": key, "name": name, "grp": grp, "d": c.index[-1].strftime("%Y-%m-%d"), "c": round(float(c.iloc[-1]), 4),
                    "chg": round(float(c.iloc[-1] - c.iloc[-2]), 4), "ytd": round(float(c.iloc[-1] / base - 1), 4) if base else None})
        series[key] = {d.strftime("%Y-%m-%d"): float(v) for d, v in c.items()}
        if key == "myr":
            hh = h.iloc[-1]
            series["myr_bar"] = [float(hh["High"]), float(hh["Low"]), float(hh["Close"])]
    return out, series


# ---------------- technicals on the third month ----------------
def sma(x, n):
    return sum(x[-n:]) / n if len(x) >= n else None


def rsi(c, n=14):
    g = l = 0.0
    for i in range(1, n + 1):
        d = c[i] - c[i - 1]; g += max(d, 0); l += max(-d, 0)
    g /= n; l /= n
    for i in range(n + 1, len(c)):
        d = c[i] - c[i - 1]
        g = (g * (n - 1) + max(d, 0)) / n; l = (l * (n - 1) + max(-d, 0)) / n
    return 100 - 100 / (1 + g / l) if l else 100.0


def psar(h, l, step=0.02, mx=0.2):
    up, af, ep, sar = True, step, h[0], l[0]
    for i in range(1, len(h)):
        sar = sar + af * (ep - sar)
        if up:
            sar = min(sar, l[i - 1], l[i - 2] if i > 1 else l[i - 1])
            if l[i] < sar:
                up, sar, ep, af = False, ep, l[i], step
            elif h[i] > ep:
                ep, af = h[i], min(af + step, mx)
        else:
            sar = max(sar, h[i - 1], h[i - 2] if i > 1 else h[i - 1])
            if h[i] > sar:
                up, sar, ep, af = True, ep, h[i], step
            elif l[i] < ep:
                ep, af = l[i], min(af + step, mx)
    return sar, up


def adx(h, l, c, n=14):
    tr, pdm, ndm = [], [], []
    for i in range(1, len(c)):
        tr.append(max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1])))
        u, d = h[i] - h[i - 1], l[i - 1] - l[i]
        pdm.append(u if u > d and u > 0 else 0); ndm.append(d if d > u and d > 0 else 0)
    def wild(x):
        s = sum(x[:n]); out = [s]
        for v in x[n:]:
            s = s - s / n + v; out.append(s)
        return out
    atr, p, m = wild(tr), wild(pdm), wild(ndm)
    dx = [abs(pp - mm) / (pp + mm) * 100 if pp + mm else 0 for pp, mm in zip(p, m)]
    a = sum(dx[:n]) / n
    for v in dx[n:]:
        a = (a * (n - 1) + v) / n
    return a, p[-1] / atr[-1] * 100, m[-1] / atr[-1] * 100


def pivots(hi, lo, cl):
    p = (hi + lo + cl) / 3
    return {"p": p, "r1": 2 * p - lo, "s1": 2 * p - hi, "r2": p + (hi - lo), "s2": p - (hi - lo), "r3": hi + 2 * (p - lo), "s3": lo - 2 * (hi - p)}


def stats(vals):
    n = len(vals); m = sum(vals) / n; sd = math.sqrt(sum((v - m) ** 2 for v in vals) / (n - 1))
    return {"now": vals[-1], "mean": m, "hi": max(vals), "lo": min(vals), "sd": sd, "up2": m + 2 * sd, "dn2": m - 2 * sd, "n": n}


def corr(a, b):
    ra = [a[i] / a[i - 1] - 1 for i in range(1, len(a))]; rb = [b[i] / b[i - 1] - 1 for i in range(1, len(b))]
    ma, mb = sum(ra) / len(ra), sum(rb) / len(rb)
    cov = sum((x - ma) * (y - mb) for x, y in zip(ra, rb)); va = sum((x - ma) ** 2 for x in ra); vb = sum((y - mb) ** 2 for y in rb)
    return cov / math.sqrt(va * vb)


def technicals(fc, series, dce):
    bars = fc["bars"]
    d = [b[0] for b in bars]; o = [b[1] for b in bars]; h = [b[2] for b in bars]; l = [b[3] for b in bars]; c = [b[4] for b in bars]
    s50, s200, r = sma(c, 50), sma(c, 200), rsi(c[-300:])
    sar, sar_up = psar(h[-250:], l[-250:])
    a, pdi, ndi = adx(h[-300:], l[-300:], c[-300:])
    pv = pivots(h[-1], l[-1], c[-1])
    lo20, hi20 = min(l[-20:]), max(h[-20:])
    ind = {"date": d[-1], "close": c[-1], "chg": c[-1] - c[-2], "high": h[-1], "low": l[-1], "sma50": s50, "sma200": s200, "rsi": r,
           "sar": sar, "sarUp": sar_up, "adx": a, "pdi": pdi, "ndi": ndi, "piv": pv, "lo20": lo20, "hi20": hi20,
           "chart": [[d[i], o[i], h[i], l[i], c[i]] for i in range(max(0, len(d) - 130), len(d))],
           "sma50s": [sma(c[:i + 1], 50) for i in range(max(0, len(d) - 130), len(d))],
           "sma200s": [sma(c[:i + 1], 200) for i in range(max(0, len(d) - 130), len(d))]}
    # spread statistics (aligned on common dates)
    zl = series.get("zl", {}); myr = series.get("myr", {}); ho = series.get("ho", {}); cny = series.get("cny", {})
    if not zl:
        zl = {x[0]: x[1] for x in fc["extra"].get("soyoil", [])}
    if not myr:
        myr = {x[0]: x[1] for x in fc["extra"].get("usdmyr", [])}
    def ff(ser, day):  # last value on or before day
        if day in ser:
            return ser[day]
        ks = [k for k in ser if k <= day]
        return ser[max(ks)] if ks else None
    out = {"fcpo30": stats(c[-30:])}
    pobo, pogo, pc_fc, pc_zl, pc_ho = [], [], [], [], []
    for i in range(max(0, len(d) - 1000), len(d)):
        dd = d[i]; fx = ff(myr, dd); s = zl.get(dd); g = ho.get(dd)
        if fx and s:
            usd = c[i] / fx; zt = s * 22.0462
            pobo.append(usd - zt); pc_fc.append(usd); pc_zl.append(zt)
        if fx and g:
            pogo.append(c[i] / fx - g * 312.6); pc_ho.append(g)
    if len(pobo) > 30:
        out["pobo"] = stats(pobo); out["pobo"]["corr"] = corr(pc_fc, pc_zl); out["poboSeries"] = [round(v, 1) for v in pobo]
    if len(pogo) > 30:
        out["pogo"] = stats(pogo); out["pogoSeries"] = [round(v, 1) for v in pogo]
    # Dalian olein (third listed month, CNY) minus FCPO converted to CNY
    if dce and myr and cny:
        dmain = sorted(dce, key=lambda r: -r["oi"])[0]
        fx_c = ff(cny, dce[0]["d"]) / ff(myr, dce[0]["d"])
        out["dceSpreadNow"] = {"m": dmain["m"], "olein": dmain["s"], "fcpoCny": c[-1] * fx_c, "spread": dmain["s"] - c[-1] * fx_c}
    mb = series.get("myr_bar")
    ringgit = {"bar": mb, "piv": pivots(*mb)} if mb else None
    return ind, out, ringgit


# ---------------- other sources ----------------
def mpob():
    rows = list(csv.DictReader(open(ROOT / "data" / "mpob_malaysia.csv", encoding="utf-8")))
    def pick(r):
        x = {k: int(float(r[k])) for k in ("production_t", "imports_t", "exports_t", "domestic_t", "end_stocks_t")}
        x["month"] = r["month"]; x["sur"] = x["end_stocks_t"] / (x["exports_t"] + x["domestic_t"]) if x["exports_t"] + x["domestic_t"] else None
        return x
    last = rows[-1]; y, m = map(int, last["month"].split("-"))
    yago = next((r for r in rows if r["month"] == f"{y - 1}-{m:02d}"), None)
    return {"last": pick(last), "prev": pick(rows[-2]), "yago": pick(yago) if yago else None,
            "stocks": [[r["month"], int(float(r["end_stocks_t"]))] for r in rows[-25:]]}


def cftc():
    d = json.loads((ROOT / "data" / "cftc_managed_money.json").read_text(encoding="utf-8"))
    want = ["wti", "brent", "gasoil", "soy", "soymeal", "soyoil", "corn", "wheat"]
    out = []
    for m in d["markets"]:
        if m["id"] not in want or len(m["hist"]) < 2:
            continue
        a, b = m["hist"][-1], m["hist"][-2]
        net, pnet = a[1] - a[2], b[1] - b[2]
        out.append({"id": m["id"], "name": m["name"], "date": a[0], "oi": a[3], "netPctOi": net / a[3] if a[3] else None,
                    "ls": a[1] / a[2] if a[2] else None, "net": net, "chg": net - pnet, "chgPct": (net - pnet) / abs(pnet) if pnet else None})
    out.sort(key=lambda x: want.index(x["id"]))
    return {"asof": d.get("latest"), "rows": out}


def margins():
    d = json.loads((ROOT / "data" / "import_margins.json").read_text(encoding="utf-8"))
    return {"india": d["india"][-60:], "china": d["china"][-60:], "fi": d["fields_india"], "fc": d["fields_china"]}


def sea():
    rows = list(csv.DictReader(open(ROOT / "data" / "sea_daily_prices.csv", encoding="utf-8")))
    return {"last": rows[-1], "prev": rows[-2] if len(rows) > 1 else None}


# ---------------- cargo surveyors and production estimates ----------------
SURVEY_LOG = ROOT / "data" / "palm_surveys_log.json"
UA = {"User-Agent": "Mozilla/5.0 (compatible; boonwui-research/1.0)"}
MONTHS = {m.lower(): i + 1 for i, m in enumerate(["January", "February", "March", "April", "May", "June", "July", "August",
                                                  "September", "October", "November", "December"])}
WHO = [("AmSpec", r"amspec"), ("ITS", r"intertek|\bITS\b"), ("SGS", r"\bSGS\b"), ("Cargo Surveying", r"cargo surveying"),
       ("SPPOMA", r"sppoma|southern peninsular"), ("MPOA", r"\bMPOA\b|palm oil association")]


def _who(s):
    for n, rx in WHO:
        if re.search(rx, s, re.I):
            return n
    return None


def _yr(mon, ref):
    """Year for a month name, given the publish date `ref` (a December survey read in January belongs to last year)."""
    m = MONTHS[mon.lower()]
    return ref.year - 1 if m > ref.month + 1 else ref.year


def _flashes():
    """AmSpec / ITS tonnage flashes from Longbridge's public news sitemap (last ~2 days), e.g.
    'AMSPEC AGRI: Malaysia's palm oil exports from November 1 to 20 are estimated at 973,805 metric tons, compared to 1,084,928 ...'"""
    import html as H_
    out = []
    for i in (1, 2, 3):
        try:
            s = S.get(f"https://longbridge.com/sitemaps/en/news/sitemap-{i}.xml", headers=UA, timeout=40).text
        except Exception as e:
            print("sitemap failed", i, e.__class__.__name__)
            continue
        for u, d, t in re.findall(r"<loc>([^<]+)</loc>.*?<news:publication_date>([^<]+)</news:publication_date>\s*<news:title>([^<]*)</news:title>", s, re.S):
            t = H_.unescape(t)
            if not (re.search(r"palm oil", t, re.I) and re.search(r"export", t, re.I) and _who(t)):
                continue
            try:
                body = H_.unescape(S.get(u, headers=UA, timeout=30).text)
            except Exception:
                continue
            m = re.search(r"exports? (?:from|for|during) (\w+) (\d{1,2})(?: to |\s*[-–]\s*)(\d{1,2}) (?:are|is|were|was) (?:estimated )?(?:at )?([\d,]+) (?:metric )?tons?,? compared (?:to|with) ([\d,]+)", body, re.I)
            if not m or m.group(1).lower() not in MONTHS:
                continue
            pub = datetime.fromisoformat(d)
            y, mo = _yr(m.group(1), pub), MONTHS[m.group(1).lower()]
            a, b = int(m.group(4).replace(",", "")), int(m.group(5).replace(",", ""))
            out.append({"who": _who(t), "kind": "exports", "ym": f"{y}-{mo:02d}", "d0": int(m.group(2)), "d1": int(m.group(3)),
                        "t": a, "prev": b, "chg": round(a / b - 1, 4) if b else None, "pub": d[:10], "src": "Longbridge", "url": u})
    return out


def _reports():
    """Percent changes quoted in Commodity Board's daily palm reports (its public RSS feed and article pages), e.g.
    'AmSpec Agri Malaysia estimates ... shipments during 1–25 November down about 9.3% ... Intertek ... around 4%'."""
    import xml.etree.ElementTree as ET
    import email.utils
    out = []
    try:
        root = ET.fromstring(S.get("https://commodity-board.com/feed/", headers=UA, timeout=30).content)
    except Exception as e:
        print("commodity-board feed failed", e.__class__.__name__)
        return out
    for it in list(root.iter("item"))[:40]:
        title, link = it.findtext("title") or "", it.findtext("link") or ""
        if not re.search(r"palm", title, re.I):
            continue
        try:
            pub = email.utils.parsedate_to_datetime(it.findtext("pubDate"))
            txt = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", S.get(link, headers=UA, timeout=30).text)).replace("‑", "-")
        except Exception:
            continue
        for sent in re.split(r"(?<=[a-z%)])\.\s+(?=[A-Z])", txt):
            if not re.search(r"export|shipment|production|output", sent, re.I):
                continue
            per = re.search(r"(\d{1,2})\s*[-–]\s*(\d{1,2}) (January|February|March|April|May|June|July|August|September|October|November|December)", sent)
            if not per:
                continue
            kind = "exports" if re.search(r"export|shipment", sent, re.I) else "production"
            pcts = [(m.start(), float(m.group(1))) for m in re.finditer(r"(\d+(?:\.\d+)?)\s*%", sent)]
            names = [(m.start(), n) for n, rx in WHO for m in [re.search(rx, sent, re.I)] if m]
            used = set()
            for pos, n in sorted(names):   # pair each surveyor with the nearest unused percent
                cand = sorted((abs(pp - pos), i) for i, (pp, _) in enumerate(pcts) if i not in used)
                if not cand:
                    break
                i = cand[0][1]; used.add(i)
                pp, pct = pcts[i]
                before = sent[max(0, pp - 70):pp]
                down = re.search(r"down|fell|fall|decrease|decline|drop|lower|slump|negative", before, re.I)
                up = re.search(r"up|rose|rise|increase|gain|higher|jump", before, re.I)
                if not down and not up:   # no direction next to the number: use the sentence's
                    down = re.search(r"down|fell|decline|drop|lower|slowdown|negative", sent, re.I)
                y, mo = _yr(per.group(3), pub), MONTHS[per.group(3).lower()]
                out.append({"who": n, "kind": kind, "ym": f"{y}-{mo:02d}", "d0": int(per.group(1)), "d1": int(per.group(2)),
                            "chg": round((-pct if down and not (up and up.end() > down.end()) else pct) / 100, 4),
                            "pub": pub.strftime("%Y-%m-%d"), "src": "Commodity Board", "url": link})
    return out


def surveys():
    log = json.loads(SURVEY_LOG.read_text(encoding="utf-8")) if SURVEY_LOG.exists() else []
    have = {(r["who"], r["kind"], r["ym"], r["d0"], r["d1"]): r for r in log}
    for r in _flashes() + _reports():
        k = (r["who"], r["kind"], r["ym"], r["d0"], r["d1"])
        if k not in have:
            have[k] = r
        elif r.get("t") and not have[k].get("t"):   # a tonnage flash beats a percent-only mention
            have[k].update(r)
    # a reading cannot be published before its period ends (catches a month misread from the article text)
    have = {k: r for k, r in have.items() if f'{r["ym"]}-{r["d1"]:02d}' <= r["pub"]}
    log = sorted(have.values(), key=lambda r: (r["ym"], r["d1"], r["kind"], r["who"]))[-120:]
    SURVEY_LOG.write_text(json.dumps(log, indent=0, ensure_ascii=False), encoding="utf-8")
    return log[-24:]


# ---------------- weather, El Nino, Indonesia levy ----------------
def weather():
    try:
        w = json.loads((ROOT / "weather-monitor" / "data.json").read_text(encoding="utf-8"))
        oni = json.loads((ROOT / "palm-oil-monitor" / "data.json").read_text(encoding="utf-8"))["oni"]
    except Exception as e:
        print("weather failed", e)
        return None
    rows = []
    for r in w["regions"]:
        rec = r["recent"][-30:]
        tot = sum(v for _, v in rec)
        # normal for the same 30 days: daily normal of each month x days
        norm = 0.0
        for d, _ in rec:
            y, m, _d = map(int, d.split("-"))
            dim = (datetime(y + (m == 12), m % 12 + 1, 1) - datetime(y, m, 1)).days
            norm += r["normal"][m - 1] / dim
        fc = r.get("forecast") or []
        ftot = sum(v for _, v in fc)
        fnorm = sum(r["normal"][int(d[5:7]) - 1] / 30.4 for d, _ in fc)
        rows.append({"name": r["name"], "country": r["country"], "rain30": round(tot), "norm30": round(norm),
                     "pct30": round(tot / norm, 3) if norm else None, "fc": round(ftot), "fcNorm": round(fnorm),
                     "fcDays": len(fc), "to": rec[-1][0] if rec else None})
    last = oni[-1]
    phase = "El Niño" if last["anom"] >= 0.5 else "La Niña" if last["anom"] <= -0.5 else "neutral"
    return {"rows": rows, "oni": {"season": last["season"], "year": last["year"], "anom": last["anom"], "phase": phase,
                                   "hist": [[o["season"] + " " + str(o["year"]), o["anom"]] for o in oni[-12:]]},
            "built": w.get("built"), "source": w.get("source")}


def indonesia():
    try:
        h = (ROOT / "indonesia-export-tax" / "index.html").read_text(encoding="utf-8")
    except Exception:
        return None
    m = re.search(r"var HIST = \{([^}]*)\}", h)
    cpo = re.search(r"k: 'CPO'[^}]*levy: ([\d.]+), duty: \[([^\]]*)\]", h)
    if not m or not cpo:
        return None
    hist = sorted((k, float(v)) for k, v in re.findall(r"'(\d{4}-\d{2})': ([\d.]+)", m.group(1)))
    levy, duty = float(cpo.group(1)), [float(x) for x in cpo.group(2).split(",")]
    def br(p): return 1 if p <= 680 else min(17, math.ceil((p - 680) / 50) + 1)
    out = []
    for k, p in hist[-6:]:
        b = br(p); lv = p * levy / 100; du = duty[b - 1]
        out.append({"m": k, "ref": p, "bracket": b, "levy": round(lv, 1), "duty": du, "total": round(lv + du, 1)})
    return {"rows": out, "levyPct": levy}


def movers(fcpo, dce, glob, tech):
    """Biggest day moves among the main palm drivers, scaled by their usual daily move."""
    m = []
    if tech and tech.get("chg") is not None and tech.get("close"):
        m.append(("FCPO 3rd month", tech["chg"] / (tech["close"] - tech["chg"]), 0.015, tech["chg"], "RM"))
    bench = max(dce, key=lambda r: r.get("v") or 0) if dce else None
    if bench and bench.get("s"):
        m.append(("Dalian olein " + bench["m"], bench["chg"] / (bench["s"] - bench["chg"]), 0.015, bench["chg"], "yuan"))
    usual = {"zl": 0.017, "zs": 0.011, "bz": 0.02, "cl": 0.022, "ho": 0.022, "myr": 0.004, "idr": 0.004, "inr": 0.003}  # palm drivers only
    for g in glob:
        if g["k"] in usual and g.get("c") and g.get("chg") is not None and g["c"] - g["chg"]:
            m.append((g["name"], g["chg"] / (g["c"] - g["chg"]), usual[g["k"]], g["chg"], ""))
    first, rest = m[:1], sorted(m[1:], key=lambda x: abs(x[1]) / x[2], reverse=True)   # FCPO always first
    return [{"name": n, "pct": round(p, 4), "z": round(p / u, 2), "chg": c} for n, p, u, c, _ in (first + rest)[:4]]


# ---------------- Indonesia CPO reference price: official log and forecast ----------------
REF_LOG = ROOT / "data" / "indonesia_ref_log.json"
REF_FC = ROOT / "data" / "indonesia_ref_forecast.json"
CPO_LEVY = 12.5
CPO_DUTY = [0, 3, 18, 33, 52, 74, 124, 148, 178, 201, 220, 240, 250, 260, 270, 280, 288]  # by bracket 1-17, PMK 38/2024 + 68/2025


def bracket(p):
    return 1 if p <= 680 else min(17, math.ceil((p - 680) / 50) + 1)


def bracket_range(b):
    if b == 1:
        return (0, 680)
    lo = 680 + 50 * (b - 2)
    return (lo + 1, lo + 50) if b < 17 else (1431, 99999)


def _ncdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def ref_official():
    """Official monthly CPO reference prices: the export-tax page's table plus any new month found in headlines
    (e.g. 'Indonesia Cuts November 2026 CPO Reference Price 6.07% to US$978.90/MT')."""
    log = json.loads(REF_LOG.read_text(encoding="utf-8")) if REF_LOG.exists() else {}
    try:
        h = (ROOT / "indonesia-export-tax" / "index.html").read_text(encoding="utf-8")
        m = re.search(r"var HIST = \{([^}]*)\}", h)
        for k, v in re.findall(r"'(\d{4}-\d{2})': ([\d.]+)", m.group(1)):
            log.setdefault(k, {"ref": float(v), "src": "export tax page"})
    except Exception as e:
        print("export tax page unreadable", e)
    import xml.etree.ElementTree as ET
    for url in ("https://www.palmoilmagazine.com/feed", "https://commodity-board.com/feed/"):
        try:
            root = ET.fromstring(S.get(url, headers=UA, timeout=30).content)
        except Exception:
            continue
        for it in root.iter("item"):
            t = it.findtext("title") or ""
            m = re.search(r"(January|February|March|April|May|June|July|August|September|October|November|December)\s+(20\d\d)\s+CPO Reference Price.*?US\$\s?([\d,]+(?:\.\d+)?)", t, re.I)
            if m:
                k = f"{m.group(2)}-{MONTHS[m.group(1).lower()]:02d}"
                if k not in log:
                    log[k] = {"ref": float(m.group(3).replace(",", "")), "src": "headline", "url": it.findtext("link")}
                    print("new official reference price", k, log[k]["ref"])
    REF_LOG.write_text(json.dumps(log, indent=0, sort_keys=True), encoding="utf-8")
    return {k: v["ref"] for k, v in sorted(log.items())}


def _window(ym):
    """Reference window for month `ym`: the 20th two months before to the 19th of the month before."""
    y, m = map(int, ym.split("-"))
    def back(y, m, n):
        m -= n
        while m < 1:
            m += 12; y -= 1
        return y, m
    a, b = back(y, m, 2), back(y, m, 1)
    return f"{a[0]}-{a[1]:02d}-20", f"{b[0]}-{b[1]:02d}-19"


def _next(ym, n=1):
    y, m = map(int, ym.split("-"))
    m += n
    while m > 12:
        m -= 12; y += 1
    return f"{y}-{m:02d}"


def ref_forecast(fc, series):
    """Estimate the next reference prices from FCPO third month in US$ x the recent official/FCPO ratio."""
    off = ref_official()
    bars = {b[0]: b[4] for b in fc["bars"]}
    fx = series.get("myr") or {}
    fxd = sorted(fx)
    def usd(day):
        ks = [k for k in fxd if k <= day]
        return bars[day] / fx[ks[-1]] if ks and day in bars else None
    days = sorted(bars)
    def avg(a, b):
        v = [usd(d) for d in days if a <= d <= b]
        v = [x for x in v if x]
        return (sum(v) / len(v), len(v)) if v else (None, 0)
    hist = []
    for ym, ref in off.items():
        a, b = _window(ym)
        if a < days[0] or b > days[-1]:
            continue
        av, n = avg(a, b)
        if av and n >= 12:
            hist.append({"m": ym, "from": a, "to": b, "fcpoUsd": round(av, 1), "ref": ref, "ratio": round(ref / av, 4)})
    hist = hist[-6:]
    rs = [h["ratio"] for h in hist]
    rm = sum(rs) / len(rs)
    rsd = math.sqrt(sum((r - rm) ** 2 for r in rs) / (len(rs) - 1)) if len(rs) > 2 else 0.02
    # daily volatility of FCPO in US$ (last 60 days)
    u = [usd(d) for d in days[-61:]]
    u = [x for x in u if x]
    rets = [math.log(u[i] / u[i - 1]) for i in range(1, len(u))]
    dvol = math.sqrt(sum(r * r for r in rets) / len(rets)) if rets else 0.015
    last_day, last_usd = days[-1], usd(days[-1])
    out = []
    ym = _next(max(off))
    for _ in range(2):
        a, b = _window(ym)
        if a > last_day:      # window not started yet
            break
        done = [usd(d) for d in days if a <= d <= b and usd(d)]
        # trading days left in the window (weekdays after the last bar)
        cur, rem = datetime.strptime(last_day, "%Y-%m-%d") + timedelta(days=1), 0
        end = datetime.strptime(b, "%Y-%m-%d")
        while cur <= end:
            rem += cur.weekday() < 5; cur += timedelta(days=1)
        N = len(done) + rem
        fav = (sum(done) + last_usd * rem) / N if N else None
        # spread of the window average if FCPO keeps moving like a random walk for the remaining days
        fsd = last_usd * dvol * math.sqrt(sum((rem - j) ** 2 for j in range(rem))) / N if rem else 0.0
        est = fav * rm
        sd = math.sqrt((fav * rsd) ** 2 + (rm * fsd) ** 2)
        b0 = bracket(est)
        probs = []
        for bk in range(max(1, b0 - 2), min(17, b0 + 2) + 1):
            lo, hi = bracket_range(bk)
            p = _ncdf((hi + 0.5 - est) / sd) - _ncdf((lo - 0.5 - est) / sd) if sd else float(bk == b0)
            if p >= 0.02:
                lv = est * CPO_LEVY / 100
                probs.append({"bracket": bk, "lo": lo, "hi": hi, "p": round(p, 3), "duty": CPO_DUTY[bk - 1],
                              "total": round(min(max(est, lo), hi) * CPO_LEVY / 100 + CPO_DUTY[bk - 1], 1)})
        levy = est * CPO_LEVY / 100
        out.append({"m": ym, "from": a, "to": b, "daysDone": len(done), "daysLeft": rem, "fcpoUsdSoFar": round(sum(done) / len(done), 1) if done else None,
                    "fcpoUsdAssumed": round(last_usd, 1), "fcpoUsdWindow": round(fav, 1), "est": round(est, 1),
                    "lo": round(est - sd, 1), "hi": round(est + sd, 1), "bracket": b0, "levy": round(levy, 1), "duty": CPO_DUTY[b0 - 1],
                    "total": round(levy + CPO_DUTY[b0 - 1], 1), "probs": probs})
        ym = _next(ym)
    res = {"updated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "asOf": last_day, "levyPct": CPO_LEVY, "duty": CPO_DUTY,
           "official": [{"m": k, "ref": v} for k, v in off.items()][-8:], "fit": {"ratioMean": round(rm, 4), "ratioSd": round(rsd, 4), "months": hist},
           "forecast": out}
    REF_FC.write_text(json.dumps(res, indent=1), encoding="utf-8")
    return res


# ---------------- rule-based commentary ----------------
def commentary(ind, spreads, fc_rows, mp):
    c, s50, s200 = ind["close"], ind["sma50"], ind["sma200"]
    trend = "above both" if c > max(s50, s200) else "below both" if c < min(s50, s200) else "between"
    bias = "upside" if c > s50 and ind["sarUp"] else "downside" if c < s50 and not ind["sarUp"] else "mixed"
    pv = ind["piv"]
    res = sorted(v for v in [pv["r1"], pv["r2"], ind["hi20"], s50, s200, ind["sar"] if not ind["sarUp"] else None] if v and v > c)
    sup = sorted((v for v in [pv["s1"], pv["s2"], ind["lo20"], s50 if s50 < c else None, s200 if s200 < c else None, ind["sar"] if ind["sarUp"] else None] if v and v < c), reverse=True)
    t = [f"The FCPO third month {'gained' if ind['chg'] > 0 else 'lost' if ind['chg'] < 0 else 'was unchanged at'} {abs(ind['chg']):.0f} points to {c:,.0f} "
         f"(range {ind['low']:,.0f}–{ind['high']:,.0f}). It trades {trend} its 50-day ({s50:,.0f}) and 200-day ({s200:,.0f}) averages, "
         f"RSI is {ind['rsi']:.0f} ({'overbought' if ind['rsi'] > 70 else 'oversold' if ind['rsi'] < 30 else 'neutral'}) and the Parabolic SAR at {ind['sar']:,.0f} is "
         f"{'below price (bullish)' if ind['sarUp'] else 'above price (bearish)'}; ADX {ind['adx']:.0f} says the trend is {'strong' if ind['adx'] > 25 else 'weak'}."]
    if res and sup:
        t.append(f"Near-term bias: {bias}. Resistance at {', '.join(f'{v:,.0f}' for v in res[:3])}; support at {', '.join(f'{v:,.0f}' for v in sup[:3])}. "
                 f"A close above {res[0]:,.0f} opens {res[1] if len(res) > 1 else res[0] * 1.02:,.0f}; a close below {sup[0]:,.0f} points to {sup[1] if len(sup) > 1 else sup[0] * 0.98:,.0f}.")
    sp = []
    if "pobo" in spreads:
        z = (spreads["pobo"]["now"] - spreads["pobo"]["mean"]) / spreads["pobo"]["sd"]
        sp.append(f"palm is US${abs(spreads['pobo']['now']):,.0f}/t {'below' if spreads['pobo']['now'] < 0 else 'above'} soybean oil ({z:+.1f} SD vs its 1000-day mean)")
    if mp:
        l = mp["last"]; sp.append(f"MPOB {l['month']} stocks {l['end_stocks_t'] / 1e6:.2f} Mt, stock-to-usage {l['sur']:.2f} months")
    if sp:
        t.append("Context: " + "; ".join(sp) + ".")
    curve = [r["c"] for r in fc_rows[:8]]
    if len(curve) >= 4:
        shape = "backwardation (nearby above deferred)" if curve[1] > curve[-1] else "contango (deferred above nearby)"
        t.append(f"The curve to {fc_rows[min(7, len(fc_rows) - 1)]['m']} is in {shape}.")
    return t


# ---------------- news headlines (publishers' own RSS feeds: title, source, link only) ----------------
FEEDS = [
    ("Bernama", "https://www.bernama.com/en/rssfeed.php"), ("Malay Mail", "https://www.malaymail.com/feed/rss/money"),
    ("New Straits Times", "https://www.nst.com.my/feed"), ("Business Today", "https://www.businesstoday.com.my/feed/"),
    ("Free Malaysia Today", "https://www.freemalaysiatoday.com/category/business/feed/"),
    ("Investing.com", "https://www.investing.com/rss/news_11.rss"), ("Investing.com", "https://www.investing.com/rss/news_25.rss"),
    ("CNBC", "https://www.cnbc.com/id/20910258/device/rss/rss.html"), ("CNBC", "https://www.cnbc.com/id/10000664/device/rss/rss.html"),
    ("MarketWatch", "https://feeds.marketwatch.com/marketwatch/marketpulse/"), ("FXStreet", "https://www.fxstreet.com/rss/news"),
    ("Palm Oil Magazine", "https://www.palmoilmagazine.com/feed"), ("The Malaysian Reserve", "https://themalaysianreserve.com/feed/"),
    ("The Sun", "https://thesun.my/rss/business"), ("The Hindu BusinessLine", "https://www.thehindubusinessline.com/economy/agri-business/feeder/default.rss"),
    ("Economic Times", "https://economictimes.indiatimes.com/news/economy/agriculture/rssfeeds/1202099874.cms"),
    ("Business Recorder", "https://www.brecorder.com/feeds/markets"), ("Commodity Board", "https://commodity-board.com/feed/"),
    ("World-Grain", "https://www.world-grain.com/rss/articles"), ("Hellenic Shipping News", "https://www.hellenicshippingnews.com/feed/"),
]
NEWS_HOURS = {"palm": 72}   # palm news is sparser: look back three days; others 36 hours
TOPICS = [  # first match wins
    ("palm", "Palm and edible oils", r"\bpalm|\bcpo\b|edible oil|cooking oil|cold-pressed|mustard oil|groundnut oil|olive oil|vegetable oil|veg oil|\bffb\b|soy ?oil|soybean oil|sunflower oil|rapeseed|canola|oilseed|biodiesel|\bb40\b|\bb50\b|mpob|mpoc|gapki|plantation|oleochem|lard|tallow"),
    ("energy", "Crude oil and energy", r"crude|brent|\bwti\b|opec|oil price|barrel|gasoil|diesel|refiner|natural gas|\blng\b|oil (?:output|supply|demand|market|futures|prices?)"),
    ("comm", "Grains and commodities", r"commodit|soybean|\bsoy\b|\bcorn\b|wheat|grain|\bgold\b|silver|copper|\bcrb\b|fertili|sugar|cocoa|coffee|rubber|el ni|la ni|weather"),
    ("macro", "Stocks and markets", r"stocks?\b|s&p|wall street|nasdaq|\bdow\b|\bfed\b|federal reserve|dollar|ringgit|bursa|klci|inflation|treasury|yields?\b|rate (?:cut|hike)|tariff|ecb|yuan|rupiah|rupee"),
]


def news():
    import email.utils
    import html as H_
    import xml.etree.ElementTree as ET
    now = datetime.now(timezone.utc)
    seen, out = set(), {k: [] for k, _, _ in TOPICS}
    for src, url in FEEDS:
        try:
            r = requests.get(url, headers={"User-Agent": "Mozilla/5.0 (compatible; boonwui-research/1.0)"}, timeout=25)
            root = ET.fromstring(r.content)
        except Exception as e:
            print("feed failed", src, url, e.__class__.__name__)
            continue
        for it in root.iter("item"):
            title = H_.unescape((it.findtext("title") or "").strip())
            link = (it.findtext("link") or "").strip()
            pub = it.findtext("pubDate") or it.findtext("{http://purl.org/dc/elements/1.1/}date") or ""
            try:
                t = email.utils.parsedate_to_datetime(pub) if "," in pub else datetime.fromisoformat(pub.replace("Z", "+00:00"))
                if t.tzinfo is None:
                    t = t.replace(tzinfo=timezone.utc)
            except Exception:
                continue
            if not title or not link.startswith("http") or now - t > timedelta(hours=max(NEWS_HOURS.values())):
                continue
            key = re.sub(r"[^a-z0-9]", "", title.lower())[:70]
            if key in seen:
                continue
            for k, _, rx in TOPICS:
                if re.search(rx, title, re.I):
                    if now - t > timedelta(hours=NEWS_HOURS.get(k, 36)):
                        break
                    seen.add(key)
                    out[k].append({"t": title, "src": src, "url": link, "at": t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%MZ")})
                    break
    for k in out:
        out[k] = sorted(out[k], key=lambda x: x["at"], reverse=True)[:8]
    return {"topics": [{"k": k, "name": n, "items": out[k]} for k, n, _ in TOPICS], "feeds": sorted({s for s, _ in FEEDS})}


def recap(glob):
    g = {x["k"]: x for x in glob}
    def mv(k):
        x = g.get(k)
        if not x: return None
        prev = x["c"] - x["chg"]
        return x, (x["chg"] / prev if prev else 0)
    out = []
    a, b = mv("spx"), mv("dxy")
    if a:
        s = f"The S&P 500 {'rose' if a[1] > 0 else 'fell' if a[1] < 0 else 'was flat'} {abs(a[1]) * 100:.2f}% to {a[0]['c']:,.2f} ({a[0]['ytd'] * 100:+.1f}% this year)"
        if b: s += f", while the dollar index {'firmed' if b[1] > 0 else 'eased'} {abs(b[1]) * 100:.2f}% to {b[0]['c']:.2f}"
        out.append(s + ".")
    a, b = mv("bz"), mv("cl")
    if a and b:
        out.append(f"Oil: Brent {'gained' if a[1] > 0 else 'lost'} {abs(a[0]['chg']):.2f} ({a[1] * 100:+.2f}%) to US${a[0]['c']:.2f} a barrel and WTI {'gained' if b[1] > 0 else 'lost'} {abs(b[0]['chg']):.2f} to US${b[0]['c']:.2f}; heating oil, the gasoil proxy, {'rose' if (mv('ho') or (0, 0))[1] > 0 else 'fell'} {abs((mv('ho') or (0, 0))[1]) * 100:.2f}%.")
    a, b = mv("zl"), mv("zs")
    if a and b:
        out.append(f"CBOT soybean oil {'rose' if a[1] > 0 else 'fell'} {abs(a[0]['chg']):.2f} cents to {a[0]['c']:.2f} US¢/lb ({a[0]['ytd'] * 100:+.1f}% this year) and soybeans {'rose' if b[1] > 0 else 'fell'} {abs(b[0]['chg']):.2f} cents to {b[0]['c']:,.2f}.")
    a, b, c = mv("gc"), mv("myr"), mv("idr")
    if a:
        s = f"Gold {'rose' if a[1] > 0 else 'fell'} {abs(a[1]) * 100:.2f}% to US${a[0]['c']:,.0f}"
        if b: s += f"; the ringgit {'weakened' if b[1] > 0 else 'strengthened'} to {b[0]['c']:.4f} per US dollar"
        if c: s += f" and the rupiah {'weakened' if c[1] > 0 else 'strengthened'} to {c[0]['c']:,.0f}"
        out.append(s + ".")
    return out



# ---------------- Palm oil monitor: estimate for the month not yet published ----------------
MONTH_EST = ROOT / "data" / "palm_month_estimate.json"


def month_estimate(fc, series):
    """Early read on the first month the monthly sources (World Bank, MPOB) have not published yet.
    Uses FCPO third month (daily), the ringgit, AmSpec/ITS export flashes and the MPOB nowcast. Written to a public file
    that palm-oil-monitor shows until the official numbers arrive."""
    mon = json.loads((ROOT / "palm-oil-monitor" / "data.json").read_text(encoding="utf-8"))
    wb = {r["month"]: r for r in mon["prices"]}
    mp = {r["month"]: r for r in mon["mpob"]}
    target = _next(max(mp))                     # first month MPOB has not published
    y, m = map(int, target.split("-"))
    prev = f"{y - 1}-12" if m == 1 else f"{y}-{m - 1:02d}"
    fx = series.get("myr") or {}
    fxd = sorted(fx)

    def usd(d, c):
        ks = [k for k in fxd if k <= d]
        return c / fx[ks[-1]] if ks else None

    by_m = {}
    for b in fc["bars"]:
        u = usd(b[0], b[4])
        if u:
            by_m.setdefault(b[0][:7], []).append((b[0], b[4], u))

    def avg(ym, i):
        v = [x[i] for x in by_m.get(ym, [])]
        return sum(v) / len(v) if v else None

    # World Bank palm (CIF Rotterdam) for the target month: last published month x FCPO's US$ change.
    # Error band from the same rule applied to every past month we can check.
    errs = []
    for k in sorted(wb):
        ky, km = map(int, k.split("-"))
        kp = f"{ky - 1}-12" if km == 1 else f"{ky}-{km - 1:02d}"
        if kp in wb and avg(k, 2) and avg(kp, 2) and wb[kp].get("palm") and wb[k].get("palm"):
            errs.append(math.log(wb[k]["palm"] / (wb[kp]["palm"] * avg(k, 2) / avg(kp, 2))))
    errs = errs[-36:]
    rmse = math.sqrt(sum(e * e for e in errs) / len(errs)) if errs else None
    wb_last = max(k for k in wb if wb[k].get("palm"))
    out = {"updated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "month": target, "prevMonth": prev}
    days = by_m.get(target, [])
    if days and avg(prev, 2):
        out["fcpo"] = {"days": len(days), "from": days[0][0], "to": days[-1][0], "myr": round(avg(target, 1)), "usd": round(avg(target, 2), 1),
                       "prevMyr": round(avg(prev, 1)), "prevUsd": round(avg(prev, 2), 1), "last": days[-1][1]}
        if wb_last == prev:
            est = wb[prev]["palm"] * avg(target, 2) / avg(prev, 2)
            out["wbPalm"] = {"est": round(est), "lo": round(est * math.exp(-1.28 * rmse)), "hi": round(est * math.exp(1.28 * rmse)),
                             "prev": wb[prev]["palm"], "checkedMonths": len(errs), "errPct": round(rmse * 100, 1)}
    # export flashes for the target month: the latest AmSpec and ITS reading
    try:
        sv = json.loads((ROOT / "data" / "palm_surveys_log.json").read_text(encoding="utf-8"))
    except Exception:
        sv = []
    fl = []
    for who in ("ITS", "AmSpec"):
        r = [s for s in sv if s.get("who") == who and s.get("ym") == target and s.get("kind") == "exports" and s.get("chg") is not None]
        if r:
            r = max(r, key=lambda s: (s["d1"], s.get("pub", "")))
            fl.append({"who": who, "d1": r["d1"], "chg": r["chg"], "t": r.get("t"), "pub": r.get("pub"), "url": r.get("url")})
    if fl:
        c = sum(f["chg"] for f in fl) / len(fl)
        out["exports"] = {"flashes": fl, "avgChg": round(c, 4), "prevMpob": mp[prev]["exp"], "implied": round(mp[prev]["exp"] * (1 + c), -3)}
    # MPOB nowcast for the target month
    try:
        nl = json.loads((ROOT / "data" / "mpob_nowcast_log.json").read_text(encoding="utf-8"))
        n = [x for x in nl if x["month"] == target][-1]
        out["nowcast"] = {"est": n["est"], "range80": n["range80"], "made": n["made"][:10],
                          "prevStock": mp[prev]["stock"], "prevProd": mp[prev]["prod"], "prevExp": mp[prev]["exp"]}
    except Exception as e:
        print("no nowcast for", target, e)
    MONTH_EST.write_text(json.dumps(out, indent=1), encoding="utf-8")
    return out


def main():
    fc = json.loads((ROOT / "data" / "bmd_fcpo.json").read_text(encoding="utf-8"))
    old = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    fcpo = fcpo_contracts()
    if not fcpo["rows"]:
        if old:
            print("FCPO contracts unreadable; keeping the previous contract table")
            fcpo = old["fcpo"]
        else:
            raise SystemExit("no FCPO contract data")
    dce = dce_contracts() or old.get("dce", [])
    glob, series = globals_()
    if not glob and old:
        glob = old.get("globals", [])
    ind, spreads, ringgit = technicals(fc, series, dce)
    if dce and series.get("myr") and series.get("cny"):
        fxday = dce[0]["d"]
        def ff(ser):
            ks = [k for k in ser if k <= fxday]; return ser[max(ks)] if ks else None
        fx_c = ff(series["cny"]) / ff(series["myr"])
        byM = {r["ym"]: r["c"] for r in fcpo["rows"]}
        for r in dce:
            r["spreadCny"] = round(r["s"] - byM[r["ym"]] * fx_c, 1) if r["ym"] in byM else None
    mp = mpob()
    data = {
        "title": "Palm Daily Notes",   # shown only after the password unlocks the data
        "lede": "A one-page daily palm oil market sheet, refreshed every weekday evening after Bursa closes.",
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "fcpo": fcpo, "dce": dce, "globals": glob, "tech": ind, "spreads": spreads, "ringgit": ringgit,
        "mpob": mp, "cftc": cftc(), "margins": margins(), "sea": sea(),
        "notes": commentary(ind, spreads, fcpo["rows"], mp),
        "recap": recap(glob),
        "news": news(),
        "surveys": surveys(), "weather": weather(), "indonesia": indonesia(), "refForecast": ref_forecast(fc, series), "monthEstimate": month_estimate(fc, series),
        "movers": movers(fcpo, dce, glob, ind),
        "sources": {"fcpo": "Sina Finance (BMD FCPO all months; last traded price, volume)", "dce": "Sina Finance (DCE palm olein)", "globals": "Yahoo Finance",
                    "mpob": "MPOB", "cftc": "CFTC / ICE Commitments of Traders", "sea": "Solvent Extractors' Association of India",
                    "margins": "this site's import-margin model",
                    "surveys": "AmSpec / ITS flashes via Longbridge news; percentages from Commodity Board's daily palm report",
                    "weather": "Open-Meteo (ERA5 and forecast, CC BY 4.0); NOAA CPC Oceanic Niño Index",
                    "indonesia": "Indonesia Ministry of Trade reference prices as reported; levy and duty per PMK 38/2024 and 68/2025"},
    }
    plain = json.dumps(data, separators=(",", ":"), default=lambda x: round(x, 4) if isinstance(x, float) else x)
    OUT.write_text(plain, encoding="utf-8")
    import os
    pw = os.environ.get("PALM_NOTES_PASSWORD", "")
    if pw:
        ENC.write_text(json.dumps(encrypt(plain.encode("utf-8"), pw)), encoding="utf-8")
        print("wrote encrypted", ENC)
    else:
        print("PALM_NOTES_PASSWORD not set: encrypted copy not written (the page stays on its last version)")
    print("wrote", OUT, fcpo["date"], len(fcpo["rows"]), "FCPO months,", len(dce), "DCE months,", len(glob), "global rows")


if __name__ == "__main__":
    main()
