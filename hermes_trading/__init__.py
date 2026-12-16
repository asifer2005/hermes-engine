from pathlib import Path
import json
import os
import yaml

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / "state"
REFLECTIONS_ENABLED = False

def settings():
    path = ROOT / ".env"
    values = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                name, value = line.split("=", 1)
                values[name.strip()] = value.strip().strip('"')
    if values.get("HERMES_TRADING_MODE", "paper") != "paper" or os.getenv("HERMES_TRADING_MODE", "paper") != "paper":
        raise ValueError("Esta versión solo admite simulación.")
    return values

def config(name):
    return yaml.safe_load((STATE / (name + ".yaml")).read_text(encoding="utf-8"))

def dump(data):
    return json.dumps(data, allow_nan=False, ensure_ascii=False)

def save(path, content):
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(content, encoding="utf-8")
    temp.replace(path)
