import numpy as np
import pandas as pd
import pytest

from backtest.__main__ import evaluate
from backtest.data import panel, tradable
from backtest.engine import run
from backtest.metrics import alpha, stats
from backtest.strategies import STRATEGIES, hold, on_change
from patterns.patterns import Hammer, Marubozu


def fake(n=600, tickers=4, seed=0, late=0):
    """Random-walk prices; the last ticker lists `late` days after the others."""
    out, ix = {}, pd.bdate_range('2020-01-01', periods=n)
    for k in range(tickers):
        r = np.random.default_rng([seed, k])
        c = 50 * np.exp(np.cumsum(r.normal(0, .015, n)))
        o = np.r_[50, c[:-1]] * np.exp(r.normal(0, .005, n))
        h = np.maximum(o, c) * np.exp(abs(r.normal(0, .006, n)))
        l = np.minimum(o, c) * np.exp(-abs(r.normal(0, .006, n)))
        out[f'T{k}'] = pd.DataFrame(dict(Open=o, High=h, Low=l, Close=c, Volume=1e6), ix)
    out[f'T{tickers - 1}'] = out[f'T{tickers - 1}'].iloc[late:]
    return out


def table(rows, cols='A'):
    return pd.DataFrame(rows, pd.bdate_range('2024-01-01', periods=len(rows)), list(cols), dtype=float)


def test_fills_at_next_open_and_values_at_last_close():
    r = run(table([1, np.nan, np.nan]), table([10, 20, 30]), table([15, 25, 50]), cost_bps=0, cash=1000)
    assert r.equity.tolist() == [1000, 50 * 25, 50 * 50]


def test_order_on_last_day_never_fills():
    r = run(table([np.nan, np.nan, 1]), table([10, 20, 30]), table([10, 20, 30]), cash=1000)
    assert r.equity.iloc[-1] == 1000 and r.turnover == 0


def test_costs_are_paid_on_both_sides():
    r = run(table([1, 0, np.nan]), table([10, 10, 10]), table([10, 10, 10]), cost_bps=100, cash=1000)
    assert r.equity.iloc[-1] == pytest.approx(1000 / 1.01 * .99)
    assert r.costs == pytest.approx(1000 - r.equity.iloc[-1])


def test_no_order_lets_position_drift():
    r = run(table([[.5, .5], [np.nan] * 2, [np.nan] * 2], 'AB'), table([[10, 10], [10, 10], [20, 10]], 'AB'),
            table([[10, 10], [10, 10], [20, 10]], 'AB'), cost_bps=0, cash=1000)
    assert r.equity.iloc[-1] == 1500 and r.turnover * r.equity.mean() == pytest.approx(1000)


def test_order_waits_for_a_ticker_that_is_not_trading():
    r = run(table([1, np.nan, np.nan, np.nan]), table([np.nan, np.nan, 10, 10]), table([np.nan, np.nan, 10, 20]),
            cost_bps=0, cash=1000)
    assert r.equity.tolist() == [1000, 1000, 1000, 2000]


def test_missing_price_keeps_last_value():
    r = run(table([1, np.nan, np.nan]), table([10, 10, np.nan]), table([10, 12, np.nan]), cost_bps=0, cash=1000)
    assert r.equity.iloc[-1] == 1200


def test_starting_late_takes_existing_position():
    r = run(table([1, np.nan, np.nan, np.nan]), table([10] * 4), table([10, 10, 10, 20]), cost_bps=0,
            start='2024-01-03', cash=1000)
    assert len(r.equity) == 2 and r.equity.iloc[-1] == 2000


@pytest.mark.parametrize('bad', [[[.6, .6]], [[-.1, .5]]])
def test_rejects_leverage_and_shorting(bad):
    x = table(bad * 2, 'AB')
    with pytest.raises(ValueError):
        run(x, x * 0 + 10, x * 0 + 10)


@pytest.mark.parametrize('name', STRATEGIES)
@pytest.mark.parametrize('cut', [300, 451])
def test_strategies_cannot_see_the_future(name, cut):
    data = fake(late=100)
    day = data['T0'].index[cut]
    full = STRATEGIES[name](data)
    past = STRATEGIES[name]({t: d[d.index <= day] for t, d in data.items()})
    assert full.notna().any().any()
    pd.testing.assert_frame_equal(full[full.index <= day], past, check_freq=False)


@pytest.mark.parametrize('name', STRATEGIES)
def test_strategies_stay_solvent(name):
    data = fake(late=100)
    r = run(STRATEGIES[name](data), panel(data, 'Open'), panel(data, 'Close'), cost_bps=50)
    assert (r.equity > 0).all() and r.exposure.between(0, 1 + 1e-9).all()


def test_hold_equals_average_of_tickers():
    data = fake()
    r = run(hold(data), panel(data, 'Open'), panel(data, 'Close'), cost_bps=0, cash=1)
    assert r.equity.iloc[-1] == pytest.approx(np.mean([d.Close.iloc[-1] / d.Open.iloc[1] for d in data.values()]))


