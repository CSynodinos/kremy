"""
What kremy prints when something goes wrong: a wrong command line (`ErrorDisplay`, exit 2), the app's own exception
(`TracebackDisplay`, 1), an app kremy refuses (`LibTracebackDisplay`, 1). All three write to stderr.

`display_for` picks the display by the kind of problem, through `enforced.dispatch` (`PLAN_cli.md`, "Displays"):
one version per kind, anything unforeseen falling to the base, the app's traceback. Each display holds text already
worded, as `HelpDisplay` does: tests assert on its fields, then on `render()`. rich only in `render()`, and this
module only imported when something went wrong (`Main` imports it then), so a command that runs never pays for it.
A blueprint for now (`PLAN_errors.md`, E1 to E4).
"""
from ._bind import ValueProblem, ValueProblems
from ._help import (
    _KEEP,
    _drawing_console,
    _drawn,
    _generate_type_repr,
    _named_aliases,
    _styled,
    _usage_grid,
    _usage_line,
    )
from ._scan import (
    ScannedCommand,
    UsageProblem,
    _create_flag_table,
    _extract_flag_info_from_word,
    _is_switch,
    _shown,
    _word_looks_like_flag,
    )
from ._spec import AppSpec, CommandSpec, Flag, GroupSpec, KremyDefinitionError, Node, Positional, flag_form
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import PurePosixPath, PureWindowsPath
from typing import Final
from enforced import dispatch
import re
import shlex
import subprocess
import sys


_ERROR_STYLE: Final = "bold red"
_SEE_STYLE: Final = "bold cyan"
_WRITE_STYLE: Final = "bold green"


__all__ = [
    "KremyIssueDisplay",
    "ErrorDisplay",
    "ErrorLine",
    "LibTracebackDisplay",
    "RunContext",
    "TracebackDisplay",
    "error_renderer",
    "traceback_display",
    ]


@dataclass(frozen = True, slots = True)
class ErrorLine:
    """
    One problem of a command line, worded: what is wrong, and what to write instead.

    Args:
        text (str): The sentence, kremy's form (`--lod is not a flag of greet.py`, `--times:
            "two" is not an int`): no capitals, no Python type, positionals as the help names them.
        fix (str): The whole command line to write (`python3 greet.py Ana --loud`), quoted for the shell, where the
            fix replaces one word; the word alone where the value is the user's to choose (`<name>`); empty when
            there is nothing to offer. Shown as `write: ...` under the sentence.
    """
    text: str
    fix: str = ""


@dataclass(frozen = True, slots = True)
class ErrorDisplay:
    """
    The command line is wrong: every usage problem the scanner found, or every value enforced refused.

    Laid out as the help (the owner, 2026-12-06; `PLAN_errors.md`, "Decided", 1): in a log or a pipe, an `error: ...`
    line per problem, `write: ...` under one with a fix, the usage line, `see: <program> --help`; on a terminal, the
    problems in a box titled `Error`, its border red, the usage line and `see:` under it. To stderr, exit 2.

    Args:
        problems (tuple[ErrorLine, ...]): Every problem: usage problems in the order typed (several share one
            `write:` line, under the last), value problems in the signature's order.
        usage (str): The usage line after `usage: `, as the help writes it, every flag in it.
        usage_short (str): The same with the optional flags as `[flags]`, for a narrow terminal.
        program (str): The program's name, for `see: <program> --help`.
        exit_code (int): 2, the command line is wrong (`PLAN_cli.md`, "Displays").
    """
    problems: tuple[ErrorLine, ...]
    usage: str
    usage_short: str
    program: str
    exit_code: int = field(default = 2, init = False)

    def render(self, /, *, width: int | None = None, colour: bool | None = None) -> str:
        """
        The error as text to print on stderr, laid out by rich, as the help is: boxed on a terminal, plain anywhere
        else. Width and colour are read from stderr, where it is written, by the help's rule (the terminal's, else
        `COLUMNS`, else 80). rich is imported here.

        Args:
            width (int | None): The width to lay out at; `None` for stderr's.
            colour (bool | None): `None` for rich's choice for stderr; `False` for plain text (the tests); `True`
                to force it. The box goes with it.

        Returns:
            str: The error, ending in a newline, ready for `print(..., end = "", file = sys.stderr)`.
        """
        from rich.box import ROUNDED
        from rich.console import Group
        from rich.panel import Panel
        from rich.text import Text

        console, terminal, buffer = _drawing_console(width, colour, stderr = True)

        def written(fix: str, /) -> Text:
            #* A fix line is never wrapped where it can be helped: it is copied whole, by a person or a log tool.
            return Text.assemble(("write:", _WRITE_STYLE), " ", _styled(fix))

        def sentence(text: str, /) -> str:
            #* A quoted name ("mycli deploy run") is never split by a wrap: it is read, and searched for, whole.
            return re.sub(r'"[^"]*"', lambda match: match.group().replace(" ", _KEEP), text)

        if terminal:
            lines: list[Text] = []
            for problem in self.problems:
                lines.append(Text(sentence(problem.text)))
                if problem.fix:
                    lines.append(written(problem.fix))
            console.print(
                Panel(
                    Group(*lines),
                    title = Text("Error", style = _ERROR_STYLE),
                    title_align = "left",
                    box = ROUNDED,
                    border_style = _STYLE_ERROR,
                    padding = (0, 1),
                    )
                )
        else:
            for problem in self.problems:
                console.print(Text.assemble(("error:", _ERROR_STYLE), " ", sentence(problem.text)))
                if problem.fix:
                    console.print(written(problem.fix), soft_wrap = True)
        #* The width decides, as in the help: every flag while the line fits, else [flags].
        usage = self.usage if len(f"usage: {self.usage}") <= console.width else self.usage_short
        console.print(_usage_grid(usage))
        console.print(Text.assemble(("see:", _SEE_STYLE), " ", _styled(f"{self.program} --help")))
        return _drawn(buffer)


