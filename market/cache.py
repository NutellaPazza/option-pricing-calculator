"""Remember downloaded data for a while, and keep the last good copy for when a source fails."""

from __future__ import annotations

import logging
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from functools import wraps
from typing import Any

log = logging.getLogger(__name__)

_MOST = 200
_LAST_RESORT = 24 * 3600  # A copy older than this is worse than an error message.


def remember(seconds: float) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Cache by position of the arguments. Callers share the result, so they must not change it.

    A server that has just started remembers nothing: the CDN in front covers that case.
    """

    def decorate(function: Callable[..., Any]) -> Callable[..., Any]:
        kept: OrderedDict[tuple, tuple[float, Any]] = OrderedDict()
        lock = threading.Lock()

        @wraps(function)
        def call(*key: Any) -> Any:
            with lock:
                when, value = kept.get(key, (-float("inf"), None))
            age = time.time() - when
            if age < seconds:
                return value
            try:
                value = function(*key)
            except Exception:
                if age > _LAST_RESORT:
                    raise
                log.warning("%s%r failed, using a copy %.0f s old", function.__name__, key, age)
                return value
            with lock:
                kept[key] = (time.time(), value)
                kept.move_to_end(key)
                while len(kept) > _MOST:
                    kept.popitem(last=False)
            return value

        call.clear = kept.clear  # type: ignore[attr-defined]
        return call

    return decorate
