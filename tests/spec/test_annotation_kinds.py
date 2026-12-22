"""
`kremy._spec.annotation_kinds`, `names` and `docstrings`: what an annotation is to a command line (a switch, a list, a
dict, a value), how a name is typed, a docstring's `Args:` section.
"""
from enum import Enum
from typing import Annotated, Literal, Optional

import pytest

from kremy._spec import section_heading, arg_docs_from_docstring, build_function_spec, flag_form


@pytest.mark.parametrize(
    ("name", "form"),
    [
        ("n", "-n"),
        ("x", "-x"),
        ("verbose", "--verbose"),
        ("dry_run", "--dry-run"),
        ("no_cache_at_all", "--no-cache-at-all"),
        ("v2", "--v2"),
        ],
    )
def test_flag_form(name: str, form: str) -> None:
    assert flag_form(name) == form


class Colour(Enum):
    RED = "red"
    BLUE = "blue"


@pytest.mark.parametrize(
    ("annotation", "kind"),
    [
        (bool, "switch"),
        (int, "value"),
        (str, "value"),
        (Literal["json", "toml"], "value"),
        (Colour, "value"),
        (int | None, "value"),
        (list[int], "list"),
        (Annotated[list[int], "a note"], "list"),
        (Annotated[Annotated[list[str], "a"], "b"], "list"),
        (tuple[int, ...], "list"),
        ],
    )
def test_flag_kind(annotation: object, kind: str) -> None:
    def command(*, flag = None) -> None: ...

    command.__annotations__ = {"flag": annotation}
    if annotation is bool:
        command.__kwdefaults__ = {"flag": False}
    (only,) = build_function_spec(command).flags
    assert only.kind == kind
    assert only.annotation == annotation


@pytest.mark.parametrize(
    ("doc", "docs"),
    [
        ("", {}),
        ("Just a summary.", {}),
        #* the other names of the section (2026-11-29): the help leaves out what is read here
        ("Run it.\n\nArguments:\n    tag: The tag.", {"tag": "The tag."}),
        ("Parameters:\n    n (int): How many.", {"n": "How many."}),
        ("Params:\n    n (int): How many.", {}),
        ("Summary.\n\nArgs:\n    name: Who.\n    times (int): How many.", {"name": "Who.", "times": "How many."}),
        ("Args:\n    times: How many\n        times, on two lines.", {"times": "How many times, on two lines."}),
        ("Args:\n    *args: More.\n    **kwargs: Options.", {"args": "More.", "kwargs": "Options."}),
        ("Args:\n    name: Who.\n\nReturns:\n    str: The greeting.", {"name": "Who."}),
        #* example.py's run: the developer's note after the section is not an entry.
        (
            "Deploy TAG.\n\nArgs:\n    tag: The tag.\n    dry_run: Simulate it.\n\ntag is positional (before /).",
            {"tag": "The tag.", "dry_run": "Simulate it."},
            ),
        #* An indented Args: inside an example is text; the section is the one at the margin.
        (
            "Summary.\n\nExample:\n    Args:\n        param1 (int): The first.\n\nArgs:\n    doc (str): A docstring.",
            {"doc": "A docstring."},
            ),
        ("Example:\n    Args:\n        param1 (int): The first.", {}),
        #* The type may hold parentheses of its own; the text, a colon and more of them.
        (
            "Args:\n    a (int): first\n    cb (Callable[[int], str], default f()): the cb (or: none)",
            {"a": "first", "cb": "the cb (or: none)"},
            ),
        ("Args:\n    a: The first.\n\nArgs:\n    a: The second.\n    b: Another.", {"a": "The first."}),
        ],
    ids = [
        "empty",
        "summary only",
        "Arguments:",
        "Parameters:",
        "Params: is no heading",
        "two entries",
        "continued",
        "stars",
        "next section",
        "text after",
        "indented Args: first",
        "indented Args: only",
        "parentheses in the type",
        "two sections: the first",
        ],
    )
def test_arg_docs(doc: str, docs: dict[str, str]) -> None:
    assert arg_docs_from_docstring(doc) == docs


#* Written out: an entry lost from the code's own set would pass a test that reads the set.
@pytest.mark.parametrize("heading", [
    "Args", "Arguments", "Parameters", "Attributes", "Example", "Examples", "Keyword Args", "Keyword Arguments",
    "Methods", "Note", "Notes", "Other Parameters", "Raises", "References", "Return", "Returns", "See Also", "Todo",
    "Warning", "Warnings", "Warns", "Yield", "Yields",
    ])
def test_every_section_heading_of_the_style(heading: str) -> None:
    assert section_heading(f"{heading}:") == heading
    assert section_heading(f"  {heading}:") == ""       # indented, it is text
    assert section_heading(heading) == ""


