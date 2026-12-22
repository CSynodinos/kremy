"""
The environment variables kremy reads: one `Enum`, so that one place lists and documents them.

Each is read when it is needed, never at import: an app sets one in a test or a wrapper script, and the next display
sees it.
"""
from enum import StrEnum
import os
import sys


__all__ = [
    "KremyEnv",
    "is_env_on",
    ]


class KremyEnv(StrEnum):
    """
    Every environment variable kremy reads, by its name as it is set.

    Members:
        DEBUG: `KREMY_DEBUG`. Set, every display that hides something shows it whole: kremy's own frames in the
            traceback of the app's exception (`TracebackDisplay`), the Python traceback of a refusal
            (`LibTracebackDisplay`). For whoever works on an app, or on kremy.
        COMPLETE: `KREMY_COMPLETE`. Set to a shell (`bash`, `zsh`, `fish`), the app prints that shell's
            completion script; set to `<shell>_complete` by that script, it answers what to offer at the word being
            typed. Either way no command runs.
    """
    DEBUG = "KREMY_DEBUG"
    COMPLETE = "KREMY_COMPLETE"


def is_env_on(variable: KremyEnv) -> bool:
    """
    Whether a variable that is a switch is on: its value in enforced's eight bool spellings (`1`, `true`, `yes`,
    ...), unset or empty off.

    An unreadable value (`KREMY_DEBUG=maybe`) is said once on stderr and taken as off: a debug switch never stops an
    app.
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


#* An unreadable variable is said once in a process, not at every display.
_WARNED: set[KremyEnv] = set()
