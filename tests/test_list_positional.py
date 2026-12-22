"""
A positional of a collection (a list, a tuple, a set, an abstract one) typed as one word in brackets, `[a,b,c]`: its
items split at the commas and each read by its type; what is refused (no brackets, an empty item, an item of the
wrong type, a fixed-length tuple's count, a word the shell split at its spaces), the help, a default.
"""
from collections.abc import Callable, Collection, Iterable, MutableSequence, MutableSet, Sequence, Set
from enum import Enum
from typing import Annotated, Literal

import pytest
from enforced.data_types import SecretStr

from kremy import KremyDefinitionError, Main
from kremy.testing import Runner


def _run(fn: Callable[..., object], argv: list[str]) -> tuple[int, str, str]:
    result = Runner(Main(fn), program = "show").invoke(argv, width = 200)
    return result.exit_code, result.stdout, result.stderr


class Region(Enum):
    EU = "eu"
    US = "us"


def listed(load: list, /) -> None:
    print(repr(load))

def texts(load: list[str]) -> None:
    print(repr(load))

def numbers(counts: list[int]) -> None:
    print(repr(counts))

def many(counts: tuple[int, ...]) -> None:
    print(repr(counts))

def unique(names: set[str]) -> None:
    print(repr(sorted(names)), type(names).__name__)

def frozen(names: frozenset[int]) -> None:
    print(repr(sorted(names)), type(names).__name__)

def styles(styles: list[Literal["a", "b"]]) -> None:
    print(repr(styles))

def regions(regions: list[Region]) -> None:
    print(repr(regions))

def point(point: tuple[int, str]) -> None:
    print(repr(point))

def bare_tuple(items: tuple) -> None:
    print(repr(items))


# ── read ──────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize(
    ("fn", "argv", "printed"),
    [
        (listed, ["[a,b]"], "['a', 'b']"),
        (listed, ["[1]"], "['1']"),
        (texts, ["[a,b,c]"], "['a', 'b', 'c']"),
        (texts, ["[a]"], "['a']"),
        (texts, ["[]"], "[]"),
        (texts, ["[ ]"], "[]"),
        (texts, ["[ a , b ]"], "['a', 'b']"),
        (texts, ["[New York, Paris]"], "['New York', 'Paris']"),
        (texts, ["--load", "[a,b]"], "['a', 'b']"),
        (texts, ["--load=[a,b]"], "['a', 'b']"),
        (texts, ["--", "[-a,-b]"], "['-a', '-b']"),
        (numbers, ["[1,2,3]"], "[1, 2, 3]"),
        (numbers, ["[1]"], "[1]"),
        (numbers, ["[-1,-2]"], "[-1, -2]"),
        (numbers, ["--counts", "[1, 2]"], "[1, 2]"),
        (many, ["[1,2]"], "(1, 2)"),
        (many, ["[1]"], "(1,)"),
        (many, ["[]"], "()"),
        (unique, ["[b,a,b]"], "['a', 'b'] set"),
        (unique, ["[a]"], "['a'] set"),
        (unique, ["[]"], "[] set"),
        (frozen, ["[2,1]"], "[1, 2] frozenset"),
        (styles, ["[a,b,a]"], "['a', 'b', 'a']"),
        (regions, ["[eu,us]"], "[<Region.EU: 'eu'>, <Region.US: 'us'>]"),
        (point, ["[1,x]"], "(1, 'x')"),
        (point, ["--point", "[1, x]"], "(1, 'x')"),
        (bare_tuple, ["[a,1]"], "('a', '1')"),
        (bare_tuple, ["[]"], "()"),
        ],
    )
def test_a_collection_is_one_word_in_brackets(fn: Callable[..., object], argv: list[str], printed: str) -> None:
    assert _run(fn, argv) == (0, f"{printed}\n", "")


def sequence(counts: Sequence[int]) -> None:
    print(repr(counts))

def iterable(counts: Iterable[int]) -> None:
    print(repr(counts))

def collection(names: Collection[str]) -> None:
    print(repr(names))

def mutable(counts: MutableSequence[int]) -> None:
    print(repr(counts))