@dataclass(frozen = True, slots = True)
class TracebackDisplay:
    """
    The app's own code raised: Python's traceback, in Python's own format, from the app's function down (the owner,
    2026-12-06; `PLAN_errors.md`, "Decided", 5). kremy's frames above it are left out; with `KREMY_DEBUG`, they are
    kept. No rich, no locals. To stderr, exit 1.

    Args:
        text (str): The traceback as Python formats it, ending with the exception's line.
        exit_code (int): 1, the app ran and failed (Python's own code for an uncaught exception).
    """
    text: str
    exit_code: int = field(default = 1, init = False)

    def render(self, /) -> str:
        """
        The traceback as it is printed on stderr: `text`, as Python wrote it (no colour, no rich).

        Returns:
            str: The traceback, ending in a newline.
        """
        return self.text if self.text.endswith("\n") else f"{self.text}\n"


@dataclass(frozen = True, slots = True)
class LibTracebackDisplay:
    """
    kremy refused the app (`KremyDefinitionError`, through `run()`): the developer's mistake, for the developer.
    `KremyDefinitionError: <message>`, the name bold red, and under it the place of the definition (the owner,
    2026-12-06; `PLAN_errors.md`, "Decided", 6). With `KREMY_DEBUG`, the Python traceback of the refusal too. To
    stderr, exit 1. (`Main()` called directly raises, as Python raises: no display.)

    Args:
        message (str): The refusal's message, whole (what is wrong and the fix).
        place (str): Where the refused definition is (`examples/app.py:5, in wait`); empty when it has none (a
            lambda, a builtin).
        traceback (str): With `KREMY_DEBUG`, the refusal's Python traceback; else empty.
        exit_code (int): 1.
    """
    message: str
    place: str
    traceback: str = ""
    exit_code: int = field(default = 1, init = False)

    def render(self, /, *, width: int | None = None, colour: bool | None = None) -> str:
        """
        The refusal as text to print on stderr, by rich: the name and message, the place under it, the traceback
        last when there is one. rich is imported here.

        Args:
            width (int | None): The width to wrap the message at; `None` for stderr's.
            colour (bool | None): As for `ErrorDisplay.render`.

        Returns:
            str: The refusal, ending in a newline.
        """
        from rich.text import Text

        console, _, buffer = _drawing_console(width, colour, stderr = True)
        #* Never wrapped: the message and the place are read by a developer, and copied into an editor or a search.
        console.print(Text.assemble(("KremyDefinitionError:", _STYLE_REFUSAL), " ", self.message), soft_wrap = True)
        if self.place:
            console.print(Text(f"  at {self.place}", style = _STYLE_PLACE), soft_wrap = True)
        if self.traceback:
            console.print()
            console.print(Text(self.traceback.rstrip("\n")), soft_wrap = True)
        return _drawn(buffer)


type KremyIssueDisplay = ErrorDisplay | TracebackDisplay | LibTracebackDisplay

#* The error box's border: bold red, as the problem it holds; bold as the help's boxes are (the owner, 2026-12-06).
_STYLE_ERROR = "bold red"
#* A refusal's name, and where the refused definition is.
_STYLE_REFUSAL = "bold red"
_STYLE_PLACE = "dim"


@dataclass(frozen = True, slots = True)
class RunContext:
    """
    What a display needs to know about the run that went wrong, beyond the problem itself.

    Args:
        argv (tuple[str, ...]): The words after the program's name, as typed (a fix line is made from them).
        program (str): The program's name, as the user types it (`program_name()`, or the function's name).
        target (Callable[..., object]): The app's function (the traceback starts at it; a refusal's place is
            its definition).
        spec (CommandSpec | None): The command, once the line reached one; `None` for a refusal, or a problem of a
            class app's path.
        scanned (ScannedCommand | None): What the scanner read, for a value problem (which positionals were named,
            which words filled which positional); `None` before it.
        debug (bool): `KREMY_DEBUG` is on: nothing hidden.
        rescan (Callable[[list[str]], object] | None): Reads a command line as the run read its own (`scan_app` or
            `scan_commandspec` with the app's spec), raising `UsageProblem` if it can't: a `write:` line is shown only
            if it reads clean (kremy 0.1.2, A2). `None` (a display made by hand): not checked.
    """
    argv: tuple[str, ...]
    program: str
    target: Callable[..., object]
    spec: CommandSpec | None = None
    scanned: ScannedCommand | None = None
    debug: bool = False
    rescan: Callable[[list[str]], object] | None = None


