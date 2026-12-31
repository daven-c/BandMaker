"""Portfolio simulator.

A strategy produces an orders table (dates x tickers) of target portfolio
weights: 0.1 means "hold 10% of the portfolio in this", 0 means "sell it all"
and NaN means "no order, leave the position alone". An order written on one
day's close is filled at the next open, so results cannot use future prices.
Long only, no borrowing.
"""
from dataclasses import dataclass

import numpy as np
import pandas as pd


@dataclass
class Result:
    equity: pd.Series    # portfolio value at each close
    exposure: pd.Series  # share of the portfolio that is invested
    turnover: float      # value traded over the whole run / average equity
    costs: float         # total trading costs paid


def run(orders: pd.DataFrame, opens: pd.DataFrame, closes: pd.DataFrame,
        cost_bps: float = 5, cash: float = 10_000, start=None) -> Result:
    """Simulates `orders`. With `start`, trading begins there, first taking the positions already called for."""
    assert orders.index.equals(opens.index) and orders.columns.equals(opens.columns)
    assert opens.index.equals(closes.index) and opens.columns.equals(closes.columns)
    if start is not None:
        s = orders.index.searchsorted(pd.Timestamp(start))
        first = orders.iloc[:s + 1].ffill().iloc[[-1]]
        orders = pd.concat([first, orders.iloc[s + 1:]])
        opens = opens.iloc[s:]
        closes = pd.concat([closes.iloc[:s + 1].ffill().iloc[[-1]], closes.iloc[s + 1:]])

    W, O, C = orders.to_numpy(float), opens.to_numpy(float), closes.ffill().to_numpy(float)
    if np.nanmin(W, initial=0) < 0 or np.nansum(W, axis=1).max() > 1 + 1e-9:
        raise ValueError('Target weights must be >= 0 and add up to at most 1')
    fee = cost_bps / 1e4
    T, N = W.shape
    shares, pending = np.zeros(N), np.full(N, np.nan)
    equity, exposure = np.full(T, float(cash)), np.zeros(T)
    traded, costs = 0.0, 0.0
    # Tickers that stop trading for good (takeovers) can still be sold, at their last price
    last = np.array([np.flatnonzero(~np.isnan(c))[-1] if (~np.isnan(c)).any() else T for c in closes.to_numpy(float).T])

    for t in range(1, T):
        wanted = ~np.isnan(W[t - 1])
        pending[wanted] = W[t - 1][wanted]
        # An order for a ticker that does not trade today waits until it does
        go = ~np.isnan(pending) & (~np.isnan(O[t]) | ((t > last) & (pending == 0) & (shares > 0)))
        if go.any():
            price = np.where(np.isnan(O[t]), C[t - 1], O[t])
            value = np.where(shares > 0, shares * np.nan_to_num(price), 0)
            total = cash + value.sum()
            change = np.where(go, np.nan_to_num(pending) * total - value, 0)
            sells, buys = np.minimum(change, 0), np.maximum(change, 0)
            cash += -sells.sum() * (1 - fee)
            if buys.sum() > 0:
                buys *= min(1, cash / (buys.sum() * (1 + fee)))
                cash = max(cash - buys.sum() * (1 + fee), 0)
            trade = sells + buys
            shares[go] += trade[go] / price[go]
            shares[go & (pending == 0)] = 0
            pending[go] = np.nan
            amount = np.abs(trade).sum()
            traded += amount
            costs += amount * fee
        invested = np.where(shares > 0, shares * np.nan_to_num(C[t]), 0).sum()
        equity[t] = cash + invested
        exposure[t] = invested / equity[t]

    ix = orders.index
    return Result(pd.Series(equity, ix), pd.Series(exposure, ix), traded / equity.mean(), costs)
