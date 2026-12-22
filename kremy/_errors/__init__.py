"""
What kremy prints when something goes wrong: a wrong command line (`ErrorDisplay`, exit 2), the app's own exception
(`TracebackDisplay`, 1), the app's `Fail` (`FailDisplay`, 1), an app kremy refuses (`LibTracebackDisplay`, 1). All
four write to stderr.

`error_renderer` (`choose_display`) picks the display by the kind of problem. Each display (`error_displays`) holds text
already worded, as `HelpDisplay` does: tests assert on its fields, then on `render()`. A usage problem is worded in
`usage_problems`, its fix line made in `fixes`, a secret in either hidden by
`hidden_secrets`; a value problem in `value_problems`; a place in the code and the app's traceback in
`tracebacks`. rich is imported only in `render()`.

`Fail` and `UsageError` (`failures`) are what an app raises, so they load with the package, at start-up. Everything
else is loaded when first asked for (`import_module`, below): a command that runs never pays for a display, nor for
the help's wording they share, nor for rich.
"""
from .failures import Fail, UsageError
from importlib import import_module
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .error_displays import (
        ErrorDisplay,
        ErrorLine,
        FailDisplay,
        KremyIssueDisplay,
        LibTracebackDisplay,
        RunContext,
        TracebackDisplay,
        changed_words,
        )
    from .hidden_secrets import Placeholder
    from .choose_display import error_renderer, traceback_display
    from .usage_problems import usage_problem_line
    from .value_problems import value_problem_line


__all__ = [
    "Fail",
    "KremyIssueDisplay",
    "ErrorDisplay",
    "ErrorLine",
    "FailDisplay",
    "LibTracebackDisplay",
    "Placeholder",
    "RunContext",
    "TracebackDisplay",
    "UsageError",
    "changed_words",
    "error_renderer",
    "traceback_display",
    "usage_problem_line",
    "value_problem_line",
    ]

#* Which module each name above comes from, for `__getattr__`.
_WHERE = {
    "ErrorDisplay": "error_displays",
    "ErrorLine": "error_displays",
    "FailDisplay": "error_displays",
    "KremyIssueDisplay": "error_displays",
    "LibTracebackDisplay": "error_displays",
    "RunContext": "error_displays",
    "TracebackDisplay": "error_displays",
    "changed_words": "error_displays",
    "Placeholder": "hidden_secrets",
    "error_renderer": "choose_display",
    "traceback_display": "choose_display",
    "usage_problem_line": "usage_problems",
    "value_problem_line": "value_problems",
    }


def __getattr__(name: str) -> Any:
    """A display, loaded the first time it is asked for (`from kremy._errors import ErrorDisplay`)."""
    module = _WHERE.get(name)
    if module is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(import_module(f".{module}", __name__), name)
    globals()[name] = value
    return value
