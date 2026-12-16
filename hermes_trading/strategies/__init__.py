"""Registro de estrategias y resolución data-driven del type declarado en strategy.yaml."""
from .grid import Grid
from .rsi_signal import RsiSignal

REGISTRY = {
    "rsi_signal": RsiSignal,
    "grid": Grid,
}


def build_strategy(strategy_yaml, assets):
    if not isinstance(strategy_yaml, dict):
        raise ValueError("strategy.yaml debe ser un diccionario.")
    name = strategy_yaml.get("type")
    if name not in REGISTRY:
        raise ValueError(
            f"Tipo de estrategia desconocido: {name!r}. "
            f"Tipos válidos: {', '.join(sorted(REGISTRY))}.")
    cls = REGISTRY[name]
    params = cls.validate(strategy_yaml, assets)
    return cls(params, assets)