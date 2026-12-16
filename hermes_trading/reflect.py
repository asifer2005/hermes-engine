"""Future review interface. Disabled for the local lesson."""
import argparse
import json
import subprocess
from copy import deepcopy
import yaml
from . import REFLECTIONS_ENABLED, STATE, config, dump, save
from .loop import exclusive
from .score import metrics

def reflect(hermes):
    if not REFLECTIONS_ENABLED:
        raise SystemExit("Revisiones desactivadas hasta recibir la lección corregida.")
    with exclusive():
        strategy=config("strategy")
        goal=config("goal")
        trades=[json.loads(line) for line in (STATE/"trades.jsonl").read_text(encoding="utf-8").splitlines()]
        journal=STATE/"hypotheses.jsonl"
        history=journal.read_text(encoding="utf-8")
        last=json.loads(history.splitlines()[-1])["closed"] if history else 0
        if len(trades)-last<goal["reflection_every"]:
            return
        stats=metrics(trades,goal)
        if hermes:
            prompt=("Propose one change. Return only JSON with field (entry.threshold or stop_loss_pct), "
                    "value (number) and reason. "+dump(dict(trades=trades[-25:],strategy=strategy,metrics=stats,goal=goal)))
            response=subprocess.run(["hermes","chat","-q",prompt],check=True,capture_output=True,text=True,timeout=120)
            change=json.loads(response.stdout)
        elif stats["drawdown"]>=goal["max_drawdown"]:
            change=dict(field="stop_loss_pct",value=round(strategy["stop_loss_pct"]-.2,2),reason="Drawdown")
        elif stats["realised_return"]<goal["target_return_30d"]:
            change=dict(field="entry.threshold",value=strategy["entry"]["threshold"]+2,reason="Rentabilidad")
        else:
            return
        candidate=deepcopy(strategy)
        field,value=change["field"],float(change["value"])
        if field=="entry.threshold" and 1<=value<strategy["exit_rsi"]:
            candidate["entry"]["threshold"]=value
        elif field=="stop_loss_pct" and .2<=value<=5:
            candidate["stop_loss_pct"]=value
        else:
            raise ValueError("Cambio fuera de los parámetros operativos permitidos")
        if candidate==strategy:
            return
        version=int(strategy["version"])
        candidate["version"]=f"{version+1:02d}"
        file=STATE/"strategy.yaml"
        archive=STATE/"history"/f"v{version:04d}.yaml"
        with archive.open("x",encoding="utf-8") as f:
            f.write(file.read_text(encoding="utf-8"))
        record=dict(closed=len(trades),version=candidate["version"],field=field,value=value,reason=change["reason"])
        save(journal,history+dump(record)+"\n")
        save(file,yaml.safe_dump(candidate,sort_keys=False))

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    modes=parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--fallback",action="store_true")
    modes.add_argument("--hermes",action="store_true")
    reflect(parser.parse_args().hermes)
