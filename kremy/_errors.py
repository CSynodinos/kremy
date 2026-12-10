"""
What kremy prints when something goes wrong: a wrong command line (`ErrorDisplay`, exit 2), the app's own exception
(`TracebackDisplay`, 1), an app kremy refuses (`LibTracebackDisplay`, 1). All three write to stderr.

`error_renderer` picks the display by the kind of problem, through `enforced.dispatch`: one version per kind, anything
unforeseen falling to the base, the app's traceback. Each display holds text already worded, as `HelpDisplay` does:
tests assert on its fields, then on `render()`. rich is imported only in `render()`, and this module only when
something went wrong, so a command that runs never pays for either.
"""
from ._bind import ValueProblem, ValueProblems
from ._entrypoint import program_word
from ._failures import Fail, UsageError
from ._text_transform import Words
from ._help import (
    KEPT_SPACE,
    ONION,
    drawing_console,
    drawn_text,
    named_aliases,
    style_line,
    type_wording,
    usage_grid,
    usage_line,
    )
from ._scan import (
    ScannedCommand,
    UsageProblem,
    flag_table,
    is_switch,
    looks_like_flag,
    split_flag_word,
    )
from ._spec import (
    AppSpec,
    CommandSpec,
    Flag,
    GroupSpec,
    KremyDefinitionError,
    Node,
    Positional,
    dict_types,
    flag_form,
    forms_of,
    without_trailing_underscore,
    )
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Annotated, Any, Final, get_args, get_origin
from enforced import dispatch
import re
import shlex
import sys


__all__ = [
    "KremyIssueDisplay",
    "ErrorDisplay",
    "ErrorLine",
    "FailDisplay",
    "LibTracebackDisplay",
    "RunContext",
    "TracebackDisplay",
    "error_renderer",
    "traceback_display",
    ]


#* An error's title and its box's border, bold red as the problem it holds; a fix line, and the help to see.
_STYLE_ERROR: Final = "bold red"
_STYLE_ERROR_BORDER: Final = "bold red"
_STYLE_WRITE: Final = "bold green"
_STYLE_SEE: Final = "bold cyan"
#* A refusal's name, and where the refused definition is.
_STYLE_REFUSAL: Final = "bold red"
_STYLE_PLACE: Final = "dim"
_STYLE_CHANGED: Final = "bold"                          # added to a fix line's own styles: the words it corrected


@dataclass(frozen = True, slots = True)
class ErrorLine:
    """
    One problem of a command line, worded: what is wrong, and what to write instead.

    Args:
        text (str): The sentence (`--lod is not a flag of greet.py`, `--times: "two" is not an int`): no capitals,
            no Python type, positionals as the help names them.
        fix (str): The whole command line to write, quoted for the shell, a placeholder (`<name>`) where the value is
            the user's to choose; empty when there is nothing to offer. Shown as `write: ...` under the sentence.
        typed (str): The line as typed, quoted as `fix` is: what `fix` changes in it is drawn bold.
    """
    text: str
    fix: str = ""
    typed: str = field(default = "", compare = False)