def abstract_set(counts: Set[int]) -> None:
    print(repr(sorted(counts)), type(counts).__name__)

def mutable_set(counts: MutableSet[int]) -> None:
    print(repr(sorted(counts)), type(counts).__name__)

def bare_sequence(names: Sequence) -> None:
    print(repr(names))


@pytest.mark.parametrize(
    ("fn", "argv", "printed"),
    [
        (sequence, ["[1,2]"], "[1, 2]"),
        (sequence, ["[1]"], "[1]"),
        (iterable, ["[1,2]"], "[1, 2]"),        # each item read as an int, as a list's
        (iterable, ["[]"], "[]"),
        (collection, ["[a,b]"], "['a', 'b']"),
        (mutable, ["[3]"], "[3]"),
        (abstract_set, ["[2,1,2]"], "[1, 2] set"),
        (mutable_set, ["[1]"], "[1] set"),
        (bare_sequence, ["[a,b]"], "['a', 'b']"),
        ],
    )
def test_an_abstract_collection_is_read_as_a_list_or_a_set(
    fn: Callable[..., object],
    argv: list[str],
    printed: str,
    ) -> None:
    assert _run(fn, argv) == (0, f"{printed}\n", "")


def before_another(counts: list[int], name: str, /) -> None:
    print(repr(counts), name)


def test_a_collection_before_another_positional() -> None:
    assert _run(before_another, ["[1,2]", "Ana"]) == (0, "[1, 2] Ana\n", "")


def optional(names: list[str] | None = None) -> None:
    print(repr(names))


def test_a_collection_or_none() -> None:
    assert _run(optional, ["[a]"]) == (0, "['a']\n", "")
    assert _run(optional, []) == (0, "None\n", "")


def checked(counts: Annotated[list[int], "a note"]) -> None:
    print(repr(counts))


def test_a_collection_in_annotated() -> None:
    assert _run(checked, ["[4,5]"]) == (0, "[4, 5]\n", "")


# ── refused ───────────────────────────────────────────────────────────────────

_USAGE_TEXTS = "usage: show <load: [text,...]>\nsee: show --help\n"


@pytest.mark.parametrize(
    ("word", "fix"),
    [
        ("a", "'[a]'"),
        ("a,b", "'[a,b]'"),
        ("[a", "'[a]'"),
        ("a]", "'[a]'"),
        ("[", "'[]'"),
        ],
    )
def test_a_word_not_in_brackets_is_refused_with_its_fix(word: str, fix: str) -> None:
    assert _run(texts, [word]) == (
        2,
        "",
        f'error: <load>: "{word}" is not a list: write it in brackets, items split by commas\n'
        f"write: show {fix}\n"
        f"{_USAGE_TEXTS}",
        )


def test_a_word_not_in_brackets_typed_by_name() -> None:
    assert _run(texts, ["--load", "a"]) == (
        2,
        "",
        'error: --load: "a" is not a list: write it in brackets, items split by commas\n'
        "write: show --load '[a]'\n"
        f"{_USAGE_TEXTS}",
        )
    assert _run(texts, ["--load=a,b"]) == (
        2,
        "",
        'error: --load: "a,b" is not a list: write it in brackets, items split by commas\n'
        "write: show '--load=[a,b]'\n"
        f"{_USAGE_TEXTS}",
        )


def test_a_word_not_in_brackets_is_read_as_if_it_were_and_its_items_reported() -> None:
    #* In brackets, "a" would still be refused: both at once, and no fix line, which would fail again.
    assert _run(numbers, ["a"]) == (
        2,
        "",
        'error: <counts>: "a" is not a list: write it in brackets, items split by commas\n'
        'error: <counts> (the first): "a" is not an int\n'
        "usage: show <counts: [int,...]>\n"
        "see: show --help\n",
        )
    assert _run(numbers, ["1,x"]) == (
        2,
        "",
        'error: <counts>: "1,x" is not a list: write it in brackets, items split by commas\n'
        'error: <counts> (the second): "x" is not an int\n'
        "usage: show <counts: [int,...]>\n"
        "see: show --help\n",
        )
    assert _run(numbers, ["1,2"]) == (
        2,
        "",
        'error: <counts>: "1,2" is not a list: write it in brackets, items split by commas\n'
        "write: show '[1,2]'\n"
        "usage: show <counts: [int,...]>\n"
        "see: show --help\n",
        )


