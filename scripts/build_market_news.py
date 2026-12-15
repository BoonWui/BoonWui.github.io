"""Daily global-markets news for the locked Method Search page, sorted into "worth a look" and "FUD and junk".

Headlines come from public RSS feeds (CNBC, MarketWatch, Yahoo Finance and Google News searches).
Each headline is scored with fixed, published rules: the source's track record, plus words that mark
factual reporting (data, central banks, earnings) or clickbait, fear-mongering and promotion. Every item
keeps the reasons it was sorted the way it was.

The result is written only encrypted (AES-256-GCM, key from METHOD_SEARCH_PASSWORD via PBKDF2-SHA256),
to data/method_news.enc.json. Without the password nothing is written.
Usage: python scripts/build_market_news.py [--print]
"""
import base64, datetime as dt, email.utils, html, json, os, re, sys, urllib.parse, urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "method_news.enc.json"
KDF_ITER = 310000
UA = {"User-Agent": "Mozilla/5.0 (compatible; boonwui-research/1.0)"}
HOURS = 36

FEEDS = [
    ("CNBC", "https://www.cnbc.com/id/100003114/device/rss/rss.html"),
    ("CNBC", "https://www.cnbc.com/id/15839069/device/rss/rss.html"),
    ("CNBC", "https://www.cnbc.com/id/20910258/device/rss/rss.html"),
    ("MarketWatch", "https://feeds.content.dowjones.io/public/rss/mw_topstories"),
    ("MarketWatch", "https://feeds.content.dowjones.io/public/rss/mw_marketpulse"),
    ("Yahoo Finance", "https://finance.yahoo.com/news/rssindex"),
]
GN_QUERIES = ["stock market today", "Federal Reserve interest rates", "Wall Street stocks", "Treasury yields",
              "oil prices", "gold price", "US dollar", "Asian markets", "stock market crash", "stocks to buy now",
              "recession warning", "Nasdaq Nvidia stocks"]