@dataclass(frozen = True, slots = True)
class ErrorDisplay:
    """
    The command line is wrong: every usage problem the scanner found, or every value enforced refused.

    Laid out as the help: on a terminal, the problems in a box titled `Error`, its border red; elsewhere an `error:`
    line per problem, `write:` under one with a fix. Then the usage line and `see: <program> --help`. To stderr, exit 2.

    Args:
        problems (tuple[ErrorLine, ...]): Every problem: usage problems in the order typed (several share one
            `write:` line, under the last), value problems in the signature's order.
        usage (str): The usage line after `usage: `, as the help writes it, every flag in it.
        usage_short (str): The same with the optional flags as `[flags]`, for a narrow terminal.
        program (str): The program's name, for `see: <program> --help`.
        exit_code (int): 2, the command line is wrong.
    """
    problems: tuple[ErrorLine, ...]
    usage: str
    usage_short: str
    program: str
    exit_code: int = field(default = 2, init = False)

    def render(self, *, width: int | None = None, colour: bool | None = None) -> str:
        """
        The error as text to print on stderr, laid out by rich as the help is, width and colour read from stderr.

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

        console, terminal, buffer = drawing_console(width, colour, stderr = True)

        def written(problem: ErrorLine) -> Text:
            #* A fix line is never wrapped where it can be helped: it is copied whole, by a person or a log tool.
            line = style_line(problem.fix)
            for start, end in changed_words(problem.typed, problem.fix):
                line.stylize(_STYLE_CHANGED, start, end)        # what was corrected (`report` for `reprt`)
            return Text.assemble(("write:", _STYLE_WRITE), " ", line)

        def sentence(text: str) -> str:
            #* A quoted name ("mycli deploy run") is never split by a wrap: it is read, and searched for, whole.
            return re.sub(r'"[^"]*"', lambda match: match.group().replace(" ", KEPT_SPACE), text)

        if terminal:
            #* A fix line wider than the box goes under it, whole (the terminal wraps it, a copy keeps it one line):
            #* all of them, in order, so none is read as another problem's.
            inside = all(len(f"write: {problem.fix}") <= console.width - 4 for problem in self.problems)
            lines: list[Text] = []
            for problem in self.problems:
                lines.append(Text(sentence(problem.text)))
                if problem.fix and inside:
                    lines.append(written(problem))
            console.print(
                Panel(
                    renderable = Group(*lines),
                    title = Text("Error", style = _STYLE_ERROR),
                    title_align = "left",
                    box = ROUNDED,
                    border_style = _STYLE_ERROR_BORDER,
                    padding = (0, 1),
                    )
                )
            for problem in self.problems:
                if problem.fix and not inside:
                    console.print(written(problem), soft_wrap = True)
        else:
            for problem in self.problems:
                console.print(Text.assemble(("error:", _STYLE_ERROR), " ", sentence(problem.text)))
                if problem.fix:
                    console.print(written(problem), soft_wrap = True)
        #* The width decides, as in the help: every flag while the line fits, else [flags].
        usage = self.usage if len(f"usage: {self.usage}") <= console.width else self.usage_short
        console.print(usage_grid(usage, terminal = terminal))
        see = Text.assemble(ONION if terminal else "", ("see:", _STYLE_SEE), " ", style_line(f"{self.program} --help"))
        console.print(see)
        return drawn_text(buffer)


@dataclass(frozen = True, slots = True)
class TracebackDisplay:
    """
    The app's own code raised: Python's traceback, in Python's own format, from the app's function down (kremy's
    frames above it left out unless `KREMY_DEBUG` is set). To stderr, exit 1.

    Args:
        text (str): The traceback as Python formats it, ending with the exception's line.
        exit_code (int): 1, the app ran and failed (Python's own code for an uncaught exception).
    """
    text: str
    exit_code: int = field(default = 1, init = False)

    def render(self) -> str:
        """The traceback as printed on stderr, as Python wrote it, ending in a newline."""
        return self.text if self.text.endswith("\n") else f"{self.text}\n"


@dataclass(frozen = True, slots = True)
class LibTracebackDisplay:
    """
    kremy refused the app (`KremyDefinitionError`, through `run()`): `KremyDefinitionError: <message>`, the place of
    the definition under it, and with `KREMY_DEBUG` the refusal's traceback. To stderr, exit 1.

    Args:
        message (str): The refusal's message, whole (what is wrong and the fix).
        place (str): Where the refused definition is (`examples/app.py:5, in wait`); empty when it has none.
        traceback (str): With `KREMY_DEBUG`, the refusal's Python traceback; else empty.
        exit_code (int): 1.
    """
    message: str
    place: str
    traceback: str = ""
    exit_code: int = field(default = 1, init = False)

    def render(self, *, width: int | None = None, colour: bool | None = None) -> str:
        """
        The refusal as text to print on stderr, by rich; never wrapped, as it is copied into an editor or a search.

        Args:
            width (int | None): The width; `None` for stderr's.
            colour (bool | None): As for `ErrorDisplay.render`.
        """
        from rich.text import Text

        console, _, buffer = drawing_console(width, colour, stderr = True)
        console.print(Text.assemble(("KremyDefinitionError:", _STYLE_REFUSAL), " ", self.message), soft_wrap = True)
        if self.place:
            console.print(Text(f"  at {self.place}", style = _STYLE_PLACE), soft_wrap = True)
        if self.traceback:
            console.print()
            console.print(Text(self.traceback.rstrip("\n")), soft_wrap = True)
        return drawn_text(buffer)


@dataclass(frozen = True, slots = True)
class FailDisplay:
    """
    The app failed on purpose (`Fail`): `error: <message>`, boxed on a terminal as `ErrorDisplay`'s problems are, no
    usage line (the command line was right), no traceback unless `KREMY_DEBUG` is set. To stderr, exit 1.

    Args:
        message (str): The app's message.
        traceback (str): With `KREMY_DEBUG`, the traceback of the `Fail`; else empty.
        exit_code (int): 1, the app ran and failed.
    """
    message: str
    traceback: str = ""
    exit_code: int = field(default = 1, init = False)

    def render(self, *, width: int | None = None, colour: bool | None = None) -> str:
        """
        The failure as text to print on stderr, by rich, width and colour read from stderr.

        Args:
            width (int | None): The width; `None` for stderr's.
            colour (bool | None): As for `ErrorDisplay.render`.
        """
        from rich.box import ROUNDED
        from rich.panel import Panel
        from rich.text import Text

        console, terminal, buffer = drawing_console(width, colour, stderr = True)
        if terminal:
            console.print(
                Panel(
                    renderable = Text(self.message),
                    title = Text("Error", style = _STYLE_ERROR),
                    title_align = "left",
                    box = ROUNDED,
                    border_style = _STYLE_ERROR_BORDER,
                    padding = (0, 1),
                    )
                )
        else:
            console.print(Text.assemble(("error:", _STYLE_ERROR), " ", self.message))
        if self.traceback:
            console.print()
            console.print(Text(self.traceback.rstrip("\n")), soft_wrap = True)
        return drawn_text(buffer)


type KremyIssueDisplay = ErrorDisplay | TracebackDisplay | LibTracebackDisplay | FailDisplay


@dataclass(frozen = True, slots = True)
class RunContext:
    """
    What a display needs to know about the run that went wrong, beyond the problem itself.

    Args:
        argv (tuple[str, ...]): The words after the program's name, as typed (a fix line is made from them).
        program (str): The program's name, as the user types it.
        target (Callable[..., object]): The app's function or class (the traceback starts at it; a refusal's place is
            its definition).
        spec (CommandSpec | None): The command, once the line reached one.
        scanned (ScannedCommand | None): What the scanner read, for a value problem; `None` before it.
        debug (bool): `KREMY_DEBUG` is on: nothing hidden.
        rescan (Callable[[list[str]], object] | None): Reads a command line as the run read its own, raising
            `UsageProblem` if it can't: a `write:` line is shown only if it reads clean. `None`: not checked.
    """
    argv: tuple[str, ...]
    program: str
    target: Callable[..., object]
    spec: CommandSpec | None = None
    scanned: ScannedCommand | None = None
    debug: bool = False
    rescan: Callable[[list[str]], object] | None = None


def traceback_display(error: BaseException, ctx: RunContext) -> TracebackDisplay:
    """
    The app's own exception, whatever it is, as its traceback from the app's function down (whole with
    `KREMY_DEBUG`): only kremy's own steps give an `ErrorDisplay`.
    """
    return TracebackDisplay(_app_traceback(error, ctx.target, debug = ctx.debug))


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
        worded = [_word_problem(problem, ctx) for problem in problems]
        combined = ""
        if all(fix.edits for _, fix in worded):
            words = _apply_edits(ctx.argv, [edit for _, fix in worded for edit in fix.edits])
            if words is not None and _reads_clean(ctx, words):
                combined = _shell_line(ctx, words)
        lines = tuple(
            ErrorLine(text, combined, _shell_line(ctx, list(ctx.argv))) if position == len(worded) - 1 and combined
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
    traceback = _app_traceback(e, ctx.target, debug = True) if ctx.debug else ""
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
        place = _code_place(*e.at) if e.at is not None else _definition_place(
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


def usage_problem_line(problem: UsageProblem, ctx: RunContext) -> ErrorLine:
    """
    A usage problem worded (`--lod is not a flag of greet.py`), with its fix as a whole command line: the line typed,
    its word replaced (a value typed after `=` kept); a placeholder where the value is the user's to choose
    (`<name>`). None where which one was meant is the user's to say (`given_twice`), and none that would not read
    clean.
    """
    text, fix = _word_problem(problem, ctx)
    if fix.whole_line is not None:
        words: list[str] | None = list(fix.whole_line)
    else:
        words = _apply_edits(ctx.argv, list(fix.edits)) if fix.edits else None
    if words is None or not _reads_clean(ctx, words):
        return ErrorLine(text)
    return ErrorLine(text, _shell_line(ctx, words), _shell_line(ctx, list(ctx.argv)))


class Placeholder(str):
    """
    A word of a fix line kremy wrote for the user to replace (`<name>`, `<eu|us>`), as the help writes one: never
    quoted for the shell, read as its first choice when the line is read again. Marked by its type, never its shape:
    a value the user typed as `<html>` is theirs, and quoted.
    """
    __slots__ = ()


@dataclass(frozen = True, slots = True)
class _Edit:
    """
    One change a fix makes to the words typed: at `at`, `remove` words taken out and `insert` put in their place, so
    the fixes of a line's problems can be made at once. `last`: after anything else inserted at the same place (a
    flag moved to the end goes after a command written there: `deploy <run|rollback> --region eu`).
    """
    at: int
    remove: int
    insert: tuple[str, ...] = ()
    last: bool = False


@dataclass(frozen = True, slots = True)
class _Fix:
    """
    A usage problem's fix: the edits to the words typed (none: nothing to offer), or a whole line where only a whole
    line can be given, which is never made at once with another's.
    """
    edits: tuple[_Edit, ...] = ()
    whole_line: tuple[str, ...] | None = None


def _apply_edits(argv: tuple[str, ...], edits: list[_Edit]) -> list[str] | None:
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


def _reads_clean(ctx: RunContext, words: list[str]) -> bool:
    """
    Whether a fix line reads clean, as the run read its own line; a placeholder stands for a value the user chooses
    (`<eu|us>` read as `eu`). True when the run gave no way to read it.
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


