"""Daily OHLCV for the Technical Analysis page: data/ta/index.json (the list) and data/ta/<id>.json (3 years of daily bars).

Universe: the 100 largest S&P 500 stocks and the 100 largest Nasdaq-100 stocks (overlap counted once), plus both indices.
Source: Yahoo Finance via yfinance.
Run: python scripts/update_ta_prices.py   (needs requests, pandas, lxml, yfinance)
"""
import json
import math
from datetime import datetime, timezone
from pathlib import Path

import yfinance as yf

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "ta"


def universe():
    """Top 100 S&P 500 members and top 100 Nasdaq-100 members by market value (same sources as US Market Connections)."""
    import sys
    sys.path.insert(0, str(ROOT / "scripts"))
    from update_us_connections import members, sina_quotes
    M = members()
    q = sina_quotes(sorted(M))
    cap = lambda s: q.get(s, {}).get("cap", 0)
    sp = sorted((s for s in M if M[s]["sp"] and cap(s) > 0), key=lambda s: -cap(s))[:100]
    nd = sorted((s for s in M if M[s]["ndx"] and cap(s) > 0), key=lambda s: -cap(s))[:100]
    keep = sorted(set(sp) | set(nd), key=lambda s: -cap(s))
    if len(keep) < 120:
        raise RuntimeError("universe looks incomplete")
    out = [("Indices", [("^GSPC", "S&P 500", "", 0), ("^NDX", "Nasdaq-100", "", 0)])]
    out.append(("Stocks", [(s, M[s]["name"], ("S&P" if s in sp else "") + ("+" if s in sp and s in nd else "") + ("NDX" if s in nd else ""), round(cap(s) / 1e9)) for s in keep]))
    return out


def fid(sym):
    return sym.replace("^", "").replace("=", "_").replace(".", "_").replace("-", "_")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    LIST = universe()
    syms = [s.replace(".", "-") for _, g in LIST for s, *_ in g]
    df = yf.download(syms, period="3y", interval="1d", auto_adjust=True, progress=False, threads=False, group_by="ticker")
    idx = []
    for grp, items in LIST:
        for sym, name, idxs, capb in items:
            try:
                x = df[sym.replace(".", "-")].dropna(subset=["Close"])
            except Exception:
                print("missing", sym); continue
            rows = []
            for d, r in x.iterrows():
                o, h, l, c = (float(r[k]) for k in ("Open", "High", "Low", "Close"))
                if any(math.isnan(v) for v in (o, h, l, c)) or c <= 0:
                    continue
                v = r.get("Volume")
                v = 0 if v is None or (isinstance(v, float) and math.isnan(v)) else int(v)
                dig = 4 if c < 10 else 2
                rows.append([d.strftime("%Y-%m-%d"), round(o, dig), round(max(h, o, c), dig), round(min(l, o, c), dig), round(c, dig), v])
            if len(rows) < 100:
                print("too short", sym); continue
            (OUT / (fid(sym) + ".json")).write_text(json.dumps({"s": sym, "n": name, "bars": rows}, separators=(",", ":")), encoding="utf-8")
            idx.append({"id": fid(sym), "s": sym, "n": name, "g": grp, "in": idxs, "cap": capb, "last": rows[-1][4], "chg": round(rows[-1][4] / rows[-2][4] - 1, 4), "date": rows[-1][0]})
    (OUT / "index.json").write_text(json.dumps({"updated": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "list": idx}, separators=(",", ":")), encoding="utf-8")
    print("wrote", len(idx), "symbols")


if __name__ == "__main__":
    main()
