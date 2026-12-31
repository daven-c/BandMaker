"""python -m backtest STRATEGY [--holdout] [--tickers ...]    See README.md."""
import argparse
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd

from backtest.data import UNIVERSE, load, load_sp500, panel, tradable
from backtest.engine import run
from backtest.metrics import active_t, alpha, stats
from backtest.strategies import STRATEGIES, hold

HOLDOUT_START = '2024-01-01'
WARMUP_END = '2011-01-01'  # leaves indicators a year of history before trading starts
LOG = Path(__file__).parent / 'holdout_log.csv'


def random_picks(orders, allowed, rng):
    """The same rebalance dates and number of holdings, but in random tickers."""
    out = orders.to_numpy(copy=True)
    for i in np.flatnonzero(~np.isnan(out[:, 0])):
        names = np.flatnonzero(allowed[i])
        weights = out[i][out[i] > 0]
        out[i] = 0
        out[i, rng.choice(names, len(weights), replace=False)] = weights
    return pd.DataFrame(out, orders.index, orders.columns)


def random_dates(orders, rng):
    """The same orders on other dates: keeps the trading style, destroys the timing."""
    k = rng.integers(20, len(orders) - 20)
    return pd.DataFrame(np.roll(orders.to_numpy(), k, axis=0), orders.index, orders.columns)


def evaluate(name, data, start, cost_bps=5, shuffles=200, seed=0) -> SimpleNamespace:
    opens, closes = panel(data, 'Open'), panel(data, 'Close')
    orders = STRATEGIES[name](data).reindex(index=opens.index, columns=opens.columns)
    go = lambda o, bps=cost_bps: run(o, opens, closes, bps, start=start)
    strat, free, bench = go(orders), go(orders, 0), go(hold(data))

    # Holding the benchmark at the strategy's average exposure: what you get for no timing or picking skill
    matched = (1 + bench.equity.pct_change().fillna(0) * strat.exposure.iloc[1:].mean()).cumprod()
    table = pd.DataFrame({
        name: stats(strat.equity, strat),
        f'{name}, no costs': stats(free.equity),
        'hold, same exposure': stats(matched),
        'hold': stats(bench.equity, bench)}).T

    # Strategies that re-pick the whole portfolio are compared with random picks, others with random dates
    first = opens.index.searchsorted(pd.Timestamp(start))
    window, O, C = orders.iloc[first:], opens.iloc[first:], closes.iloc[first:]
    empty = window.isna()
    picks = bool((empty.all(axis=1) | ~empty.any(axis=1)).all())
    allowed = tradable(data).reindex(columns=opens.columns).iloc[first:].to_numpy()
    own = stats(run(window, O, C, 0).equity)['sharpe']

    def beats(seed):
        rng = np.random.default_rng(seed)
        fake = random_picks(window, allowed, rng) if picks else random_dates(window, rng)
        return own > stats(run(fake, O, C, 0).equity)['sharpe']

    luck = np.mean([beats([seed, k]) for k in range(shuffles)]) if shuffles else np.nan
    return SimpleNamespace(table=table, t=active_t(strat.equity, matched), alpha=alpha(strat.equity, bench.equity),
                           luck=luck, luck_test='random tickers' if picks else 'random dates',
                           equity=strat.equity, hold=bench.equity)


def main():
    p = argparse.ArgumentParser(prog='python -m backtest')
    p.add_argument('strategy', choices=STRATEGIES)
    p.add_argument('--tickers', nargs='+', default=UNIVERSE)
    p.add_argument('--sp500', action='store_true', help='every S&P 500 stock, only while it was in the index')
    p.add_argument('--cost-bps', type=float, default=5, help='cost per trade in 0.01%% units (default 5)')
    p.add_argument('--shuffles', type=int, default=200, help='random runs to compare with (default 200)')
    p.add_argument('--refresh', action='store_true', help='download prices again')
    p.add_argument('--holdout', action='store_true',
                   help=f'final exam on data from {HOLDOUT_START}; every use is logged')
    a = p.parse_args()

    data = load_sp500(a.refresh) if a.sp500 else load(a.tickers, a.refresh)
    start = WARMUP_END
    if a.holdout:
        start = HOLDOUT_START
        uses = LOG.read_text().count(f',{a.strategy},') if LOG.exists() else 0
        if uses:
            print(f'WARNING: {a.strategy} has already seen the holdout {uses} time(s); this is no longer a clean test')
    else:  # cut the holdout off before the strategy can see it
        data = {t: d[d.index < HOLDOUT_START] for t, d in data.items()}
        data = {t: d for t, d in data.items() if len(d)}

    res = evaluate(a.strategy, data, start, a.cost_bps, a.shuffles)
    table, (extra, extra_t, beta) = res.table, res.alpha
    if a.holdout:
        new = not LOG.exists()
        with LOG.open('a') as f:
            if new:
                f.write('date,strategy,tickers,cost_bps,cagr,sharpe,active_t\n')
            r = table.loc[a.strategy]
            f.write(f'{date.today()},{a.strategy},{len(data)},{a.cost_bps:g},{r.cagr:.4f},{r.sharpe:.3f},{res.t:.2f}\n')

    ends = panel(data, 'Close').index
    print(f"\n{'HOLDOUT' if a.holdout else 'DEVELOPMENT'} {max(ends[0], pd.Timestamp(start)).date()} to {ends[-1].date()}, "
          f'{len(data)} tickers, {a.cost_bps:g} bps per trade\n')
    show = table.copy()
    for c in ('cagr', 'volatility', 'max_drawdown', 'exposure'):
        show[c] = table[c].map(lambda v: '' if pd.isna(v) else f'{v:.1%}')
    for c in ('sharpe', 'turnover'):
        show[c] = table[c].map(lambda v: '' if pd.isna(v) else f'{v:.2f}')
    print(show.to_string())
    print(f'\nvs hold at the same exposure: t = {res.t:.2f}')
    print(f'alpha after market moves (beta {beta:.2f}): {extra:.1%} a year, t = {extra_t:.2f}'
          ' (above 2 is evidence of skill; ask for more if you tried many ideas)')
    if a.shuffles:
        print(f'luck: beat {res.luck:.0%} of {a.shuffles} runs using {res.luck_test} (50% = no skill)')
    if a.sp500:
        print('Prices are missing for many companies that were later taken over or failed (about 30% of 2011 members),'
              ' so returns look better than they were.')
    else:
        print('Tickers were chosen today, so failed companies are missing and all returns look better than they were.')


if __name__ == '__main__':
    main()
