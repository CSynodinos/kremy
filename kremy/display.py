"""
Tools for showing work to the person at the terminal: `progress` over a loop, `status` for a wait, and `TableOut`, a
table a command returns.

`progress` and `status` draw on the standard error, so what a command prints stays data, and only when that is a
terminal: in a pipe or a log they draw nothing and the work goes on. A `TableOut` is a table on a terminal and one
line of tab-separated cells a row, with a header, anywhere else (`cut` and `awk` read it).

rich draws all three and is imported when one is used, never by importing this module.

    >>> from kremy.display import TableOut, progress, status
    >>> def servers() -> TableOut:
    ...     return TableOut([["web", 3], ["db", 1]], columns = ["name", "count"])
"""
from ._main_flags.log import any_run_has_a_log, log_kremy_note
from ._spec import KremyDefinitionError, describe_object
from collections.abc import Generator, Iterable, Iterator, Mapping
from contextlib import contextmanager
from enforced import validate
from types import GeneratorType
from typing import Any, cast
import sys
import threading


__all__ = ["TableOut", "progress", "status"]


type _Row = Mapping[str, object] | list[object] | tuple[object, ...]


def _stream_is_a_terminal(stream: object) -> bool:
    """Whether the stream is a terminal: one that can't say (a replacement of `sys.stderr`) is not."""
    isatty = getattr(stream, "isatty", None)
    return bool(callable(isatty) and isatty())


#* One console on the standard error for everything drawn there, so a `status` inside a `progress` loop nest as rich
#* nests live displays on one console; it is made by the first and dropped when the last is done.
_SHARED_CONSOLE_LOCK = threading.Lock()
_shared_stderr_console: Any = None
_shared_console_user_count = 0


def _take_shared_stderr_console() -> Any:
    """The stderr console every live display shares; give it back with `_give_back_shared_stderr_console`."""
    global _shared_stderr_console, _shared_console_user_count
    with _SHARED_CONSOLE_LOCK:
        if _shared_stderr_console is None:
            from rich.console import Console
            _shared_stderr_console = Console(stderr = True)
        _shared_console_user_count += 1
        return _shared_stderr_console


def _give_back_shared_stderr_console() -> None:
    global _shared_stderr_console, _shared_console_user_count
    with _SHARED_CONSOLE_LOCK:
        _shared_console_user_count -= 1
        if _shared_console_user_count == 0:
            _shared_stderr_console = None
    return


class _ProgressIterator[T]:
    """
    The items of an iterable, with a progress bar drawn while they are taken (`draw`), and a line in the run's log when
    they start and when they stop. The bar starts at the first item, advances as each is finished, and stops (left as
    it is) when the items run out, when `close` is called, or when it is dropped, so a loop left early doesn't leave the
    bar drawing. rich is not asked to take over what the command prints.
    """

    def __init__(self, items: Iterable[T], label: str, draw: bool) -> None:
        self._closed = False                                # first, so that `__del__` is safe if the rest raises
        self._close_lock = threading.Lock()
        self._bar: Any = None
        self._task: Any = None
        self._started = False
        self._taken = 0
        self._ran_out = False
        self._draw = draw
        self._label = label
        self._items = iter(items)
        self._total = len(items) if hasattr(items, "__len__") else None      # pyright: ignore[reportArgumentType]

    def __iter__(self) -> "_ProgressIterator[T]":
        return self

    def __next__(self) -> T:
        if self._closed:
            raise StopIteration
        if not self._started:
            self._started = True
            log_kremy_note(f"{self._label_or_default()}: started")
            if self._draw:
                self._start_drawing_the_bar()
        elif self._bar is not None:
            self._bar.advance(self._task)
        try:
            item = next(self._items)
        except StopIteration:
            self._ran_out = True
            self.close()
            raise
        except BaseException:
            self.close()
            raise
        self._taken += 1
        return item

    def _start_drawing_the_bar(self) -> None:
        from rich.markup import escape
        from rich.progress import Progress
        console = _take_shared_stderr_console()
        try:
            bar = Progress(console = console, redirect_stdout = False, redirect_stderr = False)
            #* The bar reads its label as rich's markup: escaped, `[web]` is shown as it is, and `[/x]` is no closing tag.
            self._task = bar.add_task(escape(self._label), total = self._total)
        except BaseException:
            _give_back_shared_stderr_console()                        # no bar was made to give it back at `close`
            raise
        self._bar = bar
        self._bar.start()
        return

    def close(self) -> None:
        """Stop drawing: the bar stays as it is. Done once, however often it is called."""
        with self._close_lock:                              # once, even when two threads close it together
            if self._closed:
                return
            self._closed = True
        if self._started:
            counted = f"{self._taken} of {self._total}" if self._total is not None else str(self._taken)
            log_kremy_note(f"{self._label_or_default()}: {'done' if self._ran_out else 'stopped'}, {counted}")
        if self._bar is not None:
            self._bar.stop()
            _give_back_shared_stderr_console()
        return

    def _label_or_default(self) -> str:
        return self._label or "progress"

    def __del__(self) -> None:
        self.close()


