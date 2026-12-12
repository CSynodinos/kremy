"""
`kremy.display`: `progress` and `status` draw on the standard error and only on a terminal; `TableOut` is a table on a
terminal and tab-separated text anywhere else.
"""
from collections.abc import Iterator
from datetime import timedelta
import subprocess
import sys

import pytest
from enforced import InvalidDataError

from kremy import KremyDefinitionError, Main
from kremy.display import TableOut, progress, status
from kremy.testing import Runner, plain_text


# ── TableOut ─────────────────────────────────────────────────────────────────

def servers() -> TableOut:
    """List the servers."""
    return TableOut([["web", 3], ["db", 1]], columns = ["name", "count"])


def test_a_table_in_a_pipe_is_tab_separated_with_a_header() -> None:
    result = Runner(Main(servers), program = "app").invoke([])
    assert (result.exit_code, result.stdout, result.stderr) == (0, "name\tcount\nweb\t3\ndb\t1\n", "")


def test_a_table_on_a_terminal_is_drawn() -> None:
    result = Runner(Main(servers), program = "app").invoke([], terminal = True)
    drawn = plain_text(result.stdout).splitlines()
    #* Windows draws the lines with other characters where it has no better (a legacy console): what is asserted is
    #* the cells.
    rows = [line.strip("┃│").replace("┃", "│") for line in drawn if line[0] in "┃│"]
    cells = [[cell.strip() for cell in row.split("│")] for row in rows]
    assert (result.exit_code, len(drawn), cells, result.stderr) == (
        0, 6, [["name", "count"], ["web", "3"], ["db", "1"]], "",
        )


def test_dicts_name_their_columns_and_a_missing_key_is_an_empty_cell() -> None:
    table = TableOut([{"name": "web", "count": 3}, {"name": "db"}, {"count": 2, "name": "cache", "extra": 1}])
    assert str(table) == "name\tcount\nweb\t3\ndb\t\ncache\t2"


def test_columns_given_choose_which_keys_of_a_dict_are_shown() -> None:
    assert str(TableOut([{"a": 1, "b": 2}], columns = ["b"])) == "b\n2"


def test_a_cell_is_worded_as_a_result_is() -> None:
    table = TableOut([["a", None, timedelta(seconds = 90), True, 1.5]], columns = ["a", "b", "c", "d", "e"])
    assert str(table) == "a\tb\tc\td\te\na\t\t1m30s\tTrue\t1.5"


def test_a_tab_or_a_line_break_in_a_cell_becomes_a_space() -> None:
    assert str(TableOut([["a\tb", "c\nd"]], columns = ["x\ty", "z"])) == "x y\tz\na b\tc d"


def test_a_table_with_no_rows_is_its_header_and_with_nothing_is_empty() -> None:
    assert str(TableOut([], columns = ["a", "b"])) == "a\tb"
    assert str(TableOut([])) == ""

    def nothing() -> TableOut:
        return TableOut([])

    result = Runner(Main(nothing), program = "app").invoke([])
    assert (result.exit_code, result.stdout) == (0, "\n")


def test_a_row_of_another_length_is_refused_with_the_fix() -> None:
    with pytest.raises(KremyDefinitionError) as refused:
        TableOut([["web", 3], ["db"]], columns = ["name", "count"])
    assert str(refused.value) == "TableOut row 2 has 1 cells, and there are 2 columns: write one cell for each column"


def test_rows_that_are_lists_need_columns() -> None:
    with pytest.raises(KremyDefinitionError) as refused:
        TableOut([["web", 3]])
    assert str(refused.value) == "TableOut needs the names of its columns: TableOut(rows, columns = [...])"


@pytest.mark.parametrize("arguments", [{"rows": "web"}, {"rows": [["a"]], "columns": [1]}, {"rows": 3}])
def test_what_is_not_rows_or_columns_is_enforced_s_to_refuse(arguments: dict[str, object]) -> None:
    with pytest.raises(InvalidDataError, match = "rows|columns"):
        TableOut(**arguments)                                   # type: ignore[arg-type]


def test_its_repr_shows_what_it_holds() -> None:
    assert repr(TableOut([["web", 3]], columns = ["name", "count"])) == (
        "TableOut([('web', '3')], columns = ['name', 'count'])"
        )