def traceback_display(error: BaseException, ctx: RunContext, /) -> TracebackDisplay:
    """
    The app's own exception as a `TracebackDisplay`: its traceback from the app's function down, whole with
    `KREMY_DEBUG`. Called by `Main` for whatever the app's code raised, whatever it is (an `UsageProblem` the app
    raised itself too: only kremy's own steps give an `ErrorDisplay`), and by `error_renderer`'s base.

    Args:
        error (BaseException): What the app's code raised.
        ctx (RunContext): The run (`target`, `debug`).
    """
    return TracebackDisplay(
        _app_traceback(error, ctx.target, debug = ctx.debug)
        )


@dispatch
def error_renderer(e: BaseException, ctx: RunContext, /) -> KremyIssueDisplay:
    """
    The display for what went wrong, by its kind (`enforced.dispatch`: one version per kind, registered below).

    This one, the base, takes anything no version below fits: the app's own exception, whatever it is (an
    `InvalidDataError` raised by the app's own code too), as its traceback.

    Args:
        error (BaseException): What was raised.
        context (RunContext): The run.

    Returns:
        Display: Its display.
    """
    return traceback_display(e, ctx)

@error_renderer.register
def _(e: UsageProblem, ctx: RunContext, /) -> KremyIssueDisplay:
    """
    The usage problems of a line (the first, and those it carries in `also`): an `ErrorDisplay` of a line each, in
    the order typed (kremy 0.1.2, A2). One problem has its own fix (`usage_problem_line`); several share one
    `write:` line, under the last, applying every fix at once, and shown only if it reads clean (`RunContext.rescan`):
    a `write:` line is never one that would fail again. The usage line is the one of what the line reached last.
    """
    problems = (e, *e.also)
    if len(problems) == 1:
        lines: tuple[ErrorLine, ...] = (usage_problem_line(e, ctx),)
    else:
        worded = [_worded(problem, ctx) for problem in problems]
        fixes = [fix for _, fix in worded]
        combined = ""
        if all(isinstance(fix, tuple) and fix for fix in fixes):
            words = _applied(ctx.argv, [edit for fix in fixes if isinstance(fix, tuple) for edit in fix])
            if words is not None and _reads_clean(ctx, words):
                combined = _shell_line(ctx, words)
        lines = tuple(
            ErrorLine(text, combined if position == len(worded) - 1 else "")
            for position, (text, _) in enumerate(worded)
            )
    return _error_display(problems = lines, spec = problems[-1].spec, ctx = ctx)

@error_renderer.register
def _(e: ValueProblems, ctx: RunContext, /) -> KremyIssueDisplay:
    """Every value enforced refused: an `ErrorDisplay` of a line each (`value_problem_line`), in their order."""
    return _error_display(
        problems = tuple(value_problem_line(problem, ctx) for problem in e.problems),
        spec = e.spec,
        ctx = ctx
        )


def _error_display(problems: tuple[ErrorLine, ...], spec: Node, ctx: RunContext) -> ErrorDisplay:
    """
    An `ErrorDisplay` of worded problems, with the usage lines of what the line reached as the help writes them, and
    its help to see (`see: mycli deploy --help`).

    Args:
        problems (tuple[ErrorLine, ...]): The problems, worded.
        spec (Node): The command, or for a problem of the path the app or the group reached.
        ctx (RunContext): The run (the program).
    """
    aliases = _named_aliases(spec)
    return ErrorDisplay(
        problems = problems,
        usage = _usage_line(spec, ctx.program, every_flag = True, aliases = aliases),
        usage_short = _usage_line(spec, ctx.program, every_flag = False, aliases = aliases),
        program = " ".join((ctx.program, *spec.command_sequence)),
        )


@error_renderer.register
def _(e: KremyDefinitionError, ctx: RunContext, /) -> KremyIssueDisplay:
    """
    kremy refused the app: a `LibTracebackDisplay` with the place of the definition refused: the class it is about
    (`about`, `PLAN_classes.md`, question 8), else the app's function or class.
    """
    import traceback
    return LibTracebackDisplay(
        message = str(e),
        place = _definition_place(e.about if e.about is not None else ctx.target),
        traceback = "".join(traceback.format_exception(e)) if ctx.debug else "",
        )


