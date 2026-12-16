import asyncio
import math
import time
from . import get, result, SchemaError
from .. import config, settings

async def fetch(assets=None):
    assets = assets or config("goal")["asset"]
    key = settings().get("EXCHANGE_API_KEY")
    base = "https://api.binance.com" if key else "https://data-api.binance.vision"
    end = int(time.time()) // 60 * 60
    async def candles(pair):
        response = await get(base + "/api/v3/klines", params={
            "symbol": pair.replace("/", ""), "interval": "1m", "limit": 120, "endTime": end*1000-1
        }, headers={"X-MBX-APIKEY": key} if key else {})
        bars = []
        for row in response.json():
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