def _word_index(problem: UsageProblem, ctx: RunContext) -> int:
    """The place of a problem's word in argv: as the scanner found it, else looked for (a problem made by hand)."""
    return problem.at if problem.at >= 0 else _index_of(ctx, problem.word, problem.start)


def _replace_word(problem: UsageProblem, ctx: RunContext, *words: str) -> _Fix:
    """The fix that replaces a problem's word with `words` (none: the word left out)."""
    return _Fix((_Edit(_word_index(problem, ctx), 1, words),))


def _replace_value(problem: UsageProblem, ctx: RunContext, value: str) -> _Fix:
    """The fix that replaces the value typed after a flag: in its own word, or after the `=` of the flag's."""
    word = problem.word
    if split_flag_word(word)[1] is not None:
        return _replace_word(problem, ctx, f"{word.partition('=')[0]}={value}")
    return _Fix((_Edit(_word_index(problem, ctx) + 1, 1, (value,)),))


def _word_problem(problem: UsageProblem, ctx: RunContext) -> tuple[str, _Fix]:
    """A usage problem's sentence, by its kind, and its fix."""
    spec, word, fix, start = problem.spec, problem.word, problem.fix, problem.start
    command = _command_name(ctx, spec)
    form = split_flag_word(word)[0] if word.startswith("-") else word
    shown = _typed_form(word) if word.startswith("-") else word      # a sentence's: `--_version`, never `---version`
    match problem.kind:
        case "unknown_flag":
            text = f"{shown} is not a flag of {command}"
            if not fix:
                return text, _Fix()
            #* No "did you mean": the fix line names the flag, and it is the line that is copied.
            return text, _replace_word(problem, ctx, _keep_value(spec, word, _first_spelling(fix)))
        case "negated_switch":
            #* --no-verbose for the switch --verbose: the word is left out, never turned into its opposite.
            return f"{fix} is a switch, off unless typed: leave it out", _replace_word(problem, ctx)
        case "dash_count":
            spelling = _first_spelling(fix)
            one_letter = not spelling.startswith("--")
            rule = "has one letter, so it takes one dash" if one_letter else "is a word, so it takes two dashes"
            return f"{shown} {rule}", _replace_word(problem, ctx, spelling)
        case "bundled_value":
            #* -qn 3: the switches are words of their own, and the value flag keeps the value after it.
            text = f"{word}: -{word[-1]} takes a value, so it is a word of its own"
            return text, _replace_word(problem, ctx, *fix.split())
        case "glued_value":
            #* The value as typed, one word, even with spaces in it: never split again.
            flag_word, _, value = fix.partition(" ")
            replacement = (flag_word, value) if value else (flag_word,)
            return f"{word}: a flag's value is a word of its own", _replace_word(problem, ctx, *replacement)
        case "switch_value":
            return (
                f"{shown} is a switch: typing it sets it, so it takes no value",
                _replace_word(problem, ctx, _first_spelling(fix)),
                )
        case "help_value":
            return f"{shown} takes no value", _replace_word(problem, ctx, form)
        case "missing_value":
            entry = flag_table(spec).get(form)
            aliases = named_aliases(spec)
            kind = type_wording(entry.annotation, short = True, aliases = aliases) if entry else "value"
            return f"{shown} needs a value", _replace_word(problem, ctx, word, Placeholder(f"<{kind}>"))
        case "count_too_high":
            #* -lvvvv: the run of one letter is cut to three; the rest of the word stays.
            return f"{word}: -{problem.value} counts to three at most", _replace_word(problem, ctx, fix)
        case "given_twice":
            entry = flag_table(spec).get(form)
            if isinstance(entry, Flag) and entry.kind == "count" and entry.short:
                return f"{shown} is given twice: type it once, as -{entry.short * 2} to count two", _Fix()
            return f"{shown} is given twice: type it once", _Fix()
        case "pair_no_equals":
            return (
                f'{shown} needs KEY=VALUE: "{problem.value}" has no =',
                _replace_value(problem, ctx, f"{problem.value}=VALUE"),
                )
        case "pair_no_key":
            return (
                f'{shown} needs a key before the =: "{problem.value}"',
                _replace_value(problem, ctx, f"KEY{problem.value}"),
                )
        case "pair_key_twice":
            return f"{shown} gives {problem.value} twice: type it once", _Fix()
        case "too_few":
            missing = fix.split()
            return f"{command} needs {_listed(missing)}", _Fix((_Edit(len(ctx.argv), 0, tuple(map(Placeholder, missing))),))
        case "too_many":
            fixed_positionals = [p for p in spec.positionals if not p.variadic]
            if not fixed_positionals:
                return f"{command} takes no positional arguments: {word} is one too many", _Fix()
            names = ", ".join(f"<{without_trailing_underscore(p.name)}>" for p in fixed_positionals)
            plural = "argument" if len(fixed_positionals) == 1 else "arguments"
            takes = f"takes at most {len(fixed_positionals)} positional {plural} ({names})"
            return f"{command} {takes}: {word} is one too many", _Fix()
        case "positional_as_flag":
            #* As the scanner found it: the name typed, with either number of dashes, is a positional's.
            assert isinstance(spec, CommandSpec)
            typed_name = form.lstrip("-")
            positional = next(p for p in spec.positionals if flag_form(p.name).lstrip("-") == typed_name)
            return (
                f"{without_trailing_underscore(positional.name)} is typed by place, never by name",
                _Fix(whole_line = tuple(_positional_in_place(
                    ctx = ctx,
                    spec = spec,
                    word = word,
                    positional = positional,
                    start = start,
                    ))),
                )
        case "flag_too_early":
            #* The flag (and its value) moved after the command, before any `--`: two edits, so it can be made with
            #* others; a problem made by hand has only the scanner's line.
            if problem.moved <= 0:
                return f"{shown} must come after the command", _Fix(whole_line = problem.line)
            at = problem.at
            end = ctx.argv.index("--") if "--" in ctx.argv else len(ctx.argv)
            moved = tuple(ctx.argv[at:at + problem.moved])
            edits = (_Edit(at, problem.moved), _Edit(end, 0, moved, last = True))
            return f"{shown} must come after the command", _Fix(edits)
        case "foreign_flag":
            #* Which command was meant is the user's to say: no fix line.
            owners = _listed([_command_name(ctx, path = tuple(owner.split())) for owner in problem.owners])
            return f"{shown} is a flag of {owners}, not of {command}", _Fix()
        case "unknown_command":
            text = f'"{word}" is not a command of {command}'
            return text, (_Fix((_Edit(problem.at, 1, (fix,)),)) if fix else _Fix())
        case "broken_plugin":
            #* Disabled, so nothing to type instead: the sentence (the scanner's) ends with what to fix.
            return fix, _Fix()
        case "missing_command":
            #* The choice is the user's: the line with a placeholder where the command goes, as too_few has.
            names = ", ".join(spec.commands) if isinstance(spec, AppSpec | GroupSpec) else ""
            if not names:
                #* An app made only of plugins, every one disabled: nothing to choose from, and the help says why.
                return f"{command} has no command to run: every plugin is broken and disabled. See {command} --help", _Fix()
            return f"{command} needs a command: {names}", _Fix((_Edit(problem.at, 0, (Placeholder(fix),)),))
        case "private_command":
            return f'"{word}" is a private method of {command}: it can\'t be run from the command line', _Fix()


