"""
A class app on the command line: the scanner with a path, values of every layer at once and the objects made, the
help of a path, the path's problems worded with their fix lines.
"""
from dataclasses import dataclass
import asyncio
import os
from pathlib import Path
from typing import Any
import random
import re
import shlex
import sys

import pytest
from enforced.data_types import Port

from kremy import BaseApp, CommandGroup, Main, flag
from kremy._app import build_app_spec
from kremy._errors import RunContext, WordedProblem, usage_problem_line
from kremy._errors.fixes import apply_edits
from kremy._errors.usage_problems import sentence_and_fix
from kremy._help import build_help_display
from kremy._scan import ScannedCommand, UsageProblem, scan_app
from kremy.testing import Runner
from cases.app_cases import app_with


PROGRAM = "python3 app.py"
made: list[str] = []                                # which classes a run made, in order


class App(BaseApp):
    """Deploy and watch the services."""
    _version: str = "1.0.0"
    verbose: bool = flag(default = False, doc = "Print every step.")
    retries: int = flag(default = 0, doc = "How often to retry.")
    tags: list[str] = flag(default_factory = list, doc = "Labels; repeat to add several.")

    def __post_init__(self) -> None:
        made.append("App")

    def version(self) -> str:
        """Print the version."""
        return f"mycli {self._version}"

    def make(self, target: str = "site", /, *, fast: bool = False) -> str:
        """
        Build the site.

        Args:
            target: Where the site is written.
            fast: Skip the images.
        """
        return f"built {target} fast={fast} verbose={self.verbose}"


class Deploy(CommandGroup[App]):
    """Put a release on the servers."""
    region: str = flag(default = "eu", doc = "Where to deploy.")
    token: str = flag(doc = "The deploy token.")

    def __post_init__(self) -> None:
        made.append("Deploy")

    def run(self, tag: str, /, *, dry_run: bool = False) -> str:
        """
        Deploy the release.

        Args:
            tag: The release.
            dry_run: Change nothing.
        """
        root = self.kremy.root
        return f"{tag} to {self.region} verbose={root.verbose} dry={dry_run} tags={root.tags} retries={root.retries}"

    async def rollback(self, *, steps: int = 1) -> str:
        """Go back STEPS releases."""
        await asyncio.sleep(0)
        return f"back {steps}"

    def fail(self) -> None:
        """Raise, as an app's bug would."""
        raise RuntimeError("the server is down")

    def assign(self) -> None:
        """Assign a value its annotation refuses (enforced checks the Python side too)."""
        self.region = 5                             # type: ignore[assignment]

    def _notify(self) -> None: ...


class Status(CommandGroup[App]):
    """See how the services are doing."""
    port: Port = flag(default = 8080, doc = "The health port.")    # pyright: ignore  (a TypeModel's default as typed: enforced makes it a Port)
    force: bool = False

    def __post_init__(self) -> None:
        made.append("Status")

    def show(self, *services: str) -> str:
        """Show each service's health."""
        return f"{' '.join(services) or 'all'} on {int(self.port)}"


cli = Main(app_with(App, [Deploy, Status]))
SPEC = build_app_spec(app_with(App, [Deploy, Status]))


@pytest.fixture(autouse = True)
def _posix_forms(monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest) -> None:
    """
    The messages as on Linux and macOS (`python3 app.py`, shlex's quoting): Windows' forms are tested by name. Not for a
    test with `tmp_path`: pytest reads `sys.platform` to make its folders, and would call `os.getuid` on Windows.
    """
    if "tmp_path" in request.fixturenames:
        return
    monkeypatch.setattr(sys, "platform", "linux")


@pytest.fixture(autouse = True)
def _program(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["app.py"])
    made.clear()


def run(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, str]:
    code = cli(argv)
    out, err = capsys.readouterr()
    return code, out, err


# ── running ───────────────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize(("argv", "out"), [
    (["version"], "mycli 1.0.0"),
    (["deploy", "run", "v1", "--token", "T"], "v1 to eu verbose=False dry=False tags=[] retries=0"),
    (["deploy", "run", "--token", "T", "--verbose", "v1", "--dry-run", "--region=us"],
     "v1 to us verbose=True dry=True tags=[] retries=0"),
    (["--verbose", "--tags", "a", "deploy", "run", "v1", "--token", "T", "--tags", "b", "--retries", "2"],
     "v1 to eu verbose=True dry=False tags=['a', 'b'] retries=2"),
    (["deploy", "rollback", "--steps", "3", "--token", "T"], "back 3"),                 # async def
    (["deploy_", "rollback_", "--token", "T"], "back 1"),                               # names by the flags' rules
    (["status", "show", "web", "api", "--port", "8443"], "web api on 8443"),           # Deploy's token not needed
    (["make"], "built site fast=False verbose=False"),
    (["make", "out", "--fast", "--verbose"], "built out fast=True verbose=True"),
    (["deploy", "run", "--token", "T", "--", "-v1"], "-v1 to eu verbose=False dry=False tags=[] retries=0"),
    ])
