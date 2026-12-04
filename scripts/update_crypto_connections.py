"""Build data/crypto_connections.json for the Crypto Connections page.

The 40 largest crypto coins by market value (CoinGecko), leaving out stablecoins, gold tokens and tokenised funds,
grouped by what they do; one year of daily prices (Binance public market data, Yahoo Finance as fallback) to measure
how each coin moves with Bitcoin and with the S&P 500, Nasdaq-100, gold, the dollar, the 10-year yield and VIX.
Also: Bitcoin's falls from its record high since 2014 (Yahoo), the Fear & Greed index (alternative.me),
stablecoin supply (DefiLlama) and Bitcoin's share of the whole market.
Run: python scripts/update_crypto_connections.py   (needs requests, pandas, numpy, yfinance)
"""
import json
import math
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "crypto_connections.json"
H = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)", "Accept": "application/json"}
N = 40
FACTORS = {"^GSPC": "S&P 500", "^NDX": "Nasdaq-100", "GC=F": "Gold", "DX-Y.NYB": "US dollar", "^TNX": "10-year yield", "^VIX": "VIX"}
# not real crypto risk: dollar and euro coins, gold tokens, tokenised funds and loans
SKIP = {"tether", "usd-coin", "usds", "ethena-usde", "dai", "tether-gold", "pax-gold", "ripple-usd", "global-dollar", "ondo-us-dollar-yield", "paypal-usd",
        "usd1-wlfi", "hashnote-usyc", "spiko-amundi-overnight-swap-fund-eur", "falcon-finance", "united-stables", "blackrock-usd-institutional-digital-liquidity-fund",
        "usdd", "bfusd", "open-usd", "usdgo", "figure-heloc", "first-digital-usd", "true-usd", "frax", "susds", "susde", "euro-coin", "stasis-eurs",
        "wrapped-bitcoin", "wrapped-steth", "staked-ether", "weth", "coinbase-wrapped-btc", "wrapped-eeth", "rocket-pool-eth", "binance-staked-sol"}
GROUP = {
    "Bitcoin": ["bitcoin"],
    "Smart-contract chains": ["ethereum", "solana", "cardano", "avalanche-2", "sui", "near", "the-open-network", "tron", "polkadot", "internet-computer", "algorand",
                              "hedera-hashgraph", "aptos", "cosmos", "mantle", "canton-network", "kaspa", "sei-network", "arbitrum", "optimism", "polygon-ecosystem-token"],
    "Payments and old coins": ["ripple", "stellar", "litecoin", "bitcoin-cash", "ethereum-classic", "bitcoin-sv"],
    "Privacy": ["monero", "zcash"],
    "Exchange tokens": ["binancecoin", "leo-token", "okb", "crypto-com-chain", "bitget-token", "whitebit", "htx-dao", "gatechain-token", "kucoin-shares"],
    "DeFi and data": ["chainlink", "uniswap", "aave", "hyperliquid", "ethena", "ondo-finance", "morpho", "sky", "aster-2", "just", "quant-network", "jupiter-exchange-solana",
                      "pump-fun", "lido-dao", "maker", "pendle", "curve-dao-token"],
    "Meme coins": ["dogecoin", "shiba-inu", "pepe", "memecore", "bonk", "official-trump", "dogwifcoin", "floki"],
    "AI": ["bittensor", "venice-token", "render-token", "fetch-ai", "virtual-protocol"],
}
# tickers where the CoinGecko symbol does not match the exchange
BN = {"the-open-network": "TON"}
YH = {"hyperliquid": "HYPE32196-USD", "mantle": "MNT27075-USD", "the-open-network": "TON11419-USD", "sui": "SUI20947-USD"}
GOF = {cid: g for g, ids in GROUP.items() for cid in ids}


def get(url, **kw):
    for i in range(4):
        try:
            r = requests.get(url, headers=H, timeout=40, **kw)
            if r.status_code == 429:
                time.sleep(20 * (i + 1)); continue
            r.raise_for_status()
            return r.json()
        except Exception:
            if i == 3:
                raise
            time.sleep(5)


