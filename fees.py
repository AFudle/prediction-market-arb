"""
Taker fee formulas for both venues, exact Decimal arithmetic. Kalshi from the
2022 CFTC filing (data/raw/docs/kalshi-fee-schedule-cftc-2022_extract.txt) with
the rounding the current fee_rounding doc page states; Polymarket from the
trading fees doc page. Makers pay nothing on either venue.
"""

from decimal import Decimal, ROUND_CEILING

# "fees = round up (0.07 x C x P x (1-P))", general schedule, 12 Sep 2022 filing.
KALSHI_GENERAL_RATE = Decimal("0.07")
# Fee rounding page: trade fee rounded up to the nearest $0.000001; non-direct
# member balances aligned to $0.01. The prereg uses micro as primary and cent
# as sensitivity.
KALSHI_MICRO = Decimal("0.000001")
CENT = Decimal("0.01")
# USDC has 6 decimals; the Polymarket page gives no rounding rule, so this is my
# choice and it is the conservative direction.
USDC_UNIT = Decimal("0.000001")


def kalshi_taker_fee(contracts: Decimal, price: Decimal, rounding: str = "micro",
                     rate: Decimal = KALSHI_GENERAL_RATE) -> Decimal:
    # P in dollars (50 cents is 0.5), C contracts; rounding "micro" or "cent".
    raw = rate * contracts * price * (1 - price)
    unit = KALSHI_MICRO if rounding == "micro" else CENT
    return raw.quantize(unit, rounding=ROUND_CEILING)


def poly_taker_fee(shares: Decimal, price: Decimal, fee_rate: Decimal) -> Decimal:
    # fee = C x feeRate x p x (1 - p), feeRate from the market object.
    raw = shares * fee_rate * price * (1 - price)
    return raw.quantize(USDC_UNIT, rounding=ROUND_CEILING)


def poly_fee_rate(market: dict) -> Decimal | None:
    # Gamma market objects carry feesEnabled and feeSchedule.rate (probe). A
    # market with fees disabled is fee-free; a missing schedule is unknown.
    if market.get("feesEnabled") is False:
        return Decimal(0)
    schedule = market.get("feeSchedule") or {}
    if "rate" in schedule and schedule["rate"] is not None:
        return Decimal(str(schedule["rate"]))
    return None
