"""
What is typed is what the function gets: values of every kind, each flag in any spelling it can be typed in
(`--name v`, `--name=v`, `-n 5`, `-n5`, `-n=5`), a positional's items in brackets (`[1, 2]`), the flags in any order
and among the positionals, reach the function exactly, in a function app and in a class app (its flags at every layer,
the app's before the path or after it). A value that looks like a flag is typed after `=`, as it must be.
"""
import pytest

pytest.importorskip("hypothesis")

from hypothesis import given

from kremy import Main
from kremy.testing import Runner
from fuzzing.apps import CALLS, Shop, lists, tool
from fuzzing.lines import lists_lines, shop_lines, tool_lines


RUNNER = Runner(Main(tool), program = "app")


@pytest.mark.fuzz
@given(line = tool_lines())
def test_every_value_reaches_the_function_as_typed(line: tuple[list[list[str]], dict[str, object]]) -> None:
    units, expected = line
    argv = [word for unit in units for word in unit]
    CALLS.clear()
    result = RUNNER.invoke(argv)
    assert (result.exit_code, result.output) == (0, ""), f"{argv!r}:\n{result.output}"
    assert CALLS == [("tool", expected)], argv


SHOP_RUNNER = Runner(Main(Shop), program = "shop")


@pytest.mark.fuzz
@given(line = shop_lines())
def test_every_value_reaches_a_class_app_s_command_as_typed(line: tuple[list[str], tuple[str, object], str]) -> None:
    argv, call, printed = line
    CALLS.clear()
    result = SHOP_RUNNER.invoke(argv)
    assert (result.exit_code, result.stdout, result.stderr) == (0, printed, ""), f"{argv!r}:\n{result.output}"
    assert CALLS == [call], argv


LISTS_RUNNER = Runner(Main(lists), program = "app")


@pytest.mark.fuzz
@given(line = lists_lines())
def test_every_item_in_brackets_reaches_the_function_as_typed(line: tuple[list[list[str]], dict[str, object]]) -> None:
    units, expected = line
    argv = [word for unit in units for word in unit]
    CALLS.clear()
    result = LISTS_RUNNER.invoke(argv)
    assert (result.exit_code, result.output) == (0, ""), f"{argv!r}:\n{result.output}"
    assert CALLS == [("lists", expected)], argv
