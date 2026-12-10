"""
The program, as the user types it: how it was started (`python3 app.py`, `mycli`), and its name in a sentence.
"""
from pathlib import PurePosixPath, PureWindowsPath
import sys


__all__ = [
    "program_name",
    "program_word",
    ]


def program_name() -> str:
    """
    How the program was started, as the user would type it again: a script as `python3 app.py` (`python app.py` on
    Windows), a package's `__main__.py` as `python3 -m mytool`, an installed script by its file name (`mycli`).
    Never the interpreter's full path: a venv's path is noise, and made every usage line long. Read when the app is
    called, never when `Main` builds.

    Returns:
        str: The name, or `""` when `sys` can't tell (`python -c`, an empty `sys.argv[0]`).
    """
    started_as = sys.argv[0] if sys.argv else ""
    if started_as in ("", "-c", "-"):
        return ""
    #* Python's own command on each: python3 where python may be Python 2 or missing, python on Windows (the launcher).
    interpreter = "python" if sys.platform == "win32" else "python3"
    #* Read as the platform's own path (the same as Path there), so that each can be tested on the other.
    path = PureWindowsPath(started_as) if sys.platform == "win32" else PurePosixPath(started_as)
    if path.name == "__main__.py":
        return f"{interpreter} -m {path.parent.name}"
    if path.suffix == ".py":
        return f"{interpreter} {started_as}"
    return path.name


def program_word(program: str) -> str:
    """The program as a sentence names it: its last word's file name (`mycli`, `app.py`, `mytool` of `-m mytool`)."""
    last = program.split()[-1] if program.split() else program
    return (PureWindowsPath(last) if sys.platform == "win32" else PurePosixPath(last)).name or last
