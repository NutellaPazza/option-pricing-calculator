| What | Compared with | Contracts | Median error | Largest error |
|---|---|---:|---:|---:|
| Black-Scholes price | Analytic engine | 500 | 7.1e-15 | 1.7e-13 |
| Implied volatility | Volatility used by QuantLib | 484 | 2.2e-16 | 2.0e-13 |
| Tree, European, 501 steps | Black-Scholes | 500 | 1.9e-06 | 6.7e-06 |
| Tree, American, 501 steps | Finite differences, 1000 x 1000 | 500 | 2.6e-04 | 8.3e-03 |
| Barrier options | Analytic barrier engine | 500 | 6.1e-15 | 4.9e-13 |
| Heston | Analytic Heston engine | 500 | 8.9e-15 | 4.6e-13 |

The 95% interval of Monte Carlo contained the exact price for 475 contracts out of 500 (95.0%).

Contracts are drawn at random: spot 100, strike 60 to 150, 7 days to 3 years, volatility 8% to 70%, rate -1% to 8%, dividends 0 to 6%. Errors are in units of price, except for implied volatility, where 0.01 is one point.