def _typed_form(word: str) -> str:
    """
    A flag word as a sentence shows it: its form (`--dry_rnu` is `--dry-rnu`, a value after `=` left out); a name
    that starts with `_` as typed (`--_version`), since its form would add a dash (`---version`).
    """
    dashes = "--" if word.startswith("--") else "-"
    if word[len(dashes):].startswith("_"):
        return word.partition("=")[0]
    return split_flag_word(word)[0]


def _command_name(ctx: RunContext, spec: Node | None = None, *, path: tuple[str, ...] | None = None) -> str:
    """
    The command as a sentence names it: the program's file name alone (`greet.py` for `python3 examples/greet.py`);
    for a group or a command of a class app, with its path, quoted (`"mycli deploy run"`).

    Args:
        ctx (RunContext): The run.
        spec (Node | None): What the line reached (its path).
        path (tuple[str, ...] | None): A path given instead of `spec`.
    """
    name = program_word(ctx.program)
    words = path if path is not None else (spec.command_sequence if spec is not None else ())
    return f'"{name} {" ".join(words)}"' if words else name


def _first_spelling(fix: str) -> str:
    """The first of a fix's spellings (`--dry-run` of `--dry-run or --dry_run`): the one a fix line writes."""
    return fix.split(" or ")[0]


def _keep_value(spec: Node, word: str, spelling: str) -> str:
    """A flag's spelling with the value typed after `=` kept (`--regoin=eu` is `--region=eu`), unless it is a switch."""
    _, equals, value = word.partition("=")
    entry = flag_table(spec).get(spelling)
    if not equals or entry is None or is_switch(entry):
        return spelling
    return f"{spelling}={value}"


