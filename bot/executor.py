import time

from .exchange import round_price


class Executor:
    def __init__(self, cfg, ex, state, notify):
        self.cfg = cfg
        self.ex = ex
        self.state = state
        self.notify = notify

    def enter(self, symbol: str, price: float, amount: float, stop: float, tp: float):
        client_id = f"bot{int(time.time() * 1000)}"
        risk_quote = (price - stop) * amount

        if self.cfg.dry_run:
            pos_id = self.state.add_position(
                symbol=symbol, amount=amount, entry=price, stop=stop, tp=tp,
                risk_quote=risk_quote, client_id=client_id,
            )
            self.notify.send(f"[DRY] BUY {symbol} {amount} @ {price:.2f} stop {stop:.2f}")
            return pos_id

        order = self.ex.create_order(
            symbol, "market", "buy", amount, params={"newClientOrderId": client_id}
        )
        fill = float(order.get("average") or order.get("price") or price)
        pos_id = self.state.add_position(
            symbol=symbol, amount=amount, entry=fill, stop=stop, tp=tp,
            risk_quote=risk_quote, client_id=client_id,
        )
        self._place_stop(pos_id, symbol, amount, stop)
        self.notify.send(f"BUY {symbol} {amount} @ {fill:.2f} stop {stop:.2f}")
        return pos_id

    def _place_stop(self, pos_id: int, symbol: str, amount: float, stop: float) -> None:
        try:
            limit = round_price(self.ex, symbol, stop * 0.999)
            order = self.ex.create_order(
                symbol, "stop_loss_limit", "sell", amount,
                price=limit, params={"stopPrice": round_price(self.ex, symbol, stop)},
            )
            self.state.set_stop_order(pos_id, order["id"])
        except Exception as exc:
            self.notify.send(f"WARN: protective stop not placed ({exc})")

    def move_stop(self, pos_id: int, symbol: str, amount: float, new_stop: float):
        old_order = self.state.stop_order_id(pos_id)
        self.state.update_stop(pos_id, new_stop)
        if self.cfg.dry_run or not old_order:
            return
        try:
            self.ex.cancel_order(old_order, symbol)
        except Exception:
            pass
        self._place_stop(pos_id, symbol, amount, new_stop)

    def exit(self, pos_id: int, symbol: str, amount: float, price: float, reason: str):
        old_order = self.state.stop_order_id(pos_id)
        fill = price
        if not self.cfg.dry_run:
            if old_order:
                try:
                    self.ex.cancel_order(old_order, symbol)
                except Exception:
                    pass
            order = self.ex.create_order(symbol, "market", "sell", amount)
            fill = float(order.get("average") or order.get("price") or price)
        self.state.close_position(pos_id, fill)
        self.notify.send(f"SELL {symbol} {amount} @ {fill:.2f} ({reason})")