def test_no_fix_line_for_a_word_in_brackets_beside_a_value_refused() -> None:
    #* The line would be refused again, for the other value.
    def weighed(counts: list[int], *, limit: int = 0) -> None: ...

    assert _run(weighed, ["1,2", "--limit", "x"]) == (
        2,
        "",
        'error: <counts>: "1,2" is not a list: write it in brackets, items split by commas\n'
        'error: --limit: "x" is not an int\n'
        "usage: show <counts: [int,...]> [--limit <int>]\n"
        "see: show --help\n",
        )


def test_a_word_not_in_brackets_with_an_empty_item_has_one_fix() -> None:
    assert _run(numbers, ["1,,2"]) == (
        2,
        "",
        'error: <counts>: "1,,2" is not a list: write it in brackets, items split by commas\n'
        "error: <counts> (the second) is empty: write a value there, or remove its comma\n"
        "write: show '[1,2]'\n"
        "usage: show <counts: [int,...]>\n"
        "see: show --help\n",
        )


def test_a_fixed_tuple_not_in_brackets_is_counted_as_if_it_were() -> None:
    usage = "usage: show <point: [int,text]>\nsee: show --help\n"
    assert _run(point, ["3"]) == (
        2,
        "",
        'error: <point>: "3" is not a list: write it in brackets, items split by commas\n'
        'error: <point>: "3" has 1 item, not 2: write it as [int,text]\n'
        f"{usage}",
        )
    assert _run(point, ["x,a"]) == (
        2,
        "",
        'error: <point>: "x,a" is not a list: write it in brackets, items split by commas\n'
        'error: <point> (the first): "x" is not an int\n'
        f"{usage}",
        )
    assert _run(point, ["3,a"]) == (
        2,
        "",
        'error: <point>: "3,a" is not a list: write it in brackets, items split by commas\n'
        f"write: show '[3,a]'\n{usage}",
        )


@pytest.mark.parametrize(
    ("word", "place", "fixed"),
    [("[a,,b]", "second", "[a,b]"), ("[a,]", "second", "[a]"), ("[,a]", "first", "[a]"), ("[a, ,b]", "second", "[a,b]")],
    )
def test_an_empty_item_is_refused_and_its_fix_leaves_it_out(word: str, place: str, fixed: str) -> None:
    assert _run(texts, [word]) == (
        2,
        "",
        f"error: <load> (the {place}) is empty: write a value there, or remove its comma\n"
        f"write: show '{fixed}'\n"
        f"{_USAGE_TEXTS}",
        )


def test_several_empty_items_share_one_fix() -> None:
    assert _run(texts, ["[,a,,b,]"]) == (
        2,
        "",
        "error: <load> (the first) is empty: write a value there, or remove its comma\n"
        "error: <load> (the third) is empty: write a value there, or remove its comma\n"
        "error: <load> (the fifth) is empty: write a value there, or remove its comma\n"
        "write: show '[a,b]'\n"
        f"{_USAGE_TEXTS}",
        )


def test_an_empty_item_typed_by_name_keeps_the_form_typed() -> None:
    assert _run(texts, ["--load=[a,,b]"]) == (
        2,
        "",
        "error: --load (the second) is empty: write a value there, or remove its comma\n"
        "write: show '--load=[a,b]'\n"
        f"{_USAGE_TEXTS}",
        )
    assert _run(texts, ["--load", "[a,,b]"]) == (
        2,
        "",
        "error: --load (the second) is empty: write a value there, or remove its comma\n"
        "write: show --load '[a,b]'\n"
        f"{_USAGE_TEXTS}",
        )


