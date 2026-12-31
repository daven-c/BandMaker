"""Daily prices from Yahoo, cached on disk so repeat runs use identical data."""
from pathlib import Path

import pandas as pd

CACHE = Path(__file__).parent / 'cache'
START = '2010-01-01'
FIELDS = ['Open', 'High', 'Low', 'Close', 'Volume']

UNIVERSE = '''SPY QQQ IWM GLD TLT AAPL MSFT NVDA AMZN GOOGL TSLA JPM XOM JNJ PG KO WMT CAT BA INTC PFE DIS F T
CDW SHOP DPZ BAP ICL TRU EDU AOS VTRS PODD L PAG AP FTS GLPI DOCN ON PHI CRWD NXE TENB'''.split()


def load(tickers=UNIVERSE, refresh: bool = False) -> dict[str, pd.DataFrame]:
    """{ticker: OHLCV}, adjusted for splits and dividends. Tickers without data are reported and skipped."""
    CACHE.mkdir(exist_ok=True)
    out = {}
    for t in dict.fromkeys(t.upper() for t in tickers):
        path = CACHE / f'{t}.csv'
        if path.exists() and not refresh:
            out[t] = pd.read_csv(path, index_col=0, parse_dates=True)
            continue
        import yfinance as yf
        df = yf.Ticker(t).history(start=START, interval='1d')
        if df.empty:
            print(f'WARNING: no data for {t}, skipped')
            continue
        df = df[FIELDS].dropna()
        df.index = pd.DatetimeIndex(df.index.tz_localize(None).normalize(), name='Date')
        # Today's candle may still be forming
        df = df[df.index < pd.Timestamp.now(tz='America/New_York').tz_localize(None).normalize()]
        df.to_csv(path)
        out[t] = df
    if not out:
        raise SystemExit('No price data for any ticker')
    return out


def panel(data: dict[str, pd.DataFrame], field: str) -> pd.DataFrame:
    """One field for every ticker: dates down, tickers across, NaN where a ticker did not trade."""
    return pd.DataFrame({t: d[field] for t, d in data.items()}).sort_index()
