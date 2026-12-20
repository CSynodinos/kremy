"""
The program, as the user types it: how it was started (`python3 app.py`, `mycli`), and its name in a sentence.
"""
import sys


__all__ = [
    "path_parts",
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
    parts = path_parts(started_as, windows = sys.platform == "win32")
    name = parts[-1] if parts else ""
    if name == "__main__.py":
        return f"{interpreter} -m {parts[-2] if len(parts) > 1 else ''}"
    if name.lstrip(".").endswith(".py"):               # a suffix, as PurePath's: a name's leading dots are none
        return f"{interpreter} {started_as}"
    return name


def program_word(program: str) -> str:
    """The program as a sentence names it: its last word's file name (`mycli`, `app.py`, `mytool` of `-m mytool`)."""
    last = program.split()[-1] if program.split() else program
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
