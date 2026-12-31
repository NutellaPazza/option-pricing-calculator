"""Compare the engine with QuantLib on random contracts and write docs/validation.md.

Run from the project folder: python -m scripts.validate
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from pricing import Contract, exotics, heston, monte_carlo, tree
from pricing import black_scholes as bs
from tests import reference

COUNT = 500


def random_contracts(rng: np.random.Generator, style: str = "european") -> list[Contract]:
    return [
        Contract(
            spot=100.0,
            strike=float(rng.uniform(60, 150)),
            maturity=int(rng.integers(7, 1096)) / 365,
            rate=float(rng.uniform(-0.01, 0.08)),
            volatility=float(rng.uniform(0.08, 0.7)),
            dividend=float(rng.uniform(0, 0.06)),
            kind=str(rng.choice(["call", "put"])),  # type: ignore[arg-type]
            style=style,  # type: ignore[arg-type]
        )
        for _ in range(COUNT)
    ]


def main() -> None:
    rng = np.random.default_rng(1)
    rows: list[tuple[str, str, int, np.ndarray]] = []

    european = random_contracts(rng)
    errors = [bs.contract_price(c) - reference.vanilla(c).NPV() for c in european]
    rows.append(("Black-Scholes price", "Analytic engine", COUNT, np.array(errors)))

    solved = []
    for c in european:
        price = reference.vanilla(c).NPV()
        low, _ = bs.no_arbitrage_bounds(c.spot, c.strike, c.maturity, c.rate, c.dividend, c.kind)
        if price - low > 1e-4:
            iv = bs.implied_volatility(
                price, c.spot, c.strike, c.maturity, c.rate, c.dividend, c.kind
            )
            solved.append(float(iv) - c.volatility)
    rows.append(
        ("Implied volatility", "Volatility used by QuantLib", len(solved), np.array(solved))
    )

    errors = [tree.price(c) - bs.contract_price(c) for c in european]
    rows.append(("Tree, European, 501 steps", "Black-Scholes", COUNT, np.array(errors)))

    american = random_contracts(rng, "american")
    errors = [tree.price(c) - reference.vanilla(c).NPV() for c in american]
    rows.append(
        ("Tree, American, 501 steps", "Finite differences, 1000 x 1000", COUNT, np.array(errors))
    )

    errors = []
    for c in european:
        side = str(rng.choice(exotics.BARRIER_TYPES))
        level = float(rng.uniform(60, 98) if side.startswith("down") else rng.uniform(102, 160))
        errors.append(exotics.barrier(c, level, side) - reference.barrier(c, level, side))
    rows.append(("Barrier options", "Analytic barrier engine", COUNT, np.array(errors)))

    errors = []
    for c in european:
        p = heston.HestonParameters(
            float(rng.uniform(0.01, 0.2)),
            float(rng.uniform(0.01, 0.2)),
            float(rng.uniform(0.5, 5)),
            float(rng.uniform(0.1, 1)),
            float(rng.uniform(-0.9, 0.3)),
        )
        ours = heston.price(c.spot, c.strike, c.maturity, c.rate, p, c.dividend, c.kind)
        errors.append(float(ours) - reference.heston(c, p))
    rows.append(("Heston", "Analytic Heston engine", COUNT, np.array(errors)))

    inside = 0
    for i, c in enumerate(european):
        low, high = monte_carlo.european(c, 20_000, seed=i).interval()
        inside += low <= bs.contract_price(c) <= high

    lines = [
        "| What | Compared with | Contracts | Median error | Largest error |",
        "|---|---|---:|---:|---:|",
    ]
    for what, against, count, values in rows:
        size = np.abs(values)
        lines.append(f"| {what} | {against} | {count} | {np.median(size):.1e} | {size.max():.1e} |")
    lines += [
        "",
        f"The 95% interval of Monte Carlo contained the exact price for {inside} contracts out of "
        f"{COUNT} ({100 * inside / COUNT:.1f}%).",
        "",
        "Contracts are drawn at random: spot 100, strike 60 to 150, 7 days to 3 years, volatility "
        "8% to 70%, rate -1% to 8%, dividends 0 to 6%. Errors are in units of price, except for "
        "implied volatility, where 0.01 is one point.",
        "",
    ]
    path = Path(__file__).parent.parent / "docs" / "validation.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
