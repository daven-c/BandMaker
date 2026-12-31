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
python -m backtest trend --holdout             # final exam on 2024 onwards
python -m pytest                               # run the tests
```

Strategies: `candles` (the original pattern idea), `candles_flipped` and `trend`. To add one, write a function in
`backtest/strategies.py` that returns target portfolio weights for each day. Orders are filled at the next day's open.

How to read a result:

- **hold, same exposure** is the number to beat. It is what you'd earn by simply holding with the same amount invested.
- **t** above 2 is evidence of skill. If you tried ten ideas, expect one to look good by luck and ask for more.
- **timing** compares the strategy with the same trades moved to random dates.
- Use `--holdout` once, when an idea is finished. Each use is logged in `backtest/holdout_log.csv`; changing a
  strategy after seeing its holdout result makes that result meaningless.

Limits: daily prices, long only, no taxes. The default tickers were chosen with hindsight, so companies that failed are
missing and returns look better than they were.