def _listed(names: list[str]) -> str:
    """Names in a sentence: `<a>`, `<a> and <b>`, `<a>, <b> and <c>`."""
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def _index_of(ctx: RunContext, word: str, start: int = 0) -> int:
    """
    Where a word is in argv: its first place before `--` (a flag word never comes after it), from `start` (where the
    command's own words start); the end of argv when it isn't there (an empty word: `too_few`).
    """
    end = ctx.argv.index("--", start) if "--" in ctx.argv[start:] else len(ctx.argv)
    for index in range(start, end):
        if ctx.argv[index] == word:
            return index
    return len(ctx.argv)


def changed_words(typed: str, fix: str) -> list[tuple[int, int]]:
    """
    Where a fix line differs from the line typed: the spans of its words (as split at spaces) that replace or add to
    the words typed, compared in order (`report` in `app report --help` for `app reprt --help`; of words moved, one
    side). None when nothing was typed to compare with.
    """
    from difflib import SequenceMatcher

    if not typed:
        return []
    spans = [match.span() for match in re.finditer(r"\S+", fix)]
    words = [fix[start:end] for start, end in spans]
    matcher = SequenceMatcher(a = typed.split(), b = words, autojunk = False)
    return [
        spans[index]
        for tag, _, _, first, last in matcher.get_opcodes() if tag in ("replace", "insert")
        for index in range(first, last)
        ]


