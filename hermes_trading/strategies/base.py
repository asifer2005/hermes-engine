"""Clase base de estrategia e interfaz común.

Cada tipo registrado debe implementar:
- ``type`` (atributo de clase, clave del registro).
- ``validate(cls, params, assets)`` -> params validados o ValueError con mensaje claro.
- ``min_bars(self)`` -> int, nº mínimo de velas necesarias para decidir.
- ``initialize(self, book)`` -> siembra ``book["strategy_state"]`` (idempotente).
- ``on_tick(self, book, data, ctx)`` -> decide órdenes vía ctx.buy/ctx.sell/ctx.mark/ctx.close_all.
"""


class Strategy:
    type = None  # clave de registro, p.ej. "rsi_signal"

    def __init__(self, params, assets):
        self.params = params
        self.assets = list(assets)

    @classmethod
    def _no_placeholder(cls, params):
        """Rechaza placeholders sin rellenar (el repo público usa '<...>' o '')."""
        def walk(node, path=""):
            if isinstance(node, dict):
                for k, v in node.items():
                    walk(v, f"{path}.{k}" if path else str(k))
            elif isinstance(node, list):
                for i, v in enumerate(node):
                    walk(v, f"{path}[{i}]")
            elif isinstance(node, str):
                if node == "" or ("<" in node and ">" in node):
                    raise ValueError(f"Placeholder sin rellenar en '{path}': {node!r}.")
        walk(params)

    @classmethod
    def _num(cls, params, key, lo=None, hi=None, integer=False):
        if key not in params:
            raise ValueError(f"Falta el parámetro '{key}'.")
        v = params[key]
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise ValueError(f"'{key}' debe ser numérico; recibido {v!r}.")
        if integer and not float(v).is_integer():
            raise ValueError(f"'{key}' debe ser entero; recibido {v!r}.")
        if lo is not None and v < lo:
            raise ValueError(f"'{key}' debe ser >= {lo}; recibido {v}.")
        if hi is not None and v > hi:
            raise ValueError(f"'{key}' debe ser <= {hi}; recibido {v}.")
        return v

    @classmethod
    def _validate_common(cls, params):
        cls._no_placeholder(params)
        if "version" not in params or not isinstance(params["version"], str) or not params["version"].strip():
            raise ValueError("Falta 'version' (string no vacío).")
        cls._num(params, "initial_usdt", lo=0)
        if not params["initial_usdt"] > 0:
            raise ValueError("'initial_usdt' debe ser > 0.")
        cls._num(params, "fee_pct_per_side", lo=0)
        cls._num(params, "slippage_pct_per_side", lo=0)

    @classmethod
    def validate(cls, params, assets):
        raise NotImplementedError

    def min_bars(self):
        return 0

    def initialize(self, book):
        book.setdefault("strategy_state", {})

    def on_tick(self, book, data, ctx):
        raise NotImplementedError