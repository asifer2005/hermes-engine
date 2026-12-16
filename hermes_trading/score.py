"""Rentabilidad realizada conjunta, drawdown de cartera y Sharpe diario."""
import math
from statistics import mean, stdev

DAY = 86400

def metrics(trades, goal, asof=None, start=None, drawdown=None):
    if asof is None:
        asof = trades[-1]["closed"] if trades else 0
    if start is None:
        start = trades[0]["portfolio_start"] if trades else asof
    since = max(start, asof - 30*DAY)
    balance = trades[0]["initial_usdt"] if trades else 1000
    daily = {}
    for trade in trades:
        t, net = trade["closed"], trade["net_usdt"]
        if t <= since:
            balance += net
        elif t <= asof:
            bucket = (t-since-1)//DAY
            daily[bucket] = daily.get(bucket,0) + net
    base = balance
    changes = []
    days = (asof-since)//DAY
    for day in range(days):
        net = daily.get(day,0)
        changes.append(net/balance if balance>0 else 0)
        balance += net
    balance += daily.get(days,0)
    sharpe = None
    if len(changes)>=2 and stdev(changes)>0:
        sharpe = mean(changes)/stdev(changes)*math.sqrt(365)
    if drawdown is None:
        drawdown = max((r["portfolio_drawdown"] for r in trades),default=0)
    realised = balance/base-1 if base>0 else -1
    def clip(v):
        return max(-1.0,min(1.0,v))
    quality = clip(sharpe/goal["min_sharpe"]) if sharpe is not None else 0
    value = clip(.6*clip(realised/goal["target_return_30d"]) + .4*quality - drawdown/goal["max_drawdown"])
    if realised <= goal["failure_below"] or drawdown >= goal["max_drawdown"]:
        value = -1.0
    return dict(realised_return=realised, drawdown=drawdown, sharpe=sharpe,days=days,score=value,
                success=days==30 and realised>=goal["target_return_30d"] and
                sharpe is not None and sharpe>=goal["min_sharpe"] and drawdown<goal["max_drawdown"])

def score(trades, goal):
    return metrics(trades,goal)["score"]
