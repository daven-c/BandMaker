"""Daily prices from Yahoo, cached on disk so repeat runs use identical data."""
import logging
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd

from backtest.sp500 import members

CACHE = Path(__file__).parent / 'cache'
START = '2010-01-01'
FIELDS = ['Open', 'High', 'Low', 'Close', 'Volume']

UNIVERSE = '''SPY QQQ IWM GLD TLT AAPL MSFT NVDA AMZN GOOGL TSLA JPM XOM JNJ PG KO WMT CAT BA INTC PFE DIS F T
CDW SHOP DPZ BAP ICL TRU EDU AOS VTRS PODD L PAG AP FTS GLPI DOCN ON PHI CRWD NXE TENB'''.split()


def _fetch(ticker: str, refresh: bool) -> pd.DataFrame:
    """Prices for one ticker; empty if Yahoo has none (which is cached too)."""
    path = CACHE / f'{ticker}.csv'
    if path.exists() and not refresh:
        return pd.read_csv(path, index_col=0, parse_dates=True)
    import yfinance as yf
    logging.getLogger('yfinance').setLevel(logging.CRITICAL)  # load() reports missing tickers
    df = yf.Ticker(ticker).history(start=START, interval='1d')
    if df.empty:
        df = pd.DataFrame(columns=FIELDS, index=pd.DatetimeIndex([], name='Date'), dtype=float)
    else:
        df = df[FIELDS].dropna()
        df = df[(df[['Open', 'High', 'Low', 'Close']] > 0).all(axis=1)]
        df.index = pd.DatetimeIndex(df.index.tz_localize(None).normalize(), name='Date')
        # Today's candle may still be forming
        df = df[df.index < pd.Timestamp.now(tz='America/New_York').tz_localize(None).normalize()]
    df.to_csv(path)
    return df


def load(tickers=UNIVERSE, refresh: bool = False) -> dict[str, pd.DataFrame]:
    """{ticker: OHLCV}, adjusted for splits and dividends. Tickers without data are reported and skipped."""
    CACHE.mkdir(exist_ok=True)
    tickers = list(dict.fromkeys(t.upper() for t in tickers))
    with ThreadPoolExecutor(6) as pool:
        frames = dict(zip(tickers, pool.map(lambda t: _fetch(t, refresh), tickers)))
    out = {t: d for t, d in frames.items() if len(d)}
    if missing := [t for t in tickers if t not in out]:
        print(f"WARNING: no prices for {len(missing)} of {len(tickers)} tickers: {' '.join(missing[:8])}"
              + (' ...' if len(missing) > 8 else ''))
    if not out:
        raise SystemExit('No price data for any ticker')
    return out


def load_sp500(refresh: bool = False) -> dict[str, pd.DataFrame]:
    """Every S&P 500 member since 2010, with a Member column saying when it was in the index."""
    spells = members()
    data = load(sorted(spells.yahoo.unique()), refresh)
    for t, d in data.items():
        d['Member'] = False
        for s in spells[spells.yahoo == t].itertuples():
            d.loc[(d.index >= s.start_date) & ~(d.index >= s.end_date), 'Member'] = True
    return {t: d for t, d in data.items() if d.Member.any()}


def cash_rate(refresh: bool = False) -> pd.Series:
    """Daily interest on cash: the 13-week Treasury bill rate known the day before."""
    return (_fetch('^IRX', refresh).Close / 100 / 252).shift().dropna()


def panel(data: dict[str, pd.DataFrame], field: str) -> pd.DataFrame:
    """One field for every ticker: dates down, tickers across, NaN where a ticker did not trade."""
    return pd.DataFrame({t: d[field] for t, d in data.items()}).sort_index()


def tradable(data: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """Where a strategy may hold each ticker: it has started trading and, if membership is known, is a member."""
    listed = panel(data, 'Close').ffill().notna()
    if all('Member' in d for d in data.values()):
        listed &= panel(data, 'Member').astype(float).ffill(limit=5).eq(1)  # the limit drops delisted tickers
    return listed
