"""
An `async` command, or an app with an async context manager, called where an event loop runs already (an async test, a
notebook, an async program): `asyncio.run` refuses to start there, so the command runs in a thread of its own, with its
own loop and a copy of the caller's context, and the caller gets what it would have got with no loop running.
"""
from collections.abc import Callable
from typing import Self
import asyncio
import threading

import pytest
from enforced import InvalidDataError

from kremy import BaseApp, Fail, Main, verbosity_level
from kremy.testing import Result, Runner


async def later(name: str) -> str:
    await asyncio.sleep(0)
    return f"later {name}"


async def refuses() -> str:
    raise Fail("not today")


async def crashes() -> str:
    raise ValueError("broken")


async def leaves(code: int) -> None:
    raise SystemExit(code)


async def loud() -> str:
    return f"level {verbosity_level()}"


async def wrong() -> int:
    return "three"                                      # type: ignore[return-value]


async def which_thread() -> str:
    return "main" if threading.current_thread() is threading.main_thread() else "own"


made: list[str] = []


class Pool(BaseApp):
    """A pool opened around each command."""

    async def __aenter__(self) -> Self:
        made.append("open")
        return self

    async def __aexit__(self, *exc: object) -> None:
        made.append("close")

    async def query(self) -> str:
        """Ask the pool."""
        return "rows"


def _in_a_loop(work: Callable[[], Result]) -> Result:
    """Run `work` from inside a running event loop, as an async test does."""
    async def caller() -> Result:
        return work()

    return asyncio.run(caller())


def _invoke_in_a_loop(cli: Main, argv: str) -> tuple[int, str, str]:
    result = _in_a_loop(lambda: Runner(cli).invoke(argv))
    return result.exit_code, result.stdout, result.stderr


def test_an_async_command_runs_inside_a_running_loop() -> None:
    assert _invoke_in_a_loop(Main(later), "Ana") == (0, "later Ana\n", "")


def test_it_runs_in_a_thread_of_its_own_only_then() -> None:
    assert _invoke_in_a_loop(Main(which_thread), "") == (0, "own\n", "")
    assert Runner(Main(which_thread)).invoke("").stdout == "main\n"      # no loop running: as always


def test_an_async_context_manager_is_entered_and_left() -> None:
    made.clear()
    assert _invoke_in_a_loop(Main(Pool), "query") == (0, "rows\n", "")
    assert made == ["open", "close"]


def test_fail_is_the_app_s_error() -> None:
    assert _invoke_in_a_loop(Main(refuses), "") == (1, "", "error: not today\n")


def test_a_crash_is_its_traceback_exit_1_as_with_no_loop() -> None:
    #* The same traceback: it starts at the command, with no frame of the thread or of kremy's.
    code, out, err = _invoke_in_a_loop(Main(crashes), "")
    assert (code, out, err) == (1, "", Runner(Main(crashes)).invoke("").stderr)
    assert err.splitlines()[1].endswith(", in crashes") and err.rstrip().endswith("ValueError: broken")


def test_sys_exit_is_its_code() -> None:
    assert _invoke_in_a_loop(Main(leaves), "3")[0] == 3


def test_the_verbosity_level_reaches_it() -> None:
    assert _invoke_in_a_loop(Main(loud, verbosity = True), "-vv") == (0, "level 2\n", "")


def test_the_runner_s_strict_mode_reaches_it() -> None:
    with pytest.raises(InvalidDataError):
        _in_a_loop(lambda: Runner(Main(wrong), strict = True).invoke(""))


def test_the_caller_s_loop_goes_on_afterwards() -> None:
    async def caller() -> list[str]:
        first = Runner(Main(later)).invoke("one").stdout
        await asyncio.sleep(0)                          # the caller's own loop still works
        second = Runner(Main(later)).invoke("two").stdout
        return [first, second]

    assert asyncio.run(caller()) == ["later one\n", "later two\n"]


def test_without_a_running_loop_nothing_changes() -> None:
    assert Runner(Main(later)).invoke("Ana").stdout == "later Ana\n"


def test_a_plain_command_inside_a_loop_is_untouched() -> None:
    def plain() -> str:
        return "plain"

    assert _invoke_in_a_loop(Main(plain), "") == (0, "plain\n", "")