# source track record: + = mostly careful reporting, - = mostly clickbait, promotion or opinion dressed as news
SOURCES = [
    (r"reuters", 3, "Reuters"), (r"bloomberg", 3, "Bloomberg"), (r"financial times|\bft\.com", 3, "Financial Times"),
    (r"wall street journal|\bwsj\b", 3, "WSJ"), (r"associated press|\bap news\b|apnews", 3, "AP"),
    (r"\bcnbc\b", 2, "CNBC"), (r"marketwatch", 1, "MarketWatch"), (r"barron", 2, "Barron's"), (r"economist", 3, "The Economist"),
    (r"nikkei", 2, "Nikkei Asia"), (r"\bbbc\b", 2, "BBC"), (r"new york times|nytimes", 2, "NYT"), (r"federal reserve|federalreserve\.gov", 3, "Federal Reserve"),
    (r"\baxios\b", 1, "Axios"), (r"fortune", 1, "Fortune"), (r"south china morning post|scmp", 1, "SCMP"), (r"the edge|theedgemalaysia", 1, "The Edge"),
    (r"bernama", 1, "Bernama"), (r"yahoo finance", 0, "Yahoo Finance"), (r"investing\.com", 0, "Investing.com"), (r"business insider|markets insider", 0, "Business Insider"),
    (r"kiplinger", 0, "Kiplinger"), (r"nasdaq\.com|\bnasdaq\b", 0, "Nasdaq.com"), (r"\bmsn\b", 0, "MSN"), (r"forbes", -1, "Forbes"),
    (r"benzinga", -1, "Benzinga"), (r"thestreet", -1, "TheStreet"), (r"zacks", -2, "Zacks"), (r"seeking alpha", -1, "Seeking Alpha"),
    (r"tipranks", -2, "TipRanks"), (r"gurufocus", -2, "GuruFocus"), (r"motley fool|fool\.com", -3, "Motley Fool"),
    (r"investorplace", -3, "InvestorPlace"), (r"24/7 wall st|247wallst", -3, "24/7 Wall St"), (r"finbold", -3, "Finbold"),
    (r"coinpedia|coingape|u\.today|cryptopolitan|coincodex", -3, "crypto promo site"), (r"daily express|express\.co\.uk", -3, "Express"),
    (r"daily mail|dailymail", -2, "Daily Mail"), (r"zero ?hedge", -3, "ZeroHedge"), (r"the motley", -3, "Motley Fool"),
    (r"money morning|wealthy retirement|stansberry|banyan hill|weiss ratings", -3, "newsletter marketer"),
]
FUD = [  # fear without facts
    (r"\b(crash|collapse|meltdown|bloodbath|carnage|apocalypse|armageddon|doom|catastroph\w*)\b", "fear words"),
    (r"\b(warns?|warning)\b.*\b(crash|collapse|recession|depression|bubble)", "doom warning"),
    (r"\b(biggest|worst) (crash|drop|collapse) (since|in|ever)", "extreme comparison"),
    (r"\b(imminent|coming soon|is coming|brace for)\b", "prediction sold as fact"),
    (r"\bbubble\b.*\b(burst|pop)", "bubble talk"),
    (r"\b(elliott wave|nostradamus|rich dad|kiyosaki|doomsday|great depression)\b", "doom guru"),
]
JUNK = [  # clickbait and promotion
    (r"\b(stocks?|shares|etfs?) to (buy|sell|own|hold)\b", "stock-picking listicle"),
    (r"^\s*\d+\s+(stocks?|reasons?|things|etfs?|ways|dividend)", "listicle"),
    (r"\b(could|will|to) (soar|skyrocket|explode|double|triple|10x|surge \d{3,})", "hype target"),
    (r"\b\d{3,}%\s*(gain|upside|return|rally)", "hype target"),
    (r"\b(millionaire|get rich|retire early|passive income|no-brainer|forever stock|life-changing)\b", "get-rich pitch"),
    (r"\b(you won'?t believe|shocking|secret|here'?s why|here'?s what|this is why|what happens next)\b", "clickbait phrase"),
    (r"\b(should you buy|is it too late|time to buy|buy now|before it'?s too late|next nvidia|best stock)\b", "sales pitch"),
    (r"\b(billionaire|warren buffett|cathie wood)\b.*\b(buy|buying|sell|selling|bought|sold)\b", "copy-the-famous pitch"),
    (r"\bprediction:", "prediction headline"),
    (r"!", "exclamation mark"),
    (r"\?\s*$", "question headline"),
    (r"\b(sponsored|partner content|promoted|advertorial)\b", "paid content"),
]
FACT = [  # signs of factual reporting
    (r"\b(cpi|inflation data|jobs report|payrolls|unemployment rate|gdp|pmi|retail sales|jobless claims)\b", "economic data"),
    (r"\b(fed|federal reserve|ecb|boj|bank of japan|pboc|central bank|powell|rate decision|minutes)\b", "central bank"),
    (r"\b(earnings|quarterly|revenue|guidance|profit|results)\b", "company results"),
    (r"\b(yields?|treasur(y|ies)|bond auction)\b", "bond market"),
    (r"\b(opec|inventories|crude stocks|output|production)\b", "supply data"),
    (r"\b(rises?|falls?|gains?|slips?|edges?|climbs?|declines?|drops?|rose|fell)\b.*\d", "measured move"),
    (r"\b(tariff|sanction|regulator|sec|ruling|lawsuit|antitrust)\b", "policy or legal"),
]


def get(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=25) as r:
        return r.read()


def parse(xml_bytes, feed_name):
    out = []
    root = ET.fromstring(xml_bytes)
    for it in root.iter("item"):
        t = (it.findtext("title") or "").strip()
        link = (it.findtext("link") or "").strip()
        pub = it.findtext("pubDate") or ""
        src_el = it.find("source")
        src = (src_el.text if src_el is not None and src_el.text else feed_name).strip()
        if feed_name == "Google News" and " - " in t:            # "Headline - Publisher"
            t, src2 = t.rsplit(" - ", 1); src = src_el.text.strip() if src_el is not None and src_el.text else src2
        try:
            when = email.utils.parsedate_to_datetime(pub).astimezone(dt.timezone.utc)
        except Exception:
            continue
        if t and link:
            out.append(dict(title=html.unescape(t), link=link, source=html.unescape(src), when=when))
    return out


