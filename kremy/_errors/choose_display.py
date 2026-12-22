"""
`display_for` picks the display by the kind of problem, through `enforced.dispatch`: one version per kind, anything
unforeseen falling to the base, the app's traceback.
"""
from .error_displays import (
    AnyErrorDisplay,
    ErrorDisplay,
    FailDisplay,
    RefusalDisplay,
    TracebackDisplay,
    WordedProblem,
    )
from .run_context import RunContext
from .usage_problems import missing_flags_words, sentence_and_fix, usage_problem_line
from .fix_lines import (
    apply_edits,
    node_reached,
    shell_line,
    values_fix_line,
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
    "display_for",
    "show_uncaught_refusals",
    "traceback_display",
    ]

_excepthook_installed = False


def traceback_display(error: BaseException, context: RunContext) -> TracebackDisplay:
    """
    The app's own exception, whatever it is, as its traceback from the app's function down (whole with
    `KREMY_DEBUG`): only kremy's own steps give an `ErrorDisplay`.
    """
    return TracebackDisplay(app_traceback(error, context.target, debug = context.debug))


@dispatch
def display_for(e: BaseException, context: RunContext) -> AnyErrorDisplay:
    """
    The display for what went wrong, by its kind (`enforced.dispatch`: one version per kind, registered below).

    This one, the base, takes anything no version below fits: the app's own exception, as its traceback.
    """
    return traceback_display(e, context)

@display_for.register
def _(e: UsageProblem, context: RunContext) -> AnyErrorDisplay:
    """
    The usage problems of a line (the first, and its `later_problems`), a line each, in the order typed. One
    problem has its own fix; several share one `write:` line, under the last, every fix made at once, and shown only
    if it reads clean: a `write:` line is never one that would fail again.
    """
    problems = (e, *e.later_problems)
    if len(problems) == 1:
        lines: tuple[WordedProblem, ...] = (usage_problem_line(e, context),)
    else:
        worded = [sentence_and_fix(problem, context) for problem in problems]
        typed = list(context.argv)
        words = None
        if all(fix.edits for _, fix in worded):
            words = apply_edits(context.argv, [edit for _, fix in worded for edit in fix.edits])
        node = problems[-1].node
        combined = ""
        reached = node_reached(context, words, node) if words is not None else None
        if words is not None and reached is not None:
            shown = fix_with_secrets_hidden(context, node, reached, words)
            combined = shell_line(context, shown) if shown is not None else ""
        typed_shown = shell_line(context, words_with_secrets_hidden(context, node, typed, read_positionals = False))
        sentences = [text for text, _ in worded]
        lines = tuple(
            WordedProblem(sentence, combined, typed_shown) if position == len(sentences) - 1 and combined
            else WordedProblem(sentence)
            for position, sentence in enumerate(sentences)
            )
    return _error_display(problems = lines, node = problems[-1].node, context = context)

@display_for.register
def _(e: ValueProblems, context: RunContext) -> AnyErrorDisplay:
    """
    Every value enforced refused, a line each (`value_problem_line`), in their order, the required flags not typed in
    one. The positionals typed without brackets or with an empty item share one `write:` line, under the last of their
    lines, that writes each in brackets without its empty items (`values_fix_line`: only if the line is then read without a
    problem); never for a secret. The flags not typed are in it too, or in one of their own when nothing else is wrong.
    """
    missing = [problem for problem in e.problems if problem.kind == "missing"]
    problems = [problem for problem in e.problems if problem.kind != "missing" or problem is missing[0]]
    lines = [
        missing_flags_line(missing, context) if problem.kind == "missing" else value_problem_line(problem, context)
        for problem in problems
        ]
    fixed = [problem for problem in problems if problem.kind in ("brackets", "empty")]
    names = list(dict.fromkeys(problem.name for problem in fixed))
    only_missing = all(problem.kind == "missing" or problem.name in names for problem in problems)
    if (fixed or only_missing) and all(problem.text is not None for problem in fixed):
        flags = [word for words in missing_flags_words(e.spec, missing_flags(missing, e.spec)) for word in words]
        fix_line, typed = values_fix_line(context, e.spec, names, flags)
        if fix_line:
            under = max(
                place for place, problem in enumerate(problems) if problem.name in names or problem.kind == "missing"
                )
            last = lines[under]
            lines[under] = WordedProblem(last.text, fix_line, typed, marks = last.marks)
    return _error_display(problems = tuple(lines), node = e.spec, context = context)

@display_for.register
def _(e: Fail, context: RunContext) -> AnyErrorDisplay:
    """The app failed on purpose: its message, and its traceback only with `KREMY_DEBUG`."""
    traceback = app_traceback(e, context.target, debug = True) if context.debug else ""
    return FailDisplay(message = e.message, traceback = traceback)

@display_for.register
def _(e: UsageError, context: RunContext) -> AnyErrorDisplay:
    """A command line only the app could see is wrong: its message, the usage line of the command that ran."""
    assert context.spec is not None, "a UsageError comes from a command that ran"
    line = WordedProblem(e.message.replace("\r\n", "\n"), from_the_app = True)
    return _error_display(problems = (line,), node = context.spec, context = context)

@display_for.register
def _(e: KremyDefinitionError, context: RunContext) -> AnyErrorDisplay:
    """
    kremy refused the app: the place of the definition refused, the class it is about, else the app's; for a refusal
    met while a command ran (`at`), the app's line that met it.
    """
    import traceback
    return RefusalDisplay(
        message = str(e),
        place = code_place(*e.at) if e.at is not None else definition_place(
            e.about if e.about is not None else context.target
            ),
        traceback = "".join(traceback.format_exception(e)) if context.debug else "",
        )


def _error_display(problems: tuple[WordedProblem, ...], node: Node, context: RunContext) -> ErrorDisplay:
    """
    An `ErrorDisplay` of worded problems, with the usage lines of what the line reached and its help to see (`see:
    mycli deploy --help`).
    """
    aliases = named_aliases(node)
    return ErrorDisplay(
        problems = problems,
        usage = usage_line(node, context.program, every_flag = True, aliases = aliases),
        usage_short = usage_line(node, context.program, every_flag = False, aliases = aliases),
        program = " ".join((context.program, *node.path)),
        )


def show_uncaught_refusals() -> None:
    """
    Make a refusal raised while a module is imported (`@flags` above a class with a method) show as `run` shows one,
    when nothing catches it: `sys.excepthook` draws a `KremyDefinitionError` that knows its class or its line, and leaves
    every other exception to the hook it replaced. Installed once, by what is about to raise (`import_time_refusal`), so
    a program with no refusal never has it.
    """
    global _excepthook_installed
    if _excepthook_installed:
        return
    _excepthook_installed = True
    previous = sys.excepthook

    def hook(kind: type[BaseException], error: BaseException, trace: TracebackType | None) -> None:
        if isinstance(error, KremyDefinitionError) and (error.about is not None or error.at is not None):
            from .._kremy_env import KremyEnv, is_env_on
            from .._run.program import program_as_typed

            context = RunContext(
                argv = tuple(sys.argv[1:]),
                program = program_as_typed(),
                target = error.about if error.about is not None else kind,     # with no class it has its line (`at`)
                debug = is_env_on(KremyEnv.DEBUG),
                )
            print(display_for(error, context).render(), end = "", file = sys.stderr)
            return
        previous(kind, error, trace)

    sys.excepthook = hook
    return
