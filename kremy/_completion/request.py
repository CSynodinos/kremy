"""
The answer to `KREMY_COMPLETE`: a shell's script (`bash`), or a request from one (`bash_complete`), its words in
`_KREMY_COMPLETE_WORDS`, answered with one `kind<TAB>value<TAB>description` line per candidate.
"""
from .._run.program import EXIT_OK, program_file_name
from .._spec import AppSpec, CommandSpec
from typing import TYPE_CHECKING, Final
import os
import sys

if TYPE_CHECKING:
    from .._errors import WordedProblem
    from .engine import Candidate


__all__ = [
    "SHELLS",
    "WORDS_VARIABLE",
    "answer",
    ]


#* The shells kremy completes for; `<shell>_complete` is a request from that shell's script.
SHELLS: Final = ("bash", "zsh", "fish")
#* The words of a request, from after the program's name through the word being completed (empty after a space), one
#* a line. Set by the scripts only, never documented as API.
WORDS_VARIABLE: Final = "_KREMY_COMPLETE_WORDS"

_REQUEST_SUFFIX: Final = "_complete"


def answer(request: str, app: AppSpec | CommandSpec, *, has_version: bool, program: str) -> int:
    """
    Answer `KREMY_COMPLETE=<request>`: print the script or the candidates, and give the exit code.

    Args:
        request (str): The variable's value (`bash`, `bash_complete`).
        app (AppSpec | CommandSpec): The app as `Main` scans it.
        has_version (bool): Whether the app has `--version`.
        program (str): The program's name as `program_as_typed` gives it (`mycli`, `python3 app.py`).
    """
    if request.endswith(_REQUEST_SUFFIX) and request.removesuffix(_REQUEST_SUFFIX) in SHELLS:
        _answer_request(app, has_version = has_version)
        return EXIT_OK
    started_through_python = len(program.split()) > 1
    if request in SHELLS and not started_through_python:
        from .scripts import script_for
        script = script_for(request, _command_name(program))
        _write(script if script.endswith("\n") else f"{script}\n")
        return EXIT_OK
    return _refuse(request, app, program = program, started_through_python = started_through_python)


def _answer_request(app: AppSpec | CommandSpec, *, has_version: bool) -> None:
    """The candidates for the words of the request, a line each on stdout; nothing at all if anything goes wrong."""
    try:
        from .engine import complete
        lines = os.environ.get(WORDS_VARIABLE, "").split("\n")
        candidates = complete(app, lines[:-1], lines[-1], has_version = has_version)
        _write("".join(_line(candidate) for candidate in candidates))
    except Exception:
        #* The one place kremy swallows an exception on purpose: the shell shows whatever a request writes in the
        #* middle of the line being typed, and a traceback there is the worst output a TAB can give. Offering nothing
        #* leaves the shell to its own. `KREMY_DEBUG` shows it, on stderr.
        from .._kremy_env import KremyEnv, is_env_on
        if is_env_on(KremyEnv.DEBUG):
            import traceback
            sys.stderr.write(traceback.format_exc())
    return


def _write(text: str) -> None:
    """Text on stdout as UTF-8, whatever the locale or the code page: what the scripts read, and a script itself."""
    buffer = getattr(sys.stdout, "buffer", None)
    if buffer is None:                                  # a stand-in for stdout that takes text only
        sys.stdout.write(text)
        return
    sys.stdout.flush()
    buffer.write(text.encode("utf-8"))
    buffer.flush()
    return


def _line(candidate: "Candidate") -> str:
    """
    A candidate as the scripts read it, `kind<TAB>value<TAB>description` and a newline; empty for a value holding a
    tab or a newline, which are the protocol's separators. A description's become spaces: it is shown, never typed.
    """
    if "\t" in candidate.value or "\n" in candidate.value or "\r" in candidate.value:
        return ""
    description = " ".join(candidate.description.replace("\t", " ").replace("\r", " ").split("\n"))
    return f"{candidate.kind}\t{candidate.value}\t{description}\n"


def _command_name(program: str) -> str:
    """The command a shell completes: the program's name, on Windows without its `.exe` (typed `mycli`)."""
    if sys.platform == "win32" and program.lower().endswith(".exe"):
        return program[:-len(".exe")]
    return program


def _refuse(request: str, app: AppSpec | CommandSpec, *, program: str, started_through_python: bool) -> int:
    """
    A script asked for a shell kremy doesn't complete for, or for a program started through Python: the problem, its
    fix and the usage line on stderr, as for a wrong command line; the exit code, 2.
    """
    from .._errors import ErrorDisplay, WordedProblem
    from .._help import named_aliases, usage_line

    shell = request if request in SHELLS else SHELLS[0]
    problems: list[WordedProblem] = []
    if request not in SHELLS:
        problems.append(WordedProblem(
            text = (
                f"KREMY_COMPLETE={request}: kremy completes for bash, zsh or fish, not {request}"
                ),
            #* A program started through Python has its fix under the next problem: one `write:` line, never one
            #* that would be refused again.
            fix_line = "" if started_through_python else f"KREMY_COMPLETE={shell} {_command_name(program)}",
            ))
    if started_through_python:
        problems.append(_through_python(shell, program, program_file_name(program)))
    aliases = named_aliases(app)
    display = ErrorDisplay(
        problems = tuple(problems),
        usage = usage_line(app, program, every_flag = True, aliases = aliases),
        usage_short = usage_line(app, program, every_flag = False, aliases = aliases),
        program = program,
        )
    sys.stderr.write(display.render())
    return display.exit_code


def _through_python(shell: str, program: str, word: str) -> "WordedProblem":
    """
    The refusal of a script for a program started through Python (`python3 app.py`, `python3 -m mytool`): a shell
    completes a command by its first word, and binding `python3` would take Python's own completion over.
    """
    from .._errors import WordedProblem

    command = word.removesuffix(".py") or "mycli"
    return WordedProblem(
        text = (
            f"{program} can't be completed: a shell completes a command by its first word, here "
            f"{program.split()[0]}. Install the app as a command (pyproject.toml's [project.scripts]: "
            f'{command} = "<module>:cli", where cli = Main(...)), then ask for its script'
            ),
        fix_line = f"KREMY_COMPLETE={shell} {command}",
        )