def usage_problem_line(problem: UsageProblem, ctx: RunContext, /) -> ErrorLine:
    """
    A usage problem worded, by its kind (`PLAN_errors.md`, E1): `--lod is not a flag of greet.py` (the flag it was
    likely meant to be is in the fix line, never said twice: the owner, 2026-12-06), `--v has one letter, so it takes one dash`, `-vq: switches are typed one at a time`, `-n5: a flag's
    value is a word of its own`, `--loud is a switch: typing it sets it, so it takes no value`, `--help takes no
    value`, `--region needs a value`, `--region is given twice`, `greet.py needs <name>`, `greet.py takes at most 2
    positional arguments (<name>, <times>): 4 is one too many`, `name is typed by place, never by name`,
    `--verbose is a switch, off unless typed: leave it out` (for `--no-verbose`).

    The fix, as a whole command line (the owner, 2026-12-06): where the scanner's fix replaces the word typed, argv
    with it replaced (a value typed after `=` kept); where the value is the user's to choose (`too_few`,
    `missing_value`), the line with a placeholder where it goes (`<name>`, `<eu|us>`), as the help writes one. None
    where which one was meant is the user's to say (`given_twice`, `too_many`), and none that would not read clean
    (`RunContext.rescan`; kremy 0.1.2, A2).

    Args:
        problem (UsageProblem): From the scanner.
        ctx (RunContext): The run (argv and the program, for the fix line).

    Returns:
        ErrorLine: The sentence and its fix.
    """
    text, fix = _worded(problem, ctx)
    words = list(fix) if isinstance(fix, list) else (_applied(ctx.argv, list(fix)) if fix else None)
    if words is None or not _reads_clean(ctx, words):
        return ErrorLine(text)
    return ErrorLine(text, _shell_line(ctx, words))


class Placeholder(str):
    """
    A word of a fix line that kremy wrote for the user to replace (`<name>`, `<eu|us>`, `<run|rollback>`), as the
    help writes one: never quoted for the shell, and read as its first choice when the line is read again. Marked by
    its type, never by its shape: a value the user typed as `<html>` is theirs, quoted, and no placeholder.
    """
    __slots__ = ()


@dataclass(frozen = True, slots = True)
class _Edit:
    """
    One change a fix makes to the words typed: at `at`, `remove` words taken out and `insert` put in their place.
    A problem's fix is one or more (a flag moved: taken out, then put at the end), so the fixes of a line's problems
    can be made at once (A2). `last`: put after anything else inserted at the same place (a flag moved to the end
    goes after a command written there: `deploy <run|rollback> --region eu`).
    """
    at: int
    remove: int
    insert: tuple[str, ...] = ()
    last: bool = False


def _applied(argv: tuple[str, ...], edits: list[_Edit], /) -> list[str] | None:
    """
    The words typed with every edit made, or `None` when two touch the same word (no single line makes both).

    Args:
        argv (tuple[str, ...]): The words typed.
        edits (list[_Edit]): The edits, in the order of their problems (two inserted at one place keep it).
    """
    words: list[str] = []
    position = 0
    for _, edit in sorted(enumerate(edits), key = lambda pair: (pair[1].at, pair[1].last, pair[0])):
        if edit.at < position:
            return None
        words.extend(argv[position:edit.at])
        words.extend(edit.insert)
        position = edit.at + edit.remove
    words.extend(argv[position:])
    return words


def _reads_clean(ctx: RunContext, words: list[str], /) -> bool:
    """
    Whether a fix line reads clean, as the run read its own line (`RunContext.rescan`); a placeholder stands for a
    value the user chooses (`<eu|us>` read as `eu`, `<name>` as `name`). True when the run gave no way to read it.

    Args:
        ctx (RunContext): The run.
        words (list[str]): The fix line's words.
    """
    if ctx.rescan is None:
        return True
    filled = [word[1:-1].split("|")[0] if isinstance(word, Placeholder) else word for word in words]
    try:
        ctx.rescan(filled)
    except UsageProblem as problem:
        #* A line with a placeholder is a step, not the end: once the command is chosen, its own arguments are still
        #* to come. It may still need what the user supplies (a command, a positional), never anything else.
        still = {kind.kind for kind in (problem, *problem.also)}
        return any(isinstance(word, Placeholder) for word in words) and still <= {"missing_command", "too_few"}
    return True


def _where(problem: UsageProblem, ctx: RunContext, /) -> int:
    """The place of a problem's word in argv: as the scanner found it, else looked for (a problem made by hand)."""
    return problem.at if problem.at >= 0 else _index_of(ctx, problem.word, problem.start)


