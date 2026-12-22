"""
Short switches bundled: `-lq` is `-l -q`, in a function app and everywhere a class app reads flags (before the
command, after it, a group's). Only short switches bundle; a value flag ends a bundle with a refusal that says how to
write it, and a flag typed twice is still refused, a letter of a bundle included.
"""
from dataclasses import replace
from typing import Annotated

import pytest

from kremy import BaseApp, CommandGroup, Main, flag, hide
from kremy._errors import RunContext, WordedProblem, usage_problem_line
from kremy._scan import UsageProblem, scan_app, scan_commandspec
from kremy._scan.unknown_flag import read_bundle_with_value
from kremy._app import build_app_spec
from kremy._spec import AppSpec, CommandSpec, Entry, Flag, GroupSpec, build_function_spec
from kremy.testing import Runner
from cases.app_cases import app_with


def tool(
    *,
    long: Annotated[bool, flag(short = "l")] = False,
    quiet: Annotated[bool, flag(short = "q")] = False,
    number: Annotated[int, flag(short = "n")] = 0,
    ) -> str:
    return f"{long} {quiet} {number}"


class App(BaseApp):
    loud: bool = flag(default = False, short = "l")
    quiet: bool = flag(default = False, short = "q")

    def ping(self) -> str:
        return f"{self.loud} {self.quiet}"


class Deploy(CommandGroup[App]):
    dry: bool = flag(default = False, short = "d")

    def run(self, *, force: bool = False) -> str:
        return f"{self.kremy.root.loud} {self.dry} {force}"


function_app = Runner(Main(tool), program = "app")
quiet_flag, number_flag = (
    next(flag for flag in build_function_spec(tool).flags if flag.name == name) for name in ("quiet", "number")
    )
class_app = Runner(Main(app_with(App, [Deploy])), program = "app")


@pytest.mark.parametrize(("argv", "printed"), [
    ("-lq", "True True 0\n"),
    ("-ql", "True True 0\n"),                           # the order typed doesn't matter
    ("-lq -n 3", "True True 3\n"),
    ("-l -q", "True True 0\n"),
    ("-q", "False True 0\n"),
    ])
def test_a_function_app_reads_bundled_switches(argv: str, printed: str) -> None:
    result = function_app.invoke(argv)
    assert (result.exit_code, result.stdout, result.stderr) == (0, printed, "")


@pytest.mark.parametrize(("argv", "printed"), [
    ("ping -lq", "True True\n"),                        # after the command
    ("-lq ping", "True True\n"),                        # before it: the app's switches
    ("-ql deploy run", "True False False\n"),
    ("deploy run -ld", "True True False\n"),            # a group's and the app's, in one word
    ])
def test_a_class_app_reads_them_wherever_its_flags_are(argv: str, printed: str) -> None:
    result = class_app.invoke(argv)
    assert (result.exit_code, result.stdout, result.stderr) == (0, printed, "")


def _first_lines(runner: Runner, argv: str | list[str], count: int = 2) -> list[str]:
    result = runner.invoke(argv)
    assert (result.exit_code, result.stdout) == (2, "")
    return result.stderr.splitlines()[:count]


def test_a_value_flag_ends_a_bundle_and_the_fix_writes_it_apart() -> None:
    assert _first_lines(function_app, "-qn 3") == [
        "error: -qn: -n takes a value, so it is a word of its own",
        "write: app -q -n 3",
        ]
    assert _first_lines(function_app, "-lqn 3") == [
        "error: -lqn: -n takes a value, so it is a word of its own",
        "write: app -l -q -n 3",
        ]


_FUNCTION_TAIL = "usage: app [--long] [--quiet] [--number <int>]\nsee: app --help\n"


@pytest.mark.parametrize(("argv", "written"), [
    ("-qn5", "-q -n 5"),
    ("-qn=5", "-q -n 5"),
    ("-lqn5", "-l -q -n 5"),
    ("-qn5=3", "-q -n 5=3"),                            # the value as typed, as -n5=3 alone keeps it
    ("-qn=-5", "-q -n -5"),                             # a negative number is a value, written apart
    ("-qn", "-q -n <int>"),                             # no value after it: the value's placeholder
    ])
