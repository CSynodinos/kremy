"""
`TextTransform[T]`: a type of the app's own, made from the one word typed by `parse`. The command reads `.value`; a
`ValueError`'s reason is reworded as any value's; `words` is the help's wording, short and long.
"""
import inspect
import sys

import pytest

from kremy import KremyDefinitionError, Main, TextTransform
from kremy._help import get_help_display
from kremy._spec import get_function_spec


@pytest.fixture(autouse = True)
def _program(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["app"])


class KeyValue(TextTransform[tuple[str, str]]):
    words = ("key=value", "a KEY=VALUE pair")

    @classmethod
    def parse(cls, text: str) -> tuple[str, str]:
        key, sep, value = text.partition("=")
        if not sep or not key:
            raise ValueError("write it as KEY=VALUE")
        return key, value


class Point(TextTransform[tuple[int, int]]):
    @classmethod
    def parse(cls, text: str) -> tuple[int, int]:
        x, _, y = text.partition(",")
        if not (x.isdigit() and y.isdigit()):
            raise ValueError("write it as X,Y")
        return int(x), int(y)


def deploy(target: Point, /, *, env: list[KeyValue] = []) -> str:
    """
    Deploy.

    Args:
        target: Where, as X,Y.
        env: A variable; repeat to add several.
    """
    return f"{target.value} " + " ".join(f"{key}={value}" for key, value in (pair.value for pair in env))


def run(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, str]:
    code = Main(deploy)(argv)
    out, err = capsys.readouterr()
    return code, out, err


def test_the_command_reads_value(capsys: pytest.CaptureFixture[str]) -> None:
    assert run(["3,4", "--env", "A=1", "--env", "B=2"], capsys) == (0, "(3, 4) A=1 B=2\n", "")


def test_a_wrong_word_is_reworded(capsys: pytest.CaptureFixture[str]) -> None:
    code, _, err = run(["3,4", "--env", "A=1", "--env", "oops"], capsys)
    assert code == 2
    assert err.splitlines()[0] == 'error: --env (the second): "oops" is not a KEY=VALUE pair: write it as KEY=VALUE'
    code, _, err = run(["x,4"], capsys)
    assert err.splitlines()[0] == 'error: <target>: "x,4" is not a Point[text]: write it as X,Y'


def test_the_help_s_wording() -> None:
    display = get_help_display(get_function_spec(deploy), program = "app")
    assert display.usage == "app <target: Point[text]> [--env <key=value>]..."
    assert (display.positionals[0].wording, display.flags[0].wording) == ("Point[text]", "repeatable a KEY=VALUE pair")


def test_a_text_transform_refused_when_written() -> None:
    with pytest.raises(KremyDefinitionError) as caught:
        class NoParse(TextTransform[int]):
            pass
    assert str(caught.value) == (
        "NoParse has no parse, which makes it from the word typed: @classmethod def parse(cls, text: str) -> ... "
        "(raise ValueError with the reason when the word is wrong)"
        )

    with pytest.raises(KremyDefinitionError) as caught:
        class Transformed(TextTransform[int]):
            @classmethod
            def transform(cls, raw: str) -> int:
                return int(raw)
    assert str(caught.value) == (
        "Transformed defines transform, and a TextTransform is made by parse: @classmethod def parse(cls, text: str) "
        "-> ..."
        )

    with pytest.raises(KremyDefinitionError) as caught:
        class OneWord(TextTransform[int]):
            words = "number"                                    # type: ignore[assignment]

            @classmethod
            def parse(cls, text: str) -> int:
                return int(text)
    assert str(caught.value) == (
        'OneWord.words is the help\'s wording, short and long: words = ("key=value", "a KEY=VALUE pair")'
        )


def test_a_generic_base_needs_no_parse() -> None:
    class Base[T](TextTransform[T]):
        pass

    class Number(Base[int]):
        @classmethod
        def parse(cls, text: str) -> int:
            return int(text)

    assert Number("5").value == 5


class Text(TextTransform[int]):
    @classmethod
    def parse(cls, text: str) -> int:
        return text                                             # type: ignore[return-value]


class Pair(TextTransform[tuple[str, int]]):
    @classmethod
    def parse(cls, text: str) -> tuple[str, int]:
        return text, text                                       # type: ignore[return-value]


def test_a_parse_returning_another_type_is_refused_at_the_class(capsys: pytest.CaptureFixture[str]) -> None:
    def take(value: Text) -> None: ...

    def take_pair(value: Pair) -> None: ...

    assert Main(take)(["7"]) == 1
    out, err = capsys.readouterr()
    assert out == ""
    assert err.splitlines()[0] == (
        "KremyDefinitionError: Text.parse returned an object of type str, and Text is a TextTransform[int]: make "
        "parse return its int, or raise ValueError when the word is wrong"
        )
    assert err.splitlines()[1] == f"  at tests/test_text_transform.py:{inspect.getsourcelines(Text)[1]}, in Text"
    assert Main(take_pair)(["7"]) == 1                          # an item of the wrong type too
    assert capsys.readouterr().err.splitlines()[0] == (
        "KremyDefinitionError: Pair.parse returned an object of type tuple, and Pair is a TextTransform[tuple[str, "
        "int]]: make parse return its tuple[str, int], or raise ValueError when the word is wrong"
        )


def test_a_parse_returning_its_type_is_kept_whole() -> None:
    assert Point("3,4").value == (3, 4)
    assert Point.__enforced_build__("1,2").value == (1, 2)
    with pytest.raises(ValueError, match = "write it as X,Y"):
        Point("x")
