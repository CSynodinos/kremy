"""
`kremy._spec.annotations`: an annotation read past what it is wrapped in (an alias, a generic one, a `NewType`,
`Annotated`, `| None`), and whether it holds a secret.
"""
from collections.abc import Iterator, Mapping, Sequence
from collections import OrderedDict
from dataclasses import dataclass
from typing import Annotated, Any, Generic, Literal, NamedTuple, NewType, Optional, TypedDict

import pytest

from kremy import JsonIn, TextTransform
from kremy._spec.annotations import (
    classes_in,
    is_mapping,
    is_secret,
    literal_values,
    metadata_in,
    recursive_alias,
    unwrapped,
    without_alias,
    )
from kremy.models import Port, SecretStr


type Tags = list[str]
type Deep = Tags
type Many[T] = list[T]
type Flipped[K, V] = dict[V, K]
type Same[T] = T
type Noted[T] = Annotated[T, "a note"]
type Maybe[T] = T | None
type Several[*Ts] = tuple[*Ts]
type Ending[T, *Ts] = tuple[*Ts, T]
type Nothing = None
type Itself = Itself  # pyright: ignore[reportGeneralTypeIssues]
type OrNone = OrNone | None  # pyright: ignore[reportGeneralTypeIssues]
type Tree = dict[str, Tree] | list[Tree] | str
type Grows[T] = T | list[Grows[list[T]]]
Ids = NewType("Ids", list[int])
MoreIds = NewType("MoreIds", Ids)


@pytest.mark.parametrize(("annotation", "read_as"), [
    (int, int),
    (Tags, list[str]),
    (Deep | None, list[str]),
    (Many[int], list[int]),
    (Annotated[Many[int], "a note"], list[int]),
    (Flipped[int, str], dict[str, int]),
    (Same[int], int),
    (Same[Many[int]], list[int]),
    (Noted[int], int),
    (Maybe[int], int),
    (Several[int, str], tuple[int, str]),
    (Ending[int, str, float], tuple[str, float, int]),
    (Ids, list[int]),
    (Optional[MoreIds], list[int]),
    (int | str | None, int | str | None),
    (Nothing, None),
    (Literal["a"] | None, Literal["a"]),
    (Itself, Itself),
    (OrNone, OrNone),
    ])
def test_an_annotation_is_read_past_its_wrappers(annotation: object, read_as: object) -> None:
    assert unwrapped(annotation) == read_as


def test_only_the_names_of_a_type_are_taken_off() -> None:
    assert without_alias(Noted[int]) == Annotated[int, "a note"]
    assert without_alias(Maybe[int]) == int | None
    assert without_alias(MoreIds) == list[int]
    assert without_alias(list[Tags]) == list[Tags]


@pytest.mark.parametrize(("annotation", "mapping"), [
    (dict, True), (dict[str, int], True), (Flipped[int, str], True), (Mapping[str, int] | None, True),
    (OrderedDict[str, int], True), (list[int], False), (Sequence[int], False), (Any, False), (str, False),
    ])
def test_a_mapping_is_told_through_its_wrappers(annotation: object, mapping: bool) -> None:
    assert is_mapping(annotation) is mapping


def test_the_classes_an_annotation_names_in_the_order_written() -> None:
    assert list(classes_in(Optional[Annotated[Many[int], "a note"] | dict[str, Port]])) == [
        list, int, dict, str, Port, type(None),
        ]
    assert list(classes_in(Tree)) == [dict, str, list, str]             # an alias that names itself, read once
    assert list(classes_in(Literal["a"])) == []


@pytest.mark.parametrize(("annotation", "name"), [
    (Tree, "Tree"), (list[Tree] | None, "Tree"), (Itself, "Itself"), (OrNone, "OrNone"), (Grows[int], "Grows"),
    (Many[Many[int]], None), (tuple[Tags, Tags], None), (Flipped[int, str], None), (int, None),
    ])
def test_an_alias_that_names_itself_is_found(annotation: object, name: str | None) -> None:
    assert recursive_alias(annotation) == name


type Token = SecretStr
type Checked = Annotated[SecretStr, "a check"]
type Tokens = list[Token]
type Secrets = dict[str, Secrets] | list[Secrets] | SecretStr
Password = NewType("Password", SecretStr)


class ApiKey(SecretStr):
    """A secret of the app's own."""


class Parsed(TextTransform[SecretStr]):
    """A secret made from the word typed."""
    @classmethod
    def transform(cls, raw: str) -> SecretStr:
        return SecretStr(raw)


class Keyed[T](TextTransform[T]):
    """A transform the app derives others from."""


class ParsedKey(Keyed[tuple[str, Token]]):
    """A name and a secret."""
    @classmethod
    def transform(cls, raw: str) -> tuple[str, Token]:
        return raw, SecretStr(raw)


class Login(TypedDict):
    user: str
    password: str | SecretStr


@dataclass
class Account:
    login: Login
    also: "list[Account]"


class Pair(NamedTuple):
    user: str
    password: Token


class Plain(TypedDict):
    user: str


@pytest.mark.parametrize("annotation", [
    SecretStr, SecretStr | None, Optional[Annotated[SecretStr, "a note"]], list[SecretStr], tuple[str, SecretStr],
    dict[str, SecretStr], ApiKey, Token, Checked, Tokens, Many[SecretStr], Same[Token], Flipped[SecretStr, str], Password,
    list[Password] | None, dict[str, Token], Secrets, Sequence[Token], Parsed, ParsedKey, list[Parsed],
    JsonIn[dict[str, str | SecretStr]], JsonIn[list[str | Token]], JsonIn[Secrets], JsonIn[Login], list[Account], Pair,
    ], ids = str)
def test_a_secret_is_found_wherever_it_is(annotation: object) -> None:
    assert is_secret(annotation)


@pytest.mark.parametrize("annotation", [
    str, int | None, Port, Tags, Tree, Itself, Many[int], Ids, dict[str, str], Literal["SecretStr"], Any, object, None,
    JsonIn, JsonIn[Tree], JsonIn[Plain], Iterator[str],
    ], ids = str)
def test_what_holds_no_secret(annotation: object) -> None:
    assert not is_secret(annotation)


def test_what_literals_and_annotated_hold_is_found_through_the_wrappers() -> None:
    assert literal_values(Many[Literal["a", 1]] | Literal[None]) == ("a", 1, None)
    assert metadata_in(Annotated[Noted[list[Annotated[int, "in"]]], "out"]) == ("out", "a note", "in")


def test_a_bare_generic_which_is_its_own_origin_is_read_once() -> None:
    assert list(classes_in(Generic)) == [] and not is_secret(Generic)
