"""
`Runner(cli, strict = True)`: what a command returns is checked against its return annotation after the call (a
generator's items as they are printed), and a value that doesn't fit fails the test with enforced's error. Without
`strict`, and outside the runner, nothing is checked.
"""
from collections.abc import Iterator
import threading

import pytest
from enforced import InvalidDataError

from kremy import BaseApp, CommandGroup, JsonOut, Main
from kremy.testing import Runner


def add(x: int, y: int) -> int:
    return str(x + y)                                   # type: ignore[return-value]  # the bug strict finds


def right(x: int, y: int) -> int:
    return x + y


def numbers(count: int) -> Iterator[int]:
    for index in range(count):
        yield index if index < 2 else "two"             # type: ignore[misc]


def stats(by_day: bool = False) -> JsonOut[dict[str, int]] | Iterator[JsonOut[dict[str, int]]]:
    if by_day:
        return iter([JsonOut({"mon": 1}), JsonOut({"tue": 2})])
    return JsonOut({"all": 3})


def untyped(x: int):                                    # type: ignore[no-untyped-def]
    return str(x)


async def later() -> int:
    return "soon"                                       # type: ignore[return-value]


class Tools(CommandGroup):
    def count(self) -> int:
        return "three"                                  # type: ignore[return-value]

    @staticmethod
    def ping() -> str:
        return "pong"


class App(BaseApp, groups = [Tools]):
    def ok(self) -> list[int]:
        return [1, 2]


def _raised(runner: Runner, argv: str) -> str:
    with pytest.raises(InvalidDataError) as caught:
        runner.invoke(argv)
    return str(caught.value)


# ── checked ───────────────────────────────────────────────────────────────────────────────────

def test_a_result_its_annotation_refuses_fails_the_test() -> None:
    assert _raised(Runner(Main(add), strict = True), "2 3") == "\n".join([
        "1 problem found in call:",
        "    -> For return value of <Function add>: expected type: 'int', got type 'str' (Value: '5')",
        ])


def test_a_generator_s_items_are_checked_as_they_are_printed() -> None:
    assert _raised(Runner(Main(numbers), strict = True), "3") == "\n".join([
        "1 problem found in call:",
        "    -> For return value of <Function numbers>: expected type: 'int', got type 'str' (Value: 'two')",
        ])


def test_an_async_command_s_result() -> None:
    assert _raised(Runner(Main(later), strict = True), "") == "\n".join([
        "1 problem found in call:",
        "    -> For return value of <Function later>: expected type: 'int', got type 'str' (Value: 'soon')",
        ])


def test_a_class_app_s_method() -> None:
    assert _raised(Runner(Main(App), strict = True), "tools count") == "\n".join([
        "1 problem found in call:",
        "    -> For return value of <Method Tools.count>: expected type: 'int', got type 'str' (Value: 'three')",
        ])


# ── what fits passes ──────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize(("cli", "argv", "printed"), [
    (Main(right), "2 3", "5\n"),
    (Main(stats), "", '{"all": 3}\n'),
    (Main(stats), "--by-day", '{"mon": 1}\n{"tue": 2}\n'),     # a union: its iterator's items
    (Main(untyped), "4", "4\n"),                                # no annotation: nothing to check
    (Main(App), "ok", "1\n2\n"),
    (Main(App), "tools ping", "pong\n"),                        # a staticmethod
    ])
def test_a_result_that_fits_runs_as_always(cli: Main, argv: str, printed: str) -> None:
    result = Runner(cli, strict = True).invoke(argv)
    assert (result.exit_code, result.stdout, result.stderr) == (0, printed, "")


# ── not checked ───────────────────────────────────────────────────────────────────────────────

def test_without_strict_nothing_is_checked() -> None:
    assert Runner(Main(add)).invoke("2 3").stdout == "5\n"


def test_outside_the_runner_nothing_is_checked(capsys: pytest.CaptureFixture[str]) -> None:
    assert Main(add)(["2", "3"]) == 0
    assert capsys.readouterr().out == "5\n"


def test_a_strict_runner_leaves_the_next_run_unchecked() -> None:
    with pytest.raises(InvalidDataError):
        Runner(Main(add), strict = True).invoke("2 3")
    assert Runner(Main(add)).invoke("2 3").exit_code == 0


def test_a_thread_s_run_is_its_own() -> None:
    #* The mode is a context variable: a thread started outside a strict run is never strict.
    seen: list[int] = []
    thread = threading.Thread(target = lambda: seen.append(Main(add)(["2", "3"])))
    with pytest.raises(InvalidDataError):
        Runner(Main(add), strict = True).invoke("2 3")
    thread.start()
    thread.join()
    assert seen == [0]


@pytest.fixture(params = [False, True], ids = ["plain", "strict"])
def runner(request: pytest.FixtureRequest) -> Runner:
    return Runner(Main(right), strict = request.param)


def test_a_fixture_runs_every_test_both_ways(runner: Runner) -> None:
    assert runner.invoke("2 3").stdout == "5\n"