def _worded(problem: UsageProblem, ctx: RunContext, /) -> tuple[str, tuple[_Edit, ...] | list[str]]:
    """
    A usage problem's sentence (`usage_problem_line`'s wording), and its fix: the edits to the words typed, empty when
    there is none to offer, or the whole line's words where only a whole line can be given (a positional put in its
    place; a flag moved by hand-made problem), which is never made at once with another's.

    Args:
        problem (UsageProblem): From the scanner.
        ctx (RunContext): The run.
    """
    spec, word, fix, start = problem.spec, problem.word, problem.fix, problem.start
    command = _command_name(ctx, spec)
    form = _extract_flag_info_from_word(word)[0] if word.startswith("-") else word
    shown = _typed_form(word) if word.startswith("-") else word      # a sentence's: `--_version`, never `---version`
    match problem.kind:
        case "unknown_flag":
            text = f"{shown} is not a flag of {command}"
            if not fix:
                return text, ()
            #* No "did you mean": the fix line names the flag, and it is the line that is copied (2026-12-06).
            return text, (_Edit(_where(problem, ctx), 1, (_keep_value(spec, word, _first_spelling(fix)),)),)
        case "negated_switch":
            #* --no-verbose for the switch --verbose (A3): the word is left out, never turned into its opposite.
            return f"{fix} is a switch, off unless typed: leave it out", (_Edit(_where(problem, ctx), 1),)
        case "dash_count":
            spelling = _first_spelling(fix)
            one_letter = not spelling.startswith("--")
            rule = "has one letter, so it takes one dash" if one_letter else "is a word, so it takes two dashes"
            return f"{shown} {rule}", (_Edit(_where(problem, ctx), 1, (spelling,)),)
        case "bundled":
            #* -v -q: the scanner's fix is one-letter switches, each a word of its own.
            return f"{word}: switches are typed one at a time", (_Edit(_where(problem, ctx), 1, tuple(fix.split())),)
        case "glued_value":
            #* The value as typed, one word, even with spaces in it: never split again.
            flag_word, _, value = fix.partition(" ")
            replacement = (flag_word, value) if value else (flag_word,)
            return f"{word}: a flag's value is a word of its own", (_Edit(_where(problem, ctx), 1, replacement),)
        case "switch_value":
            return (
                f"{shown} is a switch: typing it sets it, so it takes no value",
                (_Edit(_where(problem, ctx), 1, (_first_spelling(fix),)),),
                )
        case "help_value":
            return f"{shown} takes no value", (_Edit(_where(problem, ctx), 1, (form,)),)
        case "missing_value":
            entry = _create_flag_table(spec).get(form)
            aliases = _named_aliases(spec)
            kind = _generate_type_repr(entry.annotation, short = True, aliases = aliases) if entry else "value"
            return f"{shown} needs a value", (_Edit(_where(problem, ctx), 1, (word, Placeholder(f"<{kind}>"))),)
        case "given_twice":
            return f"{shown} is given twice: type it once", ()
        case "too_few":
            missing = fix.split()
            return f"{command} needs {_listed(missing)}", (_Edit(len(ctx.argv), 0, tuple(map(Placeholder, missing))),)
        case "too_many":
            fixed_positionals = [p for p in spec.positionals if not p.variadic]
            if not fixed_positionals:
                return f"{command} takes no positional arguments: {word} is one too many", ()
            names = ", ".join(f"<{_shown(p.name)}>" for p in fixed_positionals)
            plural = "argument" if len(fixed_positionals) == 1 else "arguments"
            takes = f"takes at most {len(fixed_positionals)} positional {plural} ({names})"
            return f"{command} {takes}: {word} is one too many", ()
        case "positional_as_flag":
            #* As the scanner found it: the name typed, with either number of dashes, is a positional's.
            assert isinstance(spec, CommandSpec)
            typed_name = form.lstrip("-")
            positional = next(p for p in spec.positionals if flag_form(p.name).lstrip("-") == typed_name)
            return (
                f"{_shown(positional.name)} is typed by place, never by name",
                _positional_in_place(ctx, spec, word, positional, start = start),
                )
        case "flag_too_early":
            #* The flag (and its value) moved after the command, before any `--`: two edits, so it can be made with
            #* others; a problem made by hand has only the scanner's line.
            if problem.moved <= 0:
                return f"{shown} must come after the command", list(problem.line)
            at = problem.at
            end = ctx.argv.index("--") if "--" in ctx.argv else len(ctx.argv)
            moved = tuple(ctx.argv[at:at + problem.moved])
            return f"{shown} must come after the command", (_Edit(at, problem.moved), _Edit(end, 0, moved, last = True))
        case "foreign_flag":
            #* Which command was meant is the user's to say: no fix line (PLAN_classes.md, question 7).
            owners = _listed([_command_name(ctx, path = tuple(owner.split())) for owner in problem.owners])
            return f"{shown} is a flag of {owners}, not of {command}", ()
        case "unknown_command":
            text = f'"{word}" is not a command of {command}'
            return text, ((_Edit(problem.at, 1, (fix,)),) if fix else ())
        case "missing_command":
            #* The choice is the user's: the line with a placeholder where the command goes, as too_few has.
            names = ", ".join(spec.commands) if isinstance(spec, AppSpec | GroupSpec) else ""
            return f"{command} needs a command: {names}", (_Edit(problem.at, 0, (Placeholder(fix),)),)
        case "private_command":
            return f'"{word}" is a private method of {command}: it can\'t be run from the command line', ()


def _typed_form(word: str, /) -> str:
    """
    A flag word as a sentence shows it: its form (`--dry_rnu` is `--dry-rnu`, a value after `=` left out); a name
    that starts with `_` as typed (`--_version`), since its form would add a dash (`---version`).

    Args:
        word (str): A word that starts with `-`.
    """
    dashes = "--" if word.startswith("--") else "-"
    if word[len(dashes):].startswith("_"):
        return word.partition("=")[0]
    return _extract_flag_info_from_word(word)[0]


