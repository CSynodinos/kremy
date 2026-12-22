"""
A line one mistake away from a valid one gets a fix, and the fix is that valid line: from a line that runs
(`fuzzing.lines`), one mistake (a flag misspelled, a long flag typed with one dash, a switch and a value flag bundled
with the value glued, after `=`, or apart; a positional's word in brackets typed without them, with an empty item, or
split by the shell at a space), and the `write:` line it gets must call the function with exactly what the valid line
did. A fix that is missing, drops a word or loses a value fails here, where a fix that merely reads clean would pass.
"""
import pytest

pytest.importorskip("hypothesis")

from collections.abc import Callable
import sys
import unicodedata

from hypothesis import assume, given, strategies as st

from kremy import Main
from kremy._scan import looks_like_flag
from kremy.testing import Runner
from fuzzing.apps import CALLS, lists, tool
from fuzzing.lines import lists_lines, tool_lines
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


LISTS_RUNNER = Runner(Main(lists), program = "app")


def _bracketed_at(units: list[list[str]]) -> list[tuple[int, int, str]]:
    """Where the words in brackets are: (the unit, its word, what comes before the brackets in it: `--names=` or nothing)."""
    found: list[tuple[int, int, str]] = []
    for at, unit in enumerate(units):
        for index, word in enumerate(unit):
            head = word.partition("=")[0] + "=" if word.startswith("--") and "=" in word else ""
            if word[len(head):].startswith("[") and word.endswith("]"):
                found.append((at, index, head))
    assume(found)                                       # each mistyped already
    return found


def _rewritten(units: list[list[str]], at: int, index: int, word: str) -> list[list[str]]:
    """The units with one word replaced."""
    unit = [*units[at][:index], word, *units[at][index + 1:]]
    return [*units[:at], unit, *units[at + 1:]]


def _without_brackets(units: list[list[str]], data: st.DataObject) -> list[list[str]]:
    """A word in brackets typed without them (`[1,2]` as `1,2`), where that still reads as a value."""
    at, index, head = data.draw(st.sampled_from(_bracketed_at(units)))
    word = units[at][index]
    bare = word[len(head) + 1:-1]
    assume(head or not looks_like_flag(bare))
    return _rewritten(units, at, index, f"{head}{bare}")


def _empty_item(units: list[list[str]], data: st.DataObject) -> list[list[str]]:
    """A comma too many in a word in brackets: at its start, its end, or after another (`[1,2]` as `[1,,2]`)."""
    at, index, head = data.draw(st.sampled_from(_bracketed_at(units)))
    word = units[at][index]
    places = [len(head) + 1, len(word) - 1, *(place + 1 for place, char in enumerate(word) if char == ",")]
    place = data.draw(st.sampled_from(places))
    return _rewritten(units, at, index, f"{word[:place]},{word[place:]}")


def _split_by_the_shell(units: list[list[str]], data: st.DataObject) -> list[list[str]]:
    """A word in brackets typed unquoted, its space after a comma splitting it in two (`[1, 2]` as `[1,` and `2]`)."""
    at, index, _ = data.draw(st.sampled_from(_bracketed_at(units)))
    word = units[at][index]
    places = [place for place in range(len(word) - 1) if word[place:place + 2] == ", "]
    assume(places)
    place = data.draw(st.sampled_from(places))
    first, second = word[:place + 1], word[place + 2:]
    assume(not looks_like_flag(second))
    return [*units[:at], [*units[at][:index], first, second, *units[at][index + 1:]], *units[at + 1:]]


@pytest.mark.fuzz
@given(
    line = lists_lines(),
    mistakes = st.one_of(
        st.lists(st.sampled_from([_without_brackets, _empty_item]), min_size = 1, max_size = 3),
        st.just([_split_by_the_shell]),
        ),
    data = st.data(),
    )
def test_a_word_in_brackets_mistyped_is_fixed_to_the_line_meant(
    line: tuple[list[list[str]], dict[str, object]],
    mistakes: list[Callable[[list[list[str]], st.DataObject], list[list[str]]]],
    data: st.DataObject,
    ) -> None:
    #* Several mistakes of the values (no brackets, an empty item), in one word or in several, share one fix.
    units, expected = line
    for mistake in mistakes:
        units = mistake(units, data)
    wrong = [word for unit in units for word in unit]
    escaped = [char for char in "".join(wrong) if unicodedata.category(char) in ("Zl", "Zp") or char == "\ue000"]
    assume(sys.platform != "win32" or not escaped)
    result = LISTS_RUNNER.invoke(wrong)
    fixes = [line.removeprefix("write: ") for line in result.stderr.splitlines() if line.startswith("write: ")]
    assert result.exit_code == 2 and len(fixes) == 1, f"{wrong!r} got no fix:\n{result.stderr}"
    fixed = split_fix_line(fixes[0])[1:]
    CALLS.clear()
    rerun = LISTS_RUNNER.invoke(fixed)
    assert (rerun.exit_code, CALLS) == (0, [("lists", expected)]), f"{wrong!r} was fixed as {fixed!r}:\n{rerun.output}"
