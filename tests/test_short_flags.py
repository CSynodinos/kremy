"""
Short switches bundled: `-lq` is `-l -q`, in a function app and everywhere a class app reads flags (before the
command, after it, a group's). Only short switches bundle; a value flag ends a bundle with a refusal that says how to
write it, and a flag typed twice is still refused, a letter of a bundle included.
"""
from typing import Annotated

import pytest

from kremy import BaseApp, CommandGroup, Main, flag
from kremy.testing import Runner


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
class_app = Runner(Main(App, [Deploy]), program = "app")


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


def _first_lines(runner: Runner, argv: str, count: int = 2) -> list[str]:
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


def test_a_value_flag_first_is_a_glued_value_as_before() -> None:
    assert _first_lines(function_app, "-n3") == [
        "error: -n3: a flag's value is a word of its own",
        "write: app -n 3",
        ]


def test_a_letter_that_is_no_switch_refuses_the_word() -> None:
    assert _first_lines(function_app, "-lx") == ["error: -lx is not a flag of app", "write: app --long"]
    assert _first_lines(function_app, "-lq=1")[0] == "error: -lq is not a flag of app"       # no value after =


def test_a_switch_typed_twice_is_refused_in_a_bundle_too() -> None:
    assert _first_lines(function_app, "-qq", 1) == ["error: -q is given twice: type it once"]
    assert _first_lines(function_app, "-q -lq", 1) == ["error: -q is given twice: type it once"]
    assert _first_lines(function_app, "-lq --long", 1) == ["error: --long is given twice: type it once"]


def test_a_bundle_of_the_app_s_switches_typed_too_early_is_moved_whole() -> None:
    assert _first_lines(class_app, "deploy -dl run") == [
        "error: -dl must come after the command",
        "write: app deploy run -dl",
        ]


def test_a_bundle_with_a_letter_nobody_declares_is_still_unknown_before_the_command() -> None:
    assert _first_lines(class_app, "-lx ping") == ["error: -lx is not a flag of app", "write: app --loud ping"]
