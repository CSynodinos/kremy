"""
`kremy._help.type_wording`: a type and a default as the user meets them, and nothing Python in any help.
"""
from collections.abc import Callable
from datetime import date, datetime, timedelta
from enum import Enum
from pathlib import Path
from typing import Annotated, Any, Literal, Optional

import pytest
from enforced import Check, Transform, TypeModel, validate_record
from enforced.data_types import Email, Percentage, Port, PositiveInt, SecretStr
import enforced.data_types as dt

from kremy._help import default_wording, type_wording
from kremy._spec import REQUIRED, UNANNOTATED
from kremy._printing.result_lines import duration_wording
from cases.help_cases import display


class Colour(Enum):
    RED = "red"
    BLUE = "blue"


class Seconds(Transform[int, int]):
    @classmethod
    def transform(cls, raw: int) -> int:
        return raw * 1000


class Plain:
    """A class with no __str__ of its own: its repr would leak."""


type Region = Literal["eu", "us"]


@pytest.mark.parametrize(
    ("annotation", "wording", "short"),
    [
        (str, "text", "text"),
        (UNANNOTATED, "text", "text"),
        (Any, "text", "text"),
        (int, "int", "int"),
        (float, "number", "number"),
        (bool, "True | False | yes | no", "True|False|yes|no"),
        (Path, "a path", "path"),
        (Port, "a port (1-65535)", "port"),
        (timedelta, "a duration (30s, 5m, 1h30m)", "duration"),
        (date, "a date (2026-10-17)", "date"),
        (datetime, "a date and time (2026-10-17T09:30)", "datetime"),
        (SecretStr, "secret text", "secret"),
        (Literal["json", "toml", "yaml"], "json | toml | yaml", "json|toml|yaml"),
        (Colour, "red | blue", "red|blue"),
        (Region, "eu | us", "eu|us"),
        #* what wraps a type is the type, to the user
        (int | None, "int", "int"),
        (Optional[Port], "a port (1-65535)", "port"),
        (Annotated[int, "a note"], "int", "int"),
        (int | float, "int | number", "int|number"),
        (list[int], "int", "int"),
        (set[Colour], "red | blue", "red|blue"),
        (tuple[float, ...], "number", "number"),
        (Optional[list[str]], "text", "text"),
        (list, "text", "text"),
        #* a class it doesn't know: its name, never its module
        (Seconds, "Seconds[int]", "Seconds[int]"),
        (Plain, "Plain", "Plain"),
        ],
    )
def test_type_wording(annotation: object, wording: str, short: str) -> None:
    assert (type_wording(annotation), type_wording(annotation, short = True)) == (wording, short)


@pytest.mark.parametrize(
    ("annotation", "default", "wording"),
    [
        (int, 1, "1"),
        (int, 0, "0"),
        #* a TypeModel's str() is its repr: written by its base type
        (Port, Port(8080), "8080"),
        (float, 0.5, "0.5"),
        (str, "eu", "eu"),
        (Path, Path("out/report.txt"), "out/report.txt"),
        (Colour, Colour.BLUE, "blue"),
        (Literal["json", "toml"], "toml", "toml"),
        (timedelta, timedelta(minutes = 5), "5m"),
        (date, date(2026, 10, 17), "2026-10-17"),
        (datetime, datetime(2026, 10, 17, 9, 30), "2026-10-17T09:30:00"),
        (list[str], ["a", "b"], "a, b"),
        (set[str], {"b", "a"}, "a, b"),
        (tuple[int, ...], (1, 2), "1, 2"),
        (list[bool], [True, False], "True, False"),
        #* nothing to show
        (int, REQUIRED, ""),
        (int | None, None, ""),
        #* False is a value: only a switch's row leaves it out (below)
        (bool, False, "False"),
        (UNANNOTATED, False, "False"),
        (str, "", ""),
        (list[str], [], ""),
        (SecretStr, SecretStr("hunter2"), ""),
        (Optional[SecretStr], None, ""),
        (Any, Plain(), ""),
        ],
    )
def test_default_wording(annotation: object, default: object, wording: str) -> None:
    assert default_wording(annotation, default) == wording


@pytest.mark.parametrize(
    ("duration", "wording"),
    [
        (timedelta(0), "0s"),
        (timedelta(seconds = 30), "30s"),
        (timedelta(seconds = 90), "1m30s"),
        (timedelta(hours = 1, minutes = 30), "1h30m"),
        (timedelta(days = 1, hours = 2, seconds = 15), "1d2h15s"),
        (timedelta(milliseconds = 1500), "1.5s"),
        (timedelta(microseconds = 500), "0.0005s"),
        (timedelta(days = 7), "7d"),
        (timedelta(minutes = -5), "-5m"),
        ],
    )
def test_a_duration_default_is_written_as_enforced_reads_it(duration: timedelta, wording: str) -> None:
    assert duration_wording(duration) == wording
    #* the help can't show a default the user couldn't type back
    def command(d: timedelta) -> None: ...

    (read,), _ = validate_record({"object_name": command, "record": {"d": timedelta}, "args": [wording], "kwargs": {}, "coerce": True})
    assert read == duration


def _every_kind(
    plain: str,
    unannotated,
    /,
    when: date = date(2026, 1, 2),
    *extra: Path,
    port: Port = Port(8080),
    secret: SecretStr = SecretStr("hunter2"),
    maybe_secret: Optional[SecretStr] = None,
    colour: Colour = Colour.RED,
    colours: set[Colour] = {Colour.RED, Colour.BLUE},
    region: Region = "eu",
    note: Annotated[str, "kept for the code"] = "x",
    wait: timedelta = timedelta(seconds = 90),
    at: datetime = datetime(2026, 1, 2, 3, 4),
    out: Path = Path("/tmp/out"),
    seconds: Seconds | None = None,
    thing: Any = Plain(),
    numbers: tuple[float, ...] = (0.5, 1.0),
    maybe: int | None = None,
    flags: list[bool] = [True],
    required_list: list[int],
    ) -> None:
    """
    Every kind of parameter.

    Args:
        plain: Text.
    """


