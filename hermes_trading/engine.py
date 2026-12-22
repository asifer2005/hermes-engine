"""Motor contable y de riesgo genérico. La estrategia decide; el motor contabiliza."""
from .score import metrics


def initial(params, assets):
    capital = params["initial_usdt"]
    return dict(initial=capital, cash=capital, peak=capital, equity=capital, max_dd=0,
                assets=list(assets), positions={}, closed=[], halted=False, last=0, start=None,
                strategy_state={})


class Engine:
    """Contabilidad y riesgo globales: fees, slippage, halt por drawdown."""

    def __init__(self, book, goal, params, t, data):
        self.book = book
        self.goal = goal
        self.params = params
        self.t = t
        self.data = data
        self.fee = params["fee_pct_per_side"] / 100
        self.slip = params["slippage_pct_per_side"] / 100
        self._first_close = len(book["closed"])

    def buy(self, asset, fill, cost, stop=None):
        """Abrir o acumular posición a precio medio ponderado. Devuelve la cantidad rellenada."""
        qty = cost / (fill * (1 + self.fee))
        p = self.book["positions"].get(asset)
        if p is None:
            self.book["positions"][asset] = dict(
                opened=self.t, entry=fill, qty=qty,
                entry_fee=qty * fill * self.fee, cost=cost,
                stop=stop, version=self.params.get("version"))
        else:
            total = p["qty"] + qty
            p["entry"] = (p["entry"] * p["qty"] + fill * qty) / total
            p["qty"] = total
            p["entry_fee"] += qty * fill * self.fee
            p["cost"] += cost
            if stop is not None:
                p["stop"] = stop
        self.book["cash"] -= cost
        return qty

    def sell(self, asset, price, qty=None, reason=""):
        """Liquidar toda la posición (qty=None) o una parte. Devuelve los proceeds."""
        p = self.book["positions"].get(asset)
        if p is None:
            return 0.0
        fill = price * (1 - self.slip)
        if qty is None:
            qty = p["qty"]
        qty = min(qty, p["qty"])
        if qty <= 0:
            return 0.0
        share = qty / p["qty"]
        proceeds = qty * fill * (1 - self.fee)
        exit_fee = qty * fill * self.fee
        cost_basis = p["cost"] * share
        entry_fee_basis = p["entry_fee"] * share
        self.book["cash"] += proceeds
        self.book["closed"].append(dict(
            opened=p["opened"], entry=p["entry"], qty=qty,
            asset=asset, closed=self.t, exit=fill,
            net_usdt=proceeds - cost_basis,
            entry_fee=entry_fee_basis, exit_fee=exit_fee,
            cost=cost_basis, reason=reason,
            stop=p.get("stop"), version=p.get("version"),
            initial_usdt=self.book["initial"], portfolio_start=self.book["start"]))
        p["qty"] -= qty
        p["cost"] -= cost_basis
        p["entry_fee"] -= entry_fee_basis
        if p["qty"] <= 1e-12:  # residuo de coma flotante tras ventas parciales
            del self.book["positions"][asset]
        return proceeds

    def close_all(self, reason=""):
        for a in list(self.book["positions"]):
            self.sell(a, self.data[a][-1]["c"], None, reason)

    def mark(self):
        positions = self.book["positions"]
        equity = self.book["cash"] + sum(
            p["qty"] * self.data[a][-1]["c"] * (1 - self.slip) * (1 - self.fee)
            for a, p in positions.items())
        self.book["equity"] = equity
        self.book["peak"] = max(self.book["peak"], equity)
        dd = (self.book["peak"] - equity) / self.book["peak"]
        self.book["max_dd"] = max(self.book["max_dd"], dd)
        if equity <= self.book["peak"] * (1 - self.goal["max_drawdown"]):
            self.book["halted"] = True
            self.close_all("portfolio_drawdown")

    def finalize(self):
        for trade in self.book["closed"][self._first_close:]:
            trade["portfolio_drawdown"] = self.book["max_dd"]
        self.book["metrics"] = metrics(self.book["closed"], self.goal, self.t,
                                       self.book["start"], self.book["max_dd"])


def tick(book, data, strategy, goal):
    """Un minuto cerrado sincronizado. Costs apply to buys and liquidations."""
    t = next(iter(data.values()))[-1]["t"] + 60
    if t <= book["last"] or book["halted"]:
        return
    if book["positions"] and t - book["last"] != 60:
        raise RuntimeError("Faltan minutos con posiciones abiertas. Revisa el historial antes de continuar.")
    if book["start"] is None:
        book["start"] = t
    book["last"] = t
    engine = Engine(book, goal, strategy.params, t, data)
    strategy.on_tick(book, data, engine)
    engine.finalize()