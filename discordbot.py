import asyncio
from datetime import datetime, time
from zoneinfo import ZoneInfo

import discord
from discord import app_commands
from discord.ext import tasks

import alerts

# BOT Settings
LOGS = True
LOGS_CHANNEL_ID = 1194393666740048015
ALERTS_CHANNEL_ID = 1194389374532603914
CHECK_TIME = time(17, 0, tzinfo=ZoneInfo('America/New_York'))  # after the market closes
PRIV_METHODS = ['test']

# BOT Intialization
intents = discord.Intents.default()
client = discord.Client(intents=intents)
tree = app_commands.CommandTree(client)
store = alerts.Store('bandmaker.db')


async def sendLogs(content: str, command_name: str = None):
    if LOGS:
        log_channel = client.get_channel(LOGS_CHANNEL_ID)
        now = datetime.now()
        current_time = now.strftime('%H:%M')
        if command_name is not None:
            output = f'{command_name} - {current_time}\n{content}'
        else:
            output = f'{content} - {current_time}'
        print(output)
        await log_channel.send(f"```{output}```")


@client.event
async def on_ready():
    print('We have logged in as {0.user}'.format(client))
    await tree.sync()
    await client.change_presence(activity=discord.Activity(type=discord.ActivityType.watching, name='for help'))
    if not daily_check.is_running():  # on_ready can run again after a reconnect
        daily_check.start()
        await send_alerts()  # catch up on anything missed while offline


@tree.command(name='help', description='help list')
async def help(interaction: discord.Interaction):
    embed = discord.Embed(title=f'Bot Commands', url='https://www.youtube.com/watch?v=dQw4w9WgXcQ',
                          colour=discord.Colour.red())
    embed.add_field(name='General', inline=False,
                    value='**/online**: check if client is online')
    commands_str = '\n'.join(
        [f'**/{cmd.name}**: {cmd.description}' for cmd in tree.get_commands() if cmd.name not in PRIV_METHODS])
    embed.add_field(name='Bot', inline=False, value=commands_str)
    await interaction.response.send_message(embed=embed)


@tree.command(name="track-stock", description="Alerts you when a stock crosses its 200-day average")
async def add_stock(interaction: discord.Interaction, stock: str):
    stock = stock.strip().upper()
    await interaction.response.defer()  # Yahoo can take longer than Discord's 3 second limit
    try:
        close = await asyncio.to_thread(alerts.closes, stock)
    except Exception as e:
        print(f'{stock}: {e!r}')
        await interaction.followup.send(f"Error: Could not get prices for {stock}, try again later")
        return
    if close.empty:
        await interaction.followup.send("Error: The stock name you entered is not valid: " + stock)
        return
    if not store.add(stock):
        await interaction.followup.send("Error: You are already tracking " + stock)
        return
    alerts.check_trend(store, stock, close)  # records the current side
    trend = alerts.weekly_trend(close)
    status = f'It is {alerts.describe(trend)}.' if trend else 'It needs 200 days of prices before alerts can start.'
    await interaction.followup.send(f"I am now tracking {stock}. {status}")


@tree.command(name="show-stocks", description="Show the stocks on the watchlist and their trend")
async def show_list(interaction: discord.Interaction):
    sides = {t: store.get(f'trend:{t}') for t in store.tickers()}
    lines = [f'{t}: {side} its 200-day average' if side else f'{t}: not checked yet' for t, side in sides.items()]
    # Discord allows 4096 characters in a description
    embed = discord.Embed(title='Watch List', colour=discord.Colour.red(),
                          description='\n'.join(lines)[:4096] or 'Empty. Add a stock with /track-stock')
    await interaction.response.send_message(embed=embed)


@tree.command(name="remove-stock", description="Removes the given stock from the watchlist")
async def remove_stock(interaction: discord.Interaction, stock: str):
    stock = stock.strip().upper()
    if store.remove(stock):
        await interaction.response.send_message(stock + " has been removed from the watch list")
    else:
        await interaction.response.send_message("Error: " + stock + " is not on the watch list")


async def send_alerts():
    """Checks VIX and every tracked stock, and sends whatever is new. Safe to run at any time."""
    channel = client.get_channel(ALERTS_CHANNEL_ID)
    checks = [('^VIX', alerts.check_vix)]
    checks += [(t, lambda s, c, t=t: alerts.check_trend(s, t, c)) for t in store.tickers()]
    for ticker, check in checks:
        try:
            alert = check(store, await asyncio.to_thread(alerts.closes, ticker))
            if alert:
                colour = discord.Colour.green() if alert.good else discord.Colour.red()
                await channel.send(embed=discord.Embed(title=alert.title, description=alert.text, colour=colour))
                store.set(alert.name, alert.value)  # only once sent, so a failed one is tried again
        except Exception as e:  # one bad ticker must not stop the others
            print(f'{ticker}: {e!r}')


@tasks.loop(time=CHECK_TIME)
async def daily_check():
    await send_alerts()


if __name__ == '__main__':
    client.run(open('secrets', 'r').readline().strip())
