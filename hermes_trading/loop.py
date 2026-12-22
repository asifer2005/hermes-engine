import asyncio
from contextlib import contextmanager
import json
import os
import time
from xml.etree.ElementTree import ParseError
import httpx
from . import STATE, config, dump, save, settings
from .adapters import SchemaError, price, onchain, news, macro
from .engine import initial, tick
from .strategies import build_strategy

@contextmanager
def exclusive():
    with (STATE/"worker.lock").open("a+b") as lock:
        lock.seek(0)
        if os.name=="nt":
            import msvcrt
            msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(lock,fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield

async def pull(name, fetch, failures):
    # Solo el precio decide operaciones. Un fallo del contexto degrada el
    # heartbeat, pero nunca detiene el worker.
    required=name=="price"
    for attempt in range(4):
        try:
            response=await fetch()
            if response["schema_version"]!=1 or not response["source"] or response["data"] is None:
                raise SchemaError("Contrato de datos incompatible")
            failures[name]=0
            return response
        except (ValueError, KeyError, TypeError, IndexError, ParseError) as error:
            if not required:
                failures[name]+=1
                print(f"Contexto {name} no disponible: {type(error).__name__}",flush=True)
                return None
            raise SchemaError(f"Esquema inválido en {name}") from error
        except (httpx.HTTPError,OSError) as error:
            failures[name]+=1
            if failures[name]>=5 and not required:
                print(f"Contexto {name} no disponible: {type(error).__name__}",flush=True)
                return None
            if failures[name]>=5:
                raise RuntimeError(f"Circuito abierto en {name} tras cinco fallos consecutivos") from None
            if attempt==3:
                return None
            await asyncio.sleep(2**attempt)

def heartbeat(status,**data):
    save(STATE/"heartbeat.json",dump(dict(timestamp=time.time(),status=status,mode="paper",
           reflections_enabled=False,**data)))

def export(book):
    # Recoverable projection of the atomic ledger, including after an interrupted export.
    save(STATE/"trades.jsonl","".join(dump(t)+"\n" for t in book["closed"]))

async def worker(assets,goal,once):
    settings()
    with exclusive():
        ledger=STATE/"portfolio.json"
        strategy=build_strategy(config("strategy"),assets)
        book=json.loads(ledger.read_text(encoding="utf-8")) if ledger.exists() else initial(strategy.params,assets)
        strategy.initialize(book)  # idempotente: solo siembra strategy_state si falta
        if book["assets"]!=assets:
            raise ValueError("La cartera guardada tiene una lista de activos distinta.")
        if not ledger.exists() and (STATE/"trades.jsonl").exists() and (STATE/"trades.jsonl").stat().st_size:
            raise RuntimeError("Falta el estado de cartera de las operaciones guardadas.")
        export(book)
        adapters={"price":lambda:price.fetch(assets,book["last"] if book["positions"] else None),"onchain":onchain.fetch,"news":news.fetch,"macro":macro.fetch}
        failures=dict.fromkeys(adapters,0)
        print("Booting hermes-engine worker (paper)",flush=True)
        try:
            while not book["halted"]:
                # Re-resuelve y re-valida la estrategia en cada recarga de config.
                strategy=build_strategy(config("strategy"),assets)
                responses=await asyncio.gather(*(pull(k,f,failures) for k,f in adapters.items()))
                context=dict(zip(adapters,responses))
                prices=context.pop("price")
                if prices:
                    data=prices["data"]
                    latest=data[assets[0]][-1]["t"]+60
                    # Catch up existing positions minute by minute after transient outages.
                    begin=book["last"]+60 if book["positions"] else latest
                    for end in range(begin,latest+1,60):
                        samples={a:price.window(rows,end) for a,rows in data.items()}
                        if not all(len(r)>strategy.min_bars() and r[-1]["t"]+60==end for r in samples.values()):
                            raise RuntimeError("Faltan minutos para reconstruir la cartera")
                        tick(book,samples,strategy,goal)
                        if book["halted"]:
                            break
                    save(ledger,dump(book))
                    export(book)
                status="halted" if book["halted"] else "degraded" if any(failures.values()) else "finished" if once else "running"
                heartbeat(status,context=context,failures=failures,cutoff=book["last"],equity=book["equity"],
                          metrics=book.get("metrics"),closed=len(book["closed"]))
                if once or book["halted"]:
                    return
                await asyncio.sleep(60-time.time()%60+1)
            heartbeat("halted",metrics=book.get("metrics"))
        except asyncio.CancelledError:
            heartbeat("stopped")
            raise
        except Exception as error:
            heartbeat("error",reason=type(error).__name__,failures=failures)
            raise
