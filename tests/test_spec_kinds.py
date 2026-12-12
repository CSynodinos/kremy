"""
`kremy._spec.kinds`, `names` and `docstrings`: what an annotation is to a command line (a switch, a list, a dict, a
value), how a name is typed, a docstring's `Args:` section.
"""
from enum import Enum
from typing import Annotated, Literal, Optional

import pytest

from kremy._spec import arg_docs_from_docstring, get_function_spec, flag_form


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
    (only,) = get_function_spec(command).flags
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
        ],
    )
def test_arg_docs(doc: str, docs: dict[str, str]) -> None:
    assert arg_docs_from_docstring(doc) == docs


def test_typing_list_is_a_list_flag() -> None:
    from typing import List

    def command(*, n: List[int] = []) -> None: ...

    assert get_function_spec(command).flags[0].kind == "list"


def test_list_of_bool_is_a_list_flag() -> None:
    #* Text is read as a bool where no switch could say it: an item of a list.
    def mask(*, bits: list[bool] = []) -> None: ...

    (only,) = get_function_spec(mask).flags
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
    (only,) = get_function_spec(command).flags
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

    assert [f.kind for f in get_function_spec(command).flags] == ["list", "list", "list"]


def test_a_type_alias_reads_as_what_it_names() -> None:
    from typing import Annotated

    from kremy._spec.kinds import reads_as_int

    type Count = int
    type Label = str
    type Jobs = Annotated[int, "how many"]

    assert (reads_as_int(Count), reads_as_int(Jobs), reads_as_int(Label)) == (True, True, False)
