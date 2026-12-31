# Option Pricing Calculator

Type a ticker and see what its options are worth. The site downloads the price, dividends, interest rate and listed contracts, prices them with independent methods (a binomial tree, simulation and, for European options, Black-Scholes) and shows where the market disagrees. You can also type every number by hand.

**Try it:** https://option-pricing-calculator-chi.vercel.app/

The pricing engine is a small Python package that works without the site. Its results are checked against [QuantLib](https://www.quantlib.org/).

![The Market page with SPY: one year of prices, the bid and ask of a listed call, the model price and the implied volatility](docs/images/market.png)

## Run it

You need Python 3.12 or newer and Node 22.18 or newer.

```bash
git clone https://github.com/NutellaPazza/option-pricing-calculator.git
cd option-pricing-calculator
pip install ".[dev]"
uvicorn api.index:app --port 8000
```

Leave that running, and in a second terminal, from the same folder:

```bash
cd web
npm install
npm run dev
```

The site opens at `http://localhost:5173`. The address bar holds the current contract, so you can send it as a link. If the contract is on a listed asset, the link keeps the contract and the volatility and downloads fresh prices, dividends and rates.

To put your own copy online, import the repository in [Vercel](https://vercel.com/). The settings are in [vercel.json](vercel.json).

## What you can do

| Page | What it answers |
|---|---|
| Price | What is this option worth, and do the methods agree? |
| Market | What does the real contract cost, and which volatility does that price imply? |
| Greeks | How does the price react to the asset, time, volatility and rates? |
| Scenarios | What do I gain or lose if the market moves, and which Greek explains it? |
| Strategies | How do 16 ready-made positions behave, from a covered call to an iron condor? You can edit every leg. |
| Volatility | What do the smile and the surface look like, and how well does a Heston model fit them? |
| Early exercise | When is it better to exercise an American option than to wait? |
| Exotics | What are barrier, Asian and digital options worth? |
| Method | Which formulas and assumptions are behind the numbers? |

![Implied volatility of S&P 500 options by strike, with a fitted Heston curve](docs/images/volatility.png)

![Profit and loss of an Apple call for different asset prices and volatilities](docs/images/scenarios.png)

![An iron condor with its legs, profit chart, break-even prices and Greeks](docs/images/strategies.png)

## Where the data comes from

| Data | Source |
|---|---|
| Asset prices, dividends, option quotes | Yahoo Finance, about 15 minutes late |
| Dollar interest rates | US Treasury yields, through Yahoo Finance |
| Euro interest rates | European Central Bank yield curve |

No account or key is needed. Yahoo Finance is not an official feed and sometimes refuses requests, more often from shared servers than from your own computer. It lists options for US stocks, funds and indices. For most other assets the site fills in the price, volatility and dividends, and you choose the strike and expiry.

US options trade from 9:30 to 16:00 in New York. Outside those hours most have no bid and ask, so the site falls back to trades made on the day of the asset price and says so.

You can also upload an option chain as a CSV file with the columns `expiry_years`, `strike`, `kind`, `bid` and `ask`.

## How accurate it is

`python -m scripts.validate` prices 500 random contracts here and in QuantLib. Errors are in units of price for an asset worth 100. For implied volatility, 0.01 is one percentage point.

| What | Compared with | Median error | Largest error |
|---|---|---:|---:|
| Black-Scholes price | Analytic engine | 7.1e-15 | 1.7e-13 |
| Implied volatility | Volatility used by QuantLib | 2.2e-16 | 2.0e-13 |
| Tree, European, 501 steps | Black-Scholes | 1.9e-06 | 6.7e-06 |
| Tree, American, 501 steps | Finite differences, 1000 x 1000 | 2.6e-04 | 8.3e-03 |
| Barrier options | Analytic barrier engine | 6.1e-15 | 4.9e-13 |
| Heston | Analytic Heston engine | 8.9e-15 | 4.6e-13 |

The 95% interval of Monte Carlo contained the exact price for 475 contracts out of 500. The ranges of the random contracts are in [docs/validation.md](docs/validation.md).

## Use the engine in your own code

```python
from pricing import Contract, black_scholes, tree

option = Contract(
    spot=100,
    strike=105,
    maturity=0.5,
    rate=0.04,
    volatility=0.25,
    dividend=0.01,
    kind="put",
    style="american",
)

tree.price(option)  # 9.1897
tree.greeks(option)["delta"]  # -0.5583
tree.implied_volatility(option, 10.0)  # 0.2794
black_scholes.contract_price(option.with_(style="european"))  # 8.9678
```

Rates and volatility are yearly decimals, and maturity is in years of 365 days.

## How the code is organised

```
pricing/    The engine. Knows nothing about the site.
  black_scholes.py   Prices, Greeks and implied volatility in closed form
  tree.py            Leisen-Reimer and Cox-Ross-Rubinstein trees, exercise boundary
  monte_carlo.py     European, American, Asian and barrier options by simulation
  exotics.py         Closed forms for barriers and digitals
  heston.py          Heston prices and calibration
  strategies.py      Positions with several legs
  chain.py           From raw quotes to implied volatilities
market/     Prices, rates and option chains, with a short memory
service/    What each page needs, computed from the two above
api/        The same answers over HTTP, with FastAPI
web/        The site, in React and TypeScript. The charts are plain SVG.
tests/      Tests of the engine, the market data and the API
scripts/    Comparison with QuantLib, example data, answers shipped with the site
```

## Tests

```bash
pytest
cd web && npm test
```

The tests compare the engine with QuantLib and with known identities such as put-call parity. They also ask the API for every page with extreme contracts and with simulated market data, including a closed market and an unknown ticker. They never use the network.

The site ships with the answers for the contract it opens on, so the first numbers appear without waiting for the server. After a change to the engine, `python -m scripts.make_start` writes them again. A test fails if you forget.

## What it leaves out

- Dividends are a continuous yield, not single payments on known dates. This matters most for American calls just before a dividend.
- Each contract uses one interest rate and, outside the Heston section, one volatility.
- Strategies are priced with the model, not with market quotes.
- Margin, taxes and commissions are ignored.

This is a tool for learning and research, not investment advice.

## About

I built the first version in 2025 as a finance student, using AI-assisted development (Claude). The engine was rewritten at the end of 2026, again with Claude, and checked against QuantLib. The site replaced the first Streamlit interface at the same time.

[Portfolio](https://giovanni-portfolio-rho.vercel.app/) · [LinkedIn](https://www.linkedin.com/in/gds-/)

The code is under the [MIT license](LICENSE). The font is [Mona Sans](https://github.com/github/mona-sans), under the SIL Open Font License.