def test_an_empty_item_of_a_fixed_tuple_has_a_fix_only_if_the_count_is_then_right() -> None:
    usage = "usage: show <point: [int,text]>\nsee: show --help\n"
    assert _run(point, ["[1,,a]"]) == (
        2,
        "",
        "error: <point> (the second) is empty: write a value there, or remove its comma\n"
        f"write: show '[1,a]'\n{usage}",
        )
    assert _run(point, ["[1,,]"]) == (
        2,
        "",
        "error: <point> (the second) is empty: write a value there, or remove its comma\n"
        f"error: <point> (the third) is empty: write a value there, or remove its comma\n{usage}",
        )


def test_an_item_of_the_wrong_type_is_reported_by_its_place() -> None:
    assert _run(numbers, ["[1,x,3,y]"]) == (
        2,
        "",
        'error: <counts> (the second): "x" is not an int\n'
        'error: <counts> (the fourth): "y" is not an int\n'
        "usage: show <counts: [int,...]>\n"
        "see: show --help\n",
        )


def test_an_item_after_an_empty_one_keeps_its_place() -> None:
    #* Left out, the empty item leaves "x" still refused: no fix line, which would fail again.
    assert _run(numbers, ["[1,,x]"]) == (
        2,
        "",
        "error: <counts> (the second) is empty: write a value there, or remove its comma\n"
        'error: <counts> (the third): "x" is not an int\n'
        "usage: show <counts: [int,...]>\n"
        "see: show --help\n",
        )


def test_a_choice_s_item_by_its_values() -> None:
    assert _run(regions, ["[eu,mars]"]) == (
        2,
        "",
        'error: <regions> (the second): "mars" is not one of eu | us\n'
        "usage: show <regions: [eu|us,...]>\n"
        "see: show --help\n",
        )
    assert _run(unique, ["[a,]"])[2].startswith("error: <names> (the second) is empty")


def test_a_fixed_length_tuple_s_items_are_counted() -> None:
    usage = "usage: show <point: [int,text]>\nsee: show --help\n"
    assert _run(point, ["[1]"]) == (
        2,
        "",
        f'error: <point>: "[1]" has 1 item, not 2: write it as [int,text]\n{usage}',
        )
    assert _run(point, ["[1,a,b]"]) == (
        2,
        "",
        f'error: <point>: "[1,a,b]" has 3 items, not 2: write it as [int,text]\n{usage}',
        )
    assert _run(point, ["[]"]) == (
        2,
        "",
        f'error: <point>: "[]" has no item, not 2: write it as [int,text]\n{usage}',
        )
    assert _run(point, ["[x,1]"]) == (2, "", f'error: <point> (the first): "x" is not an int\n{usage}')


def three(counts: list[int], names: set[str], point: tuple[int, str], /) -> None: ...


def test_every_problem_at_once() -> None:
    assert _run(three, ["counts", "[a,,b]", "[x,y]"]) == (
        2,
        "",
        'error: <counts>: "counts" is not a list: write it in brackets, items split by commas\n'
        'error: <counts> (the first): "counts" is not an int\n'
        "error: <names> (the second) is empty: write a value there, or remove its comma\n"
        'error: <point> (the first): "x" is not an int\n'
        "usage: show <counts: [int,...]> <names: [text,...]> <point: [int,text]>\n"
        "see: show --help\n",
        )


def test_several_words_not_in_brackets_share_one_fix() -> None:
    assert _run(three, ["1,2", "a", "[1,x]"]) == (
        2,
        "",
        'error: <counts>: "1,2" is not a list: write it in brackets, items split by commas\n'
        'error: <names>: "a" is not a list: write it in brackets, items split by commas\n'
        "write: show '[1,2]' '[a]' '[1,x]'\n"
        "usage: show <counts: [int,...]> <names: [text,...]> <point: [int,text]>\n"
        "see: show --help\n",
        )


def tokens(tokens: list[SecretStr]) -> None: ...


