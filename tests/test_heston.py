import itertools

import numpy as np
import pytest

from pricing import Contract, heston
from pricing import black_scholes as bs

from . import reference

PARAMETERS = [
    heston.HestonParameters(0.04, 0.06, 1.5, 0.6, -0.7),
    heston.HestonParameters(0.09, 0.04, 3.0, 0.3, 0.2),
    heston.HestonParameters(0.02, 0.05, 0.5, 1.2, -0.9),
]


@pytest.mark.parametrize("parameters", PARAMETERS, ids=str)
def test_prices_match_quantlib(parameters):
    for strike, days, kind in itertools.product((70, 100, 130), (14, 182, 1095), ("call", "put")):
        c = Contract(100, strike, days / 365, 0.03, 0.2, 0.01, kind)
        ours = heston.price(100, strike, days / 365, 0.03, parameters, 0.01, kind)
        assert float(ours) == pytest.approx(reference.heston(c, parameters), abs=1e-5), c


def test_without_vol_of_vol_it_is_black_scholes():
    flat = heston.HestonParameters(0.04, 0.04, 2.0, 1e-4, 0.0)
    strikes = np.array([80, 100, 120.0])
    np.testing.assert_allclose(
        heston.price(100, strikes, 1.0, 0.05, flat),
        bs.price(100, strikes, 1.0, 0.05, 0.2),
        atol=1e-6,
    )


def test_negative_correlation_tilts_the_smile_down():
    vols = heston.implied_vols(100, np.array([80, 100, 120.0]), 0.5, 0.03, PARAMETERS[0])
    assert vols[0] > vols[1] > vols[2]


def test_calibration_recovers_the_surface_it_was_given():
    true = PARAMETERS[0]
    maturities = np.repeat([0.1, 0.5, 1.5], 9)
    strikes = np.concatenate(
        [100 * np.exp(np.linspace(-1, 1, 9) * 0.4 * t**0.5) for t in (0.1, 0.5, 1.5)]
    )
    vols = np.concatenate(
        [
            heston.implied_vols(100, strikes[maturities == t], t, 0.03, true, 0.01)
            for t in (0.1, 0.5, 1.5)
        ]
    )
    result = heston.calibrate(100, strikes, maturities, vols, 0.03, 0.01)
    assert result.rmse < 1e-4
    assert result.parameters.correlation == pytest.approx(true.correlation, abs=0.02)
    assert result.parameters.variance == pytest.approx(true.variance, rel=0.02)


def test_bad_inputs_are_refused():
    with pytest.raises(ValueError):
        heston.HestonParameters(0.04, 0.04, 1, 0.5, -1)
    with pytest.raises(ValueError):
        heston.calibrate(100, [100, 110], [1, 1], [0.2, 0.2], 0.03)
