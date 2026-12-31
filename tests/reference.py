"""The same contracts priced by QuantLib, an independent library used in the industry."""

from __future__ import annotations

import QuantLib as ql

from pricing import Contract
from pricing.heston import HestonParameters

TODAY = ql.Date(15, 1, 2026)
DAY_COUNT = ql.Actual365Fixed()


def days(contract: Contract) -> int:
    whole = round(contract.maturity * 365)
    assert abs(whole - contract.maturity * 365) < 1e-9, "QuantLib dates need whole days"
    return whole


def _curves(c: Contract):
    ql.Settings.instance().evaluationDate = TODAY
    spot = ql.QuoteHandle(ql.SimpleQuote(c.spot))
    rate = ql.YieldTermStructureHandle(ql.FlatForward(TODAY, c.rate, DAY_COUNT))
    dividend = ql.YieldTermStructureHandle(ql.FlatForward(TODAY, c.dividend, DAY_COUNT))
    return spot, dividend, rate


def _process(c: Contract):
    spot, dividend, rate = _curves(c)
    volatility = ql.BlackVolTermStructureHandle(
        ql.BlackConstantVol(TODAY, ql.NullCalendar(), c.volatility, DAY_COUNT)
    )
    return ql.BlackScholesMertonProcess(spot, dividend, rate, volatility)


def _kind(c: Contract):
    return ql.Option.Call if c.kind == "call" else ql.Option.Put


def vanilla(c: Contract, steps: int = 1000):
    """An option object: call NPV(), delta(), gamma(), theta()... on it."""
    expiry = TODAY + days(c)
    process = _process(c)
    if c.style == "european":
        exercise = ql.EuropeanExercise(expiry)
        engine = ql.AnalyticEuropeanEngine(process)
    else:
        exercise = ql.AmericanExercise(TODAY, expiry)
        engine = ql.FdBlackScholesVanillaEngine(process, steps, steps)
    option = ql.VanillaOption(ql.PlainVanillaPayoff(_kind(c), c.strike), exercise)
    option.setPricingEngine(engine)
    return option


def barrier(c: Contract, level: float, barrier_type: str) -> float:
    kinds = {
        "down-and-out": ql.Barrier.DownOut,
        "down-and-in": ql.Barrier.DownIn,
        "up-and-out": ql.Barrier.UpOut,
        "up-and-in": ql.Barrier.UpIn,
    }
    option = ql.BarrierOption(
        kinds[barrier_type],
        level,
        0.0,
        ql.PlainVanillaPayoff(_kind(c), c.strike),
        ql.EuropeanExercise(TODAY + days(c)),
    )
    option.setPricingEngine(ql.AnalyticBarrierEngine(_process(c)))
    return option.NPV()


def digital(c: Contract, cash: float) -> float:
    option = ql.VanillaOption(
        ql.CashOrNothingPayoff(_kind(c), c.strike, cash), ql.EuropeanExercise(TODAY + days(c))
    )
    option.setPricingEngine(ql.AnalyticEuropeanEngine(_process(c)))
    return option.NPV()


def geometric_asian(c: Contract, fixings: int) -> float:
    gap, rest = divmod(days(c), fixings)
    assert rest == 0, "fixings must fall on whole days"
    dates = [TODAY + gap * (i + 1) for i in range(fixings)]
    option = ql.DiscreteAveragingAsianOption(
        ql.Average.Geometric,
        1.0,
        0,
        dates,
        ql.PlainVanillaPayoff(_kind(c), c.strike),
        ql.EuropeanExercise(dates[-1]),
    )
    option.setPricingEngine(ql.AnalyticDiscreteGeometricAveragePriceAsianEngine(_process(c)))
    return option.NPV()


def heston(c: Contract, p: HestonParameters) -> float:
    spot, dividend, rate = _curves(c)
    process = ql.HestonProcess(
        rate,
        dividend,
        spot,
        p.variance,
        p.reversion,
        p.long_variance,
        p.vol_of_vol,
        p.correlation,
    )
    option = ql.VanillaOption(
        ql.PlainVanillaPayoff(_kind(c), c.strike), ql.EuropeanExercise(TODAY + days(c))
    )
    option.setPricingEngine(ql.AnalyticHestonEngine(ql.HestonModel(process), 1e-12, 100_000))
    return option.NPV()