def _command_name(ctx: RunContext, spec: Node | None = None, /, *, path: tuple[str, ...] | None = None) -> str:
    """
    The command as a sentence names it: the program's last word, its file name alone (`greet.py` for `python3
    examples/greet.py`, `mytool` for `python3 -m mytool`, `mycli`); for a class app's group or command, with its
    path, quoted (`"mycli deploy run"`).

    Args:
        ctx (RunContext): The run.
        spec (Node | None): What the line reached (its path).
        path (tuple[str, ...] | None): A path given instead of `spec`.
    """
    last = ctx.program.split()[-1] if ctx.program.split() else ctx.program
    name = (PureWindowsPath(last) if sys.platform == "win32" else PurePosixPath(last)).name or last
    words = path if path is not None else (spec.command_sequence if spec is not None else ())
    return f'"{name} {" ".join(words)}"' if words else name


def _first_spelling(fix: str, /) -> str:
    """The first of a fix's spellings (`--dry-run` of `--dry-run or --dry_run`): the one a fix line writes."""
    return fix.split(" or ")[0]


def _keep_value(spec: Node, word: str, spelling: str, /) -> str:
    """
    A flag's spelling with the value typed after `=` in `word` kept (`--regoin=eu` -> `--region=eu`), unless the
    flag is a switch, which takes none.

    Args:
        spec (Node): The command.
        word (str): The word as typed.
        spelling (str): The flag to write instead.
    """
    _, equals, value = word.partition("=")
    entry = _create_flag_table(spec).get(spelling)
    if not equals or entry is None or _is_switch(entry):
        return spelling
    return f"{spelling}={value}"


def _listed(names: list[str], /) -> str:
    """Names in a sentence: `<a>`, `<a> and <b>`, `<a>, <b> and <c>`."""
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def _index_of(ctx: RunContext, word: str, start: int = 0, /) -> int:
    """
    Where `word` is in argv: its first place before `--` (a flag word never comes after it), from `start` (where the
    command's own words start, after a class app's path); the last place when it isn't there (an empty word:
    `too_few`).

    Args:
        ctx (RunContext): The run.
        word (str): The word as typed.
        start (int): Where to look from.
    """
    end = ctx.argv.index("--", start) if "--" in ctx.argv[start:] else len(ctx.argv)
    for index in range(start, end):
        if ctx.argv[index] == word:
            return index
    return len(ctx.argv)


def _shell_line(ctx: RunContext, words: list[str], /) -> str:
    """The program, then `words` quoted for the shell (`_shell_join`); a placeholder (`<name>`) is left unquoted."""
    joined = _shell_join(words)
    return f"{ctx.program} {joined}".rstrip() if joined else ctx.program


def _positional_in_place(
    ctx: RunContext,
    spec: CommandSpec,
    word: str,
    positional: Positional,
    /,
    *,
    start: int = 0,
    ) -> list[str]:
    """
    The line with a positional typed by name (where it can only be typed by place) written in its place: the flag
    word gone, its value put among the words typed by place where that positional's slot is (`greet --times 2 Ana`
    -> `greet Ana 2`); a `*args` word at the end of them.

    Args:
        ctx (RunContext): The run.
        spec (CommandSpec): The command.
        word (str): The flag word typed (`--times`, `--times=2`).
        positional (Positional): The positional it named.
        start (int): Where the command's own words start in argv (after a class app's path, kept as it is).

    Returns:
        list[str]: The modified command line's words.
    """
    head, argv = list(ctx.argv[:start]), ctx.argv[start:]
    index: int = _index_of(ctx, word, start) - start
    _, equals, value = word.partition("=")
    takes_next: bool = not equals and index + 1 < len(argv)
    if not equals:
        value = argv[index + 1] if takes_next else ""
    rest: list[str] = [*argv[:index], *argv[index + (2 if takes_next else 1):]]
    #* The words typed by place, found as the scanner finds them: what isn't a flag or a flag's value.
    table: dict[str, Flag | Positional] = _create_flag_table(spec)
    placed: list[int] = []
    position, after_dashes = 0, False
    while position < len(rest):
        typed = rest[position]
        if after_dashes or not _word_looks_like_flag(typed):
            after_dashes = after_dashes or typed == "--"
            if typed != "--":
                placed.append(position)
            position += 1
            continue
        entry = table.get(_extract_flag_info_from_word(typed)[0])
        position += 2 if entry is not None and not _is_switch(entry) and "=" not in typed else 1
    typed_forms: set[str] = {_extract_flag_info_from_word(typed)[0] for typed in rest if typed.startswith("-")}
    named: set[str] = {p.name for p in spec.positionals if p.form and p.form in typed_forms}
    before: tuple[Positional, ...] = spec.positionals[:spec.positionals.index(positional)]
    slot: int = sum(1 for p in before if not p.variadic and p.name not in named)
    at: int = placed[slot] if not positional.variadic and slot < len(placed) else (placed[-1] + 1 if placed else len(rest))
    if "--" in rest and at > rest.index("--") and not any(i > rest.index("--") for i in placed):
        at = rest.index("--")
    return [*head, *rest[:at], value, *rest[at:]]