@validate
def progress[T](items: Iterable[T], label: str = "") -> Iterator[T]:
    """
    The items of an iterable as they are taken, with a progress bar drawn on the standard error when that is a terminal
    (the bar knows the total when the iterable has a length). What the loop prints goes where it always went.

        >>> for name in progress(["a", "b", "c"], label = "Copying"):
        ...     pass

    Args:
        items (Iterable[T]): What to loop over.
        label (str): Written beside the bar.

    Raises:
        InvalidDataError: Items that can't be looped over, or a label that isn't text, checked by enforced where this is
            called.
    """
    draw = _stream_is_a_terminal(sys.stderr)
    if draw or any_run_has_a_log():
        return _ProgressIterator(items, label, draw)
    else:
        return iter(items)


@contextmanager
@validate
def status(message: str) -> Generator[None]:
    """
    A spinner beside a message on the standard error while a block runs, when that is a terminal; nothing is drawn
    in a pipe or a log. What the block prints goes where it always went. With a run's `--log`, the log has a line when
    it starts and one when it ends (`done`, or `stopped by` the error that left it).

        >>> with status("Deploying..."):
        ...     pass

    Args:
        message (str): What is being waited for.

    Raises:
        InvalidDataError: A message that isn't text, checked by enforced where this is called.
    """
    log_kremy_note(f"{message}: started")
    try:
        if not _stream_is_a_terminal(sys.stderr):
            yield
        else:
            from rich.live import Live
            from rich.spinner import Spinner
            from rich.text import Text

            console = _take_shared_stderr_console()
            try:
                with Live(
                    Spinner("dots", text = Text(message)),
                    console = console,
                    transient = True,
                    redirect_stdout = False,
                    redirect_stderr = False,
                    ):
                    yield
            finally:
                _give_back_shared_stderr_console()
    except BaseException as error:
        log_kremy_note(f"{message}: stopped by {type(error).__name__}")
        raise
    log_kremy_note(f"{message}: done")
    return


