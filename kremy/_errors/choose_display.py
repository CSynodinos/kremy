"""
`error_renderer` picks the display by the kind of problem, through `enforced.dispatch`: one version per kind, anything
unforeseen falling to the base, the app's traceback.
"""
from .error_displays import (
    ErrorDisplay,
    ErrorLine,
    FailDisplay,
    KremyIssueDisplay,
    LibTracebackDisplay,
    RunContext,
    TracebackDisplay,
    )
from .usage_problems import missing_flags_words, usage_problem_line, word_problem
from .fixes import (
    apply_edits,
    node_reached,
    shell_line,
    values_fix,
    )
from .hidden_secrets import fix_with_secrets_hidden, words_with_secrets_hidden
from .value_problems import missing_flags, missing_flags_line, value_problem_line
from .tracebacks import app_traceback, code_place, definition_place
from .failures import Fail, UsageError
from .._spec import KremyDefinitionError, Node
from .._scan import UsageProblem
from .._values.bind import ValueProblems
from .._help import named_aliases, usage_line
from enforced import dispatch
from types import TracebackType
import sys


__all__ = [
    "error_renderer",
    "show_uncaught_refusals",
    "traceback_display",
    ]

_hooked = False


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
        typed = list(ctx.argv)
        words = None
        if all(fix.edits for _, fix in worded):
            words = apply_edits(ctx.argv, [edit for _, fix in worded for edit in fix.edits])
        node = problems[-1].spec
        combined = ""
        reached = node_reached(ctx, words, node) if words is not None else None
        if words is not None and reached is not None:
            shown = fix_with_secrets_hidden(ctx, node, reached, words)
            combined = shell_line(ctx, shown) if shown is not None else ""
        typed_shown = shell_line(ctx, words_with_secrets_hidden(ctx, node, typed, read_positionals = False))
        sentences = [text for text, _ in worded]
        lines = tuple(
            ErrorLine(sentence, combined, typed_shown) if position == len(sentences) - 1 and combined
            else ErrorLine(sentence)
            for position, sentence in enumerate(sentences)
            )
    return _error_display(problems = lines, spec = problems[-1].spec, ctx = ctx)

@error_renderer.register
def _(e: ValueProblems, ctx: RunContext) -> KremyIssueDisplay:
    """
    Every value enforced refused, a line each (`value_problem_line`), in their order, the required flags not typed in
    one. The positionals typed without brackets or with an empty item share one `write:` line, under the last of their
    lines, that writes each in brackets without its empty items (`values_fix`: only if the line is then read without a
    problem); never for a secret. The flags not typed are in it too, or in one of their own when nothing else is wrong.
    """
    missing = [problem for problem in e.problems if problem.kind == "missing"]
    problems = [problem for problem in e.problems if problem.kind != "missing" or problem is missing[0]]
    lines = [
        missing_flags_line(missing, ctx) if problem.kind == "missing" else value_problem_line(problem, ctx)
        for problem in problems
        ]
    fixed = [problem for problem in problems if problem.kind in ("brackets", "empty")]
    names = list(dict.fromkeys(problem.name for problem in fixed))
    only_missing = all(problem.kind == "missing" or problem.name in names for problem in problems)
    if (fixed or only_missing) and all(problem.text is not None for problem in fixed):
        flags = [word for words in missing_flags_words(e.spec, missing_flags(missing, e.spec)) for word in words]
        fix, typed = values_fix(ctx, e.spec, names, flags)
        if fix:
            under = max(
                place for place, problem in enumerate(problems) if problem.name in names or problem.kind == "missing"
                )
            last = lines[under]
            lines[under] = ErrorLine(last.text, fix, typed, marks = last.marks)
    return _error_display(problems = tuple(lines), spec = e.spec, ctx = ctx)

@error_renderer.register
def _(e: Fail, ctx: RunContext) -> KremyIssueDisplay:
    """The app failed on purpose: its message, and its traceback only with `KREMY_DEBUG`."""
    traceback = app_traceback(e, ctx.target, debug = True) if ctx.debug else ""
    return FailDisplay(message = e.message, traceback = traceback)

@error_renderer.register
def _(e: UsageError, ctx: RunContext) -> KremyIssueDisplay:
    """A command line only the app could see is wrong: its message, the usage line of the command that ran."""
    assert ctx.spec is not None, "a UsageError comes from a command that ran"
    line = ErrorLine(e.message.replace("\r\n", "\n"), from_the_app = True)
    return _error_display(problems = (line,), spec = ctx.spec, ctx = ctx)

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


def show_uncaught_refusals() -> None:
    """
    Make a refusal raised while a module is imported (`@flags` above a class with a method) show as `run` shows one,
    when nothing catches it: `sys.excepthook` draws a `KremyDefinitionError` that knows its class or its line, and leaves
    every other exception to the hook it replaced. Installed once, by what is about to raise (`shown_at_import`), so a
    program with no refusal never has it.
    """
    global _hooked
    if _hooked:
        return
    _hooked = True
    previous = sys.excepthook

    def hook(kind: type[BaseException], error: BaseException, trace: TracebackType | None) -> None:
        if isinstance(error, KremyDefinitionError) and (error.about is not None or error.at is not None):
            from .._kremy_env import KremyEnv, env_flag
            from .._run.program import program_name

            context = RunContext(
                argv = tuple(sys.argv[1:]),
                program = program_name(),
                target = error.about if error.about is not None else kind,     # with no class it has its line (`at`)
                debug = env_flag(KremyEnv.DEBUG),
                )
            print(error_renderer(error, context).render(), end = "", file = sys.stderr)
            return
        previous(kind, error, trace)

    sys.excepthook = hook
    return
