"""
A command's result printed as JSON: `JsonOut[T]`, one line, written by `enforced.to_json`.

The only way a command prints a `dict` (or a dataclass, or anything else whose text would be its repr): a value
returned as it is stays refused, its fix naming `JsonOut`. The text is made when the `JsonOut` is, so a value JSON
can't hold fails at the app's own line (`return JsonOut(data)`, a generator's `yield`), refused as the app's bug.
"""
from ._spec import KremyDefinitionError
from enforced import validate, to_json
from pathlib import Path
from typing import Final
import re
import sys


__all__ = ["JsonOut"]


class JsonOut[T]:
    """
    A result printed as one line of JSON, the same on a terminal and in a pipe. A list or a generator of them is
    JSON Lines: one object a line, a generator's as it yields them.

        >>> def stats() -> JsonOut[dict[str, int]]:
        ...     return JsonOut({"write-docs": 2, "fix-ci": 3})          # {"write-docs": 2, "fix-ci": 3}

    What it writes is `enforced.to_json`'s: a dict, a list, a dataclass, an `Enum`'s value, a date in ISO 8601, a
    path, a `TypeModel` as its value, a secret as `"**********"`. Anything else (`bytes`, `timedelta`, a value inside
    itself, NaN) is refused here, at the line that makes it: a `KremyDefinitionError`, exit 1.

    Args:
        value (T): What to print.
        reveal_secrets (bool): Write a `SecretStr`'s text instead of masking it.

    Raises:
        KremyDefinitionError: A value JSON can't hold, naming where it is (`orders[2].total`), with the fix.
        InvalidDataError: `reveal_secrets` that isn't a bool (enforced checks it).

    Attributes:
        value (T): The value, as given.
    """
    __slots__ = ("_text", "_value")

    @validate
    def __init__(self, value: T, *, reveal_secrets: bool = False) -> None:
        try:
            text = to_json(value, reveal_secrets = reveal_secrets)
        except (TypeError, ValueError) as error:
            raise _refusal(error) from None
        self._value: T = value
        self._text: str = text
        return

    @property
    def value(self) -> T:
        """The value, as given."""
        return self._value

    def __str__(self) -> str:
        return self._text

    def __repr__(self) -> str:
        return f"JsonOut({self._text})"

    def __eq__(self, other: object) -> bool:
        """Equal to another `JsonOut` that writes the same text (`reveal_secrets` included), as a test compares two."""
        if not isinstance(other, JsonOut):
            return NotImplemented
        return self._text == other._text                # pyright: ignore[reportUnknownMemberType]

    def __hash__(self) -> int:
        return hash(self._text)


#* enforced's refusal of a type (`to_json: a timedelta can't be written as JSON at [1].total: <its repr>`): what,
#* and where, read so that the message never shows a repr. Where runs to the first ": " (a key may hold spaces; one
#* holding ": " itself is cut there: enforced gives the place only as text).
_NO_FORM: Final = re.compile(r"to_json: (?P<what>an? \S+) can't be written as JSON(?: at (?P<at>.+?))?: ")
#* Its refusal of a key: `to_json: a key must be text or a number, got a tuple at counts: (1, 2)`.
_BAD_KEY: Final = re.compile(r"to_json: a key must be text or a number, got (?P<what>an? \S+)(?: at (?P<at>.+?))?: ")
_CONVERT: Final = "Convert it first: text, a number, a bool, None, a list, a dict, or a dataclass of these"


def _refusal(error: TypeError | ValueError) -> KremyDefinitionError:
    """What `to_json` refused, worded as the app's bug, with the fix, at the app's line that made the `JsonOut`."""
    message = str(error)
    if (found := _NO_FORM.match(message)) is not None:
        where = found["at"] or "the value"
        text = f"JsonOut can't write {where}: {found['what']} has no JSON form. {_CONVERT}"
    elif (found := _BAD_KEY.match(message)) is not None:
        where = found["at"] or "the value"
        text = f"JsonOut can't write {where}: a key is text or a number, and this one is {found['what']}. Make it text"
    else:
        reason = message.removeprefix("to_json: ")
        fix = "Write a copy without the loop" if "contains itself" in reason else "Write None or text in its place"
        text = f"JsonOut can't write the value: {reason}. {fix}"
    refusal = KremyDefinitionError(text)
    refusal.at = _caller()
    return refusal


def _caller() -> tuple[str, int, str] | None:
    """
    The app's frame that made the `JsonOut`: its file, line and function, past kremy's own and enforced's (the check
    of `__init__`, its generated wrappers).
    """
    import enforced

    enforced_files = (str(Path(enforced.__file__).parent), "<enforced")
    frame = sys._getframe(1)                            # pyright: ignore[reportPrivateUsage]
    while frame is not None:
        file = frame.f_code.co_filename
        if file != __file__ and not file.startswith(enforced_files):
            return file, frame.f_lineno, frame.f_code.co_qualname
        frame = frame.f_back
    return None