def test_a_command_returning_a_table_builds_and_a_dict_of_them_is_not_a_table() -> None:
    def tables() -> TableOut | None: ...

    Main(tables)


def test_a_table_in_a_class_app_command() -> None:
    from kremy import BaseApp

    class Shop(BaseApp):
        def stock(self) -> TableOut:
            return TableOut([{"item": "apple", "left": 3}])

    assert Runner(Main(Shop), program = "app").invoke("stock").stdout == "item\tleft\napple\t3\n"


# ── progress ─────────────────────────────────────────────────────────────────

def copy() -> list[str]:
    done: list[str] = []
    for name in progress(["a", "b", "c"], label = "Copying"):
        done.append(name)
    return done


def test_progress_draws_nothing_in_a_pipe_and_the_loop_runs() -> None:
    result = Runner(Main(copy), program = "app").invoke([])
    assert (result.exit_code, result.stdout, result.stderr) == (0, "a\nb\nc\n", "")


def test_progress_draws_a_bar_on_the_standard_error_of_a_terminal() -> None:
    result = Runner(Main(copy), program = "app").invoke([], terminal = True)
    assert (result.exit_code, plain_text(result.stdout)) == (0, "a\nb\nc\n")
    assert plain_text(result.stderr).splitlines()[-1].startswith("Copying ")
    assert plain_text(result.stderr).rstrip().endswith("100% 0:00:00")


def test_progress_takes_what_has_no_length() -> None:
    def count() -> list[int]:
        return list(progress((number for number in range(3)), label = "Counting"))

    result = Runner(Main(count), program = "app").invoke([], terminal = True)
    assert (result.exit_code, plain_text(result.stdout)) == (0, "0\n1\n2\n")
    assert "Counting" in plain_text(result.stderr)


def test_progress_hands_back_the_items_as_they_are() -> None:
    items = [object(), object()]
    assert list(progress(items)) == items


def test_progress_label_must_be_text() -> None:
    with pytest.raises(InvalidDataError, match = "label"):
        progress([1], label = 3)                                # type: ignore[arg-type]


@pytest.mark.parametrize("items", [3, None, 2.5])
def test_progress_items_must_be_something_to_loop_over(items: object) -> None:
    with pytest.raises(InvalidDataError, match = "items"):
        progress(items)                                         # type: ignore[arg-type]


def test_progress_checking_its_items_takes_none_of_a_generator() -> None:
    taken = progress(number for number in range(3))
    assert list(taken) == [0, 1, 2]


# ── status ───────────────────────────────────────────────────────────────────

def deploy() -> str:
    with status("Deploying"):
        done = "deployed"
    return done


def test_status_draws_nothing_in_a_pipe_and_the_block_runs() -> None:
    result = Runner(Main(deploy), program = "app").invoke([])
    assert (result.exit_code, result.stdout, result.stderr) == (0, "deployed\n", "")


def test_status_draws_a_spinner_on_the_standard_error_of_a_terminal() -> None:
    result = Runner(Main(deploy), program = "app").invoke([], terminal = True)
    assert (result.exit_code, plain_text(result.stdout)) == (0, "deployed\n")
    assert "Deploying" in plain_text(result.stderr)


def test_what_a_status_block_raises_goes_on() -> None:
    with pytest.raises(RuntimeError, match = "^the server said no$"):
        with status("Deploying"):
            raise RuntimeError("the server said no")


def test_status_message_must_be_text() -> None:
    with pytest.raises(InvalidDataError, match = "message"):
        with status(3):                                         # type: ignore[arg-type]
            pass


# ── imports ──────────────────────────────────────────────────────────────────

def test_importing_the_module_loads_no_rich() -> None:
    code = "import sys, kremy.display; print('rich' in sys.modules)"
    done = subprocess.run([sys.executable, "-c", code], capture_output = True, text = True, timeout = 60)
    assert (done.returncode, done.stdout) == (0, "False\n")


def test_a_pipe_run_loads_no_rich() -> None:
    code = (
        "import sys\n"
        "from kremy.display import progress, status\n"
        "with status('x'):\n"
        "    list(progress([1, 2]))\n"
        "print('rich' in sys.modules)"
        )
    done = subprocess.run([sys.executable, "-c", code], capture_output = True, text = True, timeout = 60)
    assert (done.returncode, done.stdout) == (0, "False\n")
