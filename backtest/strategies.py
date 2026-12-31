"""Strategies: functions from price data to a table of target weights (see engine.py).

To add one, write a function taking {ticker: OHLCV} and returning the orders
table, and decorate it with @strategy. Row t may only use data up to and
including day t; tests/test_backtest.py checks this for every strategy here.
"""
import numpy as np
import pandas as pd

import patterns.patterns as candle_patterns
from backtest.data import panel, tradable

STRATEGIES = {}


def strategy(fn):
    STRATEGIES[fn.__name__] = fn
    return fn


def on_change(weights: pd.DataFrame) -> pd.DataFrame:
    """Orders only on days a target changes, instead of rebalancing daily."""
    return weights.where(weights.ne(weights.shift()))


def hold(data) -> pd.DataFrame:
    """The benchmark: equal weights in everything tradable, reset when that list changes."""
    ok = tradable(data)
    changed = ok.ne(ok.shift()).any(axis=1)
    return ok.astype(float).div(ok.sum(axis=1).clip(lower=1), axis=0).where(changed, np.nan)


def first_day(index: pd.DatetimeIndex, period: str) -> np.ndarray:
    """True on the first trading day of each period ('W' or 'M')."""
    p = index.to_period(period)
    return np.r_[True, p[1:] != p[:-1]]


def hold_top(data, score: pd.DataFrame, period: str = 'M', fraction: float = 0.2) -> pd.DataFrame:
    """Each period, equal weights in the tradable tickers with the highest scores."""
    score = score.where(tradable(data))
    chosen = score.rank(axis=1, ascending=False, method='first').le(
        (score.notna().sum(axis=1) * fraction).round().clip(lower=1), axis=0)
    weights = chosen.astype(float).div(chosen.sum(axis=1).clip(lower=1), axis=0)
    return weights.where(pd.Series(first_day(score.index, period), score.index), np.nan)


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
    close, ok = panel(data, 'Close').ffill(), tradable(data)
    above = (ok & (close > close.rolling(days).mean())).astype(float).div(ok.sum(axis=1).clip(lower=1), axis=0)
    weekly = above.where(pd.Series(first_day(close.index, 'W'), close.index), np.nan)
    return on_change(weekly.ffill().fillna(0))


@strategy
def momentum(data):
    """Monthly, the 20% with the best past year, ignoring the latest month."""
    close = panel(data, 'Close').ffill()
    return hold_top(data, close.shift(21) / close.shift(252) - 1)


@strategy
def momentum_trend(data):
    """momentum, but in cash while the average ticker is below its 200-day average."""
    return cash_in_downtrend(data, momentum(data))


def cash_in_downtrend(data, orders: pd.DataFrame) -> pd.DataFrame:
    """Replaces orders with 'sell everything' while the average ticker is below its 200-day average."""
    ok = tradable(data)
    daily = panel(data, 'Close').ffill().pct_change().where(ok.shift(fill_value=False)).mean(axis=1).fillna(0)
    market = (1 + daily).cumprod()
    return orders.where(orders.isna() | np.asarray(market > market.rolling(200).mean())[:, None], 0.0)


@strategy
def reversal(data):
    """Monthly, the 20% that fell most over the past month."""
    return hold_top(data, -panel(data, 'Close').ffill().pct_change(21))


@strategy
def reversal_uptrend(data):
    """Weekly, the 20% that fell most over the past week among tickers above their 200-day average."""
    close = panel(data, 'Close').ffill()
    return hold_top(data, -close.pct_change(5).where(close > close.rolling(200).mean()), 'W')


@strategy
def low_volatility(data):
    """Monthly, the 20% with the calmest past year."""
    return hold_top(data, -panel(data, 'Close').ffill().pct_change().rolling(252).std())


@strategy
def defensive(data):
    """low_volatility, but a stock's share stays in cash while it is below its 200-day average."""
    close, orders = panel(data, 'Close').ffill(), low_volatility(data)
    return orders.where(orders.isna() | (close > close.rolling(200).mean()), 0.0)


@strategy
def defensive_market(data):
    """low_volatility, but all in cash while the average ticker is below its 200-day average."""
    return cash_in_downtrend(data, low_volatility(data))
