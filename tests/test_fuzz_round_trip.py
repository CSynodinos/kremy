"""
What is typed is what the function gets: values of every kind, each flag in any spelling it can be typed in
(`--name v`, `--name=v`, `-n 5`, `-n5`, `-n=5`), the flags in any order and among the positionals, reach the function
exactly. A value that looks like a flag is typed after `=`, as it must be.
"""
import pytest

pytest.importorskip("hypothesis")

from hypothesis import given

from kremy import Main
from kremy.testing import Runner
from fuzzing.apps import CALLS, tool
from fuzzing.lines import tool_lines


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