class TableOut:
    """
    A table as a command's result. Rows are lists of cells, or dicts (the columns then default to every key the rows
    have, in the order they first appear, and a cell a row lacks is empty); `columns` names them.

        >>> def servers() -> TableOut:
        ...     return TableOut([["web", 3], ["db", 1]], columns = ["name", "count"])

    On a terminal a table is drawn; anywhere else it is a header and a line a row, cells separated by tabs (a tab or a
    new line inside a cell becomes a space). A cell prints as a result does: `None` empty, a duration as `1m30s`, and
    text as it is, even with `[brackets]`. One table is the whole result: a list or a generator of them is refused.

    Args:
        rows (list[Mapping[str, object] | list[object] | tuple[object, ...]] | tuple[...]): The rows.
        columns (list[str] | tuple[str, ...] | None): The column names; needed unless the rows are dicts.

    Raises:
        KremyDefinitionError: A row with more or fewer cells than there are columns, no columns to name list rows, a
            column that is the key of no row, or a cell that has no text of its own (a list, an object printed as its
            repr), each with the fix.
    """
    __slots__ = ("_columns", "_rows")

    @validate(deep = True, convert = False)
    def __init__(
        self,
        rows: list[_Row] | tuple[_Row, ...],
        columns: list[str] | tuple[str, ...] | None = None,
        ) -> None:
        keys = list(dict.fromkeys(key for row in rows if isinstance(row, Mapping) for key in row))
        if columns is None:
            if any(not isinstance(row, Mapping) for row in rows):
                raise KremyDefinitionError("TableOut needs the names of its columns: TableOut(rows, columns = [...])")
            columns = keys
        elif keys and (unknown := [name for name in columns if name not in keys]):
            raise KremyDefinitionError(
                f'TableOut column "{unknown[0]}" is the key of no row (the rows have {", ".join(keys)}): '
                "write the name of a key"
                )
        names = tuple(columns)
        made: list[tuple[str, ...]] = []
        for number, row in enumerate(rows, start = 1):
            if isinstance(row, Mapping):
                cells = [row.get(name) for name in names]
            elif len(row) != len(names):
                raise KremyDefinitionError(
                    f"TableOut row {number} has {len(row)} cells, and there are {len(names)} columns: "
                    "write one cell for each column"
                    )
            else:
                cells = list(row)
            made.append(tuple(_text_on_one_line(_cell_text(cell, number, name)) for cell, name in zip(cells, names)))
        self._columns: tuple[str, ...] = tuple(_text_on_one_line(name) for name in names)
        self._rows: tuple[tuple[str, ...], ...] = tuple(made)
        return

    def __str__(self) -> str:
        lines = ["\t".join(self._columns)]
        lines.extend("\t".join(row) for row in self._rows)
        return "\n".join(lines) if self._columns else ""

    def __repr__(self) -> str:
        return f"TableOut({list(self._rows)!r}, columns = {list(self._columns)!r})"

    def __kremy_print__(self) -> None:
        """
        Print it as a result: a table on a terminal, tab-separated text anywhere else, nothing for no columns. A result
        is data: never logged.
        """
        if not self._columns:
            return
        if _stream_is_a_terminal(sys.stdout):
            self._printer()
        else:
            print(str(self), flush = True)
        return

    def _printer(self) -> None:
        from rich.console import Console
        from rich.table import Table
        from rich.text import Text

        #* `Text`, so a cell with `[brackets]` is shown as it is and never read as rich's markup.
        table = Table()
        for name in self._columns:
            table.add_column(Text(name))
        for row in self._rows:
            table.add_row(*(Text(cell) for cell in row))
        Console().print(table)
        return


_COLLECTIONS = (list, tuple, set, frozenset, dict, GeneratorType)
def _cell_text(value: object, row: int, column: str) -> str:
    """
    A cell as the text of a result: `None` is empty, what kremy words (a duration, a date) as it words it. A collection,
    or an object whose text would be its repr, is refused as a result is, naming where it is.
    """
    if value is None:
        return ""
    if isinstance(value, str):
        return str(value)                               # a SecretStr's is its mask, as when it is printed

    from ._printing.returns import is_worded
    from ._printing.result_lines import value_wording_maker
    if is_worded(type(value)):
        return value_wording_maker(value)
    is_table = hasattr(type(value), "__kremy_print__")
    is_collection = isinstance(value, _COLLECTIONS)
    if is_collection or is_table or type(value).__str__ is object.__str__:
        raise KremyDefinitionError(
            f'TableOut row {row}, column "{column}" holds {describe_object(cast(object, value))}, '
            "which has no one text: write it as text first (a str, or a join of its items)"
            )

    return str(value)


def _text_on_one_line(text: str) -> str:
    """A cell on one line, free of the tab that separates cells and of line breaks."""
    return " ".join(text.replace("\t", " ").splitlines())
