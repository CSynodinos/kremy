"""
The program, as the user types it: how it was started (`python3 app.py`, `mycli`), its name in a sentence, and the codes
it exits with.
"""
from typing import Final
import sys


__all__ = [
    "EXIT_FAILED",
    "EXIT_INTERRUPTED",
    "EXIT_OK",
    "EXIT_READER_GONE",
    "EXIT_USAGE",
    "path_parts",
    "program_as_typed",
    "program_file_name",
    ]


#* The exit codes: what ran, the app that failed or is refused (the developer's mistake), a wrong command line, the
#* shell's for Ctrl-C and for a program whose output lost its reader (`mycli | head`): 128 and the signal's number,
#* SIGINT and SIGPIPE.
EXIT_OK: Final = 0
EXIT_FAILED: Final = 1
EXIT_USAGE: Final = 2
EXIT_INTERRUPTED: Final = 130
EXIT_READER_GONE: Final = 141


def program_as_typed() -> str:
    """
    How the program was started, as the user would type it again: a script as `python3 app.py` (`python app.py` on
    Windows), a package's `__main__.py` as `python3 -m mytool`, an installed script by its file name (`mycli`).
    Never the interpreter's full path: a venv's path is noise, and made every usage line long. Read when the app is
    called, never when `Main` builds. A path a shell wouldn't read as one word is quoted for it (`python3 'my app.py'`):
    the name is part of the lines a user copies.

    Returns:
        str: The name, or `""` when `sys` can't tell (`python -c`, an empty `sys.argv[0]`).
    """
    started_as = sys.argv[0] if sys.argv else ""
    if started_as in ("", "-c", "-"):
        return ""
    #* Python's own command on each: python3 where python may be Python 2 or missing, python on Windows (the launcher).
    interpreter = "python" if sys.platform == "win32" else "python3"
    parts = path_parts(started_as, windows = sys.platform == "win32")
    name = parts[-1] if parts else ""
    if name == "__main__.py":
        return f"{interpreter} -m {parts[-2] if len(parts) > 1 else ''}"
    if name.lstrip(".").endswith(".py"):               # a suffix, as PurePath's: a name's leading dots are none
        return f"{interpreter} {_quote_path(started_as)}"
    return _quote_path(name)


#* What a shell reads as itself in a word; on Windows, all but spaces, tabs and quotes.
_PLAIN = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_@%+=:,./-")


def _quote_path(path: str) -> str:
    """A path as one word of the platform's shell; what quotes it is imported only when it must be."""
    if sys.platform == "win32":
        if not path or not any(char in ' \t"' for char in path):
            return path
        from subprocess import list2cmdline
        return list2cmdline([path])
    if _PLAIN.issuperset(path):
        return path
    from shlex import quote
    return quote(path)


def program_file_name(program: str) -> str:
    """The program as a sentence names it: its last word's file name (`mycli`, `app.py`, `mytool` of `-m mytool`)."""
    last = program.split()[-1] if program.split() else program
    if last.endswith(('"', "'")) and " " in program:
        #* Quoted by `program_as_typed`: `python3 'my app.py'`, or Windows' `python "my app.py"`.
        if sys.platform == "win32":
            last = program[:-1].rpartition('"')[2]
        else:
            import shlex
            try:
                last = shlex.split(program)[-1]
            except ValueError:
                pass                                    # a name given by hand (`it's`), never quoted
    parts = path_parts(last, windows = sys.platform == "win32")
    return (parts[-1] if parts else "") or last


def path_parts(path: str, *, windows: bool) -> list[str]:
    """
    A path's names, as `PurePosixPath` or `PureWindowsPath` reads them (the platform's own, so that each can be tested
    on the other): its drive and root left out, separators repeated or trailing and `.` dropped. Plain text, not
    pathlib: every run reads the program's name, and pathlib is a module more to start.
    """
    if windows:
        from ntpath import splitdrive
        path = splitdrive(path)[1].replace("\\", "/")
    return [part for part in path.split("/") if part not in ("", ".")]