def test_a_value_in_the_bundle_is_written_apart_and_kept(argv: str, written: str) -> None:
    result = function_app.invoke(argv)
    assert (result.exit_code, result.stdout) == (2, "")
    assert result.stderr == (
        f"error: {argv}: -n takes a value, so it is a word of its own\n"
        f"write: app {written}\n"
        f"{_FUNCTION_TAIL}"
        )


def test_a_value_starting_with_a_dash_in_the_bundle_keeps_its_spaces() -> None:
    def note(*, quiet: Annotated[bool, flag(short = "q")] = False, text: Annotated[str, flag(short = "t")] = "") -> str:
        return repr(text)

    runner = Runner(Main(note), program = "app")
    assert _first_lines(runner, ["-qt-5 degrees"]) == [
        "error: -qt-5 degrees: -t takes a value, so it is a word of its own",
        "write: app -q -t '-5 degrees'",
        ]
    assert _first_lines(runner, ["-qt-x y"]) == [
        "error: -qt-x y: -t takes a value, so it is a word of its own",
        "write: app -q '-t=-x y'",
        ]


def test_a_value_in_the_bundle_leaves_the_next_word_to_be_read() -> None:
    assert function_app.invoke("-qn5 --lng").stderr == (
        "error: -qn5: -n takes a value, so it is a word of its own\n"
        "error: --lng is not a flag of app\n"
        "write: app -q -n 5 --long\n"
        f"{_FUNCTION_TAIL}"
        )


class Shop(BaseApp):
    pass


class Stock(CommandGroup):
    quiet: bool = flag(default = False, short = "q")
    number: int = flag(default = 0, short = "n")

    def show(self) -> str:
        return f"{self.quiet} {self.number}"


def test_a_value_in_a_bundle_before_the_command_is_moved_after_it_and_the_next_word_read() -> None:
    #* The bundle is one word, so the command after it is read too; the fix moves its flags after the command.
    runner = Runner(Main(app_with(Shop, [Stock])), program = "app")
    assert runner.invoke("stock -qn5 shw").stderr == (
        "error: -qn5 must come after the command\n"
        'error: "shw" is not a command of "app stock"\n'
        "write: app stock show -q -n 5\n"
        "usage: app stock <command> [--quiet] [--number <int>]\n"
        "see: app stock --help\n"
        )



class Shelf(CommandGroup):
    def count(self) -> str:
        return "0"


@pytest.mark.parametrize(("argv", "lines"), [
    #* Its value in the word, after =, or the next word: moved after the command, a word each.
    ("-qn5 stock show", ["error: -qn5 must come after the command", "write: app stock show -q -n 5"]),
    ("stock -qn=7 show", ["error: -qn must come after the command", "write: app stock show -q -n 7"]),
    ("-qn 5 stock show", ["error: -qn must come after the command", "write: app stock show -q -n 5"]),
    #* Another group's: told by the first letter its command doesn't have, as that flag alone is.
    ("-qn5 shelf count", ['error: -q is a flag of "app stock", not of "app shelf count"', "usage: app shelf count"]),
    ])
def test_a_bundle_ending_in_a_value_flag_before_the_command(argv: str, lines: list[str]) -> None:
    runner = Runner(Main(app_with(Shop, [Stock, Shelf])), program = "app")
    assert _first_lines(runner, argv) == lines
    if lines[1].startswith("write: "):
        result = runner.invoke(lines[1].removeprefix("write: app "))
        assert (result.exit_code, result.stdout) == (0, "True 5\n" if "5" in argv else "True 7\n")


def test_a_glued_value_typed_with_two_dashes_keeps_its_value() -> None:
    #* --n5 is -n 5, its number kept; --nope, no number after the letter, is a name that isn't there.
    assert _first_lines(function_app, "--n5") == ["error: --n5: a flag's value is a word of its own", "write: app -n 5"]
    assert _first_lines(function_app, "--n-2") == [
        "error: --n-2: a flag's value is a word of its own",
        "write: app -n -2",
        ]
    assert _first_lines(function_app, "--nope")[0] == "error: --nope is not a flag of app"


@hide
class Vault(CommandGroup):
    quiet: bool = flag(default = False, short = "q")
    number: int = flag(default = 0, short = "n")
    depth: int = flag(default = 0)

    def show(self) -> None: ...