def test_a_secret_list_is_never_shown() -> None:
    assert _run(tokens, ["s3cret"]) == (
        2,
        "",
        "error: <tokens>: the value typed is not a list: write it in brackets, items split by commas\n"
        "usage: show <tokens: [secret,...]>\n"
        "see: show --help\n",
        )
    assert _run(tokens, ["[s3cret,", "other]"]) == (
        2,
        "",
        "error: the shell split the value typed at its spaces: write it without them, or in quotes\n"
        "write: show <secret>\n"
        "usage: show <tokens: [secret,...]>\n"
        "see: show --help\n",
        )


# ── split by the shell ────────────────────────────────────────────────────────

_SPLIT = "at its spaces: write it without them, or in quotes"


@pytest.mark.parametrize(
    ("argv", "shown", "fix"),
    [
        (["[1,", "2]"], "[1, 2]", "'[1,2]'"),
        (["[1", ",2]"], "[1 ,2]", "'[1,2]'"),
        (["[", "1,2", "]"], "[ 1,2 ]", "'[1,2]'"),
        (["[1,", "2,", "3]"], "[1, 2, 3]", "'[1,2,3]'"),
        (["--counts", "[1,", "2]"], "[1, 2]", "--counts '[1,2]'"),
        (["--counts=[1,", "2]"], "[1, 2]", "'--counts=[1,2]'"),
        ],
    )
def test_a_list_the_shell_split_is_read_whole(argv: list[str], shown: str, fix: str) -> None:
    assert _run(numbers, argv) == (
        2,
        "",
        f'error: the shell split "{shown}" {_SPLIT}\n'
        f"write: show {fix}\nusage: show <counts: [int,...]>\nsee: show --help\n",
        )


def test_a_space_inside_an_item_is_kept() -> None:
    assert _run(texts, ["[New", "York,Paris]"]) == (
        2,
        "",
        f'error: the shell split "[New York,Paris]" {_SPLIT}\n'
        f"write: show '[New York,Paris]'\n{_USAGE_TEXTS}",
        )


def test_several_split_lists_and_another_positional() -> None:
    assert _run(three, ["[1,", "2]", "[a,", "b]", "[1,x]"]) == (
        2,
        "",
        f'error: the shell split "[1, 2]" {_SPLIT}\n'
        f'error: the shell split "[a, b]" {_SPLIT}\n'
        "write: show '[1,2]' '[a,b]' '[1,x]'\n"
        "usage: show <counts: [int,...]> <names: [text,...]> <point: [int,text]>\n"
        "see: show --help\n",
        )
    assert _run(before_another, ["[1,", "2]", "Ana"]) == (
        2,
        "",
        f'error: the shell split "[1, 2]" {_SPLIT}\n'
        "write: show '[1,2]' Ana\n"
        "usage: show <counts: [int,...]> <name: text>\n"
        "see: show --help\n",
        )


@pytest.mark.parametrize("argv", [["[1", "2", "3]"], ["[1,", "x]"], ["--counts=[1", "2]"], ["[1,", ",2]"]])
def test_a_split_list_that_would_still_be_refused_has_no_fix_line(argv: list[str]) -> None:
    shown = " ".join(argv).removeprefix("--counts=")
    assert _run(numbers, argv) == (
        2,
        "",
        f'error: the shell split "{shown}" {_SPLIT}\nusage: show <counts: [int,...]>\nsee: show --help\n',
        )


def test_a_word_closed_twice_was_not_split_by_the_shell() -> None:
    assert _run(texts, ["[a,", "b]]"]) == (
        2,
        "",
        "error: show takes at most 1 argument (<load>): \"b]]\" is one too many\n" + _USAGE_TEXTS,
        )


def test_a_split_list_is_told_before_a_mistake_typed_after_it() -> None:
    def tell(counts: list[int], *, loud: bool = False) -> None: ...

    assert _run(tell, ["[1,", "2]", "--loud=3"]) == (
        2,
        "",
        f'error: the shell split "[1, 2]" {_SPLIT}\n'
        "error: --loud is a switch: typing it sets it, so it takes no value\n"
        "write: show '[1,2]' --loud\n"
        "usage: show <counts: [int,...]> [--loud]\n"
        "see: show --help\n",
        )


