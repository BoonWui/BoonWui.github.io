"""A failed or cut-short download must never overwrite good data (the CFTC/ICE wipe of 28 Nov 2026)."""
import json
import sys
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import fetch_cftc as C  # noqa: E402
import update_etf_trend as E  # noqa: E402


def test_cftc_keeps_ice_history_when_ice_download_fails(tmp_path, monkeypatch):
    d1, d2 = (date.today() - timedelta(days=21)).isoformat(), (date.today() - timedelta(days=14)).isoformat()
    out = tmp_path / "cftc.json"
    out.write_text(json.dumps({"markets": [
        {"id": "brent", "hist": [[d1, 100, 50, 1000, 80.0], [d2, 110, 40, 1100, 81.0]]},
    ]}), encoding="utf-8")
    monkeypatch.setattr(C, "OUT", out)
    monkeypatch.setattr(C, "ROOT", tmp_path)
    wti_code = next(m[4] for m in C.MARKETS if m[0] == "wti")
    monkeypatch.setattr(C, "cftc_rows", lambda start: [{"cftc_contract_market_code": wti_code, "report_date_as_yyyy_mm_dd": d2 + "T00:00:00",
                                                      "m_money_positions_long_all": "5", "m_money_positions_short_all": "3", "open_interest_all": "9"}])
    monkeypatch.setattr(C, "ice_rows", lambda start: [])  # ICE timed out
    monkeypatch.setattr(C, "fetch_prices", lambda start: {})
    C.main()
    m = {x["id"]: x for x in json.loads(out.read_text(encoding="utf-8"))["markets"]}
    assert [r[0] for r in m["brent"]["hist"]] == [d1, d2]
    assert m["brent"]["hist"][1][1:4] == [110, 40, 1100]
    assert m["wti"]["hist"][0][1:4] == [5, 3, 9]


def _raw(n_days):
    idx = pd.bdate_range(end=pd.Timestamp.today().normalize(), periods=n_days)
    cols = pd.MultiIndex.from_product([list(E.TICKERS), ["Close"]])
    return pd.DataFrame(100.0, index=idx, columns=cols)


@pytest.fixture
def etf(tmp_path, monkeypatch):
    out = tmp_path / "etf.json"
    monkeypatch.setattr(E, "OUT", out)
    monkeypatch.setattr(E, "patch_last", lambda s, t: s)
    return out


def test_etf_refuses_cut_short_history(etf, monkeypatch):
    monkeypatch.setattr(E.yf, "download", lambda *a, **k: _raw(2000))
    E.main()
    good = etf.read_text(encoding="utf-8")
    monkeypatch.setattr(E.yf, "download", lambda *a, **k: _raw(300))  # Yahoo returned ~1 year only
    with pytest.raises(SystemExit):
        E.main()
    assert etf.read_text(encoding="utf-8") == good


def test_etf_accepts_normal_update(etf, monkeypatch):
    monkeypatch.setattr(E.yf, "download", lambda *a, **k: _raw(2000))
    E.main()
    monkeypatch.setattr(E.yf, "download", lambda *a, **k: _raw(2001))
    E.main()
    assert len(json.loads(etf.read_text(encoding="utf-8"))["monthly"]["SPY"]) >= 90
