"""Stock Paper Bot bookkeeping: fills at the next open, sells stay held until they fill, no trades before the start."""
import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd

spec = importlib.util.spec_from_file_location("bot", Path(__file__).resolve().parents[1] / "scripts" / "update_stock_bot.py")
bot = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bot)


def frames():
    idx = pd.bdate_range("2026-01-05", periods=6)
    O = pd.DataFrame({"AAA": [10, 10, 11, 12, 12, 13.0], "BBB": [20.0] * 6}, index=idx)
    C = pd.DataFrame({"AAA": [10, 11, 12, 12, 13, 13.0], "BBB": [20.0] * 6}, index=idx)
    return O, C


def test_paper_fills_next_open_and_charges_cost():
    O, C = frames()
    W = np.zeros(C.shape)
    W[1:, 0] = 1.0                       # decide to buy AAA at the close of day 1
    eq, r = bot.paper(W, O, C, 1)
    # day 2: bought at the open 11, closed 12, minus one side of cost
    assert abs(r[0] - (12 / 11 - 1 - bot.COST)) < 1e-12
    # day 3: overnight 12 -> 12, open-to-close 12 -> 12: flat
    assert abs(r[1]) < 1e-12
    assert len(eq) == len(C) - 2


def test_sell_at_last_close_is_still_held():
    O, C = frames()
    W = np.zeros(C.shape)
    W[1:5, 0] = 1.0                      # sell decided at the last close (day 5)
    closed, pos = bot.trades(W, O, C, 1)
    assert closed == []
    assert pos and pos[0]["sym"] == "AAA" and pos[0]["selling"] and pos[0]["pin"] == 11


def test_closed_trade_uses_opens_after_signals():
    O, C = frames()
    W = np.zeros(C.shape)
    W[1:3, 0] = 1.0                      # buy at day-1 close, sell at day-3 close
    closed, pos = bot.trades(W, O, C, 1)
    assert pos == []
    assert closed[0]["pin"] == 11 and closed[0]["pout"] == 12
    assert abs(closed[0]["ret"] - (12 / 11 - 1 - 2 * bot.COST)) < 1e-4