def binance(sym):
    try:
        k = requests.get("https://data-api.binance.vision/api/v3/klines", params={"symbol": sym.upper() + "USDT", "interval": "1d", "limit": 400}, timeout=30).json()
        if not isinstance(k, list) or len(k) < 200:
            return None
        return pd.Series({datetime.fromtimestamp(r[0] / 1000, timezone.utc).strftime("%Y-%m-%d"): float(r[4]) for r in k})
    except Exception:
        return None


def drawdowns(btc):
    """Every fall of 50% or more from a record high, with how long it took to bottom and to recover."""
    s = btc.dropna()
    peak_v, peak_d, out, cur = s.iloc[0], s.index[0], [], None
    for d, v in s.items():
        if v >= peak_v:
            if cur and cur["depth"] <= -0.5:
                cur["recovered"] = d; out.append(cur)
            cur = None; peak_v, peak_d = v, d
        else:
            dd = v / peak_v - 1
            if cur is None:
                cur = {"peak": peak_d, "peakPx": round(float(peak_v)), "depth": 0, "bottom": d, "bottomPx": round(float(v))}
            if dd < cur["depth"]:
                cur.update(depth=round(float(dd), 4), bottom=d, bottomPx=round(float(v)))
    ongoing = None
    if cur:
        ongoing = cur
    ds = lambda a, b: (datetime.fromisoformat(b) - datetime.fromisoformat(a)).days
    for e in out:
        e["toBottom"] = ds(e["peak"], e["bottom"]); e["toRecover"] = ds(e["peak"], e["recovered"])
    if ongoing:
        ongoing["toBottomSoFar"] = ds(ongoing["peak"], ongoing["bottom"]); ongoing["daysSincePeak"] = ds(ongoing["peak"], s.index[-1])
        ongoing["now"] = round(float(s.iloc[-1] / ongoing["peakPx"] - 1), 4)
    # weekly drawdown path for the chart
    w = s.iloc[::7]
    path = [[d, round(float(v)), round(float(v / s.loc[:d].max() - 1), 4)] for d, v in w.items()]
    if path[-1][0] != s.index[-1]:
        path.append([s.index[-1], round(float(s.iloc[-1])), round(float(s.iloc[-1] / s.max() - 1), 4)])
    return out, ongoing, path


