"""Write web/src/start: the answers for the starting contract, which ship with the website.

A visitor sees them at once, even when the server is asleep. Run it after changing the engine, the
services or the starting inputs:

    python -m scripts.make_start
"""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from api.index import app

FOLDER = Path(__file__).parent.parent / "web" / "src" / "start"
INPUTS = "spot=100&strike=100&days=365&vol=20&rate=5&yield=0&kind=call&style=european"
CONDOR = "put:1:90,put:-1:95,call:-1:105,call:1:110"

# Written exactly as the website asks for them: web/tests/start.test.ts checks that they match.
PATHS = {
    "price": f"price?{INPUTS}",
    "methods": f"methods?{INPUTS}&steps=501&paths=40000&seed=0",
    "greeks": f"greeks?{INPUTS}",
    "scenarios": f"scenarios?{INPUTS}&against=volatility&reach=20",
    "explain": f"explain?{INPUTS}&move=5&shift=2&passed=7",
    "presets": "presets?spot=100",
    "strategy": f"strategy?{INPUTS}&legs={CONDOR}&passed=0",
    "exercise": f"exercise?{INPUTS}",
    "barrier": f"barrier?{INPUTS}&level=85&barrier=down-and-out",
    "example": "example",
}


def answers() -> dict[str, object]:
    client = TestClient(app)
    found = {}
    for name, path in PATHS.items():
        answer = client.get(f"/api/{path}")
        answer.raise_for_status()
        found[name] = answer.json()
    return found


def main() -> None:
    FOLDER.mkdir(exist_ok=True)
    for name, answer in answers().items():
        (FOLDER / f"{name}.json").write_text(json.dumps(answer, separators=(",", ":")) + "\n")
    index = {path: name for name, path in PATHS.items()}
    (FOLDER / "index.json").write_text(json.dumps(index, indent=2) + "\n")


if __name__ == "__main__":
    main()