def _shell_line(ctx: RunContext, words: list[str]) -> str:
    """The program, then the words quoted for the shell (`_shell_join`)."""
    joined = _shell_join(words)
    return f"{ctx.program} {joined}".rstrip() if joined else ctx.program


def _positional_in_place(
    ctx: RunContext,
    spec: CommandSpec,
    word: str,
    positional: Positional,
    *,
    start: int = 0,
    ) -> list[str]:
    """
    The line with a positional typed by name, where it can only be typed by place, written in its place: the flag
    word gone, its value among the words typed by place at that positional's slot (`greet --times 2 Ana` is
    `greet Ana 2`); a `*args` word after them.

    Args:
        ctx (RunContext): The run.
        spec (CommandSpec): The command.
        word (str): The flag word typed (`--times`, `--times=2`).
        positional (Positional): The positional it named.
        start (int): Where the command's own words start in argv (after a class app's path, kept as it is).
    """
    head, argv = list(ctx.argv[:start]), ctx.argv[start:]
    index = _index_of(ctx, word, start) - start
    _, equals, value = word.partition("=")
    takes_next = not equals and index + 1 < len(argv)
    if not equals:
        value = argv[index + 1] if takes_next else ""
    rest: list[str] = [*argv[:index], *argv[index + (2 if takes_next else 1):]]
    #* The words typed by place, found as the scanner finds them: what isn't a flag or a flag's value.
    table: dict[str, Flag | Positional] = flag_table(spec)
    placed: list[int] = []
    position, after_dashes = 0, False
    while position < len(rest):
        typed = rest[position]
        if after_dashes or not looks_like_flag(typed):
            after_dashes = after_dashes or typed == "--"
            if typed != "--":
                placed.append(position)
            position += 1
            continue
        entry = table.get(split_flag_word(typed)[0])
        position += 2 if entry is not None and not is_switch(entry) and "=" not in typed else 1
    typed_forms = {split_flag_word(typed)[0] for typed in rest if typed.startswith("-")}
    named = {p.name for p in spec.positionals if any(form in typed_forms for form in forms_of(p))}
    before = spec.positionals[:spec.positionals.index(positional)]
    slot = sum(1 for p in before if not p.variadic and p.name not in named)
    at = placed[slot] if not positional.variadic and slot < len(placed) else (placed[-1] + 1 if placed else len(rest))
    if "--" in rest and at > rest.index("--") and not any(i > rest.index("--") for i in placed):
        at = rest.index("--")
    return [*head, *rest[:at], value, *rest[at:]]


