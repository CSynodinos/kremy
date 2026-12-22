"""
`TextTransform[T]`: a type of the app's own, made from the one word typed by `transform`. The command reads `.value`; a
`ValueError`'s reason is reworded as any value's; `words` is the help's wording, short and long.
"""
import inspect
from types import new_class
import sys

import pytest
from enforced import validate

from kremy import KremyDefinitionError, Main, TextTransform
from kremy._help import build_help_display
from kremy._spec import build_function_spec
from kremy.testing import Runner


@pytest.fixture(autouse = True)
def _program(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["app"])


class KeyValueFlag(TextTransform[tuple[str, str]]):
    words = ("key=value", "a KEY=VALUE pair")

    @classmethod
    def transform(cls, raw: str) -> tuple[str, str]:
        key, sep, value = raw.partition("=")
        if not sep or not key:
            raise ValueError("write it as KEY=VALUE")
        return key, value


class Point(TextTransform[tuple[int, int]]):
    @classmethod
    def transform(cls, raw: str) -> tuple[int, int]:
        x, _, y = raw.partition(",")
        if not (x.isdigit() and y.isdigit()):
            raise ValueError("write it as X,Y")
        return int(x), int(y)


def deploy(target: Point, /, *, env: list[KeyValueFlag] = []) -> str:
    """
    Deploy.

    Args:
        target: Where, as X,Y.
        env: A variable; repeat to add several.
    """
    return f"{target.value} " + " ".join(f"{key}={value}" for key, value in (pair.value for pair in env))


def run(argv: list[str]) -> tuple[int, str, str]:
    result = Runner(Main(deploy), program = "app").invoke(argv)
    return result.exit_code, result.stdout, result.stderr


def test_the_command_reads_value() -> None:
    assert run(["3,4", "--env", "A=1", "--env", "B=2"]) == (0, "(3, 4) A=1 B=2\n", "")


def test_a_wrong_word_is_reworded() -> None:
    code, _, err = run(["3,4", "--env", "A=1", "--env", "oops"])
    assert code == 2
    assert err.splitlines()[0] == 'error: --env (the second): "oops" is not a KEY=VALUE pair: write it as KEY=VALUE'
    code, _, err = run(["x,4"])
    assert err.splitlines()[0] == 'error: <target>: "x,4" is not a Point[text]: write it as X,Y'


def test_the_help_s_wording() -> None:
    display = build_help_display(build_function_spec(deploy), program = "app")
    assert display.usage == "app <target: Point[text]> [--env <key=value>]..."
    assert (display.positionals[0].wording, display.flags[0].wording) == ("Point[text]", "repeatable a KEY=VALUE pair")


def test_a_text_transform_refused_when_written() -> None:
    with pytest.raises(KremyDefinitionError) as caught:
        class NoTransform(TextTransform[int]):
            pass
    assert str(caught.value) == (
        "NoTransform has no transform, which makes it from the word typed: @classmethod def transform(cls, raw: str) -> ... "
        "(raise ValueError with the reason when the word is wrong)"
        )

    with pytest.raises(KremyDefinitionError) as caught:
        class OneWord(TextTransform[int]):
            words = "number"                                    # type: ignore[assignment]

            @classmethod
            def transform(cls, raw: str) -> int:
                return int(raw)
    assert str(caught.value) == (
        'OneWord.words is the help\'s wording, short and long: words = ("key=value", "a KEY=VALUE pair")'
        )


@pytest.mark.parametrize("words", [("", "a pair"), ("pair", ""), ("pair",), ["pair", "a pair"], ("pair", 3)])
def test_a_wording_that_is_not_two_texts_is_refused(words: object) -> None:
    with pytest.raises(KremyDefinitionError) as caught:
        def body(namespace: dict[str, object]) -> None:
            namespace["words"] = words
            namespace["transform"] = classmethod(lambda cls, raw: int(raw))

        new_class("Pair", (TextTransform[int],), {}, body)
    assert str(caught.value) == (
        'Pair.words is the help\'s wording, short and long: words = ("key=value", "a KEY=VALUE pair")'
        )


