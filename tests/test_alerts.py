import asyncio
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

import alerts
from alerts import Store, check_trend, check_vix, finished, vix_spike, weekly_trend
from backtest.strategies import trend

NY = 'America/New_York'


def series(values, start='2022-01-03'):
    return pd.Series(np.asarray(values, float), pd.bdate_range(start, periods=len(values)))


def walk(n=700, seed=0):
    return series(50 * np.exp(np.cumsum(np.random.default_rng(seed).normal(0, .015, n))))


@pytest.fixture
def store(tmp_path):
    return Store(str(tmp_path / 'test.db'))


@pytest.mark.parametrize('seed', range(3))
def test_side_matches_the_backtest_every_day(seed):
    close = walk(seed=seed)
    held = trend({'A': pd.DataFrame({'Close': close})})['A'].ffill() > 0
    for i in range(205, len(close)):
        assert (weekly_trend(close.iloc[:i + 1])['side'] == 'above') == held.iloc[i]


def test_alerts_once_per_change_and_never_on_first_check(store):
    close = walk()
    sides, sent = [], []
    for i in range(205, len(close)):
        now = close.iloc[:i + 1]
        sides.append(weekly_trend(now)['side'])
        for _ in range(2):  # a second check on the same day must stay silent
            if a := check_trend(store, 'A', now):
                store.set(a.name, a.value)
                sent.append('above' if a.good else 'below')
    changes = [b for a, b in zip(sides, sides[1:]) if a != b]
    assert len(changes) > 3 and sent == changes


def test_catches_up_after_being_offline(store):
    close = series(np.r_[np.linspace(50, 100, 300), np.full(30, 40.)])
    assert check_trend(store, 'A', close.iloc[:295]) is None
    alert = check_trend(store, 'A', close)
    assert alert.title == 'A: trend turned down' and not alert.good


def test_short_or_empty_history(store):
    assert weekly_trend(walk(150)) is None and weekly_trend(walk(0)) is None
    assert check_trend(store, 'NEW', walk(150)) is None and store.get('trend:NEW') is None


def test_todays_price_only_counts_after_the_close():
    close = series([1, 2, 3])
    day = close.index[-1]
    assert len(finished(close, (day + pd.Timedelta(hours=12)).tz_localize(NY))) == 2
    assert len(finished(close, (day + pd.Timedelta(hours=17)).tz_localize(NY))) == 3
    assert len(finished(close, (day + pd.Timedelta(hours=17)).tz_localize(NY).tz_convert('UTC'))) == 3


def test_vix_alerts_once_per_spell(store):
    v = np.full(400, 20.)
    v[[150, 151, 200]] = 50  # one spell with a second burst inside six months
    v[380] = 60
    vix, sent = series(v), []
    for i in range(1, 400):
        for _ in range(2):
            if a := check_vix(store, vix.iloc[:i + 1]):
                store.set(a.name, a.value)
                sent.append((i, a.title))
    assert sent == [(150, 'VIX closed above 45'), (380, 'VIX closed above 45')]


def test_old_vix_spike_is_not_news(store):
    v = np.full(100, 20.)
    v[50] = 50
    assert vix_spike(series(v)) is not None and check_vix(store, series(v)) is None
    assert check_vix(store, walk(0)) is None


def test_opens_databases_from_every_older_version(tmp_path):
    import sqlite3
    for k, cols in enumerate(['support text, resistance text', 'interval text']):
        path = str(tmp_path / f'{k}.db')
        con = sqlite3.connect(path)
        con.execute(f'CREATE TABLE stocks(stockID text UNIQUE, {cols})')
        con.execute("INSERT INTO stocks (stockID) VALUES ('AAP')")
        con.commit()
        s = Store(path)
        assert s.add('KO') and not s.add('KO') and s.tickers() == ['AAP', 'KO']
        assert s.remove('KO') and not s.remove('KO')


class Channel:
    def __init__(self):
        self.sent = []
        self.broken = False

    async def send(self, content=None, embed=None):
        if self.broken:
            raise ConnectionError
        self.sent.append(embed.title if embed else content)


@pytest.fixture
def bot(tmp_path, monkeypatch):
    pytest.importorskip('discord')
    monkeypatch.chdir(tmp_path)
    import discordbot
    channel = Channel()
    monkeypatch.setattr(discordbot, 'store', Store('bot.db'))
    monkeypatch.setattr(discordbot, 'client', SimpleNamespace(get_channel=lambda _: channel))
    return discordbot, channel


def test_bot_commands_and_alerts(bot, monkeypatch):
    discordbot, channel = bot
    up, down = np.linspace(50, 100, 300), np.r_[np.linspace(50, 100, 300), np.full(30, 40.)]
    prices = {'KO': series(up), '^VIX': series(np.full(300, 20.))}

    def closes(ticker):
        if ticker == 'BAD':
            raise ConnectionError
        return prices.get(ticker, series([]))

    monkeypatch.setattr(alerts, 'closes', closes)

    async def defer():
        pass

    interaction = SimpleNamespace(response=SimpleNamespace(defer=defer, send_message=channel.send), followup=channel)
    call = lambda command, *a: asyncio.run(command.callback(interaction, *a)) or channel.sent[-1]
    assert call(discordbot.add_stock, 'ko').startswith('I am now tracking KO. It is')
    assert 'already' in call(discordbot.add_stock, 'KO')
    assert 'not valid' in call(discordbot.add_stock, 'NOPE')
    assert 'try again' in call(discordbot.add_stock, 'BAD')
    call(discordbot.show_list), call(discordbot.help)

    channel.sent.clear()
    discordbot.store.add('BAD')  # sorts before KO and fails, but KO must still be checked
    asyncio.run(discordbot.send_alerts())
    assert channel.sent == []
    prices['KO'], prices['^VIX'] = series(down), series(np.r_[np.full(329, 20.), 50])
    channel.broken = True
    asyncio.run(discordbot.send_alerts())
    assert channel.sent == []
    channel.broken = False  # alerts that failed to send go out on the next check, once
    asyncio.run(discordbot.send_alerts())
    asyncio.run(discordbot.send_alerts())
    assert channel.sent == ['VIX closed above 45', 'KO: trend turned down']
    assert 'removed' in call(discordbot.remove_stock, 'KO') and 'not on' in call(discordbot.remove_stock, 'KO')
