"""
`-d5` is `-d 5`: a spelling, not another flag. Only a one-letter flag that takes one value read as an integer, then only
digits. Everything else keeps its refusal: another type, a list, a word flag, anything but digits after the letter.
"""
from typing import Annotated

import pytest
from enforced.data_types import Port, PositiveInt

from kremy import BaseApp, CommandGroup, Main, flag
from kremy.testing import Runner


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
class_app = Runner(Main(App, [Deploy]), program = "app")


def _errors(runner: Runner, argv: str, count: int = 2) -> list[str]:
    result = runner.invoke(argv)
    assert (result.exit_code, result.stdout) == (2, "")
    return result.stderr.splitlines()[:count]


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
    ("show -p8080", "0 x 1 Port(8080) 1.0 [] 0\n"),     # a TypeModel made from int, in a union with None
    ("deploy run -g3", "3 1\n"),                        # a group's flag
    ("deploy run -j4", "0 4\n"),                        # a command's flag
    ("deploy run -g3 -j4 -d2", "3 4\n"),
    ])
def test_a_class_app_reads_a_number_glued_to_a_one_letter_int_flag(argv: str, printed: str) -> None:
    result = class_app.invoke(argv)
    assert (result.exit_code, result.stderr) == (0, "")
    assert result.stdout == printed


@pytest.mark.parametrize(("argv", "word"), [
    ("show -t5", "-t5"),                                # text
    ("show -r5", "-r5"),                                # a float
    ("show -l5", "-l5"),                                # a list
    ("show -d5k", "-d5k"),                              # not only digits
    ("show -d-5", "-d-5"),
    ("show -d1.5", "-d1.5"),
    ("show -d5=3", "-d5=3"),                            # a value after = as well
    ])
def test_any_other_glued_value_is_refused_as_before(argv: str, word: str) -> None:
    assert _errors(class_app, argv)[0] == f"error: {word}: a flag's value is a word of its own"


def test_the_fix_of_a_refusal_writes_the_value_apart() -> None:
    assert _errors(class_app, "show -d5k") == [
        "error: -d5k: a flag's value is a word of its own",
        "write: app show -d 5k",
        ]
    assert _errors(class_app, "show -d-5")[1] == "write: app show -d -5"


def test_a_bundle_ending_in_a_glued_number_is_refused() -> None:
    assert _errors(class_app, "show -bd5") == ['error: -bd5 is not a flag of "app show"', "usage: app show [flags]"]


def test_the_number_goes_through_enforced_as_any_other() -> None:
    assert _errors(class_app, "show -c0")[0] == 'error: -c: "0" is not a PositiveInt[int]: failed check x > 0'


@pytest.mark.parametrize(("argv", "typed"), [
    ("-d5 show -d 6", "-d"),
    ("show -d 6 -d7", "-d"),
    ("show -d5 -d7", "-d"),
    ("show -d5 --depth 6", "--depth"),                  # named by the second spelling typed, as any flag is
    ])
def test_a_flag_typed_twice_is_given_twice_however_it_is_spelled(argv: str, typed: str) -> None:
    assert _errors(class_app, argv)[0] == f"error: {typed} is given twice: type it once"


def test_a_group_s_flag_before_the_path_is_moved_whole() -> None:
    assert _errors(class_app, "-g3 deploy run") == ["error: -g3 must come after the command", "write: app deploy run -g3"]


def test_the_help_of_a_path_is_found_past_a_glued_number() -> None:
    result = class_app.invoke("-d5 deploy --help")
    assert (result.exit_code, result.stderr, result.stdout.splitlines()[0]) == (0, "", "usage: app deploy <command> [flags]")
