"""
The environment variables kremy reads: one `Enum`, so that one place lists and documents them (the owner,
2026-12-06; `PLAN_errors.md`, "Decided", 5).

Each is read when it is needed, never at import: an app sets one in a test or a wrapper script, and the next display
sees it.
"""
from enum import StrEnum
import os
import sys


__all__ = [
    "KremyEnv",
    "env_flag",
    ]


class KremyEnv(StrEnum):
    """
    Every environment variable kremy reads, by its name as it is set.

    Members:
        DEBUG: `KREMY_DEBUG`. Set, every display that hides something shows it whole: kremy's own frames in the
            traceback of the app's exception (`TracebackDisplay`), the Python traceback of a refusal
            (`LibTracebackDisplay`). For whoever works on an app, or on kremy.
    """
    DEBUG = "KREMY_DEBUG"


def env_flag(variable: KremyEnv, /) -> bool:
    """
    Whether a variable that is a switch is on: its value in enforced's eight bool spellings (`1`, `true`, `yes`,
    ...), unset or empty off.

    An unreadable value (`KREMY_DEBUG=maybe`) is said once on stderr and taken as off: a debug switch never stops an
    app (`PLAN_errors.md`, "Decided", 5).

    Args:
        variable (KremyEnv): The variable.

    Returns:
        bool: On or off.
    """
    text = os.environ.get(variable.value, "").strip()
    if not text:
        return False
    #* enforced reads it, so that kremy's switches take what its values take, and nothing else.
    from enforced import InvalidDataError, validate_record

    def read(value: bool) -> None: ...

    try:
        (value,), _ = validate_record({
            "object_name": read,
            "record": {"value": bool},
            "args": [text],
            "kwargs": {},
            "coerce": True,
            })
    except InvalidDataError:
        if variable not in _WARNED:
            _WARNED.add(variable)
            sys.stderr.write(
                f"kremy: {variable.value}={text} is neither on nor off (write 1 or 0, true or false, yes or no): "
                "taken as off\n"
                )
        return False
    return bool(value)


#* An unreadable variable is said once per run, not at every display.
_WARNED: set[KremyEnv] = set()