_LEAKS = (
    "<class", " at 0x", "enforced", "typing", "datetime.", "timedelta(", "pathlib", "PosixPath", "kremy", "test_help",
    ".py", "Literal", "Optional", "Annotated", "NoneType", "None", "SecretStr", "hunter2", "*****", "REQUIRED",
    "UNANNOTATED", "Colour.", "Plain", "__", "Any", "Port(",
    )


@pytest.mark.parametrize("width", [40, 80, 200])
@pytest.mark.parametrize("colour", [False, True])
def test_no_help_shows_anything_python(width: int, colour: bool) -> None:
    rendered = display(_every_kind).render(width = width, colour = colour)
    assert [leak for leak in _LEAKS if leak in rendered] == []


def test_every_kind_worded() -> None:
    #* the rows, whole: what the leak test above renders
    help = display(_every_kind)
    assert [(row.name, row.wording, row.default, row.required) for row in (*help.positionals, *help.flags)] == [
        ("<plain>", "text", "", True),
        ("<unannotated>", "text", "", True),
        ("<when>, --when", "a date (2026-10-17)", "2026-01-02", False),
        ("<extra>...", "a path", "", False),
        ("--port", "a port (1-65535)", "8080", False),
        ("--secret", "secret text", "", False),
        ("--maybe-secret", "secret text", "", False),
        ("--colour", "red | blue", "red", False),
        ("--colours", "repeatable red | blue", "blue, red", False),
        ("--region", "eu | us", "eu", False),
        ("--note", "text", "x", False),
        ("--wait", "a duration (30s, 5m, 1h30m)", "1m30s", False),
        ("--at", "a date and time (2026-10-17T09:30)", "2026-01-02T03:04:00", False),
        ("--out", "a path", "/tmp/out", False),
        ("--seconds", "Seconds[int]", "", False),
        ("--thing", "text", "", False),
        ("--numbers", "repeatable number", "0.5, 1.0", False),
        ("--maybe", "int", "", False),
        ("--flags", "repeatable True | False | yes | no", "True", False),
        ("--required-list", "repeatable int", "", True),
        ]


class Even(TypeModel[int]):
    """An app's own TypeModel."""
    @classmethod
    def clean(cls, value: int) -> int:
        return value


class WorkEmail(Email):
    """A subclass of one of enforced's."""


Count = Annotated[int, Check(lambda value: value < 10)]
type Small = Annotated[int, Check(lambda value: value < 5)]
_Hidden = Annotated[str, Check(lambda value: value != "")]


def checked(
    n: PositiveInt,
    /,
    *,
    share: Percentage | None = None,
    count: Count = 1,
    small: Small = 1,
    inline: Annotated[int, Check(lambda value: value > 1)] = 2,
    hidden: _Hidden = "x",
    name: dt.NonEmptyStr = "a",
    sizes: list[PositiveInt] = [],
    email: Email = Email("a@b.co"),
    work: WorkEmail | None = None,
    even: Even = Even(2),
    seconds: Seconds | None = None,
    ) -> None: ...


def test_the_real_type_is_shown() -> None:
    help = display(checked)
    assert help.usage == (
        "mycli <n: PositiveInt[int]> [--share <Percentage[number]>] [--count <Count[int]>] [--small <Small[int]>] "
        "[--inline <int>] [--hidden <text>] [--name <NonEmptyStr[text]>] [--sizes <PositiveInt[int]>]... "
        "[--email <Email[text]>] [--work <WorkEmail[text]>] [--even <Even[int]>] [--seconds <Seconds[int]>]"
        )
    assert [(row.name, row.wording, row.default) for row in (*help.positionals, *help.flags)] == [
        ("<n>", "PositiveInt[int]", ""),
        #* enforced's, imported under its own name
        ("--share", "Percentage[number]", ""),
        #* the app's own, named by assignment or by a type statement
        ("--count", "Count[int]", "1"),
        ("--small", "Small[int]", "1"),
        #* no name to give: the type it checks; a private name is never one
        ("--inline", "int", "2"),
        ("--hidden", "text", "x"),
        #* reached through the module, found in enforced.data_types
        ("--name", "NonEmptyStr[text]", "a"),
        ("--sizes", "repeatable PositiveInt[int]", ""),
        #* any TypeModel, enforced's or the app's, by the builtin it is made from
        ("--email", "Email[text]", "a@b.co"),
        ("--work", "WorkEmail[text]", ""),
        ("--even", "Even[int]", "2"),
        #* a Transform by what it takes
        ("--seconds", "Seconds[int]", ""),
        ]


def test_the_table_words_its_own_models() -> None:
    #* Port and SecretStr are TypeModels too: the table's wording wins
    assert (type_wording(Port), type_wording(SecretStr)) == ("a port (1-65535)", "secret text")


def test_a_named_check_found_by_value_without_the_app_s_module() -> None:
    assert type_wording(PositiveInt, aliases = (("PositiveInt", PositiveInt),)) == "PositiveInt[int]"
    assert type_wording(PositiveInt) == "int"


def test_a_generic_alias_kremy_does_not_know_is_a_value_never_its_repr() -> None:
    assert type_wording(Callable[[int], str]) == "value"
