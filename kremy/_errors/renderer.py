"""
`error_renderer` picks the display by the kind of problem, through `enforced.dispatch`: one version per kind, anything
unforeseen falling to the base, the app's traceback.
"""
from .displays import (
    ErrorDisplay,
    ErrorLine,
    FailDisplay,
    KremyIssueDisplay,
    LibTracebackDisplay,
    RunContext,
    TracebackDisplay,
    )
from .usage import usage_problem_line, word_problem
from .fixes import apply_edits, reads_clean, shell_line
from .values import value_problem_line
from .tracebacks import app_traceback, code_place, definition_place
from .._failures import Fail, UsageError
from .._spec import KremyDefinitionError, Node
from .._scan import UsageProblem
from .._values.bind import ValueProblems
from .._help import named_aliases, usage_line
from enforced import dispatch


__all__ = [
    "error_renderer",
    "traceback_display",
    ]


def traceback_display(error: BaseException, ctx: RunContext) -> TracebackDisplay:
    """
    The app's own exception, whatever it is, as its traceback from the app's function down (whole with
    `KREMY_DEBUG`): only kremy's own steps give an `ErrorDisplay`.
    """
    return TracebackDisplay(app_traceback(error, ctx.target, debug = ctx.debug))


@dispatch
def error_renderer(e: BaseException, ctx: RunContext) -> KremyIssueDisplay:
    """
    The display for what went wrong, by its kind (`enforced.dispatch`: one version per kind, registered below).

    This one, the base, takes anything no version below fits: the app's own exception, as its traceback.
    """
    return traceback_display(e, ctx)

@error_renderer.register
def _(e: UsageProblem, ctx: RunContext) -> KremyIssueDisplay:
    """
    The usage problems of a line (the first, and those it carries in `also`), a line each, in the order typed. One
    problem has its own fix; several share one `write:` line, under the last, every fix made at once, and shown only
    if it reads clean: a `write:` line is never one that would fail again.
    """
    problems = (e, *e.also)
    if len(problems) == 1:
        lines: tuple[ErrorLine, ...] = (usage_problem_line(e, ctx),)
    else:
        worded = [word_problem(problem, ctx) for problem in problems]
        combined = ""
        if all(fix.edits for _, fix in worded):
            words = apply_edits(ctx.argv, [edit for _, fix in worded for edit in fix.edits])
            if words is not None and reads_clean(ctx, words):
                combined = shell_line(ctx, words)
        lines = tuple(
            ErrorLine(text, combined, shell_line(ctx, list(ctx.argv))) if position == len(worded) - 1 and combined
            else ErrorLine(text)
            for position, (text, _) in enumerate(worded)
            )
    return _error_display(problems = lines, spec = problems[-1].spec, ctx = ctx)

@error_renderer.register
def _(e: ValueProblems, ctx: RunContext) -> KremyIssueDisplay:
    """Every value enforced refused, a line each (`value_problem_line`), in their order."""
    return _error_display(
        problems = tuple(value_problem_line(problem, ctx) for problem in e.problems),
        spec = e.spec,
        ctx = ctx
        )

@error_renderer.register
def _(e: Fail, ctx: RunContext) -> KremyIssueDisplay:
    """The app failed on purpose: its message, and its traceback only with `KREMY_DEBUG`."""
    traceback = app_traceback(e, ctx.target, debug = True) if ctx.debug else ""
    return FailDisplay(message = e.message, traceback = traceback)

@error_renderer.register
def _(e: UsageError, ctx: RunContext) -> KremyIssueDisplay:
    """A command line only the app could see is wrong: its message, the usage line of the command that ran."""
    assert ctx.spec is not None, "a UsageError comes from a command that ran"
    return _error_display(problems = (ErrorLine(e.message),), spec = ctx.spec, ctx = ctx)

@error_renderer.register
def _(e: KremyDefinitionError, ctx: RunContext) -> KremyIssueDisplay:
    """
    kremy refused the app: the place of the definition refused, the class it is about, else the app's; for a refusal
    met while a command ran (`at`), the app's line that met it.
    """
    import traceback
    return LibTracebackDisplay(
        message = str(e),
        place = code_place(*e.at) if e.at is not None else definition_place(
            e.about if e.about is not None else ctx.target
            ),
        traceback = "".join(traceback.format_exception(e)) if ctx.debug else "",
        )


def _error_display(problems: tuple[ErrorLine, ...], spec: Node, ctx: RunContext) -> ErrorDisplay:
    """
    An `ErrorDisplay` of worded problems, with the usage lines of what the line reached and its help to see (`see:
    mycli deploy --help`).
    """
    aliases = named_aliases(spec)
    return ErrorDisplay(
        problems = problems,
        usage = usage_line(spec, ctx.program, every_flag = True, aliases = aliases),
        usage_short = usage_line(spec, ctx.program, every_flag = False, aliases = aliases),
        program = " ".join((ctx.program, *spec.command_sequence)),
        )
