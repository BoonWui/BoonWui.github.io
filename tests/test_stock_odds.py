"""US Stock Odds Desk: model odds, variance left in the day, and settling paper bets from Polymarket's result."""
import datetime as dt
import importlib.util
import json
from pathlib import Path

spec = importlib.util.spec_from_file_location("odds", Path(__file__).resolve().parents[1] / "scripts" / "update_stock_odds.py")
odds = importlib.util.module_from_spec(spec)
spec.loader.exec_module(odds)


def test_model_odds_are_sensible():
    assert abs(odds.p_up(100, 100, 0.02, 0.5) - 0.5) < 1e-9
    assert odds.p_up(101, 100, 0.02, 0.5) > 0.6
    assert abs(odds.p_up(101, 100, 0.02, 0.5) + odds.p_up(100 * 100 / 101, 100, 0.02, 0.5) - 1) < 1e-9
    assert odds.p_up(100.01, 100, 0.02, 0.0) == 1.0          # after the close it's settled
    assert odds.p_up(101, 100, 0.02, 0.1) > odds.p_up(101, 100, 0.02, 0.9)   # less time left = surer


def test_variance_left_runs_from_one_to_zero():
    vals = [odds.var_left(dt.time(h, m)) for h, m in [(9, 0), (9, 30), (10, 0), (12, 0), (15, 30), (16, 0)]]
    assert vals[0] == 1.0 and abs(vals[1] - 1.0) < 1e-9 and vals[-1] == 0.0
    assert all(a >= b for a, b in zip(vals, vals[1:]))
    assert abs(sum(odds.PROFILE) - 1.0) < 0.02


def test_fee_peaks_at_half():
    assert abs(odds.fee(0.5) - 0.0125) < 1e-12 and odds.fee(0.9) < odds.fee(0.5)


def test_settles_bets_from_polymarket(tmp_path, monkeypatch):
    out = tmp_path / "odds.json"
    out.write_text(json.dumps({"snaps": [], "results": {}, "refs": {}, "refsDay": "2026-12-01",
                               "bets": [{"d": "2026-11-27", "k": "nvda", "t": "15:30", "side": "Up", "px": 0.6, "fee": 0.012, "sh": 10, "p": 0.8, "edge": 0.18, "res": None},
                                        {"d": "2026-11-27", "k": "aapl", "t": "15:30", "side": "Down", "px": 0.3, "fee": 0.0105, "sh": 10, "p": 0.5, "edge": 0.19, "res": None}]}))
    monkeypatch.setattr(odds, "OUT", out)
    monkeypatch.setattr(odds, "market", lambda k, d: {"up": "u", "down": "d", "closed": True, "res": 1})
    monkeypatch.setattr(odds, "refs", lambda d: {})

    class Now(dt.datetime):
        @classmethod
        def now(cls, tz=None):
            return dt.datetime(2026, 11, 28, 12, 0, tzinfo=tz)   # Saturday: settle only
    monkeypatch.setattr(odds.dt, "datetime", Now)
    odds.main()
    b = json.loads(out.read_text())["bets"]
    assert b[0]["res"] == 1 and abs(b[0]["pl"] - 10 * (1 - 0.6 - 0.012)) < 1e-9
    assert b[1]["res"] == 0 and abs(b[1]["pl"] - 10 * (0 - 0.3 - 0.0105)) < 1e-9
