"""The web API. It checks the inputs, calls the services and writes the answers as JSON."""

from __future__ import annotations

import logging
import math
from datetime import date, datetime
from typing import Annotated, Any, Literal

import numpy as np
from fastapi import Depends, FastAPI, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from pricing import Contract, ExerciseStyle, OptionKind
from pricing.exotics import BarrierType
from pricing.heston import HestonParameters
from pricing.strategies import Leg
from service import export, pages

log = logging.getLogger("api")

# The same inputs always give the same result, so the CDN keeps it until the next deployment.
FIXED = "public, max-age=3600, s-maxage=2592000"
# Market data is shared for a minute. If its source fails, yesterday's answer beats none: the
# page always shows the time it belongs to.
MARKET = "public, max-age=0, s-maxage=60, stale-while-revalidate=60, stale-if-error=86400"
MOST_LEGS = 12
MOST_BYTES = 2_000_000


def plain(value: Any) -> Any:
    """Python values that JSON can write. What is not a number becomes null."""
    if isinstance(value, dict):
        return {key: plain(v) for key, v in value.items()}
    if isinstance(value, np.ndarray):
        return plain(value.tolist())
    if isinstance(value, (list, tuple)):
        return [plain(v) for v in value]
    if isinstance(value, (float, np.floating)):
        # Nine digits are more than any page shows, and halve the size of the charts.
        return float(f"{value:.9g}") if math.isfinite(value) else None
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    return value


class Answer(JSONResponse):
    def render(self, content: Any) -> bytes:
        return super().render(plain(content))


def fixed(content: Any) -> Answer:
    return Answer(content, headers={"Cache-Control": FIXED})


def live(content: Any) -> Answer:
    return Answer(content, headers={"Cache-Control": MARKET})


app = FastAPI(title="Option pricing", docs_url="/api/docs", openapi_url="/api/openapi.json")


def refusal(status: int, message: str) -> JSONResponse:
    return JSONResponse({"message": message}, status, headers={"Cache-Control": "no-store"})


NAMES = {
    "spot": "The asset price",
    "strike": "The strike price",
    "days": "Days to expiry",
    "vol": "Volatility",
    "rate": "The interest rate",
    "yield": "The dividend yield",
    "level": "The barrier",
    "cash": "The fixed amount",
    "price": "The market price",
    "width": "The distance between strikes",
}


@app.exception_handler(RequestValidationError)
async def bad_input(request: Request, error: RequestValidationError) -> JSONResponse:
    first = error.errors()[0]
    name = str(first["loc"][-1])
    limits = first.get("ctx", {})
    subject = NAMES.get(name, f"The input “{name}”")
    if "ge" in limits or "gt" in limits:
        least = limits.get("ge", limits.get("gt"))
        rule = f"must be {'at least' if 'ge' in limits else 'more than'} {least:g}"
    elif "le" in limits:
        rule = f"must be at most {limits['le']:g}"
    else:
        rule = "is missing or cannot be read"
    return refusal(422, f"{subject} {rule}.")


@app.exception_handler(ValueError)
async def refused(request: Request, error: ValueError) -> JSONResponse:
    # The engine raises ValueError with a sentence written for the reader.
    log.warning("Refused %s: %s", request.url, error)
    return refusal(422, str(error))


@app.exception_handler(Exception)
async def failed(request: Request, error: Exception) -> JSONResponse:
    log.error("Failed %s", request.url, exc_info=error)
    return refusal(500, "This could not be calculated. Change the inputs or reset them.")


def read_contract(
    spot: Annotated[float, Query(ge=0.01, le=1e6)],
    strike: Annotated[float, Query(ge=0.01, le=1e6)],
    days: Annotated[int, Query(ge=1, le=3650)],
    vol: Annotated[float, Query(ge=0.5, le=300)],
    rate: Annotated[float, Query(ge=-10, le=50)],
    dividend: Annotated[float, Query(ge=-10, le=50, alias="yield")] = 0.0,
    kind: OptionKind = "call",
    style: ExerciseStyle = "european",
) -> Contract:
    """Percentages come in as people write them: 20 for 20%."""
    return Contract(spot, strike, days / 365, rate / 100, vol / 100, dividend / 100, kind, style)


Given = Annotated[Contract, Depends(read_contract)]
Steps = Annotated[int, Query(ge=51, le=2001)]
Paths = Annotated[int, Query(ge=10_000, le=200_000)]
Seed = Annotated[int, Query(ge=0, le=1_000_000)]
Symbol = Annotated[str, Query(min_length=1, max_length=60)]


@app.get("/api/ready")
def ready() -> Response:
    """Asked when a visitor arrives, so the server is awake before the first change."""
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


@app.get("/api/price")
def price(c: Given) -> Answer:
    return fixed(pages.price(c))


@app.get("/api/methods")
def methods(c: Given, steps: Steps = 501, paths: Paths = 40_000, seed: Seed = 0) -> Answer:
    return fixed(pages.methods(c, steps, paths, seed))


@app.get("/api/report")
def report(
    c: Given,
    file: Literal["xlsx", "csv"],
    steps: Steps = 501,
    paths: Paths = 40_000,
    seed: Seed = 0,
) -> Response:
    tables = export.report(c, steps, paths, seed)
    excel = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    headers = {
        "Content-Disposition": f'attachment; filename="option.{file}"',
        "Cache-Control": "no-store",
    }
    if file == "xlsx":
        return Response(export.to_excel(tables), media_type=excel, headers=headers)
    return Response(export.to_csv(tables), media_type="text/csv", headers=headers)


@app.get("/api/greeks")
def greeks(c: Given) -> Answer:
    return fixed(pages.greeks(c))