@pytest.mark.parametrize("argv", ["-qn5 shelf count", "--depth 3 shelf count"])
def test_a_hidden_group_s_flag_before_another_command_never_names_its_group(argv: str) -> None:
    #* The group is hidden, so no line names it: the flag is told as typed too early, with no fix.
    runner = Runner(Main(app_with(Shop, [Vault, Shelf])), program = "app")
    flag_word = argv.split()[0]
    assert runner.invoke(argv).stderr == (
        f"error: {flag_word} must come after the command\n"
        "usage: app <command>\n"
        "see: app --help\n"
        )


def test_a_bundle_starting_with_a_value_flag_is_left_to_the_glued_value_rule() -> None:
    #* -nq is -n with the value q: never split as a bundle of switches.
    table: dict[str, Entry] = {"-n": number_flag, "-q": quiet_flag}
    assert read_bundle_with_value("-nq", table) is None
    bundle = read_bundle_with_value("-qn5", table)
    assert bundle is not None and (bundle.fix, bundle.meant) == (("-q", "-n", "5"), None)


def test_a_problem_made_by_hand_finds_its_word_in_the_line() -> None:
    #* With no place of its own, its word is looked for in the line: the value it needs is a placeholder.
    spec = build_function_spec(tool)
    problem = UsageProblem("unknown_flag", "--numbr", spec, fix = ("--number",))
    line = usage_problem_line(problem, RunContext(argv = ("--numbr",), program = "app", target = tool))
    assert (line.text, line.fix) == ("--numbr is not a flag of app", "app --number <int>")

def test_a_value_flag_first_is_a_glued_value_as_before() -> None:
    assert _first_lines(function_app, "-n3k") == [
        "error: -n3k: a flag's value is a word of its own",
        "write: app -n 3k",
        ]


def test_a_letter_that_is_no_switch_refuses_the_word() -> None:
    assert _first_lines(function_app, "-lx") == ["error: -lx is not a flag of app", "write: app --long"]
    assert _first_lines(function_app, "-lq=1")[0] == "error: -lq is not a flag of app"       # no value after =


def test_a_switch_typed_twice_is_refused_in_a_bundle_too() -> None:
    assert _first_lines(function_app, "-qq", 1) == ["error: -q is typed twice: type it once"]
    assert _first_lines(function_app, "-q -lq", 1) == ["error: -q is typed twice: type it once"]
    assert _first_lines(function_app, "-lq --long", 1) == ["error: --long is typed twice: type it once"]


@pytest.mark.parametrize(("argv", "flags"), [
    ("-q ping -lq", ["-q"]),                            # a switch before the path, bundled again after the command
    ("-ql ping -ql", ["-q", "-l"]),
    ("-ql ping -lq", ["-q", "-l"]),
    ("-l ping -ql", ["-l"]),
    ("--quiet ping -lq", ["-q"]),                       # typed by its word before, by its letter after
    ])
def test_an_app_switch_typed_before_the_path_and_bundled_after_the_command_is_given_twice(
    argv: str,
    flags: list[str],
    ) -> None:
    result = class_app.invoke(argv)
    assert (result.exit_code, result.stdout, result.stderr.splitlines()) == (2, "", [
        *(f"error: {name} is typed twice: type it once" for name in flags),
        "usage: app ping [--loud] [--quiet]",
        "see: app ping --help",
        ])


def test_a_counted_flag_typed_before_the_path_and_bundled_after_the_command_is_given_twice() -> None:
    app = Runner(Main(App, verbosity = True), program = "app")
    result = app.invoke("-v ping -lv")
    assert (result.exit_code, result.stdout, result.stderr.splitlines()) == (2, "", [
        "error: -v is typed twice: type it once, as -vv to count two",
        "usage: app ping [--loud] [--quiet] [--verbose]",
        "see: app ping --help",
        ])


@pytest.mark.parametrize("argv", ["-ql deploy --help", "-q -l deploy --help", "deploy -ql --help"])
def test_the_help_of_a_path_is_found_past_a_bundle_of_switches(argv: str) -> None:
    result = class_app.invoke(argv)
    assert (result.exit_code, result.stderr) == (0, "")
    assert result.stdout == "\n".join([
        "usage: app deploy <command> [--dry] [--loud] [--quiet]",
        "",
        "Commands",
        "  run",
        "",
        "Flags",
        "  -d, --dry",
        "",
        "Global flags",
        "  -l, --loud",
        "  -q, --quiet",
        "",
        ])


