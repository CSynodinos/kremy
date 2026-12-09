"""
`kremy.testing`: `plain` takes the colour, style and link codes out of a terminal run's output, and nothing else.
"""
import pytest
from enforced import InvalidDataError

from kremy.testing import plain


def test_plain_removes_the_codes_and_keeps_every_other_character() -> None:
    coloured = "\x1b[1;31mError\x1b[0m: x\n\x1b[32mok\x1b[0m\n\n  indented\r\ntabs\there\n"
    assert plain(coloured) == "Error: x\nok\n\n  indented\r\ntabs\there\n"


def test_plain_removes_a_link() -> None:
    assert plain("\x1b]8;;https://x.io\x1b\\link\x1b]8;;\x1b\\ end") == "link end"


@pytest.mark.parametrize("text", ["", "no codes", "\N{ONION} onion"])
def test_plain_leaves_text_without_codes_as_it_is(text: str) -> None:
    assert plain(text) == text


@pytest.mark.parametrize("text", [3, None, b"bytes", ["a"]])
def test_plain_takes_text_only(text: object) -> None:
    with pytest.raises(InvalidDataError) as caught:
        plain(text)                                                # type: ignore[arg-type]
    assert "text" in str(caught.value) and "<Function plain>" in str(caught.value)