def value_problem_line(problem: ValueProblem, ctx: RunContext) -> ErrorLine:
    """
    A value problem worded, by enforced's `type`, the type in the help's words: `--times: "two" is not an int`, an
    invalid value with enforced's reason, `--token is required`, an item by its place (`--tag (the second)`), any
    other kind enforced's message. A secret's text is never shown. No fix line: the value is the user's to choose.
    """
    spec = ctx.spec
    assert spec is not None, "a value problem comes from a command that was built"
    parameter = next(p for p in (*spec.positionals, *spec.flags) if p.name == problem.name)
    head = problem.typed_as if problem.item is None else f"{problem.typed_as} ({_ordinal(problem.item)})"
    #* A secret's text is never shown (ValueProblem.text is None for one): "the value typed" stands for it.
    typed = "the value typed" if problem.text is None else f'"{problem.text}"'
    annotation = parameter.annotation
    if problem.key is not None:
        #* A dict's value problem names its key, and says what the value is: `--limit cpu: "x" is not an int`.
        head = f"{problem.typed_as} {problem.key}"
        annotation = dict_types(annotation)[1]
    wording = type_wording(annotation, aliases = named_aliases(spec))
    match problem.kind:
        case "type":
            sentence = f"{head}: {typed} is not {_as_a(wording)}"
            if (reason := _refusal_of(annotation, problem.text)) is not None:
                sentence = f"{sentence}: {reason}"          # a checked path's own reason (`it is a folder`)
        case "invalid" if problem.reason.startswith("failed check ") and _has_words(annotation):
            #* A check's own source (`failed check x > 0`) is no reason for a user: the type's wording says it.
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


def _refusal_of(annotation: object, text: str | None) -> str | None:
    """
    The reason a type that checks what it is made of refused the text (`kremy.models`' paths: `it is a folder`), read
    by asking it again: enforced reports only that the text made none. `None` when no such type is in the annotation,
    or more than one is (which refused is unknown), or nothing was typed.
    """
    if text is None:
        return None
    found = _refusing_types(annotation)
    if len(found) != 1:
        return None
    return found[0].__kremy_refusal__(text)


def _has_words(annotation: object) -> bool:
    """Whether an annotation is worded by a `Words` in its metadata (`kremy.models.PositiveInt`), through a union."""
    if get_origin(annotation) is Annotated:
        return any(isinstance(item, Words) for item in get_args(annotation)[1:])
    return any(_has_words(member) for member in get_args(annotation))


def _refusing_types(annotation: object) -> list[Any]:
    """The classes with a `__kremy_refusal__` in an annotation: through `Annotated`, a union and a collection's items."""
    if isinstance(annotation, type):
        return [annotation] if hasattr(annotation, "__kremy_refusal__") else []
    if get_origin(annotation) is Annotated:
        return _refusing_types(get_args(annotation)[0])
    return [found for member in get_args(annotation) for found in _refusing_types(member)]


