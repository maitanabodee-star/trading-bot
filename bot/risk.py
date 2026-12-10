from dataclasses import dataclass

from .state import State


@dataclass
class RiskDecision:
    ok: bool
    reason: str = ""


class RiskManager:
    def __init__(self, cfg, state: State):
        self.cfg = cfg
        self.state = state

    def check_entry(self, ex, symbol: str, price: float) -> RiskDecision:
        if len(self.state.open_positions()) >= self.cfg.max_open_positions:
            return RiskDecision(False, "max open positions reached")

        if self.state.realized_today() <= -self.cfg.max_daily_loss_quote:
            return RiskDecision(False, "daily loss limit hit")

        book = ex.fetch_order_book(symbol, limit=5)
        bid, ask = book["bids"][0][0], book["asks"][0][0]
        spread_bps = (ask - bid) / ((ask + bid) / 2) * 10_000
        if spread_bps > self.cfg.max_spread_bps:
            return RiskDecision(False, f"spread too wide ({spread_bps:.1f} bps)")

        return RiskDecision(True)

    def size(self, ex, symbol: str, price: float, stop: float) -> float:
        from .exchange import round_amount

        raw = float(self.cfg.quote_alloc) / price
        amount = round_amount(ex, symbol, raw)
        if amount <= 0:
            return 0.0
        cost = amount * price
        min_cost = float(ex.market(symbol)["limits"]["cost"]["min"] or 0)
        if cost < min_cost:
            return 0.0
        return amount