def test_a_word_left_open_with_nothing_to_close_it_is_a_value_problem() -> None:
    assert _run(before_another, ["[1,", "Ana"]) == (
        2,
        "",
        'error: <counts>: "[1," is not a list: write it in brackets, items split by commas\n'
        "error: <counts> (the second) is empty: write a value there, or remove its comma\n"
        "write: show '[1]' Ana\n"
        "usage: show <counts: [int,...]> <name: text>\n"
        "see: show --help\n",
        )


def test_a_split_list_in_a_group_s_command() -> None:
    from kremy import BaseApp, CommandGroup

    class Deploy(CommandGroup):
        def run(self, tags: list[str]) -> None:
            print(repr(tags))

    class App(BaseApp, groups = [Deploy]):
        verbose: bool = False

    result = Runner(Main(App), program = "app").invoke(["--verbose", "deploy", "run", "[a,", "b]"], width = 200)
    assert (result.exit_code, result.stderr) == (
        2,
        f'error: the shell split "[a, b]" {_SPLIT}\n'
        "write: app --verbose deploy run '[a,b]'\n"
        "usage: app deploy run <tags: [text,...]> [--verbose]\n"
        "see: app deploy run --help\n",
        )
    assert Runner(Main(App)).invoke(["deploy", "run", "[a,b]"]).stdout == "['a', 'b']\n"


# ── the help ──────────────────────────────────────────────────────────────────

def defaults(
    counts: list[int],
    point: tuple[int, str],
    regions: list[Region] = [Region.EU],
    names: Sequence[str] = ("a", "b"),
    none: list[str] = [],
    unique: set[str] = {"b", "a"},
    /,
    rest: list[str] | None = None,
    ) -> None:
    """
    Show the lists.

    Args:
        counts: How many.
    """


def test_the_help_shows_the_brackets_and_the_defaults() -> None:
    result = Runner(Main(defaults), program = "show").invoke(["--help"], width = 200)
    assert (result.exit_code, result.stdout) == (
        0,
        "usage: show <counts: [int,...]> <point: [int,text]> [<regions: [eu|us,...]>] [<names: [text,...]>] "
        "[<none: [text,...]>] [<unique: [text,...]>] [<rest: [text,...]>]\n"
        "\n"
        "Show the lists.\n"
        "\n"
        "Arguments\n"
        "  <counts>        [int,...]    How many. (required)\n"
        "  <point>         [int,text]   (required)\n"
        "  <regions>       [eu|us,...]  (default: [eu])\n"
        "  <names>         [text,...]   (default: [a,b])\n"
        "  <none>          [text,...]   (default: [])\n"
        "  <unique>        [text,...]   (default: [a,b])\n"
        "  <rest>, --rest  [text,...]\n",
        )


def test_a_list_flag_is_unchanged() -> None:
    def tagged(*, tags: list[str] = []) -> None:
        print(repr(tags))

    assert Runner(Main(tagged)).invoke(["--tags", "a", "--tags", "b"]).stdout == "['a', 'b']\n"
    assert Runner(Main(tagged)).invoke(["--tags", "[a,b]"]).stdout == "['[a,b]']\n"


def test_args_is_unchanged() -> None:
    def gathered(*rest: str) -> None:
        print(repr(rest))

    assert Runner(Main(gathered)).invoke(["a", "[b,c]"]).stdout == "('a', '[b,c]')\n"


def test_a_dict_positional_is_refused() -> None:
    def pairs(load: dict[str, str]) -> None: ...

    with pytest.raises(KremyDefinitionError) as caught:
        Main(pairs)
    assert str(caught.value) == (
        "pairs: load is a dict, and only a flag is typed as KEY=VALUE pairs: a positional is one word each. Make it a "
        "flag: *, load: dict[str, str]"
        )


def test_a_fixed_length_tuple_flag_is_still_refused() -> None:
    def pointed(*, point: tuple[int, int] = (0, 0)) -> None: ...

    with pytest.raises(KremyDefinitionError) as caught:
        Main(pointed)
    assert str(caught.value) == (
        "pointed: point is a fixed-length tuple, and each word on the command line is one value. Write "
        "tuple[T, ...] for several of one type, or one parameter per item"
        )
