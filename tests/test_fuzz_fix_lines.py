"""
A line one mistake away from a valid one gets a fix, and the fix is that valid line: from a line that runs
(`fuzzing.lines`), one mistake (a flag misspelled, a long flag typed with one dash, a switch and a value flag bundled
with the value glued, after `=`, or apart), and the `write:` line it gets must call the function with exactly what the
valid line did. A fix that is missing, drops a word or loses a value fails here, where a fix that merely reads clean
would pass.
"""
import pytest

pytest.importorskip("hypothesis")

from collections.abc import Callable
import sys
import unicodedata

from hypothesis import assume, given, strategies as st

from kremy import Main
from kremy.testing import Runner
from fuzzing.apps import CALLS, tool
from fuzzing.lines import tool_lines
from fuzzing.oracles import split_fix_line


RUNNER = Runner(Main(tool), program = "app")
#* The long flags a letter can be dropped from, and still be the closest name to what was typed.
LONG_NAMES = ("name", "level", "tags", "ratio", "verbose")


def _long_flag(unit: list[str]) -> str:
    """A unit's long flag's name (`--name v`, `--name=v`: `name`), or `""`: a positional is none, whatever its text."""
    head = unit[0].partition("=")[0]
    return head[2:] if head.startswith("--") else ""


def _misspelled(units: list[list[str]], data: st.DataObject) -> list[list[str]]:
    """A long flag with a letter dropped from inside its name (`--name` as `--nme`), its value kept as typed."""
    places = [index for index, unit in enumerate(units) if _long_flag(unit) in LONG_NAMES]
    assume(places)
    at = data.draw(st.sampled_from(places))
    head, equals, value = units[at][0].partition("=")
    name = head.removeprefix("--")
    dropped = data.draw(st.integers(min_value = 1, max_value = len(name) - 2))
    word = f"--{name[:dropped]}{name[dropped + 1:]}{equals}{value}"
    return [*units[:at], [word, *units[at][1:]], *units[at + 1:]]


def _one_dash(units: list[list[str]], data: st.DataObject) -> list[list[str]]:
    """A long flag typed with one dash (`-name v`, `-name=v`)."""
    places = [index for index, unit in enumerate(units) if _long_flag(unit) in LONG_NAMES]
    assume(places)
    at = data.draw(st.sampled_from(places))
    return [*units[:at], [units[at][0][1:], *units[at][1:]], *units[at + 1:]]


def _bundled(units: list[list[str]], data: st.DataObject) -> list[list[str]]:
    """`-q` and `-n` typed as one bundle, the number glued (`-qn5`), after `=` (`-qn=5`), or apart (`-qn 5`)."""
    switch = [index for index, unit in enumerate(units) if unit == ["-q"]]
    number = [index for index, unit in enumerate(units) if unit[0].startswith("-n")]
    assume(switch and number)
    unit = units[number[0]]
    value = unit[1] if len(unit) == 2 else unit[0][2:].removeprefix("=")
    spellings = [[f"-qn={value}"], ["-qn", value]]
    if value.isdigit():
        spellings.append([f"-qn{value}"])
    bundle = data.draw(st.sampled_from(spellings))
    kept = [unit for index, unit in enumerate(units) if index != switch[0]]
    at = kept.index(unit)
    return [*kept[:at], bundle, *kept[at + 1:]]


@pytest.mark.fuzz
@given(
    line = tool_lines(secrets = False),
    mistake = st.sampled_from([_misspelled, _one_dash, _bundled]),
    data = st.data(),
    )
def test_a_line_one_mistake_away_is_fixed_to_the_line_meant(
    line: tuple[list[list[str]], dict[str, object]],
    mistake: Callable[[list[list[str]], st.DataObject], list[list[str]]],
    data: st.DataObject,
    ) -> None:
    units, expected = line
    wrong = [word for unit in mistake(units, data) for word in unit]
    #* No Windows shell can type a line separator in a word (nor kremy's own marker, U+E000, which it escapes as one):
    #* its fix shows it as a placeholder, to be replaced by hand.
    escaped = [char for char in "".join(wrong) if unicodedata.category(char) in ("Zl", "Zp") or char == "\ue000"]
    assume(sys.platform != "win32" or not escaped)
    result = RUNNER.invoke(wrong)
    fixes = [line.removeprefix("write: ") for line in result.stderr.splitlines() if line.startswith("write: ")]
    assert result.exit_code == 2 and len(fixes) == 1, f"{wrong!r} got no fix:\n{result.stderr}"
    fixed = split_fix_line(fixes[0])[1:]
    CALLS.clear()
    rerun = RUNNER.invoke(fixed)
    assert (rerun.exit_code, CALLS) == (0, [("tool", expected)]), f"{wrong!r} was fixed as {fixed!r}:\n{rerun.output}"


def test_a_positional_with_a_flag_s_name_is_no_flag_to_make_a_mistake_in() -> None:
    #* A target typed `verbose` is the positional, never `--verbose` to misspell or give one dash.
    assert [_long_flag(unit) for unit in (["verbose"], ["--verbose"], ["--name=x"], ["--name", "x"])] == [
        "", "verbose", "name", "name",
        ]
