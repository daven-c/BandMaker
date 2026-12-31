# StockBot

## Setup

1. Run in powershell administrator mode: Set-ExecutionPolicy -ExecutionPolicy Unrestricted -Scope CurrentUser
2. Use python -m venv venv in terminal
3. Use .\venv\Scripts\activate
4. Use pip install -r requirements.txt

## Discord bot

Put the bot's token in a file called `secrets`, then run `python discordbot.py`. Needs Python 3.10 or newer.

- `/track-stock AAPL` adds a stock, `/show-stocks` lists them, `/remove-stock AAPL` removes one.
- **Trend alert:** sent when a tracked stock moves above or below its 200-day average, judged on the first close of each
  week. This is the `trend` rule from the backtests: it limited losses but did not beat the market.
- **VIX notice:** sent when VIX closes above 45 for the first time in about six months.

Checks run at 5pm New York time and when the bot starts, so anything missed while it was off is caught up.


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
`reversal`, `reversal_uptrend`, `low_volatility`, `defensive` and `defensive_market`. To add one, write a function in
`backtest/strategies.py` that returns target portfolio weights for each day. Orders are filled at the next day's open.

How to read a result:

- **hold + cash, same risk** is the number to beat: holding everything, with enough cash to match the strategy's ups and
  downs. **same exposure** instead matches the amount invested.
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

S&P 500 members, 2011-2023, 0.05% cost per trade, cash earning the Treasury bill rate. "Same risk" is a mix of hold and
cash with the strategy's volatility: what you would get by simply investing less. For strategies more
volatile than hold it means borrowing to invest more.

| Strategy | Return per year | Sharpe | Worst drop | Same risk: return | Same risk: worst drop | Alpha t |
|---|---|---|---|---|---|---|
| hold (equal weight) | 12.8% | 0.69 | -39.9% | | | |
| low_volatility | 12.1% | 0.80 | -36.6% | 10.3% | -32.1% | 1.46 |
| trend | 7.4% | 0.70 | -13.2% | 7.2% | -21.9% | 0.89 |
| defensive | 7.6% | 0.69 | -22.2% | 7.6% | -23.1% | 0.90 |
| defensive_market | 7.2% | 0.64 | -15.7% | 7.7% | -23.5% | 1.09 |
| momentum | 12.0% | 0.63 | -36.1% | 13.3% | -41.4% | 0.09 |
| reversal | 12.3% | 0.58 | -48.6% | 15.1% | -47.0% | -0.74 |
| momentum_trend | 7.4% | 0.48 | -24.2% | 10.8% | -33.6% | 0.25 |
| reversal_uptrend | 7.9% | 0.45 | -32.0% | 12.8% | -39.9% | -1.08 |

Pass marks were set before each round, and nothing passed:

- **Beating the market** (the first six): better Sharpe than hold, alpha t above 2.6, better than 95% of random picks.
- **Lower risk** (`defensive`, `defensive_market`): worst drop of 20% or less, and in both halves of the period a better
  Sharpe than hold and a smaller worst drop than the same-risk mix. Both fell short on Sharpe from mid-2017 to 2023
  (0.31 and 0.36, against 0.54 for hold).

### 2026 stress test

2026 was run on request, so only 2024-2025 is still unseen for these strategies. Volatility came in two bursts (VIX up to
31 in March and 36 in November), but the year's average of 18.7 was ordinary. January 1 to December 29:

| Strategy | Return | Worst drop | Sharpe |
|---|---|---|---|
| hold (equal weight) | 15.2% | -7.8% | 0.87 |
| momentum, momentum_trend | 22.2% | -17.1% | 0.80 |
| low_volatility, defensive_market | 11.3% | -9.1% | 0.66 |
| reversal | 9.2% | -13.9% | 0.34 |
| trend | 8.5% | -4.6% | 0.63 |
| reversal_uptrend | 3.2% | -14.7% | 0.07 |
| defensive | 3.1% | -7.3% | -0.04 |

The pairs are identical because the market average never fell below its 200-day average at a monthly check.
