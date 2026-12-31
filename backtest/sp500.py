"""S&P 500 membership by date, so tests only hold stocks that were in the index at the time.

sp500.csv is derived from https://github.com/fja05680/sp500 (MIT License,
Copyright (c) 2019-2020 Farrell J. Aultman). To rebuild it from a clone:

    python -m backtest.sp500 PATH_TO_CLONE
"""
import sys
from pathlib import Path

import pandas as pd

CSV = Path(__file__).parent / 'sp500.csv'

# Yahoo's prices under these symbols belong to a different company: the symbol was reused, or a merger kept the
# other side's history. Found by comparing Yahoo's company names with the index's.
WRONG_COMPANY = ['CPWR', 'EP', 'GENZ', 'KG', 'SII', 'MWV', 'EQR']


def build(clone: str, since: str = '2010-01-01') -> pd.DataFrame:
    """Membership spells, with renamed tickers (FB) filed under their latest symbol (META)."""
    spells = pd.read_csv(Path(clone) / 'S&P 500 Ticker Intervals.csv')
    changes = pd.read_csv(Path(clone) / 'inputs' / 'sp500_changes.csv')
    renames = changes[(changes.action == 'remove') & (changes.reason == 'rename')]

    def latest(ticker, date):
        while True:
            later = renames[(renames.ticker == ticker) & (renames.date >= date)].sort_values('date')
            if later.empty or (ended := ends.get((ticker, date))) != later.date.iloc[0]:
                return ticker
            ticker, date = later.related.iloc[0], ended

    ends = {(t, s): e for t, s, e in zip(spells.ticker, spells.start_date, spells.end_date)}
    spells['yahoo'] = [latest(t, s).replace('.', '-') for t, s in zip(spells.ticker, spells.start_date)]
    return spells[(spells.end_date.fillna('9999') > since) & ~spells.ticker.isin(WRONG_COMPANY)]


def members() -> pd.DataFrame:
    return pd.read_csv(CSV, parse_dates=['start_date', 'end_date'])


if __name__ == '__main__':
    build(sys.argv[1]).to_csv(CSV, index=False)
