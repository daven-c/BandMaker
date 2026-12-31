import numpy as np
import pandas as pd

YEAR = 252


def stats(equity: pd.Series, result=None, rates=0.0) -> dict:
    """`rates`: daily interest on cash (aligned with equity), which the Sharpe ratio only counts returns above."""
    r = equity.pct_change().dropna()
    excess = r - rates
    years = len(r) / YEAR
    vol = r.std()
    return {
        'cagr': (equity.iloc[-1] / equity.iloc[0]) ** (1 / years) - 1,
        'volatility': vol * YEAR ** .5,
        'sharpe': excess.mean() / excess.std() * YEAR ** .5 if vol > 0 else 0.0,
        'max_drawdown': (equity / equity.cummax() - 1).min(),
        'exposure': result.exposure.iloc[1:].mean() if result else np.nan,
        'turnover': result.turnover / years if result else np.nan,  # times the portfolio is traded per year
    }


def active_t(equity: pd.Series, benchmark: pd.Series) -> float:
    """t-statistic of the daily return difference against a benchmark."""
    d = (equity.pct_change() - benchmark.pct_change()).dropna()
    return d.mean() / d.std() * len(d) ** .5 if d.std() > 0 else 0.0


def alpha(equity: pd.Series, market: pd.Series, rates=0.0) -> tuple[float, float, float]:
    """(yearly alpha, its t-statistic, beta): return left after allowing for how much the strategy moves with the market."""
    y, x = ((s.pct_change() - rates).iloc[1:].to_numpy() for s in (equity, market))
    X = np.column_stack([np.ones_like(x), x])
    (a, b), *_ = np.linalg.lstsq(X, y, rcond=None)
    e = y - X @ [a, b]
    se = np.sqrt(e @ e / (len(y) - 2) * np.linalg.inv(X.T @ X)[0, 0])
    return a * YEAR, a / se if se > 0 else 0.0, b