def test_finds_an_edge_that_exists_and_none_that_does_not(monkeypatch):
    data = fake(n=1000)

    def cheat(d):  # peeks at tomorrow's open-to-open move
        o = panel(d, 'Open')
        return (o.shift(-2) > o.shift(-1)).astype(float) / 4

    monkeypatch.setitem(STRATEGIES, 'cheat', cheat)
    monkeypatch.setitem(STRATEGIES, 'noise', lambda d: cheat(fake(n=1000, seed=9)))
    monkeypatch.setitem(STRATEGIES, 'sparse', lambda d: on_change(cheat(d)))
    for name in ('cheat', 'sparse'):
        r = evaluate(name, data, '2020-01-02', 0, shuffles=20)
        assert r.alpha[1] > 5 and r.luck == 1
    assert (r.luck_test == 'random dates') and evaluate('cheat', data, '2020-01-02', 0, 1).luck_test == 'random tickers'
    assert abs(evaluate('noise', data, '2020-01-02', 0, shuffles=0).alpha[1]) < 3


def test_alpha_recovers_known_values():
    rng = np.random.default_rng(0)
    m = rng.normal(.0005, .01, 5000)
    curve = lambda r: pd.Series(np.cumprod(np.r_[1, 1 + r]))
    a, t, b = alpha(curve(.0004 + .5 * m + rng.normal(0, .001, 5000)), curve(m))
    assert a == pytest.approx(.0004 * 252, abs=.01) and b == pytest.approx(.5, abs=.01) and t > 10


def with_members(data, name, first, last):
    """Marks one ticker as an index member only between two row numbers."""
    for t, d in data.items():
        d['Member'] = True
    d = data[name]
    d['Member'] = (d.index >= d.index[first]) & (d.index < d.index[last])
    return data


@pytest.mark.parametrize('name', ['trend', 'momentum', 'momentum_trend', 'reversal', 'reversal_uptrend', 'low_volatility',
                                  'defensive', 'defensive_market'])
def test_only_holds_index_members(name):
    data = with_members(fake(n=900, tickers=6), 'T1', 400, 600)
    w = STRATEGIES[name](data).ffill()['T1']
    outside = np.r_[w.iloc[:400], w.iloc[625:]]  # a monthly strategy sells at its next rebalance
    assert np.nansum(outside) == 0
    h = hold(data).ffill()['T1']
    assert h.iloc[:400].sum() == 0 and h.iloc[400:600].gt(0).all() and h.iloc[600:].sum() == 0


def test_delisted_ticker_is_sold_at_its_last_price():
    r = run(table([1, np.nan, 0, np.nan]), table([10, 10, np.nan, np.nan]), table([10, 12, np.nan, np.nan]),
            cost_bps=0, cash=1000)
    assert r.equity.iloc[-1] == 1200 and r.exposure.iloc[-1] == 0


def test_delisted_ticker_stops_being_tradable():
    data = with_members(fake(n=300), 'T1', 0, 299)
    data['T1'] = data['T1'].iloc[:200].assign(Member=True)
    ok = tradable(data)['T1']
    assert ok.iloc[:200].all() and not ok.iloc[210:].any()


def test_stats():
    s = stats(pd.Series([100, 120, 90, 110.]))
    assert s['max_drawdown'] == pytest.approx(-.25)


def candle(o, h, l, c):
    return pd.DataFrame(dict(Open=[o], High=[h], Low=[l], Close=[c]), dtype=float)


def test_hammer_and_marubozu():
    assert Hammer().signals(candle(108, 110, 100, 110)).tolist() == [1]
    assert Hammer().signals(candle(100, 110, 100, 102)).tolist() == [0]
    assert Hammer().signals(candle(100, 100, 100, 100)).tolist() == [0]
    assert Marubozu().signals(candle(100, 110, 100, 110)).tolist() == [1]
    assert Marubozu().signals(candle(110, 110, 100, 100)).tolist() == [-1]
    assert Marubozu().signals(candle(102, 110, 100, 108)).tolist() == [0]


def test_cash_earns_interest_and_sharpe_ignores_it():
    x = table([np.nan] * 300)
    rate = pd.Series(.0001, x.index)
    r = run(x, x.fillna(10), x.fillna(10), cash=1000, rates=rate)
    assert r.equity.iloc[-1] == pytest.approx(1000 * 1.0001 ** 299)
    moves = pd.Series(np.random.default_rng(0).normal(.0005, .01, 300), x.index)
    plain, lifted = (1 + moves).cumprod(), (1 + moves + rate).cumprod()
    assert stats(lifted, rates=rate)['sharpe'] == pytest.approx(stats(plain)['sharpe'])


def test_same_risk_mix_has_the_strategys_volatility():
    data = fake(n=900, tickers=6)
    t = evaluate('trend', data, '2021-01-04', shuffles=0, rates=pd.Series(.0001, data['T0'].index)).table
    assert t.volatility['hold + cash, same risk'] == pytest.approx(t.volatility['trend'], rel=.02)
