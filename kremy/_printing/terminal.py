"""
What a terminal is to what is printed: whether a stream is one, and the codes that colour text there.
"""
from typing import Final
import re


__all__ = ["is_terminal", "strip_escapes"]


#* Colours and styles (`ESC [ ... m`, any other `ESC [ ...`), and links (`ESC ] ...`, ended by BEL or `ESC \\`).
_ESCAPES: Final = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")


def strip_escapes(text: str) -> str:
    """The text without a terminal's escape sequences."""
    return _ESCAPES.sub("", text)


def is_terminal(stream: object) -> bool:
    """Whether a stream is a terminal: one that can't say (a replacement of `sys.stdout`) is not."""
    isatty = getattr(stream, "isatty", None)
    return bool(callable(isatty) and isatty())
