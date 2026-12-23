"""
The words of a fix line quoted for the platform's shell, a placeholder (`<name>`) left as the help writes it.
"""
from .hidden_secrets import Placeholder
from .._drawing import is_control
import shlex
import sys


__all__ = ["shell_join"]


def shell_join(words: list[str]) -> str:
    """
    Words as one command line a shell reads back as the same words: `shlex.join` on POSIX, `subprocess.list2cmdline`
    on Windows. A placeholder (`<name>`) stays as the help writes it: it is replaced by hand, never run as it is.
    """
    return " ".join(word if isinstance(word, Placeholder) else _quote_word(word) for word in words)


def _quote_word(word: str) -> str:
    """
    A word quoted for the platform's shell: `_posix_quote`, or on Windows as `subprocess.list2cmdline` quotes it; there
    a word with a control character, which no Windows shell can type, is shown escaped as a placeholder (`<a\\nb>`):
    the line stays one line, the word replaced by hand.
    """
    if sys.platform != "win32":
        return _posix_quote(word)
    import subprocess

    if any(is_control(char) for char in word):
        return f"<{_posix_quote(word)[2:-1]}>"
    return subprocess.list2cmdline([word])


def _posix_quote(word: str) -> str:
    """
    A word quoted for a POSIX shell: `shlex.quote`, or, when it holds a control character or a line separator (a
    newline, an escape, NEL, U+2028), as bash and zsh write one, `$'...'` with each such character escaped: the fix line
    stays one line, and never sends the terminal a code of its own.
    """
    if not any(is_control(char) for char in word):
        return shlex.quote(word)
    named = {"\n": "\\n", "\t": "\\t", "\r": "\\r", "\\": "\\\\", "'": "\\'"}

    def escape(char: str) -> str:
        if char in named:
            return named[char]
        if not is_control(char):
            return char
        return f"\\x{ord(char):02x}" if ord(char) < 0x80 else f"\\u{ord(char):04x}"

    return "$'" + "".join(escape(char) for char in word) + "'"