def main():
    mk = get("https://api.coingecko.com/api/v3/coins/markets", params={"vs_currency": "usd", "order": "market_cap_desc", "per_page": 150, "page": 1,
                                                                          "price_change_percentage": "24h,7d,30d,1y"})
    time.sleep(3)
    glob = get("https://api.coingecko.com/api/v3/global")["data"]
    coins = [c for c in mk if c["id"] not in SKIP and c.get("market_cap")]
    import yfinance as yf
    fx = yf.download(list(FACTORS) + ["BTC-USD"], period="max", auto_adjust=True, progress=False, threads=False)["Close"].sort_index()
    fx.index = [d.strftime("%Y-%m-%d") for d in fx.index]
    btc_long = fx["BTC-USD"].dropna()
    # one year of prices, keep the first N coins with clean history that are not stable
    px, picked = {}, []
    for c in coins:
        if len(picked) >= N:
            break
        s = binance(BN.get(c["id"], c["symbol"]))
        src = "Binance"
        if s is None or abs(s.iloc[-1] / c["current_price"] - 1) > 0.08:
            try:
                y = yf.download(YH.get(c["id"], c["symbol"].upper() + "-USD"), period="13mo", auto_adjust=True, progress=False, threads=False)["Close"]
                y = (y.iloc[:, 0] if isinstance(y, pd.DataFrame) else y).dropna()
                y.index = [d.strftime("%Y-%m-%d") for d in y.index]
                s, src = (y, "Yahoo") if len(y) > 200 and abs(y.iloc[-1] / c["current_price"] - 1) < 0.08 else (None, None)
            except Exception:
                s = None
        if s is None:
            print("no history:", c["id"]); continue
        r = s.pct_change().dropna().iloc[-365:]
        if r.std() * math.sqrt(365) < 0.15:   # something pegged that slipped through
            print("too stable, skipped:", c["id"]); continue
        px[c["id"]] = s; picked.append((c, src))
        time.sleep(0.25)
    P = pd.DataFrame(px).sort_index().iloc[-366:]
    R = P.pct_change().iloc[1:]
    # all days for coin vs Bitcoin; US trading days for coin vs markets
    F = fx[list(FACTORS)].reindex(P.index).dropna(subset=["^GSPC"])
    FR = F.pct_change()
    for k in ("^TNX", "^VIX"):
        FR[k] = F[k].diff()
    PR = P.reindex(F.index).pct_change()   # crypto moves between US closes (weekend moves land on Monday)
    tot = sum(c["market_cap"] for c, _ in picked)
    allcap = glob["total_market_cap"]["usd"]

    def corr(a, b):
        x = pd.concat([a, b], axis=1).dropna()
        return (None, None) if len(x) < 60 else (float(x.corr().iloc[0, 1]), float(x.iloc[:, 0].cov(x.iloc[:, 1]) / x.iloc[:, 1].var()))

    def ch(cid, n):
        s = P[cid].dropna()
        return float(s.iloc[-1] / s.iloc[-1 - n] - 1) if len(s) > n else None

    out = []
    for rank, (c, src) in enumerate(picked, 1):
        cid = c["id"]
        cb, bb = corr(R[cid], R["bitcoin"]) if cid != "bitcoin" else (1.0, 1.0)
        f = {k: (lambda v: None if v is None or math.isnan(v) else round(v, 3))(corr(PR[cid], FR[k])[0]) for k in FACTORS}
        vol = float(R[cid].iloc[-90:].std() * math.sqrt(365))
        out.append({"id": cid, "s": c["symbol"].upper(), "n": c["name"], "g": GOF.get(cid, "Other"), "rank": rank, "src": src,
                    "cap": round(c["market_cap"] / 1e9, 2), "w": round(c["market_cap"] / tot * 100, 3), "last": c["current_price"],
                    "d1": None if c.get("price_change_percentage_24h_in_currency") is None else round(c["price_change_percentage_24h_in_currency"] / 100, 4),
                    "d7": None if c.get("price_change_percentage_7d_in_currency") is None else round(c["price_change_percentage_7d_in_currency"] / 100, 4),
                    "m1": None if c.get("price_change_percentage_30d_in_currency") is None else round(c["price_change_percentage_30d_in_currency"] / 100, 4),
                    "m3": round(ch(cid, 90), 4) if ch(cid, 90) is not None else None, "y1": round(ch(cid, 365), 4) if ch(cid, 365) is not None else None,
                    "ath": c.get("ath"), "athDate": (c.get("ath_date") or "")[:10], "fromAth": round((c.get("ath_change_percentage") or 0) / 100, 4),
                    "corrBtc": cb and round(cb, 3), "betaBtc": bb and round(bb, 3), "vol": round(vol, 3), "fx": f})
    # groups: value-weighted daily returns
    groups = []
    for g in [g for g in list(GROUP) + ["Other"] if any(x["g"] == g for x in out)]:
        mem = [x for x in out if x["g"] == g]
        w = pd.Series({x["id"]: x["w"] for x in mem})
        gr = (R[list(w.index)].fillna(0) * w).sum(axis=1) / w.sum()
        gp = (PR[list(w.index)].fillna(0) * w).sum(axis=1) / w.sum()
        cb, bb = corr(gr, R["bitcoin"]) if g != "Bitcoin" else (1.0, 1.0)
        wt = lambda k: round(sum(x["w"] * (x[k] or 0) for x in mem) / w.sum(), 4)
        groups.append({"g": g, "n": len(mem), "w": round(float(w.sum()), 2), "corrBtc": round(cb, 3), "betaBtc": round(bb, 3),
                       "fx": {k: round(corr(gp, FR[k])[0], 3) for k in FACTORS}, "d1": wt("d1"), "m1": wt("m1"), "m3": wt("m3"), "y1": wt("y1")})
    fac = {}
    for k, nm in FACTORS.items():
        s = fx[k].dropna()
        pts = k in ("^TNX", "^VIX")
        fac[k] = {"n": nm, "last": round(float(s.iloc[-1]), 3), "pts": pts,
                  "d1": round(float(s.iloc[-1] - s.iloc[-2]) if pts else float(s.iloc[-1] / s.iloc[-2] - 1), 4),
                  "m1": round(float(s.iloc[-1] - s.iloc[-22]) if pts else float(s.iloc[-1] / s.iloc[-22] - 1), 4),
                  "corrBtc": round(corr(PR["bitcoin"], FR[k])[0], 3)}
    # Bitcoin against stocks and gold over time: 26-week rolling correlation of weekly moves since 2016
    wk = pd.DataFrame({"btc": btc_long, "ndx": fx["^NDX"], "gold": fx["GC=F"]}).ffill()
    wk.index = pd.to_datetime(wk.index)
    wk = wk[wk.index >= "2015-06-01"].resample("W-FRI").last().pct_change()
    rc = pd.DataFrame({"ndx": wk["btc"].rolling(26).corr(wk["ndx"]), "gold": wk["btc"].rolling(26).corr(wk["gold"])}).dropna()
    rc = rc[rc.index >= "2016-01-01"]
    rolling = [[d.strftime("%Y-%m-%d"), round(float(a), 3), round(float(b), 3)] for d, a, b in rc.itertuples()]
    # falls from the record
    dd_list, dd_now, dd_path = drawdowns(btc_long)
    # alt season: how many of the top alts beat Bitcoin over 90 days
    alts = [x for x in out if x["id"] != "bitcoin" and x["m3"] is not None]
    btc90 = next(x["m3"] for x in out if x["id"] == "bitcoin")
    beat = sum(1 for x in alts if x["m3"] > btc90)
    # fear and greed, stablecoins
    try:
        fg = get("https://api.alternative.me/fng/", params={"limit": 400})["data"]
        fng = {"now": int(fg[0]["value"]), "label": fg[0]["value_classification"], "week": int(fg[7]["value"]), "month": int(fg[30]["value"]),
               "hist": [[datetime.fromtimestamp(int(r["timestamp"]), timezone.utc).strftime("%Y-%m-%d"), int(r["value"])] for r in fg[::-1]]}
    except Exception as e:
        print("fear and greed failed:", e); fng = None
    try:
        st = get("https://stablecoins.llama.fi/stablecoincharts/all")
        sv = [(datetime.fromtimestamp(int(r["date"]), timezone.utc).strftime("%Y-%m-%d"), r["totalCirculatingUSD"]["peggedUSD"]) for r in st if r.get("totalCirculatingUSD")]
        last = sv[-1][1]
        stable = {"now": round(last / 1e9, 1), "m1": round(last / sv[-31][1] - 1, 4), "m3": round(last / sv[-91][1] - 1, 4),
                  "hist": [[d, round(v / 1e9, 1)] for d, v in sv[-400:]]}
    except Exception as e:
        print("stablecoins failed:", e); stable = None
    corr_m = R[[x["id"] for x in out[:15]]].corr()
    res = {"updated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "asof": P.index[-1], "count": len(out),
           "totalCap": round(allcap / 1e12, 3), "capChg": round((glob.get("market_cap_change_percentage_24h_usd") or 0) / 100, 4),
           "btcDom": round(glob["market_cap_percentage"]["btc"], 2), "ethDom": round(glob["market_cap_percentage"]["eth"], 2),
           "coins": out, "groups": groups, "factors": fac, "rolling": rolling,
           "falls": dd_list, "fallNow": dd_now, "fallPath": dd_path,
           "altSeason": {"beat": beat, "of": len(alts), "btc90": btc90},
           "fng": fng, "stable": stable,
           "coinCorr": {"s": [x["s"] for x in out[:15]], "m": [[round(float(v), 2) for v in row] for row in corr_m.values]},
           "avgCorrBtc": round(float(np.mean([x["corrBtc"] for x in out if x["id"] != "bitcoin" and x["corrBtc"] is not None])), 3),
           "spark": [[d, round(float(v))] for d, v in P["bitcoin"].dropna().items()]}
    OUT.write_text(json.dumps(res, separators=(",", ":"), ensure_ascii=False, allow_nan=False), encoding="utf-8")
    print(f"wrote {len(out)} coins, ${res['totalCap']}T, BTC {res['btcDom']}%, fear&greed {fng and fng['now']}, BTC {dd_now and dd_now['now']:.1%} from record")


if __name__ == "__main__":
    main()