def test_a_bundle_of_the_app_s_switches_typed_too_early_is_moved_whole() -> None:
    assert _first_lines(class_app, "deploy -dl run") == [
        "error: -dl must come after the command",
        "write: app deploy run -dl",
        ]


def test_a_bundle_with_a_letter_nobody_declares_is_still_unknown_before_the_command() -> None:
    assert _first_lines(class_app, "-lx ping") == ["error: -lx is not a flag of app", "write: app --loud ping"]


# ── counted flags: -v, -vv, -vvv ──────────────────────────────────────────────────────────────

def level(*, loud: Annotated[bool, flag(short = "l")] = False, verbose: bool = False) -> None: ...


def _counting() -> CommandSpec:
    """`level`'s spec with `verbose` made a counted flag, as the app's verbosity flag is."""
    spec = build_function_spec(level)
    counted = tuple(
        replace(flag, kind = "count", short = "v", form = "--verbose") if flag.name == "verbose" else flag
        for flag in spec.flags
        )
    return replace(spec, flags = counted)


def _read(*argv: str) -> dict[str, object]:
    return dict(scan_commandspec(_counting(), list(argv)).flags)


def _counted_problem(*argv: str) -> WordedProblem:
    spec = _counting()
    with pytest.raises(UsageProblem) as caught:
        scan_commandspec(spec, list(argv))
    context = RunContext(argv = argv, program = "app", target = level, spec = spec)
    return usage_problem_line(caught.value, context)


@pytest.mark.parametrize(("argv", "flags"), [
    (["-v"], {"verbose": 1}),
    (["-vv"], {"verbose": 2}),
    (["-vvv"], {"verbose": 3}),
    (["--verbose"], {"verbose": 1}),
    (["-vvl"], {"verbose": 2, "loud": True}),           # a counted flag among the switches of a bundle
    (["-lvv"], {"verbose": 2, "loud": True}),
    ([], {}),
    ])
def test_a_counted_flag_counts_its_letters(argv: list[str], flags: dict[str, object]) -> None:
    assert _read(*argv) == flags


@pytest.mark.parametrize(("argv", "text"), [
    (["-v", "-v"], "-v is typed twice: type it once, as -vv to count two"),
    (["-v", "--verbose"], "--verbose is typed twice: type it once, as -vv to count two"),
    (["--verbose", "--verbose"], "--verbose is typed twice: type it once, as -vv to count two"),
    (["-vv", "-v"], "-v is typed twice: type it once, as -vv to count two"),
    (["-vlv"], "-v is typed twice: type it once, as -vv to count two"),    # apart: not a count
    ])
def test_a_counted_flag_is_never_typed_twice(argv: list[str], text: str) -> None:
    assert _counted_problem(*argv).text == text


def test_a_counted_flag_counts_to_three_at_most() -> None:
    assert _counted_problem("-vvvv") == WordedProblem("-vvvv: -v counts to three at most", "app -vvv")
    assert _counted_problem("-lvvvv").fix == "app -lvvv"


def test_a_counted_flag_takes_no_value() -> None:
    assert _counted_problem("--verbose=2") == WordedProblem(
        "--verbose is a switch: typing it sets it, so it takes no value",
        "app --verbose",
        )


def _counted(flags: tuple[Flag, ...]) -> tuple[Flag, ...]:
    return tuple(replace(f, kind = "count", short = "v", form = "--verbose") if f.name == "quiet" else f for f in flags)


def _counting_app() -> AppSpec:
    """The class app with its `quiet` made a counted flag, wherever the spec holds it."""
    app = build_app_spec(app_with(App, [Deploy]))
    commands: dict[str, CommandSpec | GroupSpec] = {}
    for name, node in app.children.items():
        if isinstance(node, GroupSpec):
            node = replace(node, children = {
                key: replace(command, flags = _counted(command.flags)) for key, command in node.children.items()
                })
        else:
            node = replace(node, flags = _counted(node.flags))
        commands[name] = node
    return replace(app, flags = _counted(app.flags), children = commands)


@pytest.mark.parametrize("argv", [["-vv", "ping"], ["ping", "-vv"], ["-vv", "deploy", "run"], ["deploy", "run", "-vv"]])
def test_a_counted_flag_of_a_class_app_counts_before_the_command_too_and_after(argv: list[str]) -> None:
    assert scan_app(_counting_app(), argv).flags["quiet"] == 2
