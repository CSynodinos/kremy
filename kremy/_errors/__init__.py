"""
What kremy prints when something goes wrong: a wrong command line (`ErrorDisplay`, exit 2), the app's own exception
(`TracebackDisplay`, 1), an app kremy refuses (`LibTracebackDisplay`, 1). All three write to stderr.

`error_renderer` (`renderer`) picks the display by the kind of problem. Each display (`displays`) holds text already
worded, as `HelpDisplay` does: tests assert on its fields, then on `render()`. A usage problem is worded in `usage`,
its fix line made in `fixes`; a value problem in `values`; a place in the code and the app's traceback in
`tracebacks`. rich is imported only in `render()`, and this package only when something went wrong, so a command
that runs never pays for either.
"""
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
from .renderer import error_renderer, traceback_display
from .usage import usage_problem_line
from .fixes import Placeholder
from .values import value_problem_line


__all__ = [
    "KremyIssueDisplay",
    "ErrorDisplay",
    "ErrorLine",
    "FailDisplay",
    "LibTracebackDisplay",
    "Placeholder",
    "RunContext",
    "TracebackDisplay",
    "changed_words",
    "error_renderer",
    "traceback_display",
    "usage_problem_line",
    "value_problem_line",
    ]