def test_a_command_runs(argv: list[str], out: str, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(argv, capsys) == (0, f"{out}\n", "")


def test_only_the_objects_of_the_path_are_made(capsys: pytest.CaptureFixture[str]) -> None:
    run(["status", "show"], capsys)
    assert made == ["App", "Status"]
    made.clear()
    run(["version"], capsys)
    assert made == ["App"]


def test_every_problem_at_once_across_the_layers(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, err = run(["deploy", "rollback", "--steps", "two", "--retries", "x"], capsys)
    assert (code, out) == (2, "")
    assert err == (
        'error: --steps: "two" is not an int\n'
        'error: "app.py deploy rollback" needs --token <text>\n'
        'error: --retries: "x" is not an int\n'
        "usage: python3 app.py deploy rollback --token <text> [flags]\n"
        "see: python3 app.py deploy rollback --help\n"
        )
    assert made == []                               # nothing made: no value was right yet


def test_the_app_s_exception_is_its_traceback_from_the_method(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, err = run(["deploy", "fail", "--token", "T"], capsys)
    assert (code, out) == (1, "")
    assert err.startswith("Traceback (most recent call last):\n")
    package = Path(__file__).resolve().parents[2] / "kremy"
    assert ", in fail\n" in err and f"{package}{os.sep}" not in err
    assert err.endswith("RuntimeError: the server is down\n")


def test_enforced_guards_what_a_command_assigns(capsys: pytest.CaptureFixture[str]) -> None:
    code, _, err = run(["deploy", "assign", "--token", "T"], capsys)
    assert code == 1
    assert err.startswith("Traceback (most recent call last):\n")
    assert ", in assign\n" in err                  # the app's line that assigned it
    assert err.splitlines()[-1].strip() == (
        "-> Field Deploy.region of <Dataclass Deploy>: expected type: 'str', got type 'int' (Value: 5)"
        )


# ── the scanner with a path ───────────────────────────────────────────────────────────────────

@pytest.mark.parametrize(("argv", "path", "positionals", "flags"), [
    (["version"], ("version",), (), {}),
    (["deploy", "run", "v1"], ("deploy", "run"), ("v1",), {}),
    (["--verbose", "deploy", "run", "v1"], ("deploy", "run"), ("v1",), {"verbose": True}),
    (["--retries=2", "--verbose", "make"], ("make",), (), {"retries": "2", "verbose": True}),
    (["--tags", "a", "make", "--tags", "b"], ("make",), (), {"tags": ["a", "b"]}),
    (["deploy", "run", "--region", "us", "v1", "--token=T"], ("deploy", "run"), ("v1",), {"region": "us", "token": "T"}),
    (["deploy_", "run", "v1"], ("deploy", "run"), ("v1",), {}),                     # a trailing _ dropped, as for a flag
    (["make", "--", "--fast"], ("make",), ("--fast",), {}),
    ])
def test_a_line_scanned(argv: list[str], path: tuple[str, ...], positionals: tuple[str, ...], flags: dict[str, object]) -> None:
    scanned = scan_app(SPEC, argv)
    assert (scanned.path, scanned.words_by_place, scanned.flags, scanned.help) == (path, positionals, flags, False)


@pytest.mark.parametrize(("argv", "path"), [
    (["--help"], ()),
    (["-h", "deploy"], ("deploy",)),
    (["deploy", "-h"], ("deploy",)),
    (["deploy", "run", "v1", "--help"], ("deploy", "run")),
    (["deploy", "--region", "eu", "run", "-h"], ("deploy", "run")),            # a flag's value skipped
    (["--retries", "deploy", "deploy", "-h"], ("deploy",)),                     # --retries takes "deploy"
    (["make", "out", "--fast", "-h"], ("make",)),                               # a command's own words don't matter
    (["--retires", "2", "deploy", "-h"], ("deploy",)),                          # misspelled: read as --retries, its value
    (["--qqqqqq", "x", "deploy", "-h"], ()),                                    # nobody's: x may be its value, so stop
    ])
def test_help_is_for_the_path_typed_so_far(argv: list[str], path: tuple[str, ...]) -> None:
    assert scan_app(SPEC, argv) == ScannedCommand(path = path, help = True)


@pytest.mark.parametrize(("argv", "kind", "word", "at", "fix"), [
    #* A word before the command that names nothing is refused, help or not: the help of something else is never
    #* shown for it.
    (["deplo", "run", "-h"], "unknown_command", "deplo", 0, "deploy"),
    (["zzz", "--help"], "unknown_command", "zzz", 0, ""),
    (["deploy", "rnu", "--help"], "unknown_command", "rnu", 1, "run"),
    (["--retries", "2", "DEPLOY", "-h"], "unknown_command", "DEPLOY", 2, "deploy"),   # found whatever the case
    (["_notify", "-h"], "unknown_command", "_notify", 0, ""),
    (["deploy", "_notify", "--help"], "private_command", "_notify", 1, ""),
    ])
def test_help_for_a_word_that_names_nothing_is_refused(argv: list[str], kind: str, word: str, at: int, fix: str) -> None:
    with pytest.raises(UsageProblem) as caught:
        scan_app(SPEC, argv)
    assert (caught.value.kind, caught.value.word, caught.value.word_index, " ".join(caught.value.fix)) == (
        kind, word, at, fix,
        )


def test_help_after_dashes_is_a_positional() -> None:
    assert scan_app(SPEC, ["make", "--", "-h"]).words_by_place == ("-h",)


@dataclass(frozen = True)
class Problem:
    kind: str
    word: str
    at: int = -1
    fix: str = ""
    line: tuple[str, ...] = ()
    owners: tuple[str, ...] = ()


@pytest.mark.parametrize(("argv", "expected"), [
    ([], Problem("missing_command", "", 0, "<version|make|deploy|status>")),
    (["--verbose"], Problem("missing_command", "", 1, "<version|make|deploy|status>")),
    (["deploy"], Problem("missing_command", "", 1, "<run|rollback|fail|assign>")),
    (["deploy", "--", "run"], Problem("missing_command", "", 1, "<run|rollback|fail|assign>")),
    (["deplo", "run"], Problem("unknown_command", "deplo", 0, "deploy")),
    (["zzz"], Problem("unknown_command", "zzz", 0)),
    (["deploy", "rn"], Problem("unknown_command", "rn", 1, "run")),
    (["deploy", "_notify"], Problem("private_command", "_notify", 1)),
    (["_version"], Problem("unknown_command", "_version", 0, "version")),        # a private attribute: no method
    (["--region", "eu", "deploy", "run", "v1"],
     Problem("flag_too_early", "--region", 0, line = ("deploy", "run", "v1", "--region", "eu"))),
    (["--region=eu", "deploy", "run"], Problem("flag_too_early", "--region=eu", 0, line = ("deploy", "run", "--region=eu"))),
    (["deploy", "--verbose", "run", "v1"], Problem("flag_too_early", "--verbose", 1, line = ("deploy", "run", "v1", "--verbose"))),
    (["deploy", "--token", "T", "run", "--", "x"],
     Problem("flag_too_early", "--token", 1, line = ("deploy", "run", "--token", "T", "--", "x"))),
    (["--fast", "make"], Problem("flag_too_early", "--fast", 0, line = ("make", "--fast"))),
    ])
def test_a_problem_of_the_path(argv: list[str], expected: Problem) -> None:
    with pytest.raises(UsageProblem) as caught:
        scan_app(SPEC, argv)
    problem = caught.value
    line: list[str] | None = []
    if problem.kind == "flag_too_early":                # the line with the flag moved
        _, fix = sentence_and_fix(problem, RunContext(argv = tuple(argv), program = PROGRAM, target = App))
        line = apply_edits(tuple(argv), list(fix.edits))
    assert line is not None
    assert Problem(
        kind = problem.kind,
        word = problem.word,
        at = problem.word_index,
        fix = " ".join(problem.fix),
        line = tuple(line),
        owners = problem.owners,
        ) == expected


@pytest.mark.parametrize(("argv", "kind", "word", "owners"), [
    (["status", "show", "--region", "eu"], "foreign_flag", "--region", ("deploy",)),
    (["status", "show", "--dry-run"], "foreign_flag", "--dry-run", ("deploy run",)),
    (["deploy", "run", "v1", "--fast"], "foreign_flag", "--fast", ("make",)),
    (["deploy", "run", "v1", "--steps", "2"], "foreign_flag", "--steps", ("deploy rollback",)),
    (["deploy", "run", "v1", "--regoin", "eu"], "unknown_flag", "--regoin", ()),
    (["--verbose", "make", "--verbose"], "given_twice", "--verbose", ()),
    (["-vq", "make"], "unknown_flag", "-vq", ()),
    (["--verbose=yes", "make"], "switch_value", "--verbose=yes", ()),
    (["--retries"], "missing_value", "--retries", ()),
    (["--retries", "--verbose", "make"], "missing_value", "--retries", ()),
    (["--retries", "1", "--retries", "2", "make"], "given_twice", "--retries", ()),
    (["--help=x", "make"], "help_value", "--help=x", ()),
    ])
def test_a_problem_after_the_path(argv: list[str], kind: str, word: str, owners: tuple[str, ...]) -> None:
    with pytest.raises(UsageProblem) as caught:
        scan_app(SPEC, argv)
    assert (caught.value.kind, caught.value.word, caught.value.owners) == (kind, word, owners)


# ── the path's problems worded, and their fix lines work ──────────────────────────────────────

def worded(argv: list[str]) -> WordedProblem:
    with pytest.raises(UsageProblem) as caught:
        scan_app(SPEC, argv)
    return usage_problem_line(caught.value, RunContext(argv = tuple(argv), program = PROGRAM, target = App))


@pytest.mark.parametrize(("argv", "text", "fix"), [
    ([], "app.py needs a command: version, make, deploy, status", "python3 app.py <version|make|deploy|status>"),
    (["--verbose", "deploy", "--", "x"], '"app.py deploy" needs a command: run, rollback, fail, assign',
     "python3 app.py --verbose deploy <run|rollback|fail|assign> -- x"),
    (["deplo", "run", "v1"], '"deplo" is not a command of app.py', "python3 app.py deploy run v1"),
    (["deploy", "rn", "v1"], '"rn" is not a command of "app.py deploy"', "python3 app.py deploy run v1"),
    (["zzz"], '"zzz" is not a command of app.py', ""),
    (["deploy", "_notify"], '"_notify" is a private method of "app.py deploy": it can\'t be run from the command line', ""),
    (["--region", "eu", "deploy", "run", "v1"], "--region must come after the command",
     "python3 app.py deploy run v1 --region eu"),
    (["deploy", "--verbose", "run", "v1"], "--verbose must come after the command", "python3 app.py deploy run v1 --verbose"),
    (["status", "show", "--region", "eu"], '--region is a flag of "app.py deploy", not of "app.py status show"', ""),
    (["deploy", "run", "v1", "--fast"], '--fast is a flag of "app.py make", not of "app.py deploy run"', ""),
    (["deploy", "run", "v1", "--regoin", "eu"], '--regoin is not a flag of "app.py deploy run"',
     "python3 app.py deploy run v1 --region eu"),
    (["make", "--_version", "x"], '--_version is not a flag of "app.py make"', 
     "python3 app.py make --verbose x"),
    (["deploy", "run", "--tag", "v1"], "<tag> is typed by place, never by name", "python3 app.py deploy run v1"),
    (["deploy", "run"], '"app.py deploy run" needs <tag> and --token <text>',
     "python3 app.py deploy run <tag> --token <text>"),
    (["--verbose", "make", "--verbose"], "--verbose is typed twice: type it once", ""),
    (["--retries", "1", "make", "a", "b"],
     '"app.py make" takes at most 1 argument (<target>): "b" is one too many', ""),
    (["deploy", "run", "v1", "--region"], "--region needs a value", "python3 app.py deploy run v1 --region <text>"),
    (["make", "--retries", "1", "--retries", "2"], "--retries is typed twice: type it once", ""),
    ])
def test_the_path_problems_worded(argv: list[str], text: str, fix: str) -> None:
    assert worded(argv) == WordedProblem(text, fix)


def _fix_moves_on(argv: list[str]) -> None:
    """A fix line, scanned back, is accepted or gives another problem: never the same again."""
    with pytest.raises(UsageProblem) as caught:
        scan_app(SPEC, argv)
    line = usage_problem_line(caught.value, RunContext(argv = tuple(argv), program = PROGRAM, target = App)).fix
    if not line or "<" in line:
        return                                      # nothing to write, or a placeholder the user fills
    words = shlex.split(line)[2:]
    try:
        scan_app(SPEC, words)
    except UsageProblem as again:
        assert (again.kind, again.word) != (caught.value.kind, caught.value.word), (argv, line)


@pytest.mark.parametrize("argv", [
    ["deplo", "run", "v1"], ["deploy", "rn", "v1"], ["--region", "eu", "deploy", "run", "v1"],
    ["deploy", "--verbose", "run", "v1"], ["deploy", "run", "v1", "--regoin", "eu"], ["make", "--fst"],
    ["deploy", "run", "--tag", "v1"], ["--verbose=1", "make"], ["make", "-vq"],
    ])
def test_every_fix_works(argv: list[str]) -> None:
    _fix_moves_on(argv)


def test_the_error_display_of_a_path(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, err = run(["deploy"], capsys)
    assert (code, out) == (2, "")
    assert err == (
        'error: "app.py deploy" needs a command: run, rollback, fail, assign\n'
        "write: python3 app.py deploy <run|rollback|fail|assign>\n"
        "usage: python3 app.py deploy <command> --token <text> [flags]\n"
        "see: python3 app.py deploy --help\n"
        )


@pytest.mark.parametrize(("argv", "expected"), [
    #* A misspelled command with a close one is read on as that one, so what follows is read too.
    (["deplyo", "rnu", "v1", "--tokn", "T"],
     ['error: "deplyo" is not a command of app.py', 'error: "rnu" is not a command of "app.py deploy"',
      'error: --tokn is not a flag of "app.py deploy run"', "write: python3 app.py deploy run v1 --token T"]),
    #* A flag too early and a misspelled one after the command: the first moved, the second fixed, in one line.
    (["deploy", "--region", "us", "run", "v1", "--tokn", "T"],
     ["error: --region must come after the command", 'error: --tokn is not a flag of "app.py deploy run"',
      "write: python3 app.py deploy run v1 --token T --region us"]),
    #* A flag of another branch: said, with no line (which command was meant is the user's to say).
    (["status", "show", "--region", "eu", "--prot", "1"],
     ['error: --region is a flag of "app.py deploy", not of "app.py status show"',
      'error: --prot is not a flag of "app.py status show"']),
    #* A flag moved to the end goes after the command written there.
    (["--region", "eu", "deploy"], ["error: --region must come after the command",
                                    'error: "app.py deploy" needs a command: run, rollback, fail, assign',
                                    "write: python3 app.py deploy <run|rollback|fail|assign> --region eu"]),
    #* An unknown command before --help is refused, its line keeping --help.
    (["deplyo", "--help"], ['error: "deplyo" is not a command of app.py', "write: python3 app.py deploy --help"]),
    (["zzz", "-h"], ['error: "zzz" is not a command of app.py']),
    #* A command typed in another case is refused, and found.
    (["DEPLOY", "run", "v1", "--token", "T"], ['error: "DEPLOY" is not a command of app.py',
                                              "write: python3 app.py deploy run v1 --token T"]),
    ])
def test_every_problem_of_a_path_at_once(argv: list[str], expected: list[str], capsys: pytest.CaptureFixture[str]) -> None:
    code, out, err = run(argv, capsys)
    assert (code, out) == (2, "")
    assert [line for line in err.splitlines() if not line.startswith(("usage:", "see:"))] == expected


def test_a_quoted_name_is_never_split_by_a_wrap(capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COLUMNS", "60")
    _, _, err = run(["status", "show", "--region", "eu"], capsys)
    assert err.splitlines()[:2] == ['error: --region is a flag of "app.py deploy", not of', '"app.py status show"']


# ── the help of a path ────────────────────────────────────────────────────────────────────────

def helped(path: tuple[str, ...], *, colour: bool = False) -> str:
    return build_help_display(SPEC.node(path), program = PROGRAM).render(width = 100, colour = colour)


GLOBALS = (
    "Global flags\n"
    "  --verbose                   Print every step.\n"
    "  --retries  int              How often to retry. (default: 0)\n"
    "  --tags     repeatable text  Labels; repeat to add several.\n"
    )


def test_the_app_s_help() -> None:
    assert helped(()) == (
        "usage: python3 app.py <command> [--verbose] [--retries <int>] [--tags <text>]...\n"
        "\n"
        "Deploy and watch the services.\n"
        "\n"
        "Commands\n"
        "  version    Print the version.\n"
        "  make       Build the site.\n"
        "  deploy     Put a release on the servers.\n"
        "  status     See how the services are doing.\n"
        "\n"
        f"{GLOBALS}"
        )


def test_a_group_s_help() -> None:
    assert helped(("deploy",)) == (
        "usage: python3 app.py deploy <command> --token <text> [flags]\n"
        "\n"
        "Put a release on the servers.\n"
        "\n"
        "Commands\n"
        "  run         Deploy the release.\n"
        "  rollback    Go back STEPS releases.\n"
        "  fail        Raise, as an app's bug would.\n"
        "  assign      Assign a value its annotation refuses (enforced checks the Python side too).\n"
        "\n"
        "Flags\n"
        "  --region  text  Where to deploy. (default: eu)\n"
        "  --token   text  The deploy token. (required)\n"
        "\n"
        f"{GLOBALS}"
        )


def test_a_command_s_help_groups_its_flags_by_owner() -> None:
    assert helped(("deploy", "run")) == (
        "usage: python3 app.py deploy run <tag: text> --token <text> [flags]\n"
        "\n"
        "Deploy the release.\n"
        "\n"
        "Arguments\n"
        "  <tag>  text  The release. (required)\n"
        "\n"
        "Flags\n"
        "  --dry-run    Change nothing.\n"
        "\n"
        "deploy flags\n"
        "  --region  text  Where to deploy. (default: eu)\n"
        "  --token   text  The deploy token. (required)\n"
        "\n"
        f"{GLOBALS}"
        )


def test_an_app_command_s_help() -> None:
    assert helped(("make",)) == (
        "usage: python3 app.py make [<target: text>] [flags]\n"
        "\n"
        "Build the site.\n"
        "\n"
        "Arguments\n"
        "  <target>  text  Where the site is written. (default: site)\n"
        "\n"
        "Flags\n"
        "  --fast    Skip the images.\n"
        "\n"
        f"{GLOBALS}"
        )


def test_each_table_is_boxed_on_a_terminal() -> None:
    plain = re.sub(r"\x1b\[[0-9;]*m", "", helped(("deploy", "run"), colour = True))
    titles = re.findall(r"╭─ (.+?) ─", plain)
    assert titles == ["Arguments", "Flags", "deploy flags", "Global flags"]
    assert re.findall(r"╭─ (.+?) ─", re.sub(r"\x1b\[[0-9;]*m", "", helped((), colour = True))) == [
        "Commands", "Global flags",
        ]


def test_help_runs_from_main(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, err = run(["deploy", "-h"], capsys)
    assert (code, err) == (0, "")
    assert out == (
        "usage: python3 app.py deploy <command> --token <text> [flags]\n"
        "\n"
        "Put a release on the servers.\n"
        "\n"
        "Commands\n"
        "  run         Deploy the release.\n"
        "  rollback    Go back STEPS releases.\n"
        "  fail        Raise, as an app's bug would.\n"
        "  assign      Assign a value its annotation refuses (enforced checks the Python\n"
        "              side too).\n"
        "\n"
        "Flags\n"
        "  --region  text  Where to deploy. (default: eu)\n"
        "  --token   text  The deploy token. (required)\n"
        "\n"
        "Global flags\n"
        "  --verbose                   Print every step.\n"
        "  --retries  int              How often to retry. (default: 0)\n"
        "  --tags     repeatable text  Labels; repeat to add several.\n"
        )


# ── the scanner with a path: round trips, random lines ────────────────────────────────────────

def _valid_line(rng: random.Random) -> tuple[list[str], tuple[str, ...], tuple[str, ...], dict[str, object]]:
    """A valid call, written as argv: globals before or after the path, flags shuffled, each value `=` or next."""
    path, positionals = rng.choice([
        (("deploy", "run"), ("v1",)), (("status", "show"), tuple(rng.sample(["web", "api", "db"], rng.randint(0, 3)))),
        (("make",), rng.choice([(), ("out",)])), (("version",), ()),
        ])
    flags: dict[str, object] = {}
    after: list[list[str]] = []
    before: list[list[str]] = []

    def value_flag(form: str, value: str) -> list[str]:
        return [f"{form}={value}"] if rng.random() < 0.5 else [form, value]

    if rng.random() < 0.5:
        flags["verbose"] = True
        (before if rng.random() < 0.5 else after).append(["--verbose"])
    if rng.random() < 0.5:
        flags["retries"] = str(rng.randint(0, 9))
        (before if rng.random() < 0.5 else after).append(value_flag("--retries", str(flags["retries"])))
    for tag in [rng.choice("abc") for _ in range(rng.randint(0, 2))]:
        after.append(value_flag("--tags", tag))
    if path[0] == "deploy":
        flags["token"] = "T"
        after.append(value_flag("--token", "T"))
    if path == ("make",) and rng.random() < 0.5:
        flags["fast"] = True
        after.append(["--fast"])
    rng.shuffle(after)
    #* The positionals keep their order among themselves: only flags move.
    slots = sorted(rng.randint(0, len(after)) for _ in positionals)
    rest: list[list[str]] = []
    for index, group in enumerate([*after, None]):
        rest.extend([word] for slot, word in zip(slots, positionals) if slot == index)
        if group is not None:
            rest.append(group)
    #* A list gathers in the order typed.
    tags = [group[0].partition("=")[2] if "=" in group[0] else group[1] for group in rest if group[0].startswith("--tags")]
    if tags:
        flags["tags"] = tags
    argv = [word for group in (*before, *(list(path),), *rest) for word in group]
    return argv, path, positionals, flags


@pytest.mark.parametrize("seed", range(40))
def test_round_trips(seed: int) -> None:
    rng = random.Random(seed)
    for _ in range(25):
        argv, path, positionals, flags = _valid_line(rng)
        scanned = scan_app(SPEC, argv)
        assert (scanned.path, scanned.words_by_place, scanned.flags) == (path, positionals, flags), argv


@pytest.mark.parametrize("seed", range(30))
def test_random_lines_are_read_one_way_or_refused(seed: int) -> None:
    rng = random.Random(seed)
    words = ["deploy", "run", "status", "show", "make", "version", "v1", "--verbose", "--retries", "2", "--tags",
             "--token", "T", "--region", "--fast", "--port", "-h", "--", "_notify", "deplo", "-v", "--x"]
    for _ in range(40):
        argv = [rng.choice(words) for _ in range(rng.randint(0, 7))]
        try:
            first = scan_app(SPEC, argv)
        except UsageProblem as problem:
            context = RunContext(
                argv = tuple(argv),
                program = PROGRAM,
                target = App,
                rescan = lambda words: SPEC.node(scan_app(SPEC, words).path),
                )
            line = usage_problem_line(problem, context)
            assert line.text and problem.kind not in line.text, (argv, line)
            if line.fix and "<" not in line.fix:        # with nothing left to fill in, it is read without a problem
                scan_app(SPEC, shlex.split(line.fix)[2:])
            continue
        assert scan_app(SPEC, argv) == first        # the same words, the same reading


def test_an_app_whose_module_isn_t_in_sys_modules(tmp_path: object, capsys: pytest.CaptureFixture[str]) -> None:
    #* runpy runs a file under a name it removes afterwards: the help and the errors look names up, never crash.
    import runpy
    from pathlib import Path

    assert isinstance(tmp_path, Path)
    source = tmp_path / "ran.py"
    source.write_text(
        "from kremy import BaseApp, CommandGroup, Main, flag\n"
        "class Deploy(CommandGroup['App']):\n"
        "    def run(self, tag: str, /) -> str:\n"
        "        return tag\n"
        "class App(BaseApp, groups = [Deploy]):\n"
        "    verbose: bool = flag(default = False)\n"
        "cli = Main(App)\n"
        )
    ran = runpy.run_path(str(source), run_name = "ran_by_runpy")["cli"]
    assert (ran(["deploy"]), ran(["deploy", "-h"]), ran(["deploy", "run", "v1"])) == (2, 0, 0)
    out, err = capsys.readouterr()
    assert out == (
        "usage: python3 app.py deploy <command> [--verbose]\n\n"
        "Commands\n  run\n\n"
        "Global flags\n  --verbose\n"
        "v1\n"
        )
    assert err == (
        'error: "app.py deploy" needs a command: run\n'
        "write: python3 app.py deploy <run>\n"
        "usage: python3 app.py deploy <command> [--verbose]\n"
        "see: python3 app.py deploy --help\n"
        )


def test_a_group_s_flags_are_headed_by_its_name_as_typed() -> None:
    class Deploy2(CommandGroup[App], name = "ship"):
        region: str = flag(default = "eu")

        def go(self) -> None: ...

    spec = build_app_spec(app_with(App, [Deploy2]))
    shown = build_help_display(spec.node(("ship", "go")), program = PROGRAM)
    assert [heading for heading, _ in shown.flag_groups] == ["ship flags", "Global flags"]


# ── self.kremy.root: the app, wherever it is read ───────────────────────────────────────────────

def test_root_is_one_app_object_everywhere(capsys: pytest.CaptureFixture[str]) -> None:
    seen: list[object] = []

    class Shared:
        def _note(self) -> None:
            seen.append(getattr(self, "kremy").root)            # a mixin read from the app and a group alike

    class Root(Shared, BaseApp):
        verbose: bool = flag(default = False)

        def check(self) -> None:
            self._note()
            seen.append(self)

    class Jobs(Shared, CommandGroup[Root]):
        def list(self) -> None:
            self._note()

    root_cli = Main(app_with(Root, [Jobs]))
    for argv in (["check"], ["jobs", "list"]):
        seen.clear()
        assert root_cli(argv) == 0
        assert len(seen) >= 1 and all(isinstance(app, Root) for app in seen)
        assert len({id(app) for app in seen}) == 1
    assert capsys.readouterr() == ("", "")


# ── the help and the version, however they are typed ──────────────────────────────────────────

class Tools(CommandGroup):
    def run(self, target: str = "") -> None:
        """Run a tool."""


class _Own(BaseApp, groups = [Tools]):
    """An app with a flag of its own typed --version."""
    version: str = flag(default = "0")

    def go(self) -> str:
        """Go."""
        return self.version


def _outcome(app: Any, line: list[str]) -> tuple[int, str, str]:
    result = Runner(Main(app), program = "p").invoke(line, width = 200)
    return result.exit_code, result.stdout, result.stderr


def test_the_app_s_own_version_flag_has_a_value_before_help() -> None:
    assert _outcome(_Own, ["--version", "1.2", "go"]) == (0, "1.2\n", "")
    helped = _outcome(_Own, ["go", "--help"])
    assert helped[0] == 0 and helped[1].startswith("usage: p go [--version <text>]\n")
    assert _outcome(_Own, ["--version", "1.2", "go", "--help"]) == helped
    assert _outcome(_Own, ["--version=1.2", "go", "--help"]) == helped


@pytest.mark.parametrize(("line", "same"), [
    (["--help_all"], ["--help-all"]),
    (["--help_"], ["--help"]),
    (["tools", "--help_", "run", "x"], ["tools", "run", "--help"]),
    (["tools", "run", "--help_all"], ["tools", "run", "--help-all"]),
    ])
def test_help_with_an_underscore_is_the_help(line: list[str], same: list[str]) -> None:
    helped = _outcome(_Own, same)
    assert helped[0] == 0 and helped[1].startswith("usage: p ")
    assert _outcome(_Own, line) == helped


def test_help_with_a_value_between_the_path_s_words_takes_none() -> None:
    assert _outcome(_Own, ["tools", "--help=x", "run", "t"]) == (2, "", (
        "error: --help takes no value\n"
        "write: p tools --help run t\n"
        "usage: p tools <command> [--version <text>]\n"
        "see: p tools --help\n"
        ))


# ── before the command: read alike whatever the order the commands are declared in ────────────

def _one(self: BaseApp, *, out: bool = False) -> None:
    """A switch."""


def _two(self: BaseApp, *, out: str = "") -> None:
    """A value."""


_ORDERS = [
    type("App", (BaseApp,), {"__module__": __name__, **dict(commands)})
    for commands in ([("one", _one), ("two", _two)], [("two", _two), ("one", _one)])
    ]


@pytest.mark.parametrize("app", _ORDERS)
def test_a_flag_two_commands_have_is_read_by_the_word_after_it(app: Any) -> None:
    def fixed(line: list[str]) -> tuple[int, str]:
        code, _, err = _outcome(app, line)
        return code, err.split("usage:")[0]

    early = "error: --out must come after the command\n"
    assert fixed(["--out", "f", "two"]) == (2, f"{early}write: p two --out f\n")
    assert fixed(["--out", "one"]) == (2, f"{early}write: p one --out\n")          # a command's name is the path
    assert fixed(["--out", "two"]) == (2, early)                                    # its value is the user's to say
    assert _outcome(app, ["--out", "f", "two", "--help"]) == _outcome(app, ["two", "--help"])
    assert _outcome(app, ["--out", "one", "--help"]) == _outcome(app, ["one", "--help"])


@pytest.mark.parametrize("swapped", [False, True])
def test_after_another_command_such_a_flag_reads_no_further(swapped: bool) -> None:
    def three(self: BaseApp, a: int) -> None:
        """Another."""

    commands = [("one", _one), ("two", _two)]
    three.__qualname__ = "App.three"
    app = type("App", (BaseApp,), {
        "__module__": __name__, **dict(reversed(commands) if swapped else commands), "three": three,
        })
    code, _, err = _outcome(app, ["three", "--out", "f"])
    owners = '"p two" and "p one"' if swapped else '"p one" and "p two"'
    assert (code, err.split("usage:")[0]) == (2, f'error: --out is a flag of {owners}, not of "p three"\n')


# ── every problem of a line, in the order typed ───────────────────────────────────────────────

class _Levels(BaseApp):
    level: str = flag(default = "")
    env: dict[str, str] = flag(default_factory = dict)

    def go(self, *, num: int = 0) -> None:
        """Go."""


@pytest.mark.parametrize(("line", "said"), [
    (["--level", "a", "go", "--level", "b", "--num", "1", "--num", "2"], ["--level is typed twice", "--num is typed twice"]),
    (["--level", "a", "go", "--num", "1", "--num", "2", "--level", "b"], ["--num is typed twice", "--level is typed twice"]),
    #* typed three times it is one mistake
    (["--level", "a", "go", "--level", "b", "--level", "c"], ["--level is typed twice"]),
    (["--env", "A=1", "go", "--env", "A=2", "--env", "A=3"], ['"A" is typed twice for --env']),
    (
        ["--env", "A=1", "--env", "B=1", "go", "--env", "A=2", "--env", "B=2"],
        ['"A" is typed twice for --env', '"B" is typed twice for --env'],
        ),
    ])
def test_a_flag_on_both_sides_is_told_with_the_rest_in_the_order_typed(line: list[str], said: list[str]) -> None:
    code, _, err = _outcome(_Levels, line)
    assert (code, err.split("usage:")[0]) == (2, "".join(f"error: {one}: type it once\n" for one in said))


def test_a_flag_misspelled_before_the_command_takes_its_value_with_it() -> None:
    assert _outcome(_Levels, ["--levle", "eu", "go"]) == (2, "", (
        "error: --levle is not a flag of p\n"
        "write: p --level eu go\n"
        "usage: p <command> [--level <text>] [--env <KEY=VALUE>]...\n"
        "see: p --help\n"
        ))
