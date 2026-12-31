"""python -m backtest STRATEGY [--holdout] [--tickers ...]    See README.md."""
import argparse
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from backtest.data import UNIVERSE, load, panel
from backtest.engine import run
from backtest.metrics import active_t, stats
from backtest.strategies import STRATEGIES, hold

HOLDOUT_START = '2024-01-01'
WARMUP_END = '2011-01-01'  # leaves indicators a year of history before trading starts
LOG = Path(__file__).parent / 'holdout_log.csv'


def evaluate(name, data, start, cost_bps=5, shuffles=200, seed=0):
    """Returns (table of results, share of time-shifted runs the strategy beat)."""
    opens, closes = panel(data, 'Open'), panel(data, 'Close')
    orders = STRATEGIES[name](data).reindex(index=opens.index, columns=opens.columns)
    go = lambda o, bps=cost_bps: run(o, opens, closes, bps, start=start)
    strat, bench = go(orders), go(hold(data))

    # Holding the benchmark at the strategy's average exposure: what you get for no timing or picking skill
    matched = (1 + bench.equity.pct_change().fillna(0) * strat.exposure.iloc[1:].mean()).cumprod()
    table = pd.DataFrame({
        name: stats(strat.equity, strat),
        f'{name}, no costs': stats(go(orders, 0).equity),
        'hold, same exposure': stats(matched),
        'hold': stats(bench.equity, bench)}).T

    # The same orders moved to random dates: keeps the trading style, destroys the timing
    first = opens.index.searchsorted(pd.Timestamp(start))
    window = orders.iloc[first:]
    rng, sharpe, beaten = np.random.default_rng(seed), table.loc[f'{name}, no costs', 'sharpe'], []
    O, C = opens.iloc[first:], closes.iloc[first:]
    for _ in range(shuffles):
        k = rng.integers(20, len(window) - 20)
        moved = pd.DataFrame(np.roll(window.to_numpy(), k, axis=0), window.index, window.columns)
        beaten.append(sharpe > stats(run(moved, O, C, 0).equity)['sharpe'])
    return table, active_t(strat.equity, matched), np.mean(beaten) if beaten else np.nan


def main():
    p = argparse.ArgumentParser(prog='python -m backtest')
    p.add_argument('strategy', choices=STRATEGIES)
    p.add_argument('--tickers', nargs='+', default=UNIVERSE)
    p.add_argument('--cost-bps', type=float, default=5, help='cost per trade in 0.01%% units (default 5)')
    p.add_argument('--shuffles', type=int, default=200, help='random-timing runs (default 200)')
    p.add_argument('--refresh', action='store_true', help='download prices again')
    p.add_argument('--holdout', action='store_true',
                   help=f'final exam on data from {HOLDOUT_START}; every use is logged')
    a = p.parse_args()

    data = load(a.tickers, a.refresh)
    start = WARMUP_END
    if a.holdout:
        start = HOLDOUT_START
        uses = LOG.read_text().count(f',{a.strategy},') if LOG.exists() else 0
        if uses:
            print(f'WARNING: {a.strategy} has already seen the holdout {uses} time(s); this is no longer a clean test')
    else:  # cut the holdout off before the strategy can see it
        data = {t: d[d.index < HOLDOUT_START] for t, d in data.items()}
        data = {t: d for t, d in data.items() if len(d)}

    table, t, timing = evaluate(a.strategy, data, start, a.cost_bps, a.shuffles)
    if a.holdout:
        new = not LOG.exists()
        with LOG.open('a') as f:
            if new:
                f.write('date,strategy,tickers,cost_bps,cagr,sharpe,active_t\n')
            r = table.loc[a.strategy]
            f.write(f'{date.today()},{a.strategy},{len(data)},{a.cost_bps:g},{r.cagr:.4f},{r.sharpe:.3f},{t:.2f}\n')

    ends = panel(data, 'Close').index
    print(f"\n{'HOLDOUT' if a.holdout else 'DEVELOPMENT'} {max(ends[0], pd.Timestamp(start)).date()} to {ends[-1].date()}, "
          f'{len(data)} tickers, {a.cost_bps:g} bps per trade\n')
    show = table.copy()
    for c in ('cagr', 'volatility', 'max_drawdown', 'exposure'):
        show[c] = table[c].map(lambda v: '' if pd.isna(v) else f'{v:.1%}')
    for c in ('sharpe', 'turnover'):
        show[c] = table[c].map(lambda v: '' if pd.isna(v) else f'{v:.2f}')
    print(show.to_string())
    print(f'\nvs hold at the same exposure: t = {t:.2f} (above 2 is evidence of skill; more if you tried many ideas)')
    if a.shuffles:
        print(f'timing: beat {timing:.0%} of {a.shuffles} runs with the same trades on random dates (50% = luck)')
    print('Tickers were chosen today, so failed companies are missing and all returns look better than they were.')


if __name__ == '__main__':
    main()