def test_typing_list_is_a_list_flag() -> None:
    from typing import List

    def command(*, n: List[int] = []) -> None: ...

    assert build_function_spec(command).flags[0].kind == "list"


def test_list_of_bool_is_a_list_flag() -> None:
    #* Text is read as a bool where no switch could say it: an item of a list.
    def mask(*, bits: list[bool] = []) -> None: ...

    (only,) = build_function_spec(mask).flags
    assert (only.form, only.kind, only.annotation) == ("--bits", "list", list[bool])


@pytest.mark.parametrize(
    ("annotation", "kind"),
    [
        (list, "list"),
        (list[int] | None, "list"),
        (Optional[list[str]], "list"),
        (list | None, "list"),
        (Annotated[list[int] | None, "a note"], "list"),
        (Optional[Annotated[list[int], "a note"]], "list"),
        (list[int] | str, "value"),
        (list[int] | str | None, "value"),
        (set[str], "list"),
        (frozenset[int], "list"),
        (set, "list"),
        (frozenset, "list"),
        (tuple, "list"),
        (tuple[str, ...] | None, "list"),
        (Annotated[set[int], "a note"], "list"),
        ],                                          # dict[str, int]: refused, no text makes one
    )
def test_list_kinds(annotation: object, kind: str) -> None:
    def command(*, flag = None) -> None: ...

    command.__annotations__ = {"flag": annotation}
    (only,) = build_function_spec(command).flags
    assert only.kind == kind


@pytest.mark.parametrize(
    ("name", "form"),
    [
        ("from_", "--from"),
        ("type_", "--type"),
        ("dry_run_", "--dry-run"),
        ("x_", "-x"),
        ],
    )
def test_trailing_underscore_is_dropped(name: str, form: str) -> None:
    assert flag_form(name) == form


def test_typing_names_of_sets_and_tuples_are_repeated() -> None:
    from typing import FrozenSet, Set, Tuple

    def command(*, a: Set[int] = set(), b: FrozenSet[int] = frozenset(), c: Tuple[int, ...] = ()) -> None: ...

    assert [f.kind for f in build_function_spec(command).flags] == ["list", "list", "list"]


type _Count = int
type _Label = str
type _Jobs = Annotated[int, "how many"]


def test_a_type_alias_reads_as_what_it_names() -> None:
    from kremy._spec.annotation_kinds import reads_as_int

    assert (reads_as_int(_Count), reads_as_int(_Jobs), reads_as_int(_Label)) == (True, True, False)


def test_the_standard_library_s_kinds_are_told_by_their_names() -> None:
    #* By the names along the class's MRO, the module's top package: nothing imported, a subclass found too.
    from decimal import Decimal
    from pathlib import PosixPath
    from kremy._spec import is_one_of

    class Money(Decimal):
        pass

    named = [("decimal", "Decimal"), ("pathlib", "PurePath")]
    assert [is_one_of(cls, (str,), named) for cls in (Decimal, Money, PosixPath, str, int)] == [
        True, True, True, True, False,
        ]


def test_a_kind_is_found_when_its_module_left_sys_modules(monkeypatch: pytest.MonkeyPatch) -> None:
    #* A harness that clears sys.modules between tests: the class is still told by its names.
    import sys
    from decimal import Decimal
    from kremy import Main
    from kremy.testing import Runner

    def go(*, n: Decimal = Decimal(0)) -> str:
        return str(n)

    monkeypatch.delitem(sys.modules, "decimal")
    assert Runner(Main(go), program = "app").invoke("-n 2.5").stdout == "2.5\n"


def test_the_kinds_read_from_text_are_enforced_s() -> None:
    from datetime import date, datetime, time, timedelta
    from decimal import Decimal
    from fractions import Fraction
    from pathlib import Path, PurePath
    from uuid import UUID
    from kremy._spec.annotation_kinds import reads_from_text
    kinds = (str, int, float, complex, bytes, Decimal, Fraction, UUID, PurePath, Path, date, datetime, time, timedelta)
    assert all(reads_from_text(kind) for kind in kinds)
    assert not any(reads_from_text(kind) for kind in (dict, object, type(None)))


def test_a_command_with_stdlib_kinds_reads_them_from_text() -> None:
    from datetime import date, timedelta
    from decimal import Decimal
    from fractions import Fraction
    from pathlib import Path
    from uuid import UUID
    from kremy._spec.annotation_kinds import unreadable_type

    class Day(date):
        pass

    for annotation in (Decimal, Fraction, UUID, Path, Day, timedelta, list[Path], Decimal | None):
        assert unreadable_type(annotation) is None, annotation
    assert unreadable_type(dict) is dict
