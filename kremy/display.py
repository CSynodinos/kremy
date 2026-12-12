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
from ._spec import KremyDefinitionError
from collections.abc import Generator, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from enforced import validate
import sys


__all__ = ["TableOut", "progress", "status"]


type _Row = Mapping[str, object] | Sequence[object]


def _stream_is_a_terminal(stream: object) -> bool:
    """Whether the stream is a terminal: one that can't say (a replacement of `sys.stderr`) is not."""
    isatty = getattr(stream, "isatty", None)
    return bool(callable(isatty) and isatty())


@validate
def progress[T](items: Iterable[T], label: str = "") -> Iterator[T]:
    """
    The items of an iterable as they are taken, with a progress bar drawn on the standard error when that is a terminal
    (the bar knows the total when the iterable has a length).

        >>> for name in progress(["a", "b", "c"], label = "Copying"):
        ...     pass

    Args:
        items (Iterable[T]): What to loop over.
        label (str): Written beside the bar.

    Raises:
        InvalidDataError: Items that can't be looped over, or a label that isn't text, checked by enforced where this is
            called.
    """
    if _stream_is_a_terminal(sys.stderr):
        from rich.console import Console
        from rich.progress import track
        return iter(
            track(items, description = label, console = Console(stderr = True))
            )
    else:
        return iter(items)


@contextmanager
@validate
def status(message: str) -> Generator[None]:
    """
    A spinner beside a message on the standard error while a block runs, when that is a terminal; nothing is drawn
    in a pipe or a log.

        >>> with status("Deploying..."):
        ...     pass

    Args:
        message (str): What is being waited for.

    Raises:
        InvalidDataError: A message that isn't text, checked by enforced where this is called.
    """
    if not _stream_is_a_terminal(sys.stderr):
        yield
        return
    else:
        from rich.console import Console
        with Console(stderr = True).status(message):
            yield


class TableOut:
    """
    A table as a command's result. Rows are lists of cells, or dicts (the columns then default to the first row's keys,
    and a cell a row lacks is empty); `columns` names them.

        >>> def servers() -> TableOut:
        ...     return TableOut([["web", 3], ["db", 1]], columns = ["name", "count"])

    On a terminal a table is drawn; anywhere else it is a header and a line a row, cells separated by tabs (a tab or a
    new line inside a cell becomes a space). A cell prints as a result does: `None` empty, a duration as `1m30s`.

    Args:
        rows (list[Mapping[str, object] | Sequence[object]] | tuple[...]): The rows.
        columns (Sequence[str] | None): The column names; needed unless the rows are dicts.

    Raises:
        KremyDefinitionError: A row with more or fewer cells than there are columns, or no columns to name them.
    """
    __slots__ = ("_columns", "_rows")

    @validate(deep = True, convert = False)
    def __init__(self, rows: list[_Row] | tuple[_Row, ...], columns: Sequence[str] | None = None) -> None:
        if columns is None:
            first = rows[0] if rows else None
            if first is not None and not isinstance(first, Mapping):
                raise KremyDefinitionError("TableOut needs the names of its columns: TableOut(rows, columns = [...])")
            columns = list(first) if first is not None else []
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
            made.append(tuple(_one_line(_cell(cell)) for cell in cells))
        self._columns: tuple[str, ...] = tuple(_one_line(name) for name in names)
        self._rows: tuple[tuple[str, ...], ...] = tuple(made)
        return

    def __str__(self) -> str:
        lines = ["\t".join(self._columns)]
        lines.extend("\t".join(row) for row in self._rows)
        return "\n".join(lines) if self._columns else ""

    def __repr__(self) -> str:
        return f"TableOut({list(self._rows)!r}, columns = {list(self._columns)!r})"

    def __kremy_print__(self) -> None:
        """Print it as a result: a table on a terminal, tab-separated text anywhere else."""
        if _stream_is_a_terminal(sys.stdout):
            self._printer()
        else:
            print(str(self), flush = True)
        return

    def _printer(self) -> None:
        from rich.console import Console
        from rich.table import Table

        table = Table(*self._columns)
        for row in self._rows:
            table.add_row(*row)
        Console().print(table)

        return


def _cell(value: object) -> str:
    """A cell as the text of a result: `None` is empty, what kremy words (a duration, a date) as it words it."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value

    from ._printing.returns import WORDED
    from ._printing.wording import value_wording_maker
    return value_wording_maker(value) if isinstance(value, WORDED) else str(value)


def _one_line(text: str) -> str:
    """A cell on one line, free of the tab that separates cells and of line breaks."""
    return " ".join(text.replace("\t", " ").splitlines())
