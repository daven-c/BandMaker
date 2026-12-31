from abc import ABC, abstractmethod
from typing import Dict, List, Tuple

import numpy as np
import pandas as pd
import yfinance as yf


class PatternMatcher(ABC):

    SUBCLASSES = None
    CANDLES_REQUIRED = 1

    def __init__(self, type):
        self.type = type

    @abstractmethod
    def signals(self, data: pd.DataFrame) -> pd.Series:
        """1 (bullish), -1 (bearish) or 0 for each candle.

        A signal sits on the candle that completes the pattern, so it only
        ever depends on that candle and earlier ones.
        """

    def process(self, data: pd.DataFrame) -> List[Tuple[pd.Series, int]]:
        """The (candle, direction) pairs where the pattern was found."""
        s = self.signals(data).to_numpy()
        return [(data.iloc[i], int(s[i])) for i in np.flatnonzero(s)]

    @staticmethod
    def direction(data: pd.DataFrame) -> pd.Series:
        """1 for a candle that closed up, otherwise -1."""
        return pd.Series(np.where(data.Close > data.Open, 1, -1), data.index)

    @staticmethod
    def to_signal(bullish: pd.Series, bearish: pd.Series) -> pd.Series:
        return bullish.astype(int) - bearish.astype(int)

    @staticmethod
    def preprocess(data: pd.DataFrame) -> pd.DataFrame:
        data['TrailingVolume'] = data['Volume'].rolling(window=5).mean()
        return data


class MomentumCandle(PatternMatcher):
    """A body more than `scale` times the size of the previous body."""
    CANDLES_REQUIRED = 2
    NAME = 'Momentum Candle'

    def __init__(self, scale: float = 5):
        super().__init__("MomentumCandle")
        self.scale = scale

    def signals(self, data):
        body = (data.Open - data.Close).abs()
        return self.direction(data).where(body > self.scale * body.shift(), 0)


class EngulfingCandle(PatternMatcher):
    """A body that completely covers the previous body."""
    CANDLES_REQUIRED = 2
    NAME = 'Engulfing Candle'

    def __init__(self):
        super().__init__("EngulfingCandle")

    def signals(self, data):
        prev = data[['Open', 'Close']].shift()
        top, bottom = prev.max(axis=1), prev.min(axis=1)
        return self.to_signal((data.Open < bottom) & (data.Close > top),
                              (data.Open > top) & (data.Close < bottom))


class DojiCandle(PatternMatcher):  # TODO: tweak the ratio A LOT
    """A doji followed by two candles in the doji's direction."""
    CANDLES_REQUIRED = 3
    NAME = 'Doji Candle'

    def __init__(self, scale: float = 20):
        """scale: the two wicks combined are at least this many times the body"""
        super().__init__("DojiCandle")
        self.scale = scale

    def signals(self, data):
        body = (data.Open - data.Close).abs()
        wicks = data.High - data.Low - body
        d = self.direction(data)
        doji = (body * self.scale <= wicks).shift(2, fill_value=False)
        return d.where(doji & (d == d.shift(1)) & (d == d.shift(2)), 0)


class Hammer(PatternMatcher):
    """A small body at the top of the candle with a long lower wick (bullish)."""
    CANDLES_REQUIRED = 1
    NAME = 'Hammer'

    def __init__(self, min_body: float = 0.01, max_body: float = 0.3, max_upper_wick: float = 0.1):
        """All arguments are proportions of the candle's total length."""
        super().__init__("Hammer")
        self.min_body = min_body
        self.max_body = max_body
        self.max_upper_wick = max_upper_wick

    def signals(self, data):
        length = data.High - data.Low
        body = (data.Open - data.Close).abs()
        upper_wick = data.High - data[['Open', 'Close']].max(axis=1)
        return ((length > 0)
                & (body >= length * self.min_body) & (body <= length * self.max_body)
                & (upper_wick <= length * self.max_upper_wick)).astype(int)


class ShootingStar(PatternMatcher):
    """A small red body near the bottom of the candle (bearish)."""
    CANDLES_REQUIRED = 1
    NAME = 'Shooting Star'

    def __init__(self, max_body_length: float = 0.2, threshold: float = 0.4):
        """
        Args:
            max_body_length (float, optional): max length of the body in proportion to the total length. Defaults to 0.2.
            threshold (float, optional): proportion of the total candlestick length that the Open must reside below. Defaults to 0.4.
        """
        super().__init__("ShootingStar")
        self.max_body_length = max_body_length
        self.threshold = threshold

    def signals(self, data):
        length = data.High - data.Low
        body = data.Open - data.Close
        return -((body > 0) & (body <= length * self.max_body_length)
                 & (data.Open <= length * self.threshold + data.Low)).astype(int)


class Tweezer(PatternMatcher):
    """Two opposite candles sharing a low (bullish) or a high (bearish)."""
    CANDLES_REQUIRED = 2
    NAME = 'Tweezer'

    def __init__(self, difference_threshold: float = 0.005, body_threshold=0.6):
        super().__init__("Tweezer")
        self.threshold = difference_threshold
        self.body_threshold = body_threshold

    def signals(self, data):
        body = data.Open - data.Close
        prev = data.shift()
        prev_body = body.shift()
        big = prev_body.abs() >= self.body_threshold * (prev.High - prev.Low)
        lo, hi = 1 - self.threshold, 1 + self.threshold
        return self.to_signal(
            big & (prev_body > 0) & (body < 0) & (prev.Low / data.Low).between(lo, hi),
            big & (prev_body < 0) & (body > 0) & (prev.High / data.High).between(lo, hi))


class Marubozu(PatternMatcher):
    """A candle that is nearly all body."""
    CANDLES_REQUIRED = 1
    NAME = 'Marubozu'

    def __init__(self, max_wick: float = 0.02):
        """max_wick: longest allowed wick on each side, as a proportion of total length"""
        super().__init__("Marubozu")
        self.max_wick = max_wick

    def signals(self, data):
        limit = (data.High - data.Low) * self.max_wick
        body = data[['Open', 'Close']]
        full = (data.High - body.max(axis=1) <= limit) & (body.min(axis=1) - data.Low <= limit)
        return self.direction(data).where(full & (data.Open != data.Close), 0)


# Gets all candle patterns
PatternMatcher.SUBCLASSES = [x.__name__ for x in PatternMatcher.__subclasses__()]

if __name__ == '__main__':
    print(PatternMatcher.SUBCLASSES)