def score(item):
    t, s = item["title"], item["source"].lower()
    pts, why, kind = 0, [], None
    for pat, w, name in SOURCES:
        if re.search(pat, s):
            pts += w
            if w >= 2: why.append(f"{name}: careful source")
            elif w <= -2: why.append(f"{name}: clickbait-heavy source")
            break
    fud = [lab for pat, lab in FUD if re.search(pat, t, re.I)]
    junk = [lab for pat, lab in JUNK if re.search(pat, t, re.I)]
    fact = [lab for pat, lab in FACT if re.search(pat, t, re.I)]
    pts += min(len(fact), 2) - 2 * len(fud) - 2 * len(junk)
    why += fact[:2] + fud + junk
    if fud and len(fud) >= len(junk): kind = "FUD"
    elif junk or pts < 0: kind = "Junk"
    return pts, why, kind


def norm(t):
    return re.sub(r"[^a-z0-9 ]", "", t.lower())[:70]


def build():
    items = []
    for name, url in FEEDS:
        try: items += parse(get(url), name)
        except Exception as e: print(f"feed failed {url}: {e}")
    import time
    for q in GN_QUERIES:
        time.sleep(2)                                           # Google News rate-limits fast repeat requests
        u = "https://news.google.com/rss/search?" + urllib.parse.urlencode({"q": q + " when:2d", "hl": "en-US", "gl": "US", "ceid": "US:en"})
        try: items += parse(get(u), "Google News")
        except Exception as e: print(f"google news failed {q}: {e}")
    now = dt.datetime.now(dt.timezone.utc)
    seen, worth, junk = set(), [], []
    for it in sorted(items, key=lambda x: x["when"], reverse=True):
        if now - it["when"] > dt.timedelta(hours=HOURS): continue
        k = norm(it["title"])
        if k in seen: continue
        seen.add(k)
        pts, why, kind = score(it)
        row = dict(t=it["title"], s=it["source"], u=it["link"], d=it["when"].strftime("%Y-%m-%dT%H:%MZ"), p=pts, why=why)
        if pts >= 2 and not kind: worth.append(row)
        elif kind and pts <= -1: row["k"] = kind; junk.append(row)
    worth = sorted(worth, key=lambda r: (r["p"], r["d"]), reverse=True)[:25]
    junk = sorted(junk, key=lambda r: (r["p"], r["d"]))[:25]
    return dict(updated=now.strftime("%Y-%m-%d %H:%M UTC"), hours=HOURS, n_read=len(seen), worth=worth, junk=junk)


def encrypt(plain: bytes, password: str) -> dict:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    salt, iv = os.urandom(16), os.urandom(12)
    key = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=KDF_ITER).derive(password.encode("utf-8"))
    b = lambda x: base64.b64encode(x).decode()
    return {"v": 1, "kdf": "PBKDF2-SHA256", "iter": KDF_ITER, "salt": b(salt), "iv": b(iv), "ct": b(AESGCM(key).encrypt(iv, plain, None))}


if __name__ == "__main__":
    data = build()
    print(f"read {data['n_read']} headlines: {len(data['worth'])} worth a look, {len(data['junk'])} FUD/junk")
    if "--print" in sys.argv:
        for r in data["worth"][:12]: print(f"  + {r['p']:+d} [{r['s']}] {r['t']}  {r['why']}")
        for r in data["junk"][:12]: print(f"  - {r['p']:+d} {r.get('k')} [{r['s']}] {r['t']}  {r['why']}")
    pw = os.environ.get("METHOD_SEARCH_PASSWORD", "")
    if not pw:
        print("METHOD_SEARCH_PASSWORD not set: encrypted news not written (nothing unencrypted is published)")
        sys.exit(0)
    if len(data["worth"]) + len(data["junk"]) < 5:
        print("too few headlines; keeping the previous file"); sys.exit(0)
    OUT.write_text(json.dumps(encrypt(json.dumps(data, separators=(",", ":")).encode(), pw), separators=(",", ":")))
    print("wrote", OUT.relative_to(ROOT))
