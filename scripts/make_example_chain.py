"""Write data/example_chain.csv: invented quotes from a Heston model plus noise."""

from pathlib import Path

import numpy as np
import pandas as pd

from market.data import SAMPLE_DIVIDEND as DIVIDEND
from market.data import SAMPLE_RATE as RATE
from market.data import SAMPLE_SPOT as SPOT
from pricing import heston

PARAMETERS = heston.HestonParameters(0.045, 0.06, 1.8, 0.75, -0.65)


def main() -> None:
    rng = np.random.default_rng(2026)
    rows = []
    for days in (14, 35, 63, 126, 252, 504):
        maturity = days / 365
        width = 0.24 * np.sqrt(maturity)
        step = 1.0 if days < 60 else 2.5 if days < 200 else 5.0
        low, high = SPOT * np.exp(-3 * width), SPOT * np.exp(2.4 * width)
        strikes = np.arange(np.ceil(low / step), np.floor(high / step) + 1) * step
        for kind in ("call", "put"):
            fair = heston.price(SPOT, strikes, maturity, RATE, PARAMETERS, DIVIDEND, kind)
            mid = fair * (1 + rng.normal(0, 0.006, strikes.size))
            half = np.maximum(0.01, 0.012 * mid + 0.01)
            bid, ask = np.floor((mid - half) * 100) / 100, np.ceil((mid + half) * 100) / 100
            for strike, b, a in zip(strikes, bid, ask, strict=True):
                rows.append((round(maturity, 6), strike, kind, max(b, 0.0), a))
    table = pd.DataFrame(rows, columns=["expiry_years", "strike", "kind", "bid", "ask"])
    table.to_csv(Path(__file__).parent.parent / "data" / "example_chain.csv", index=False)
    print(f"{len(table)} quotes")


if __name__ == "__main__":
    main()
