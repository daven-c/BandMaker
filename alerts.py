"""Alert rules for the Discord bot. Nothing in here talks to Discord, so it can be tested on its own.

Trend: a stock's side is 'above' or 'below' its 200-day average on the first close of each week, the same rule as the
`trend` backtest. You get an alert when the side changes. In testing this limited losses; it did not beat the market.

VIX: a notice when VIX closes above 45 for the first time in about six months.
"""
import sqlite3
from typing import List, NamedTuple, Optional

import pandas as pd

DAYS = 200
VIX_LEVEL = 45
VIX_QUIET_DAYS = 126  # trading days without a close above the level before a new notice
VIX_RECENT = pd.Timedelta(days=7)  # an older spike is history, not news

VIX_NOTE = ('This is rare: it happened 6 times from 1990 to 2023. The S&P 500 was higher a year later 5 of those 6 times '
            '(average +19%), but averaged -4% over the first month, and in 2008 it fell another 42% first. '
            'Treat it as a reminder not to panic-sell, not as a buy signal.')


class Alert(NamedTuple):
    title: str
    text: str
    good: bool
    name: str  # what to store once it is sent: store.set(name, value)
    value: str


def closes(ticker: str, now: Optional[pd.Timestamp] = None) -> pd.Series:
    """Two years of finished daily closes; empty if the ticker is unknown."""
    import yfinance as yf
    close = yf.Ticker(ticker).history(period='2y', interval='1d').get('Close', pd.Series(dtype=float)).dropna()
    if close.empty:
        return close
    close.index = close.index.tz_localize(None).normalize()
    return finished(close, now or pd.Timestamp.now(tz='America/New_York'))


def finished(close: pd.Series, now: pd.Timestamp) -> pd.Series:
    """Drops today's price while the market may still be open (until 4:30pm New York)."""
    now = now.tz_convert('America/New_York').tz_localize(None)
    today = now.normalize()
    return close if now >= today + pd.Timedelta(hours=16, minutes=30) else close[close.index < today]


def weekly_trend(close: pd.Series) -> Optional[dict]:
    """The side of the 200-day average at the latest first-close-of-the-week, or None with too little history."""
    if close.empty:
        return None
    week = close.index.to_period('W')
    close = close[:close.index[week == week[-1]][0]]
    if len(close) < DAYS:
        return None
    average = close.iloc[-DAYS:].mean()
    return {'side': 'above' if close.iloc[-1] > average else 'below', 'date': close.index[-1],
            'price': close.iloc[-1], 'average': average}


def vix_spike(close: pd.Series) -> Optional[pd.Timestamp]:
    """The day the latest spell above 45 began, if any."""
    hot = close > VIX_LEVEL
    earlier = hot.shift(fill_value=False).rolling(VIX_QUIET_DAYS, min_periods=1).max().astype(bool)
    starts = close.index[hot & ~earlier]
    return starts[-1] if len(starts) else None


class Store:
    """The watchlist, plus what has already been alerted so restarts do not repeat it."""

    def __init__(self, path: str):
        self.con = sqlite3.connect(path)
        with self.con:
            self.con.execute('CREATE TABLE IF NOT EXISTS stocks(stockID text UNIQUE)')
            self.con.execute('CREATE TABLE IF NOT EXISTS alert_state(name text PRIMARY KEY, value text)')

    def tickers(self) -> List[str]:
        return [row[0] for row in self.con.execute('SELECT stockID FROM stocks ORDER BY stockID')]

    def add(self, ticker: str) -> bool:
        """False if it was already on the list."""
        with self.con:
            return self.con.execute('INSERT OR IGNORE INTO stocks (stockID) VALUES (?)', [ticker]).rowcount > 0

    def remove(self, ticker: str) -> bool:
        """False if it was not on the list."""
        with self.con:
            self.con.execute('DELETE FROM alert_state WHERE name = ?', [f'trend:{ticker}'])
            return self.con.execute('DELETE FROM stocks WHERE stockID = ?', [ticker]).rowcount > 0

    def get(self, name: str) -> Optional[str]:
        row = self.con.execute('SELECT value FROM alert_state WHERE name = ?', [name]).fetchone()
        return row[0] if row else None

    def set(self, name: str, value: str) -> None:
        with self.con:
            self.con.execute('INSERT OR REPLACE INTO alert_state VALUES (?, ?)', [name, value])


def describe(trend: dict) -> str:
    gap = trend['price'] / trend['average'] - 1
    return (f"{abs(gap):.1%} {trend['side']} its 200-day average "
            f"(${trend['price']:,.2f} vs ${trend['average']:,.2f}, close of {trend['date']:%b %d, %Y})")


def check_trend(store: Store, ticker: str, close: pd.Series) -> Optional[Alert]:
    """An alert if the ticker changed sides since the last one sent. The first check only records the side.

    The caller stores the alert after sending it, so one that fails to send is tried again.
    """
    trend = weekly_trend(close)
    if trend is None:
        return None
    before = store.get(f'trend:{ticker}')
    if trend['side'] == before:
        return None
    if before is None:
        store.set(f'trend:{ticker}', trend['side'])
        return None
    up = trend['side'] == 'above'
    return Alert(f"{ticker}: trend turned {'up' if up else 'down'}", f'{ticker} is now {describe(trend)}.', up,
                 f'trend:{ticker}', trend['side'])


def check_vix(store: Store, close: pd.Series) -> Optional[Alert]:
    start = vix_spike(close)
    if start is None or close.index[-1] - start > VIX_RECENT or store.get('vix') == str(start.date()):
        return None
    return Alert(f'VIX closed above {VIX_LEVEL}', f'VIX closed at {close[start]:.1f} on {start:%b %d, %Y}. {VIX_NOTE}',
                 False, 'vix', str(start.date()))
