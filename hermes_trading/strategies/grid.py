"""Estrategia Grid: escalera de compras bajo un ancla y ventas en cada nivel.

Reglas de fill (peor caso dentro de la vela):
- Compra del nivel L: se rellena si bar.l <= L, ejecutando a min(L, bar.o).
  (bar.o < L => gap bajista, se compra a bar.o que es mejor; bar.o >= L => se compra a L.)
- Venta del nivel S: se rellena si bar.h >= S, ejecutando a max(S, bar.o) (peor caso simétrico).
- Sin doble fill del mismo nivel en la misma vela (conjunto ``touched``).
- Notional mínimo por nivel >= 10 USDT (validado en arranque: order_usdt >= 10).

Convención off-by-one: un nivel de compra se rellena si level_price >= lower
(el nivel más profundo puede coincidir con el límite inferior) y el stop se
dispara solo si el cierre es ESTRICTAMENTE menor que lower. Se valida en
arranque levels*spacing_pct <= lower_pct para que no haya niveles muertos.

Estado persistido en book["strategy_state"]: anchor (float|None), open_buys
(dict idx -> qty) y halted (bool). Cambiar la estructura del grid con un
portfolio.json existente exige borrarlo (el ancla y la escalera persisten).
"""
from .base import Strategy


class Grid(Strategy):
    type = "grid"

    @classmethod
    def validate(cls, params, assets):
        if len(assets) != 1:
            raise ValueError(f"grid opera sobre un único activo; recibidos {len(assets)}: {assets}.")
        cls._validate_common(params)
        cls._num(params, "lower_pct", lo=0)
        cls._num(params, "upper_pct", lo=0)
        cls._num(params, "spacing_pct", lo=0)
        cls._num(params, "levels", lo=1, integer=True)
        cls._num(params, "order_usdt", lo=10)  # notional mínimo Binance Spot
        cls._num(params, "max_exposure_pct", lo=0, hi=100)
        if not params["lower_pct"] > 0 or not params["spacing_pct"] > 0:
            raise ValueError("'lower_pct' y 'spacing_pct' deben ser > 0.")

        # REGLA DE ORO: spacing >= 3x coste round-trip (fees + slippage de ida y vuelta).
        round_trip = 2 * (params["fee_pct_per_side"] + params["slippage_pct_per_side"])
        if params["spacing_pct"] < 3 * round_trip:
            raise ValueError(
                f"spacing_pct ({params['spacing_pct']}%) < 3x coste round-trip "
                f"({round(3 * round_trip, 4)}%). Regla de oro incumplida.")

        # La escalera debe caber dentro del rango.
        if params["levels"] * params["spacing_pct"] > params["lower_pct"]:
            raise ValueError("levels*spacing_pct supera lower_pct: la escalera no cabe en el rango.")

        # Cap de exposición total.
        cap_usdt = (params["max_exposure_pct"] / 100) * params["initial_usdt"]
        if params["order_usdt"] * params["levels"] > cap_usdt:
            raise ValueError(
                f"cap de exposición superado: order_usdt*levels "
                f"({params['order_usdt'] * params['levels']}) > max_exposure_pct*equity ({cap_usdt}).")
        return params

    def min_bars(self):
        return 0  # necesita una vela (len(r) > 0), cubierto por el bucle de loop

    def initialize(self, book):
        if not book.get("strategy_state"):
            book["strategy_state"] = {"anchor": None, "open_buys": {}, "halted": False}
        # JSON guarda las claves como texto: al recargar la cartera vuelven a ser enteros.
        st = book["strategy_state"]
        st["open_buys"] = {int(idx): qty for idx, qty in st["open_buys"].items()}

    def _levels(self, anchor):
        p = self.params
        spacing = p["spacing_pct"] / 100
        return {idx: {"buy": anchor * (1 - (idx + 1) * spacing),
                      "sell": anchor * (1 - idx * spacing)}
                for idx in range(int(p["levels"]))}

    def on_tick(self, book, data, ctx):
        p = self.params
        asset = self.assets[0]
        bar = data[asset][-1]
        st = book["strategy_state"]

        if st["halted"]:
            return

        # 1. Ancla = precio del primer tick con estado limpio (sin re-centrado).
        if st["anchor"] is None:
            if book["positions"]:
                raise RuntimeError("Grid con estado limpio no debe tener posiciones abiertas.")
            st["anchor"] = bar["c"]
            return

        anchor = st["anchor"]
        lower = anchor * (1 - p["lower_pct"] / 100)
        levels = self._levels(anchor)

        # 2. Stop: cierre por debajo del límite inferior => cerrar todo y parar (permanente).
        if bar["c"] < lower:
            ctx.close_all("grid_range_breach")
            st["open_buys"] = {}
            st["halted"] = True
            book["halted"] = True
            ctx.mark()
            return

        touched = set()  # niveles afectados esta vela (evita doble fill en la misma vela)

        # 3. Escalera de ventas: cada nivel retenido se vende en su nivel de venta.
        for idx in sorted(st["open_buys"]):
            sell_price = levels[idx]["sell"]
            if bar["h"] >= sell_price:
                qty = st["open_buys"][idx]
                ctx.sell(asset, max(sell_price, bar["o"]), qty, f"grid_sell_{idx}")
                del st["open_buys"][idx]
                touched.add(idx)

        ctx.mark()
        if book["halted"]:
            return

        # 4. Compras: niveles en reposo bajo el ancla (nunca por debajo del límite inferior).
        for idx in range(int(p["levels"])):
            if idx in st["open_buys"] or idx in touched:
                continue
            buy_price = levels[idx]["buy"]
            if buy_price < lower:
                continue
            if bar["l"] <= buy_price:
                fill = min(buy_price, bar["o"])  # peor caso dentro de la vela
                qty = ctx.buy(asset, fill, p["order_usdt"])
                st["open_buys"][idx] = qty
                touched.add(idx)
            if book["halted"]:
                break
        ctx.mark()