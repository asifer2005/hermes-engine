import argparse
import asyncio
import re
from . import config, settings
from .loop import worker

def main():
    parser=argparse.ArgumentParser(description="Simulador local de una cartera en USDT.")
    parser.add_argument("--asset",nargs="+",help="Pares al contado, por ejemplo BTC/USDT ETH/USDT")
    parser.add_argument("--once",action="store_true",help="Procesar un solo minuto")
    args=parser.parse_args()
    settings()
    goal=config("goal")
    assets=args.asset or goal["asset"]
    if isinstance(assets,str):
        assets=[assets]
    if not assets or len(set(assets))!=len(assets) or not all(re.fullmatch(r"[A-Z0-9]+/USDT",a) for a in assets):
        parser.error("Se requieren pares distintos cotizados en USDT")
    asyncio.run(worker(assets,goal,args.once))

if __name__=="__main__":
    main()
