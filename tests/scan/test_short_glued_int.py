"""
`-d5` is `-d 5`: a spelling, not another flag. Only a one-letter flag that takes one value read as an integer, then only
digits. Everything else keeps its refusal: another type, a list, a word flag, anything but digits after the letter.
"""
from typing import Annotated

import pytest
from enforced.data_types import Port, PositiveInt

from kremy import BaseApp, CommandGroup, Main, flag
from kremy.testing import Runner
from cases.app_cases import app_with


def tool(
    *,
    depth: Annotated[int, flag(short = "d")] = 0,
    name: Annotated[str, flag(short = "n")] = "",
    ) -> str:
    return f"{depth} {name!r}"


class App(BaseApp):
    depth: int = flag(default = 0, short = "d")
    tag: str = flag(default = "x", short = "t")
    count: PositiveInt = flag(default = 1, short = "c")
    port: Port | None = flag(default = None, short = "p")
    ratio: float = flag(default = 1.0, short = "r")
    levels: list[int] = flag(default_factory = list, short = "l")
    loud: bool = flag(default = False, short = "b")

    def show(self, *, size: int = 0) -> str:
        return f"{self.depth} {self.tag} {self.count} {self.port} {self.ratio} {self.levels} {size}"


class Deploy(CommandGroup[App]):
    region: int = flag(default = 0, short = "g")

    def run(self, *, jobs: Annotated[int, flag(short = "j")] = 1) -> str:
        return f"{self.region} {jobs}"


function_app = Runner(Main(tool), program = "app")
class_app = Runner(Main(app_with(App, [Deploy])), program = "app")


def _errors(runner: Runner, argv: str) -> list[str]:
    result = runner.invoke(argv)
    assert (result.exit_code, result.stdout) == (2, "")
    return result.stderr.splitlines()


@pytest.mark.parametrize(("argv", "printed"), [
    ("-d5", "5 ''\n"),
    ("-d5 -n x", "5 'x'\n"),
    ("-d 5", "5 ''\n"),                                 # the canonical spelling, as before
    ("-d05", "5 ''\n"),
    ])
def test_a_function_app_reads_a_number_glued_to_a_one_letter_int_flag(argv: str, printed: str) -> None:
    result = function_app.invoke(argv)
    assert (result.exit_code, result.stdout, result.stderr) == (0, printed, "")


@pytest.mark.parametrize(("argv", "printed"), [
    ("show -d5", "5 x 1 None 1.0 [] 0\n"),              # after the command
    ("-d5 show", "5 x 1 None 1.0 [] 0\n"),              # before the path: the app's own flag
    ("show -d5 -c7", "5 x 7 None 1.0 [] 0\n"),          # an Annotated int (PositiveInt)
    ("show -p8080", "0 x 1 8080 1.0 [] 0\n"),          # a TypeModel made from int, in a union with None
    ("deploy run -g3", "3 1\n"),                        # a group's flag
    ("deploy run -j4", "0 4\n"),                        # a command's flag
    ("deploy run -g3 -j4 -d2", "3 4\n"),
    ])
def test_a_class_app_reads_a_number_glued_to_a_one_letter_int_flag(argv: str, printed: str) -> None:
    result = class_app.invoke(argv)
    assert (result.exit_code, result.stderr) == (0, "")
    assert result.stdout == printed


def _show_tail(path: str = "show") -> list[str]:
    return [f"usage: app {path} [flags]", f"see: app {path} --help"]


@pytest.mark.parametrize(("argv", "word", "fix"), [
    ("show -t5", "-t5", "-t 5"),                        # text
    ("show -r5", "-r5", "-r 5"),                        # a float
    ("show -l5", "-l5", "-l 5"),                        # a list
    ("show -d5k", "-d5k", "-d 5k"),                     # not only digits
    ("show -d5_", "-d5_", "-d 5_"),                     # a trailing _ is no digit (a name's would be dropped)
    ("show -d-5", "-d-5", "-d -5"),
    ("show -d1.5", "-d1.5", "-d 1.5"),
    ("show -d5=3", "-d5=3", "-d 5=3"),                  # a value after = as well
    ])
def test_any_other_glued_value_is_refused_as_before_and_its_fix_writes_it_apart(argv: str, word: str, fix: str) -> None:
    assert _errors(class_app, argv) == [
        f"error: {word}: a flag's value is a word of its own",
        f"write: app show {fix}",
        *_show_tail(),
        ]


def test_a_number_glued_to_a_flag_of_an_int_or_text_is_refused() -> None:
    def either(*, depth: Annotated[int | str, flag(short = "d")] = 0) -> None: ...

    assert _errors(Runner(Main(either), program = "app"), "-d5")[:2] == [
        "error: -d5: a flag's value is a word of its own",
        "write: app -d 5",
        ]