def value_problem_line(problem: ValueProblem, ctx: RunContext, /) -> ErrorLine:
    """
    A value problem worded, by enforced's `type` (`PLAN_cli.md`, "Values: enforced"; `PLAN_errors.md`, E2): `type`
    -> `--times: "two" is not an int`, the type in the help's words (`_help._generate_type_repr`, so `"mars" is not
    one of eu | us | asia`, never `__main__.Region`); `invalid` -> enforced's reason (`--port: "99999" is not a port
    (1-65535): must be between 1 and 65535`); `missing` -> `--token is required`; an item by its place (`--tag (the
    second)`); anything else -> enforced's `msg`. A secret's text is never shown. A positional filled by place after
    one typed by name gets the hint of how it got there (`_filled_hint`).

    Args:
        problem (ValueProblem): One of `ValueProblems.problems`.
        ctx (RunContext): The run (the spec and what was scanned).

    Returns:
        ErrorLine: The sentence; a value problem has no fix line (the value is the user's to choose).
    """
    spec = ctx.spec
    assert spec is not None, "a value problem comes from a command that was built"
    parameter = next(p for p in (*spec.positionals, *spec.flags) if p.name == problem.name)
    head = problem.typed_as if problem.item is None else f"{problem.typed_as} ({_ordinal(problem.item)})"
    #* A secret's text is never shown (ValueProblem.text is None for one): "the value typed" stands for it.
    typed = "the value typed" if problem.text is None else f'"{problem.text}"'
    wording = _generate_type_repr(parameter.annotation, aliases = _named_aliases(spec))
    match problem.kind:
        case "type":
            sentence = f"{head}: {typed} is not {_as_a(wording)}"
        case "invalid":
            sentence = f"{head}: {typed} is not {_as_a(wording)}: {_reason_after_verdict(problem.reason)}"
        case "missing":
            sentence = f"{head} is required"
        case _:
            #* Any other kind enforced gives: its own words, so that nothing is lost.
            sentence = f"{head}: {problem.reason}"
    hint = _filled_hint(problem, ctx)
    return ErrorLine(f"{sentence} {hint}" if hint else sentence)


def _reason_after_verdict(reason: str, /) -> str:
    """
    enforced's reason without a verdict of its own at its start (`not a duration: write it as "30s", ...` is `write it
    as "30s", ...`): kremy's sentence has said it already (`"soon" is not a duration (30s, 5m, 1h30m)`), so it isn't
    said twice. A reason that is only a verdict, with nothing after it, is kept.

    Args:
        reason (str): enforced's reason for refusing the value.
    """
    verdict, colon, rest = reason.partition(": ")
    if colon and rest and verdict.startswith(("not a ", "not an ")):
        return rest
    return reason


def _as_a(wording: str, /) -> str:
    """
    A type's wording as the end of `... is not ...`: `one of casual | formal` for a choice, as it is where the table
    already has its article (`a port (1-65535)`), `text` and `secret text` bare, else with `a` or `an` (`an int`, `a
    number`, `a PositiveInt[int]`, `an Email[text]`).

    Args:
        wording (str): From the help's table (`_generate_type_repr`).
    """
    if " | " in wording:
        return f"one of {wording}"
    if wording.startswith(("a ", "an ")) or wording in ("text", "secret text"):
        return wording
    return f"{'an' if wording[:1].lower() in 'aeiou' else 'a'} {wording}"


def _shell_join(words: list[str], /) -> str:
    """
    Words as one command line a shell reads back as the same words: `shlex.join` on POSIX, `subprocess.list2cmdline`
    on Windows. The program's name is written as it is (`python3 greet.py`), never quoted as one word.

    Args:
        words (list[str]): The words after the program's name.
    """
    #* A placeholder (<name>, <eu|us>) stays as the help writes it: it is replaced by hand, never run as it is.
    placeholder = [isinstance(word, Placeholder) for word in words]
    if sys.platform == "win32":
        return " ".join(word if keep else subprocess.list2cmdline([word]) for word, keep in zip(words, placeholder))
    return " ".join(word if keep else shlex.quote(word) for word, keep in zip(words, placeholder))


def _shown_positional(positional: Positional, /, *, by_name: bool) -> str:
    """
    A positional as a message names it, as the help does (the owner, 2026-12-06): `<times>` typed by place, its form
    `--times` typed by name.

    Args:
        positional (Positional): From the spec.
        by_name (bool): It was typed by name.
    """
    return positional.form if by_name and positional.form else f"<{_shown(positional.name)}>"


def _ordinal(index: int, /) -> str:
    """
    An item's place in words, for a repeated flag: `the first`, `the second`, ..., `the 21st` past twenty.

    Args:
        index (int): 0 for the first.
    """
    if index < len(_ORDINALS):
        return f"the {_ORDINALS[index]}"
    number = index + 1
    suffix = "th" if 10 <= number % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(number % 10, "th")
    return f"the {number}{suffix}"


_ORDINALS = (
    "first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth", "eleventh",
    "twelfth", "thirteenth", "fourteenth", "fifteenth", "sixteenth", "seventeenth", "eighteenth", "nineteenth",
    "twentieth",
    )


