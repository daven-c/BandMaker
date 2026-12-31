"""Strategies: functions from price data to a table of target weights (see engine.py).

To add one, write a function taking {ticker: OHLCV} and returning the orders
table, and decorate it with @strategy. Row t may only use data up to and
including day t; tests/test_backtest.py checks this for every strategy here.
"""
import numpy as np
import pandas as pd

import patterns.patterns as candle_patterns
from backtest.data import panel

STRATEGIES = {}


def strategy(fn):
    STRATEGIES[fn.__name__] = fn
    return fn


def on_change(weights: pd.DataFrame) -> pd.DataFrame:
    """Orders only on days a target changes, instead of rebalancing daily."""
    return weights.where(weights.ne(weights.shift()))


def hold(data) -> pd.DataFrame:
    """The benchmark: equal weights, reset only when a new ticker starts trading."""
    listed = panel(data, 'Close').ffill().notna()
    n = listed.sum(axis=1)
    return listed.astype(float).div(n, axis=0).where(n.ne(n.shift()), np.nan)


def _candles(data, direction: int, buy: float = 0.4) -> pd.DataFrame:
    """Each ticker gets an equal slot. A bullish signal invests 40% of the slot's cash; a bearish one sells out."""
    index = panel(data, 'Close').index
    matchers = [getattr(candle_patterns, n)() for n in candle_patterns.PatternMatcher.SUBCLASSES]
    out = {}
    for t, d in data.items():
        S = np.column_stack([m.signals(d).to_numpy() for m in matchers]) * direction
        w, target = 0.0, np.full(len(d), np.nan)
        for i in np.flatnonzero(S.any(axis=1)):
            old = w
            for s in S[i]:
                if s > 0:
                    w += buy * (1 - w)
                elif s < 0:
                    w = 0.0
            if w != old:
                target[i] = w
        out[t] = pd.Series(target / len(data), d.index)
    return pd.DataFrame(out).reindex(index)


@strategy
def candles(data):
    """BandMaker's original idea: trade the candlestick patterns."""
    return _candles(data, 1)


@strategy
def candles_flipped(data):
    """The opposite of every candlestick pattern."""
    return _candles(data, -1)


@strategy
def trend(data, days: int = 200):
    """Hold each ticker while it closes above its 200-day average, checked at each week's first close."""
    close = panel(data, 'Close').ffill()
    above = (close > close.rolling(days).mean()).astype(float) / len(data)
    week = close.index.to_period('W')
    weekly = above.where(pd.Series(week != np.roll(week, 1), close.index), np.nan)
    return on_change(weekly.ffill().fillna(0))
