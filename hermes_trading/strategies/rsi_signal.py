"""Estrategia de referencia del motor: señal RSI sobre velas cerradas de 1 minuto."""
from .base import Strategy


def rsi(bars, period):
    close = [r["c"] for r in bars]
    delta = [b - a for a, b in zip(close, close[1:])]
    if len(delta) < period:
        raise ValueError("Historial insuficiente para RSI")
    gain = sum(max(d, 0) for d in delta[:period]) / period
    loss = sum(max(-d, 0) for d in delta[:period]) / period
    for d in delta[period:]:
        gain = (gain * (period - 1) + max(d, 0)) / period
        loss = (loss * (period - 1) + max(-d, 0)) / period
    return 100 * gain / (gain + loss) if gain + loss else 50


class RsiSignal(Strategy):
    type = "rsi_signal"

    @classmethod
    def validate(cls, params, assets):
        cls._validate_common(params)
        entry = params.get("entry")
        if not isinstance(entry, dict) or entry.get("direction") != "long":
            raise ValueError("rsi_signal exige entry.direction == 'long'.")
        cls._num(entry, "threshold", lo=1, hi=99)
        cls._num(params, "stop_loss_pct", lo=0)
        cls._num(params, "position_size_r", lo=0)
        cls._num(params, "rsi_period", lo=1, integer=True)
        cls._num(params, "exit_rsi", lo=1, hi=99)
        if not params["stop_loss_pct"] > 0 or not params["position_size_r"] > 0:
            raise ValueError("'stop_loss_pct' y 'position_size_r' deben ser > 0.")
        if entry["threshold"] >= params["exit_rsi"]:
            raise ValueError("entry.threshold debe ser < exit_rsi.")
        return params

    def min_bars(self):
        return int(self.params["rsi_period"])

    def on_tick(self, book, data, ctx):
        p = self.params
        stop = p["stop_loss_pct"] / 100
        signals = {a: rsi(rows, p["rsi_period"]) for a, rows in data.items()}
        positions = book["positions"]
        previously_open = set(positions)

        # 1. Gestiona las posiciones abiertas: stop primero, salida por RSI después.
        for a in list(positions):
            bar = data[a][-1]
            if bar["l"] <= positions[a]["stop"]:
                ctx.sell(a, min(bar["o"], positions[a]["stop"]), None, "stop")
            elif signals[a] >= p["exit_rsi"]:
                ctx.sell(a, bar["c"], None, "rsi_exit")
        ctx.mark()

        # 2. Entradas: 1R = position_size_r% del equity, capado por caja y cuota igualitaria.
        for a in data:
            if book["halted"] or a in previously_open or signals[a] > p["entry"]["threshold"]:
                continue
            risk = book["equity"] * p["position_size_r"] / 100
            stop_cost = 1 - (1 - stop) * (1 - ctx.slip) * (1 - ctx.fee) / (1 + ctx.fee)
            cost = min(book["cash"], book["equity"] / len(data), risk / stop_cost)
            if cost <= 0:
                continue
            fill = data[a][-1]["c"] * (1 + ctx.slip)
            ctx.buy(a, fill, cost, stop=fill * (1 - stop))
            ctx.mark()