"""What the numbers mean and where they stop being true."""

from __future__ import annotations

from pathlib import Path

import streamlit as st

from ui.layout import header

VALIDATION = Path(__file__).parent.parent / "docs" / "validation.md"
REPOSITORY = "https://github.com/NutellaPazza/option-pricing-calculator"


def render() -> None:
    header("Method")
    with st.container(width=760):
        st.write(
            "An option is priced by asking what it would cost to reproduce its payoff by trading "
            "the asset. The expected growth of the asset drops out, so nothing here is a forecast: "
            "probabilities are risk-neutral, the ones that make prices consistent."
        )

        st.subheader("Black-Scholes-Merton")
        st.latex(r"V = w\left[S e^{-qT} N(w d_1) - K e^{-rT} N(w d_2)\right]")
        st.latex(
            r"d_1 = \frac{\ln(S/K) + (r - q + \sigma^2/2)T}{\sigma\sqrt{T}}, \qquad "
            r"d_2 = d_1 - \sigma\sqrt{T}"
        )
        st.write(
            "w is 1 for a call and -1 for a put, and q is the dividend yield. The formula is exact "
            "for European options when volatility and rates never change and trading is free and "
            "continuous. Real markets break all of these, which is why implied volatility differs "
            "from strike to strike."
        )

        st.subheader("Binomial tree")
        st.write(
            "The price can go up or down at each step. Working back from expiry, the value at each "
            "node is the discounted average of the two that follow, or the exercise value if the "
            "option is American and exercising pays more. The app uses the Leisen-Reimer tree, and "
            "reads delta, gamma and theta from its first nodes."
        )

        st.subheader("Monte Carlo")
        st.latex(r"S_T = S\,\exp\!\left[(r - q - \tfrac{1}{2}\sigma^2)T + \sigma\sqrt{T}\,Z\right]")
        st.write(
            "The price is the discounted average payoff over many random outcomes. Each draw is "
            "used with its mirror image, and a control variate with a known value removes part of "
            "the noise. Far from the money, where few paths pay anything, importance sampling "
            "replaces it. American options use the regression of Longstaff and Schwartz: one set "
            "of paths learns the exercise rule and another one prices it."
        )

        st.subheader("Heston")
        st.latex(
            r"dS = (r-q)S\,dt + \sqrt{v}\,S\,dW_1, \qquad "
            r"dv = \kappa(\theta - v)\,dt + \xi\sqrt{v}\,dW_2, \qquad dW_1 dW_2 = \rho\,dt"
        )
        st.write(
            "Variance follows its own random path. Prices come from one integral of the "
            "characteristic function. Fitting minimises the error in volatility over all quotes. "
            "Different parameters can give almost the same surface, so read them as a description "
            "of today's prices, not as facts about the asset."
        )

        st.subheader("Market data")
        st.write(
            "Asset prices, dividends and options come from Yahoo Finance, free and about 15 "
            "minutes late. Interest rates come from US Treasury yields for assets in dollars and "
            "from the ECB yield curve for assets in euros. Volatility starts from the daily "
            "returns of the last year. An index pays no dividend, so it takes the yield of a fund "
            "that tracks it."
        )
        st.write(
            "Outside trading hours most options have no bid and ask. The app then uses the last "
            "trade, but only if it was made on the day of the asset price. Yahoo Finance is not "
            "an official source and can stop answering: every input can still be typed by hand."
        )

        st.subheader("Units")
        st.write(
            "Rates and yields are continuously compounded, on a year of 365 days. Theta is for one "
            "calendar day. Vega and rho are for one percentage point. Prices are for one unit of "
            "the asset: multiply by 100 for a standard US equity contract."
        )

        st.subheader("Checked against QuantLib")
        st.write(
            "QuantLib is an open-source library widely used in finance. It is not part of the app: "
            "the tests use it to price the same contracts independently."
        )
        st.markdown(VALIDATION.read_text(encoding="utf-8"))

        st.subheader("What is left out")
        st.write(
            "Dividends are a continuous yield, not single payments. Rates are the same for every "
            "maturity. Bid-ask spreads, taxes, margin and the risk that the counterparty fails are "
            "ignored. This is a tool for learning and research, not investment advice."
        )
        st.caption(f"By Giovanni De Stasio. Code and tests on [GitHub]({REPOSITORY}).")
