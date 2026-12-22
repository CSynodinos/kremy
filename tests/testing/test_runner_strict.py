"""
`Runner(cli, strict = True)`: what a command returns is checked against its return annotation after the call (a
generator's items as they are printed), and a value that doesn't fit fails the test with enforced's error. Without
`strict`, and outside the runner, nothing is checked.
"""
from collections.abc import Callable, Iterator
from typing import Annotated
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


def annotated_items(count: int) -> Annotated[Iterator[int], "numbers"]:
    for index in range(count):
        yield index if index < 2 else "two"             # type: ignore[misc]


def rows() -> list[int]:
    return (index for index in range(3))                # type: ignore[return-value]  # a generator is no list


def either(count: int) -> Iterator[int] | Iterator[str]:
    yield 1
    yield "two"
    if count:
        yield b"three"                                  # type: ignore[misc]


def test_an_annotated_iterator_is_read_through_its_metadata() -> None:
    assert _raised(Runner(Main(annotated_items), strict = True), "3") == "\n".join([
        "1 problem found in call:",
        "    -> For return value of <Function annotated_items>: expected type: 'int', got type 'str' (Value: 'two')",
        ])
    assert Runner(Main(annotated_items), strict = True).invoke("2").stdout == "0\n1\n"


type Rows = Iterator[int]
type MaybeRows = Annotated[Rows, "a note"] | None


def named_items(count: int) -> Rows:
    for index in range(count):
        yield index if index < 2 else "two"             # type: ignore[misc]


def maybe_items(count: int) -> MaybeRows:
    return named_items(count)


@pytest.mark.parametrize("command", [named_items, maybe_items])
def test_an_iterator_is_read_through_the_name_given_to_it(command: Callable[..., object]) -> None:
    assert _raised(Runner(Main(command), strict = True), "3") == "\n".join([
        "1 problem found in call:",
        f"    -> For return value of <Function {command.__name__}>: expected type: 'int', got type 'str' (Value: 'two')",
        ])
    assert Runner(Main(command), strict = True).invoke("2").stdout == "0\n1\n"


def test_a_generator_where_the_annotation_names_no_iterator_is_checked_whole() -> None:
    message = _raised(Runner(Main(rows), strict = True), "")
    assert message.splitlines()[0] == "1 problem found in call:"
    assert "For return value of <Function rows>: expected type: 'list'" in message


def test_a_union_of_two_iterators_allows_the_items_of_either() -> None:
    assert Runner(Main(either), strict = True).invoke("0").stdout == "1\ntwo\n"
    message = _raised(Runner(Main(either), strict = True), "1")
    assert "got type 'bytes' (Value: b'three')" in message


def test_the_first_failure_of_a_run_is_the_one_kept() -> None:
    from kremy._run.strict import strict_failures, check_result_if_strict

    failures: list[BaseException] = []
    token = strict_failures.set(failures)
    try:
        for value in ("first", "second"):
            with pytest.raises(InvalidDataError):
                check_result_if_strict(value, right)            # right() is `-> int`: neither fits
    finally:
        strict_failures.reset(token)
    assert len(failures) == 1 and "Value: 'first'" in str(failures[0])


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
