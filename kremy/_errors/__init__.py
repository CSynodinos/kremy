"""
What kremy prints when something goes wrong: a wrong command line (`ErrorDisplay`, exit 2), the app's own exception
(`TracebackDisplay`, 1), the app's `Fail` (`FailDisplay`, 1), an app kremy refuses (`LibTracebackDisplay`, 1). All
four write to stderr.

`error_renderer` (`renderer`) picks the display by the kind of problem. Each display (`displays`) holds text already
worded, as `HelpDisplay` does: tests assert on its fields, then on `render()`. A usage problem is worded in `usage`,
its fix line made in `fixes`, a secret in either hidden by
`hidden_secrets`; a value problem in `values`; a place in the code and the app's traceback in
`tracebacks`. rich is imported only in `render()`.

`Fail` and `UsageError` (`failures`) are what an app raises, so they load with the package, at start-up. Everything
else is loaded when first asked for (`import_module`, below): a command that runs never pays for a display, nor for
the help's wording they share, nor for rich.
"""
from .failures import Fail, UsageError
from importlib import import_module
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .displays import (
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
    from .renderer import error_renderer, traceback_display
    from .usage import usage_problem_line
    from .values import value_problem_line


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
_MODULE_OF = {
    "ErrorDisplay": "displays",
    "ErrorLine": "displays",
    "FailDisplay": "displays",
    "KremyIssueDisplay": "displays",
    "LibTracebackDisplay": "displays",
    "RunContext": "displays",
    "TracebackDisplay": "displays",
    "changed_words": "displays",
    "Placeholder": "hidden_secrets",
    "error_renderer": "renderer",
    "traceback_display": "renderer",
    "usage_problem_line": "usage",
    "value_problem_line": "values",
    }


def __getattr__(name: str) -> Any:
    """A display, loaded the first time it is asked for (`from kremy._errors import ErrorDisplay`)."""
    module = _MODULE_OF.get(name)
    if module is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    value = getattr(import_module(f".{module}", __name__), name)
    globals()[name] = value
    return value
