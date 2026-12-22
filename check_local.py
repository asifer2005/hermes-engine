"""Offline phase 3 check. The real paper ledger is never modified."""
import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from hermes_trading import REFLECTIONS_ENABLED, ROOT, config
from hermes_trading import loop
from hermes_trading.adapters import price, result, SchemaError
from hermes_trading.engine import initial, tick
from hermes_trading.score import score
from hermes_trading.strategies import build_strategy

RSI_YAML = dict(type="rsi_signal", version="01", initial_usdt=1000.0,
                fee_pct_per_side=0.10, slippage_pct_per_side=0.05,
                entry={"direction": "long", "threshold": 30}, stop_loss_pct=2.0,
                position_size_r=0.5, rsi_period=14, exit_rsi=50)

GRID_YAML = dict(type="grid", version="01", initial_usdt=1000.0,
                 fee_pct_per_side=0.10, slippage_pct_per_side=0.05,
                 lower_pct=8.0, upper_pct=8.0, levels=8, spacing_pct=1.0,
                 order_usdt=50.0, max_exposure_pct=60.0)

async def check():
    goal = config("goal")
    assets = goal["asset"]
    assert not REFLECTIONS_ENABLED
    assert assets == ["BTC/USDT", "ETH/USDT", "SOL/USDT"]
    assert [goal[k] for k in ("target_return_30d","max_drawdown","min_sharpe","reflection_every")]==[.3,.2,1.5,5]

    # --- RSI (regresión: debe comportarse idénticamente al motor original) ---
    rsi = build_strategy(RSI_YAML, assets)
    rows=[dict(t=60*i,o=130-i,h=130-i,l=130-i,c=130-i) for i in range(30)]
    tape={asset:list(rows) for asset in assets}
    book=initial(rsi.params,assets)
    tick(book,tape,rsi,goal)
    assert len(book["positions"])==3 and 0<book["cash"]<book["equity"]<1000
    for series in tape.values():
        series.append(dict(t=1800,o=60,h=60,l=60,c=60))
    tick(book,tape,rsi,goal)
    assert book["halted"] and not book["positions"] and len(book["closed"])==3
    assert abs(sum(t["net_usdt"] for t in book["closed"])+1000-book["cash"])<1e-8
    assert score(book["closed"],goal)==-1
    tick(book,tape,rsi,goal)
    assert len(book["closed"])==3
    exact=initial(rsi.params,assets)
    exact["cash"]=800
    tick(exact,tape,rsi,goal)
    assert exact["halted"] and not exact["positions"]
    try:
        await loop.pull("price",AsyncMock(return_value={"schema_version":2}),{"price":0})
    except SchemaError:
        pass
    else:
        raise AssertionError("Schema mismatch must halt execution")

    # Reinicio byte-idéntico del worker. Se parchea loop.config para no depender
    # del strategy.yaml en disco (cubre el bug latente de STATE partido entre
    # __init__.config y loop.STATE).
    with TemporaryDirectory(dir=ROOT) as temp:
        path=Path(temp)
        (path/"trades.jsonl").touch()
        with patch.object(loop,"STATE",path), \
             patch.object(loop,"config",lambda name:RSI_YAML if name=="strategy" else goal), \
             patch.object(loop,"pull",AsyncMock(
                side_effect=lambda name,*_:result("synthetic",tape if name=="price" else {}))):
            await loop.worker(assets,goal,True)
            snapshot=(path/"portfolio.json").read_bytes()
            await loop.worker(assets,goal,True)
            assert (path/"portfolio.json").read_bytes()==snapshot

    # placeholders sin rellenar (repo público) => arranque rechazado
    try:
        build_strategy(dict(RSI_YAML, version="<version>"), assets)
    except ValueError as e:
        assert "Placeholder" in str(e)
    else:
        raise AssertionError("placeholder sin rellenar debe rechazarse")

    # --- GRID ---
    grid = build_strategy(GRID_YAML, ["BTC/USDT"])

    # tipo desconocido => rechazado
    try:
        build_strategy(dict(GRID_YAML, type="inexistente"), ["BTC/USDT"])
    except ValueError as e:
        assert "desconocido" in str(e)
    else:
        raise AssertionError("tipo desconocido debe rechazarse")

    # spacing inválido (regla de oro) => arranque rechazado
    try:
        build_strategy(dict(GRID_YAML, spacing_pct=0.5), ["BTC/USDT"])
    except ValueError as e:
        assert "Regla de oro" in str(e)
    else:
        raise AssertionError("spacing insuficiente debe rechazarse")

    # cap de exposición => arranque rechazado (8*100=800 > 600)
    try:
        build_strategy(dict(GRID_YAML, order_usdt=100.0), ["BTC/USDT"])
    except ValueError as e:
        assert "cap de exposición" in str(e)
    else:
        raise AssertionError("cap de exposición debe rechazarse")

    # grid multi-activo => rechazado
    try:
        build_strategy(GRID_YAML, ["BTC/USDT", "ETH/USDT"])
    except ValueError as e:
        assert "único activo" in str(e)
    else:
        raise AssertionError("grid multi-activo debe rechazarse")

    # round-trip: ancla -> compra nivel 99 -> venta en 100 (conservación de caja + beneficio)
    gbook = initial(grid.params, ["BTC/USDT"])
    grid.initialize(gbook)
    gtape = {"BTC/USDT": [dict(t=0, o=100.0, h=100.0, l=100.0, c=100.0)]}
    tick(gbook, gtape, grid, goal)                      # fija ancla=100
    assert gbook["strategy_state"]["anchor"] == 100.0
    gtape["BTC/USDT"].append(dict(t=60, o=100.0, h=100.0, l=99.0, c=99.0))
    tick(gbook, gtape, grid, goal)                      # compra nivel 99
    assert list(gbook["strategy_state"]["open_buys"]) == [0]
    gtape["BTC/USDT"].append(dict(t=120, o=99.0, h=100.0, l=99.0, c=100.0))
    tick(gbook, gtape, grid, goal)                      # vende en 100
    assert not gbook["strategy_state"]["open_buys"] and not gbook["positions"]
    assert abs(sum(t["net_usdt"] for t in gbook["closed"]) + 1000 - gbook["cash"]) < 1e-8
    assert sum(t["net_usdt"] for t in gbook["closed"]) > 0

    # halt por ruptura de rango (cierre < límite inferior => cerrar todo y parar)
    hbook = initial(grid.params, ["BTC/USDT"])
    grid.initialize(hbook)
    htape = {"BTC/USDT": [dict(t=0, o=100.0, h=100.0, l=100.0, c=100.0)]}
    tick(hbook, htape, grid, goal)                       # ancla=100
    htape["BTC/USDT"].append(dict(t=60, o=100.0, h=100.0, l=99.0, c=99.0))
    tick(hbook, htape, grid, goal)                       # compra nivel 99
    assert hbook["positions"]
    htape["BTC/USDT"].append(dict(t=120, o=95.0, h=95.0, l=91.0, c=91.0))  # cierre 91 < 92
    tick(hbook, htape, grid, goal)
    assert hbook["halted"] and hbook["strategy_state"]["halted"]
    assert not hbook["positions"] and not hbook["strategy_state"]["open_buys"]

    # Reinicio del worker con compras abiertas: la cartera pasa por JSON.
    rows = [dict(t=0, o=100.0, h=100.0, l=100.0, c=100.0)]
    ggoal = dict(goal, asset=["BTC/USDT"])
    with TemporaryDirectory(dir=ROOT) as temp:
        path = Path(temp)
        with patch.object(loop, "STATE", path), \
             patch.object(loop, "config", lambda name: GRID_YAML if name == "strategy" else ggoal), \
             patch.object(loop, "pull", AsyncMock(
                side_effect=lambda name, *_: result("synthetic", {"BTC/USDT": rows} if name == "price" else {}))):
            def saved():
                return loop.json.loads((path/"portfolio.json").read_text(encoding="utf-8"))
            await loop.worker(["BTC/USDT"], ggoal, True)           # ancla=100
            rows.append(dict(t=60, o=100.0, h=100.0, l=99.0, c=99.0))
            await loop.worker(["BTC/USDT"], ggoal, True)           # compra nivel 99
            assert list(saved()["strategy_state"]["open_buys"]) == ["0"]
            # Parada de tres horas: se reconstruye minuto a minuto y no recompra el nivel.
            rows += [dict(t=60*i, o=99.0, h=99.5, l=99.0, c=99.0) for i in range(2, 182)]
            await loop.worker(["BTC/USDT"], ggoal, True)
            book = saved()
            assert book["last"] == 182*60 and list(book["strategy_state"]["open_buys"]) == ["0"]
            rows.append(dict(t=60*182, o=99.0, h=100.0, l=99.0, c=100.0))
            await loop.worker(["BTC/USDT"], ggoal, True)           # vende en 100
            book = saved()
            assert not book["positions"] and [t["reason"] for t in book["closed"]] == ["grid_sell_0"]

    # Paginación: con ``since`` llegan todas las velas desde la parada, sin huecos.
    now, since = 6_000_000, 6_000_000 - 3000*60
    async def klines(url, params, headers):
        first, last = params["startTime"]//1000, (params["endTime"]+1)//1000
        page = range(first, last, 60)[:params["limit"]]
        return SimpleNamespace(json=lambda: [[t*1000, "100", "100", "100", "100"] for t in page])
    with patch.object(price, "get", klines), patch.object(price, "settings", dict), \
         patch.object(price.time, "time", lambda: now):
        assert len((await price.fetch(["BTC/USDT"]))["data"]["BTC/USDT"]) == price.WINDOW
        bars = (await price.fetch(["BTC/USDT"], since))["data"]["BTC/USDT"]
    assert len(bars) == 3000 + price.WINDOW and bars[-1]["t"] == now - 60
    assert len(price.window(bars, since + 60)) == price.WINDOW

    # El contexto informativo nunca detiene el worker; el precio sí.
    down, broken = AsyncMock(side_effect=OSError("caída")), AsyncMock(return_value={"schema_version": 2})
    for name in ("macro", "news", "onchain"):
        assert await loop.pull(name, down, {name: 4}) is None
        assert await loop.pull(name, broken, {name: 0}) is None
    try:
        await loop.pull("price", down, {"price": 4})
    except RuntimeError as e:
        assert "Circuito abierto" in str(e)
    else:
        raise AssertionError("cinco fallos de precio deben detener el worker")

    print("OK: portfolio, fees, 20% halt, score, schema, restart, "
          "grid (golden rule, exposure cap, range halt), RSI regression.")

if __name__=="__main__":
    asyncio.run(check())