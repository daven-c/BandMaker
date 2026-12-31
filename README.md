# StockBot

## Setup

1. Run in powershell administrator mode: Set-ExecutionPolicy -ExecutionPolicy Unrestricted -Scope CurrentUser
2. Use python -m venv venv in terminal
3. Use .\venv\Scripts\activate
4. Use pip install -r requirements.txt


## Backtesting

```
pip install -r requirements-backtest.txt
python -m backtest trend                       # test an idea on data up to the end of 2023
python -m backtest candles --tickers AAPL KO   # choose tickers
python -m backtest momentum --sp500            # every S&P 500 stock, only while it was in the index
python -m backtest trend --holdout             # final exam on 2024 onwards
python -m pytest                               # run the tests
```

Strategies: `candles` (the original pattern idea), `candles_flipped`, `trend`, `momentum`, `momentum_trend`,
`reversal`, `reversal_uptrend` and `low_volatility`. To add one, write a function in
`backtest/strategies.py` that returns target portfolio weights for each day. Orders are filled at the next day's open.

How to read a result:

- **hold, same exposure** is the number to beat. It is what you'd earn by simply holding with the same amount invested.
- **alpha** is the yearly return left after allowing for how much the strategy moves with the market. Its t above 2 is
  evidence of skill. If you tried ten ideas, expect one to look good by luck and ask for more.
- **luck** compares the strategy with random tickers, or with the same trades moved to random dates.
- Use `--holdout` once, when an idea is finished. Each use is logged in `backtest/holdout_log.csv`; changing a
  strategy after seeing its holdout result makes that result meaningless.

Limits: daily prices, long only, no taxes. The default tickers were chosen with hindsight, so companies that failed are
missing and returns look better than they were.

With `--sp500`, stocks are held only while they were index members, but Yahoo has no prices for many that were later
taken over or failed (about 30% of 2011's members, 5% of 2023's). The `hold` benchmark therefore returns about 1.3% a
year more than the real equal-weight fund, RSP. Delisted-inclusive prices need a paid data source.

### Results so far

S&P 500 members, 2011-2023, 0.05% cost per trade. The pass mark, set before running these, was a better Sharpe than
hold, alpha with t above 2.6 (six ideas were tried) and beating 95% of random picks. Nothing passed, so none of these
has been run on the holdout.

| Strategy | Return per year | Sharpe | Worst drop | Alpha t |
|---|---|---|---|---|
| hold (equal weight) | 12.8% | 0.74 | -40% | |
| low_volatility | 12.1% | 0.87 | -37% | 1.62 |
| trend | 6.9% | 0.77 | -13% | 1.01 |
| momentum | 12.0% | 0.68 | -36% | 0.12 |
| reversal | 12.3% | 0.62 | -49% | -0.82 |
| momentum_trend | 7.1% | 0.53 | -25% | 0.33 |
| reversal_uptrend | 7.9% | 0.50 | -32% | -1.03 |

`low_volatility` did well in 2011 to mid-2017 (alpha t 2.6) but not from then to 2023 (t 0.4).