def test_a_bundle_ending_in_a_glued_number_is_written_apart() -> None:
    assert _errors(class_app, "show -bd5") == [
        "error: -bd5: -d takes a value, so it is a word of its own",
        "write: app show -b -d 5",
        *_show_tail(),
        ]


def test_the_number_goes_through_enforced_as_any_other() -> None:
    assert _errors(class_app, "show -c0") == [
        'error: -c: "0" is not a PositiveInt[int]: failed check x > 0',
        *_show_tail(),
        ]


@pytest.mark.parametrize(("argv", "typed"), [
    ("-d5 show -d 6", "-d"),
    ("show -d 6 -d7", "-d"),
    ("show -d5 -d7", "-d"),
    ("show -d5 --depth 6", "--depth"),                  # named by the second spelling typed, as any flag is
    ])
def test_a_flag_typed_twice_is_given_twice_however_it_is_spelled(argv: str, typed: str) -> None:
    assert _errors(class_app, argv) == [f"error: {typed} is typed twice: type it once", *_show_tail()]


def test_a_group_s_flag_before_the_path_is_moved_whole_as_typed() -> None:
    #* A fix keeps the form typed, as -v stays -v.
    assert _errors(class_app, "-g3 deploy run") == [
        "error: -g3 must come after the command",
        "write: app deploy run -g3",
        "usage: app <command> [flags]",
        "see: app --help",
        ]


def test_a_glued_flag_of_another_command_is_named_by_its_flag() -> None:
    assert _errors(class_app, "show -j3") == [
        'error: -j is a flag of "app deploy run", not of "app show"',
        *_show_tail(),
        ]


def test_the_help_of_a_path_is_found_past_a_glued_number() -> None:
    result = class_app.invoke("-d5 deploy --help")
    assert (result.exit_code, result.stderr) == (0, "")
    assert result.stdout == "\n".join([
        "usage: app deploy <command> [flags]",
        "",
        "Commands",
        "  run",
        "",
        "Flags",
        "  -g, --region  int  (default: 0)",
        "",
        "Global flags",
        "  -d, --depth   int               (default: 0)",
        "  -t, --tag     text              (default: x)",
        "  -c, --count   PositiveInt[int]  (default: 1)",
        "  -p, --port    a port (1-65535)",
        "  -r, --ratio   number            (default: 1.0)",
        "  -l, --levels  repeatable int",
        "  -b, --loud",
        "",
        ])


class Shared(BaseApp):
    def status(self, *, d: str = "") -> str:
        return f"status {d!r}"


class Ship(CommandGroup[Shared]):
    def run(self, tag: str, /, *, d: int = 0) -> str:
        return f"run {tag} {d}"


shared_letter = Runner(Main(app_with(Shared, [Ship])), program = "app")


@pytest.mark.parametrize(("argv", "where"), [("ship -d5 run v1", "app ship"), ("-d5 ship run v1", "app")])
def test_a_letter_that_is_an_int_in_one_command_and_text_in_another_is_read_where_it_is_an_int(
    argv: str,
    where: str,
    ) -> None:
    #* -d5 is ship run's -d 5 (an int), never status's -d (text): moved after the command, not refused as nobody's.
    assert _errors(shared_letter, argv) == [
        "error: -d5 must come after the command",
        "write: app ship run v1 -d5",
        f"usage: {where} <command>",
        f"see: {where} --help",
        ]
    assert shared_letter.invoke("ship run v1 -d5").stdout == "run v1 5\n"


def test_the_help_of_a_path_past_a_letter_shared_by_two_commands() -> None:
    result = shared_letter.invoke("-d5 ship --help")
    assert (result.exit_code, result.stdout, result.stderr) == (0, "usage: app ship <command>\n\nCommands\n  run\n", "")


def test_the_same_letter_glued_where_it_is_text_is_refused_as_before() -> None:
    assert _errors(shared_letter, "status -d5") == [
        "error: -d5: a flag's value is a word of its own",
        "write: app status -d 5",
        "usage: app status [-d <text>]",
        "see: app status --help",
        ]


def by_name(n: int = 0) -> str:
    return f"{n}"


@pytest.mark.parametrize("argv", ["-n5", "-n 5", "5"])
def test_a_one_letter_positional_typed_by_name_takes_a_glued_number_too(argv: str) -> None:
    result = Runner(Main(by_name), program = "app").invoke(argv)
    assert (result.exit_code, result.stdout, result.stderr) == (0, "5\n", "")