def _reason_after_verdict(reason: str) -> str:
    """
    enforced's reason without a verdict of its own at its start (`not a duration: write it as "30s", ...` is `write it
    as "30s", ...`): kremy's sentence has said it already. A reason that is only a verdict is kept.
    """
    verdict, colon, rest = reason.partition(": ")
    if colon and rest and verdict.startswith(("not a ", "not an ")):
        return rest
    return reason


def _as_a(wording: str) -> str:
    """
    A type's wording as the end of `... is not ...`: `one of casual | formal` for a choice, as it is where it has its
    article (`a port (1-65535)`), `text` bare, else with `a` or `an` (`an int`, `a PositiveInt[int]`).
    """
    if " | " in wording:
        return f"one of {wording}"
    if wording.startswith(("a ", "an ", "text ", "text,")) or wording in ("text", "secret text"):
        return wording
    return f"{'an' if wording[:1].lower() in 'aeiou' else 'a'} {wording}"


def _shell_join(words: list[str]) -> str:
    """
    Words as one command line a shell reads back as the same words: `shlex.join` on POSIX, `subprocess.list2cmdline`
    on Windows. A placeholder (`<name>`) stays as the help writes it: it is replaced by hand, never run as it is.
    """
    placeholder = [isinstance(word, Placeholder) for word in words]
    if sys.platform == "win32":
        import subprocess
        return " ".join(word if keep else subprocess.list2cmdline([word]) for word, keep in zip(words, placeholder))
    return " ".join(word if keep else shlex.quote(word) for word, keep in zip(words, placeholder))


def _ordinal(index: int) -> str:
    """An item's place in words: `the first`, `the second`, ..., `the 21st` past twenty (0 for the first)."""
    if index < len(_ORDINALS):
        return f"the {_ORDINALS[index]}"
    number = index + 1
    suffix = "th" if 10 <= number % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(number % 10, "th")
    return f"the {number}{suffix}"


_ORDINALS: Final = (
    "first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth", "eleventh",
    "twelfth", "thirteenth", "fourteenth", "fifteenth", "sixteenth", "seventeenth", "eighteenth", "nineteenth",
    "twentieth",
    )


def _filled_hint(problem: ValueProblem, context: RunContext) -> str:
    """
    How a word typed by place came to fill a positional, when a positional before it was typed by name: `(Ana was
    typed by place, and filled <times> because --name was given by name)`. Made from the scanner's record alone,
    never worked out again. Empty when no positional before it was named, or it was itself named.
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
    shown = without_trailing_underscore(problem.name)
    return f"({typed} was typed by place, and filled <{shown}> because {names} {verb} given by name)"


def _definition_place(target: Callable[..., object]) -> str:
    """
    Where a function or class is defined, as a developer looks it up: `examples/app.py:5, in wait` (the file relative
    to the working directory when it is under it). Empty for what has none (a builtin, a `functools.partial`).
    """
    import inspect
    from pathlib import Path

    function = inspect.unwrap(target) if callable(target) else target
    if isinstance(function, type):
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
    return _code_place(str(file), line, name)


def _code_place(file: str, line: int, name: str) -> str:
    """A place in the code, as a developer looks it up: the file relative to the working directory when it is under it."""
    from pathlib import Path

    try:
        shown = Path(file).resolve().relative_to(Path.cwd().resolve()).as_posix()
    except ValueError:
        shown = file
    return f"{shown}:{line}, in {name}"


def _own_codes(target: Callable[..., object]) -> tuple[object, ...]:
    """
    The code of every layer of the app's function, outermost first, through `__wrapped__` (an app's own decorator
    included: the traceback then starts at it), except the wrapper enforced generates for a checked function (its
    frame isn't the app's).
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


def _app_traceback(error: BaseException, target: Callable[..., object], *, debug: bool) -> str:
    """
    The traceback of the app's exception in Python's format, from the first frame of the app's function down: kremy's
    frames above it are left out. Where the app's function has no frame in it (the app's object raised in its
    `__str__`, called by kremy to print it), from the first frame that isn't kremy's. With `debug`, whole. Chained
    exceptions are kept, as Python prints them.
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