def test_a_generic_base_needs_no_transform() -> None:
    class Base[T](TextTransform[T]):
        pass

    class Number(Base[int]):
        @classmethod
        def transform(cls, raw: str) -> int:
            return int(raw)

    assert Number("5").value == 5


class Text(TextTransform[int]):
    @classmethod
    def transform(cls, raw: str) -> int:
        return raw                                             # type: ignore[return-value]


class Pair(TextTransform[tuple[str, int]]):
    @classmethod
    def transform(cls, raw: str) -> tuple[str, int]:
        return raw, raw                                       # type: ignore[return-value]


def test_a_transform_returning_another_type_is_refused_at_the_class(capsys: pytest.CaptureFixture[str]) -> None:
    def take(value: Text) -> None: ...

    def take_pair(value: Pair) -> None: ...

    assert Main(take)(["7"]) == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert err.splitlines()[0] == (
        "KremyDefinitionError: Text.transform returned an object of type str, and Text is a TextTransform[int]: make "
        "transform return its int, or raise ValueError when the word is wrong"
        )
    assert err.splitlines()[1] == f"  at tests/values/test_text_transform.py:{inspect.getsourcelines(Text)[1]}, in Text"
    assert Main(take_pair)(["7"]) == 1                          # an item of the wrong type too
    assert capsys.readouterr().err.splitlines()[0] == (
        "KremyDefinitionError: Pair.transform returned an object of type tuple, and Pair is a TextTransform[tuple[str, "
        "int]]: make transform return its tuple[str, int], or raise ValueError when the word is wrong"
        )


def test_a_transform_returning_its_type_is_kept_whole() -> None:
    @validate
    def take(point: Point) -> Point:
        return point

    assert Point("3,4").value == (3, 4)
    assert take("1,2").value == (1, 2)                          # type: ignore[arg-type]  # made from the word
    with pytest.raises(ValueError, match = "write it as X,Y"):
        Point("x")


_PARSE_OF_TEXT = (
    "Text.transform returned an object of type str, and Text is a TextTransform[int]: make transform return its int, or raise "
    "ValueError when the word is wrong"
    )


def test_a_transform_returning_another_type_is_refused_however_it_is_made() -> None:
    @validate(deep = True)
    def take(values: list[Text]) -> None: ...

    with pytest.raises(KremyDefinitionError) as made:
        Text("7")
    with pytest.raises(KremyDefinitionError) as converted:
        take(["7"])                                             # type: ignore[list-item]  # through a list's conversion
    assert str(made.value) == str(converted.value) == _PARSE_OF_TEXT
    assert made.value.about is Text


def test_a_list_of_a_wrong_transform_refuses_the_app(capsys: pytest.CaptureFixture[str]) -> None:
    def take(*, value: list[Text]) -> None: ...

    assert Main(take)(["--value", "7"]) == 1
    assert capsys.readouterr().err.splitlines()[0] == f"KremyDefinitionError: {_PARSE_OF_TEXT}"


class Ratio(TextTransform[float]):
    @classmethod
    def transform(cls, raw: str) -> float:
        return int(raw)                                        # a number Python takes for a float


def test_a_transform_s_number_is_converted_as_a_return_value() -> None:
    held = Ratio("10").value
    assert (held, type(held)) == (10.0, float)
    with pytest.raises(KremyDefinitionError, match = r"^Text\.transform returned an object of type str"):
        Text("10")                                              # text is never parsed into a number


def test_a_type_enforced_refuses_for_another_reason_is_enforced_s() -> None:
    #* Only a class with no transform gets kremy's refusal: any other TypeError of enforced's passes as it is.
    with pytest.raises(TypeError, match = "Out is 3, which is no type to check a value against"):
        class Three(TextTransform[3]):                          # type: ignore[type-var]
            @classmethod
            def transform(cls, raw: str) -> int:  # pyright: ignore[reportIncompatibleMethodOverride]
                return int(raw)
