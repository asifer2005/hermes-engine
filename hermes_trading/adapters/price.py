import asyncio
import math
import time
from . import get, result, SchemaError
from .. import config, settings

WINDOW = 120  # velas que ve la estrategia en cada minuto

def window(rows, end):
    """Las últimas WINDOW velas cerradas antes de ``end`` (minutos consecutivos)."""
    stop = max(0, (end - rows[0]["t"]) // 60)
    return rows[max(0, stop - WINDOW):stop]

async def fetch(assets=None, since=None):
    """Últimas velas; con ``since``, también las necesarias para continuar desde ese minuto."""
    assets = assets or config("goal")["asset"]
    key = settings().get("EXCHANGE_API_KEY")
    base = "https://api.binance.com" if key else "https://data-api.binance.vision"
    end = int(time.time()) // 60 * 60
    start = end - WINDOW*60
    if since:
        start = min(start, since - WINDOW*60)
    async def candles(pair):
        rows = []
        cursor = start
        while cursor < end:
            response = await get(base + "/api/v3/klines", params={
                "symbol": pair.replace("/", ""), "interval": "1m", "limit": 1000,
                "startTime": cursor*1000, "endTime": end*1000-1
            }, headers={"X-MBX-APIKEY": key} if key else {})
            page = response.json()
            if not page:
                break
            rows += page
            cursor = int(page[-1][0])//1000 + 60
        bars = []
        for row in rows:
            t = int(row[0])//1000
            o,h,l,c = map(float, row[1:5])
            if not all(math.isfinite(p) for p in (o,h,l,c)) or not 0 < l <= min(o,c) <= max(o,c) <= h:
                raise SchemaError("OHLC inválido")
            if t % 60 or (bars and t != bars[-1]["t"]+60):
                raise SchemaError("Secuencia de minutos inválida")
            bars.append(dict(t=t, o=o, h=h, l=l, c=c))
        if len(bars)<30 or bars[-1]["t"] != end-60:
            raise OSError("Falta la última vela cerrada")
        return bars
    values = await asyncio.gather(*(candles(a) for a in assets))
    return result("Binance Spot", dict(zip(assets,values)))