def _filled_hint(problem: ValueProblem, context: RunContext, /) -> str:
    """
    How a word typed by place came to fill a positional, when a positional before it was typed by name (the owner,
    2026-12-06: fully deterministic, tested extensively): `(Ana was typed by place, and filled <times> because
    --name was given by name)`. Made from the scanner's record alone (`ScannedCommand.placed_positionals`, which
    positional each word filled, and `named_positionals`, in the order typed), never worked out again. Empty when no
    positional before it was named, or it was itself named.

    Args:
        problem (ValueProblem): A value problem on a positional.
        context (RunContext): The run (`scanned`, `spec`).

    Returns:
        str: The hint, or empty.
    """
    spec, scanned = context.spec, context.scanned
    if spec is None or scanned is None or problem.name not in scanned.placed_positionals:
        return ""
    order = [p.name for p in spec.positionals]
    before = set(order[:order.index(problem.name)])
    #* The positionals before it typed by name, in the order they were typed: each took a slot the words skip.
    named = [p.form for name in scanned.named_positionals if name in before for p in spec.positionals if p.name == name]
    if not named:
        return ""
    word = scanned.placed_positionals[problem.name]
    typed = "it" if problem.text is None else word
    names = _listed(named)
    verb = "was" if len(named) == 1 else "were"
    return f"({typed} was typed by place, and filled <{_shown(problem.name)}> because {names} {verb} given by name)"


def _definition_place(target: Callable[..., object], /) -> str:
    """
    Where a function is defined, as a developer looks it up: `examples/app.py:5, in wait` (the file relative to the
    working directory when it is under it, else its full path; the line of its `def`). Empty for what has none (a
    builtin, a `functools.partial`, a callable object).

    Args:
        target (Callable[..., object]): The app's function.
    """
    import inspect
    from pathlib import Path

    function = inspect.unwrap(target) if callable(target) else target
    if isinstance(function, type):
        #* A class: its own line (PLAN_classes.md, question 8: the class a refusal is about).
        try:
            file, line = Path(inspect.getsourcefile(function) or ""), inspect.getsourcelines(function)[1]
        except (OSError, TypeError):
            return ""
        name = function.__qualname__
    else:
        code = getattr(function, "__code__", None)
        if code is None:
            return ""
        file, line, name = Path(code.co_filename), code.co_firstlineno, getattr(function, "__qualname__", code.co_name)
    try:
        shown = file.resolve().relative_to(Path.cwd().resolve()).as_posix()
    except ValueError:
        shown = str(file)
    return f"{shown}:{line}, in {name}"


def _own_codes(target: Callable[..., object], /) -> tuple[object, ...]:
    """
    The code of every layer of the app's function, outermost first, through `__wrapped__` (a decorator of the app's
    own, made with `functools.wraps`, included: the traceback then starts at it), except enforced's: the wrapper
    enforced generates for a checked function or a class app's method (compiled as `<enforced wrapper>`, its
    original kept in `__wrapped__`) is no frame of the app's (kremy 0.1.2, A4: the traceback started at it, above
    enforced's `bootstrap` and `fallback`).

    Args:
        target (Callable[..., object]): The app's function or method.
    """
    codes: list[object] = []
    layer: object = target
    for _ in range(64):                                 # a __wrapped__ chain that loops ends here
        code = getattr(layer, "__code__", None)
        if code is not None and getattr(code, "co_filename", "") != _ENFORCED_WRAPPER:
            codes.append(code)
        layer = getattr(layer, "__wrapped__", None)
        if layer is None:
            break
    return tuple(codes)


#* The file name enforced compiles its generated wrappers under.
_ENFORCED_WRAPPER: Final = "<enforced wrapper>"


def _app_traceback(error: BaseException, target: Callable[..., object], /, *, debug: bool) -> str:
    """
    The traceback of the app's exception in Python's format, from the first frame of the app's function down:
    kremy's frames above it (`_entrypoint`, `_call`, and `asyncio`'s for an `async def`) are left out. Where the app's
    function has no frame in it (the app's object raised in its `__str__`, which kremy called to print it), from the
    first frame that isn't kremy's. With `debug`, the whole traceback. Chained exceptions (`raise ... from ...`) are
    kept, as Python prints them.

    Args:
        error (BaseException): The app's exception, with its `__traceback__`.
        target (Callable[..., object]): The app's function (its code object finds the first frame).
        debug (bool): `KREMY_DEBUG` is on.

    Returns:
        str: The traceback.
    """
    import traceback
    from pathlib import Path

    start = error.__traceback__
    if not debug:
        code = _own_codes(target)
        kremy = Path(__file__).resolve().parent
        node, outside = start, None
        while node is not None:
            if node.tb_frame.f_code in code:
                break
            if outside is None and Path(node.tb_frame.f_code.co_filename).resolve().parent != kremy:
                outside = node
            node = node.tb_next
        start = node if node is not None else (outside or start)

    return "".join(traceback.TracebackException(type(error), error, start).format())
