"""Position sizing."""
import math


def lot_size(balance: float, risk_percent: float, sl_distance: float, money_per_point_per_lot: float,
             step: float = 0.01, min_lot: float = 0.01, max_lot: float = 100.0) -> float:
    """Lots so that hitting the stop loses `risk_percent` of `balance`.

    money_per_point_per_lot: account money gained/lost per 1.00 price move with 1 lot
                             (XAUUSD at most brokers: 100, because 1 lot = 100 oz).
    Returns 0 when even the minimum lot would risk more than allowed.
    """
    if sl_distance <= 0 or balance <= 0:
        return 0.0
    raw = balance * risk_percent / 100 / (sl_distance * money_per_point_per_lot)
    lots = math.floor(raw / step + 1e-9) * step
    lots = min(lots, max_lot)
    return round(lots, 2) if lots >= min_lot else 0.0
