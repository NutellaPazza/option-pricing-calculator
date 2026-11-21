# Option Pricing Calculator

An interactive Streamlit app that prices European and American options with three models side by side:
Black-Scholes, Monte Carlo and a Cox-Ross-Rubinstein binomial tree. It also covers Greeks, sensitivity
analysis, heatmaps and multi-leg option strategies.

[![Python](https://img.shields.io/badge/Python-3.10+-blue.svg)](https://www.python.org/)
[![Streamlit](https://img.shields.io/badge/Streamlit-1.30+-red.svg)](https://streamlit.io/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

## Features

**Pricing models**

| Model | Method | European | American |
|---|---|---|---|
| Black-Scholes | Closed-form solution | ✅ | — |
| Monte Carlo | Simulated GBM paths with antithetic variates and confidence intervals | ✅ | — |
| Binomial tree (CRR) | Lattice with early-exercise check at every node, convergence analysis and early-exercise boundary | ✅ | ✅ |

**Analysis**
- **Greeks:**
  - Delta, Gamma, Theta, Vega and Rho;
  - analytical for Black-Scholes, numerical for the tree.
- **Sensitivity:** price against volatility, and time decay.
- **Heatmaps:**
  - price and Greek heatmaps, models side by side;
  - volatility surface (strike × maturity);
  - P&L heatmap;
  - risk exposure map (spot shock × volatility shock);
  - strategy comparison grid.
- **Option strategies:** payoff, max profit and loss, break-evens and risk/reward for 11 strategies:
  - bull/bear call and put spreads;
  - long and short straddles and strangles;
  - butterfly, iron condor and iron butterfly.
- **Export:** results to CSV and Excel.
- **Education tab:** step-by-step tutorials on each model.

## Project structure

```
├── app.py               # Streamlit entry point (7 tabs)
├── models/              # Pricing models behind a common abstract interface
│   ├── base_model.py
│   ├── black_scholes.py
│   ├── monte_carlo.py
│   └── binomial_tree.py
├── calculations/        # Greeks
├── strategies/          # Multi-leg option strategies + payoff charts
├── ui/                  # Sidebar, results, charts, heatmaps, export, tutorials
├── config/              # Default parameters and app settings
└── tests/               # pytest suite
```

Every model inherits from `OptionPricingModel` (`models/base_model.py`), so the app and the tests can
treat models interchangeably and a new model only needs to implement `calculate_price`.

## Getting started

```bash
git clone https://github.com/NutellaPazza/option-pricing-calculator.git
cd option-pricing-calculator
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

Run the tests:

```bash
pytest
```

A dev container (`.devcontainer/`) is included, so the project also opens directly in GitHub Codespaces.

## How it was built

I built this project as a finance student, using AI-assisted development (Claude). I was responsible for
the modelling choices, the features and the structure of the app.

## License

MIT. See [LICENSE](LICENSE).

---

Giovanni De Stasio · [Portfolio](https://giovanni-portfolio-rho.vercel.app/) · [LinkedIn](https://www.linkedin.com/in/gds-/)