@app.get("/api/scenarios")
def scenarios(
    c: Given,
    against: Literal["volatility", "time"] = "volatility",
    reach: Annotated[float, Query(ge=5, le=60)] = 20,
) -> Answer:
    return fixed(pages.scenarios(c, against, reach))


@app.get("/api/explain")
def explain(
    c: Given,
    move: Annotated[float, Query(ge=-30, le=30)] = 5,
    shift: Annotated[float, Query(ge=-20, le=20)] = 2,
    passed: Annotated[int, Query(ge=0, le=3650)] = 7,
) -> Answer:
    return fixed(pages.explain(c, move, shift, passed))


@app.get("/api/presets")
def presets(
    spot: Annotated[float, Query(ge=0.01, le=1e6)],
    width: Annotated[float | None, Query(gt=0, le=1e6)] = None,
) -> Answer:
    return fixed(pages.presets(spot, width))


def read_legs(legs: Annotated[str, Query(max_length=600)]) -> list[Leg]:
    """Legs written as type:quantity:strike and separated by commas, so they fit in a link."""
    parts = legs.split(",")
    if len(parts) > MOST_LEGS:
        raise ValueError(f"A position can have at most {MOST_LEGS} legs.")
    found = []
    for number, part in enumerate(parts, start=1):
        try:
            instrument, quantity, strike = part.split(":")
            size, level = float(quantity), float(strike or 0)
        except ValueError:
            raise ValueError(f"Leg {number} is incomplete.") from None
        if not (0 < abs(size) <= 1e6 and 0 <= level <= 1e7):
            raise ValueError(f"Leg {number} has a quantity or a strike out of range.")
        found.append(Leg(instrument, size, level))  # type: ignore[arg-type]
    return found


@app.get("/api/strategy")
def strategy(
    c: Given,
    legs: Annotated[list[Leg], Depends(read_legs)],
    passed: Annotated[int, Query(ge=0, le=3650)] = 0,
) -> Answer:
    return fixed(pages.strategy(c, legs, passed))


@app.get("/api/exercise")
def exercise(c: Given) -> Answer:
    return fixed(pages.exercise(c))


@app.get("/api/barrier")
def barrier(c: Given, level: Annotated[float, Query(gt=0, le=1e7)], barrier: BarrierType) -> Answer:
    return fixed(pages.barrier(c, level, barrier))


@app.get("/api/asian")
def asian(c: Given, fixings: Annotated[int, Query(ge=1, le=60)] = 12) -> Answer:
    return fixed(pages.asian(c, fixings))


@app.get("/api/digital")
def digital(c: Given, cash: Annotated[float, Query(gt=0, le=1e6)] = 100) -> Answer:
    return fixed(pages.digital(c, cash))


# The routes below need pandas, which takes longer to load than the whole engine. They load it when
# they are first used, so that a plain price never waits for it.


def from_market(answer: Any) -> Response:
    """Turn a failing source into a status the CDN understands and a sentence people understand."""
    from market.data import MarketDataError, NotFound

    try:
        return live(answer())
    except NotFound as error:
        return refusal(404, str(error))
    except MarketDataError as error:
        return refusal(503, str(error))


@app.get("/api/asset")
def asset(query: Symbol) -> Response:
    from service import quotes

    return from_market(lambda: quotes.asset(query.strip()))


@app.get("/api/strikes")
def strikes(symbol: Symbol, expiry: date) -> Response:
    from service import quotes

    return from_market(lambda: quotes.strikes(symbol, expiry))


@app.get("/api/market")
def against_market(c: Given, symbol: Symbol, expiry: date) -> Response:
    from service import quotes

    return from_market(lambda: quotes.against_market(symbol, expiry, c))


@app.get("/api/chain")
def chain(c: Given, symbol: Symbol) -> Response:
    from market import data
    from service import quotes

    return from_market(
        lambda: quotes.fit(data.option_chain(symbol, c.rate, c.dividend), c.rate, c.dividend)
    )


@app.get("/api/example")
def example() -> Answer:
    from market import data
    from service import quotes

    return fixed(quotes.fit(data.example_chain(), data.SAMPLE_RATE, data.SAMPLE_DIVIDEND))


@app.post("/api/chain")
async def own_chain(c: Given, request: Request) -> Response:
    import io

    from market import data
    from service import quotes

    body = bytearray()
    async for piece in request.stream():
        body += piece
        if len(body) > MOST_BYTES:
            return refusal(413, "This file is too large. The limit is 2 MB.")
    try:
        found = data.from_csv(io.BytesIO(bytes(body)), c.spot)
        return Answer(quotes.fit(found, c.rate, c.dividend), headers={"Cache-Control": "no-store"})
    except data.MarketDataError as error:
        return refusal(422, str(error))


@app.get("/api/implied")
def implied(c: Given, price: Annotated[float, Query(ge=0, le=1e7)]) -> Answer:
    from service import quotes

    return fixed(quotes.implied(c, price))


@app.get("/api/heston")
def heston(
    c: Given,
    today: Annotated[float, Query(ge=5, le=100)] = 20,
    long_run: Annotated[float, Query(ge=5, le=100)] = 25,
    reversion: Annotated[float, Query(ge=0.1, le=10)] = 1.5,
    vol_of_vol: Annotated[float, Query(ge=0.05, le=2)] = 0.6,
    correlation: Annotated[float, Query(ge=-0.95, le=0.95)] = -0.7,
) -> Answer:
    from service import quotes

    parameters = HestonParameters(
        (today / 100) ** 2, (long_run / 100) ** 2, reversion, vol_of_vol, correlation
    )
    return fixed(quotes.heston_model(c, parameters))
