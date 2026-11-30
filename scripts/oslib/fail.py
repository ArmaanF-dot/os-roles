"""Hard rule 10: failures stop, they don't guess."""
import functools
import sys
import traceback

from . import ntfy


def run_agent(agent: str):
    """Decorator for script entry points. On any exception: alert and exit non-zero.

    The wrapped function must make its writes at the very end (or atomically) so
    a failure leaves every row at its last stage.
    """
    def deco(fn):
        @functools.wraps(fn)
        def inner(*args, **kwargs):
            try:
                return fn(*args, **kwargs)
            except Exception as exc:  # noqa: BLE001
                traceback.print_exc()
                ntfy.send(f"{agent} failed", f"{agent}: {type(exc).__name__}: {exc}"[:300], priority=4)
                sys.exit(1)
        return inner
    return deco
