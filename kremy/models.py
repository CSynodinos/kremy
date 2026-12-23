"""
Types for what a command line types, each worded by the help and refused with its reason.

Paths, checked when the word is read and held as a `pathlib.Path` (what is made from one, `path.parent`, is a plain
`Path`): `File`, `ExistingFile`, `NewFile`, `FileOrStdin`, `FileOrStdout`, `Executable`, `Dir` (existing or not; the command
makes it), `ExistingDir`, `Pipe` and `Socket` (not on Windows: an app taking one is refused there). Values read from
text, the command reading `.value`: `DataSize` (`10MB`, held as bytes), `Regex` (held compiled). Text kept as typed:
`Glob`.

enforced's data types, worded by kremy: `Email`, `Port`, `Url`, `Slug`, `PhoneNumber`, `SecretStr`, `IpAddress`, `HostPort`,
and the checked numbers and text (`PositiveInt`, `Probability`, `NonEmptyStr`, ...).

    >>> from kremy.models import DataSize, Dir, ExistingFile
    >>> def backup(source: ExistingFile, *, to: Dir, limit: DataSize | None = None) -> str: ...
"""
from ._values.text_transform import TextTransform, Worded, Words
from decimal import Decimal, localcontext
from enforced import TypeModel, data_types as _enforced
from pathlib import Path, PurePath, PureWindowsPath
from enum import StrEnum
from types import TracebackType
from typing import IO, Annotated, Any, BinaryIO, ClassVar, Final, Literal, Self, TextIO, cast, overload
import fnmatch
import io
import os
import re
import stat
import sys


__all__ = [
    # paths
    "Dir", "Executable", "ExistingDir", "ExistingFile", "File", "FileOrStdin", "FileOrStdout", "NewFile", "Pipe", "Socket",
    # values read from text
    "DataSize", "Glob", "Regex",
    # enforced's, worded by kremy
    "AlphabeticStr", "AlphanumericStr", "AwareDatetime", "Email", "HostPort", "IpAddress", "NegativeFloat",
    "NegativeInt", "NegativeNumber", "NonEmptyStr", "NonNegativeFloat", "NonNegativeInt", "NonNegativeNumber", "Number",
    "NumericalStr", "Percentage", "PhoneNumber", "Port", "PositiveFloat", "PositiveInt", "PositiveNumber", "Probability",
    "SecretStr", "Slug", "Url",
    # wording a type of your own
    "Worded", "Words",
    ]


# ── paths ────────────────────────────────────────────────────────────────────

class _CheckedPath(Path):
    """
    A `Path` checked when it is made: `problem` gives the reason it is refused, raised as a `ValueError` (which kremy
    words as `<path>: "x" is not a file: it is a folder`). What is made from one (`path.parent`, `path / "x"`) is a
    plain `Path`, never checked again; a copy, or one sent to another process, is taken as it was checked.

    An empty path is refused: to pathlib it is the current folder, and on a command line a variable that isn't set
    (`--to "$OUT"`).
    """
    words: ClassVar[tuple[str, str]] = ("path", "a path")

    def __init__(self, *segments: str | os.PathLike[str]) -> None:   # pyright: ignore[reportInconsistentConstructor]
        if len(segments) == 1 and os.fspath(segments[0]) == "":
            raise ValueError(self._empty_path_problem())
        super().__init__(*segments)
        if (problem := self.problem()) is not None:
            raise ValueError(problem)
        return

    def problem(self) -> str | None:
        """Why the path is refused, or `None` when it is taken."""
        return None

    def _empty_path_problem(self) -> str:
        """Why an empty path is refused, with what to write."""
        return "it is empty. Write a path"

    def __reduce__(self) -> tuple[Any, ...]:
        return _path_checked_before, (type(self), str(self))

    def with_segments(self, *segments: str | os.PathLike[str]) -> Self:
        return Path(*segments)                          # type: ignore[return-value]  # pyright: ignore[reportReturnType]

    @classmethod
    def cwd(cls) -> Self:
        return Path.cwd()                               # type: ignore[return-value]  # pyright: ignore[reportReturnType]

    @classmethod
    def home(cls) -> Self:
        return Path.home()                              # type: ignore[return-value]  # pyright: ignore[reportReturnType]

    @classmethod
    def __kremy_refusal__(cls, text: str) -> str | None:
        """The reason the text typed was refused: kremy's wording of a value problem asks it."""
        try:
            cls(text)
        except ValueError as error:
            return str(error)
        return None


def _path_checked_before[PathT: _CheckedPath](cls: type[PathT], text: str) -> PathT:
    """A path copied or unpickled: what is there may have changed since it was checked (a `NewFile` written)."""
    path = cls.__new__(cls)
    Path.__init__(path, text)
    return path


class _At(StrEnum):
    """What is at a path, in words."""
    FOLDER = "a folder"
    FILE = "a file"
    PIPE = "a named pipe"
    SOCKET = "a socket"
    DEVICE = "a device"


def _what_is_at(path: Path) -> _At | None:
    """What is at a path, or `None` when nothing is."""
    try:
        mode = path.stat().st_mode
    except OSError:
        return None
    if stat.S_ISDIR(mode):
        return _At.FOLDER
    if stat.S_ISREG(mode):
        return _At.FILE
    if stat.S_ISFIFO(mode):
        return _At.PIPE
    return _At.SOCKET if stat.S_ISSOCK(mode) else _At.DEVICE


def _why_not_a_file_to_read(path: Path) -> str | None:
    """Why a path can't be read as a file, or `None` when it can (a named pipe or a device can)."""
    found = _what_is_at(path)
    if found is None:
        return "there is no such file"
    return "it is a folder" if found is _At.FOLDER else None


class File(_CheckedPath):
    """
    A path to a file, existing or not (to write, or read when it is there); a folder there is refused. Anything else
    read or written as a file is taken: a named pipe, a device (`/dev/null`).
    """
    words = ("file", "a file")

    def problem(self) -> str | None:
        return "it is a folder" if _what_is_at(self) is _At.FOLDER else None


class ExistingFile(_CheckedPath):
    """
    A file that exists; a folder is refused. A named pipe or a device is read as a file is (`app <(curl ...)` gives
    one).
    """
    words = ("file", "an existing file")

    def problem(self) -> str | None:
        return _why_not_a_file_to_read(self)


class NewFile(_CheckedPath):
    """A file that doesn't exist yet, in a folder that does (to write, never over another)."""
    words = ("file", "a new file")

    def problem(self) -> str | None:
        if (found := _what_is_at(self)) is not None:
            return f"it exists already ({found})"
        if self.is_symlink():
            return "it exists already (a link to nothing, which writing would follow)"
        parent = Path(self).absolute().parent
        if _what_is_at(parent) is not _At.FOLDER:
            return f"its folder, {parent}, doesn't exist"
        return None


#* The modes `open` takes, as typeshed types the builtin's: text gives a `TextIO`, binary a `BinaryIO`.
_TextMode = Literal[
    "r", "w", "a", "x", "rt", "wt", "at", "xt", "tr", "tw", "ta", "tx",
    "r+", "w+", "a+", "x+", "r+t", "w+t", "a+t", "x+t", "rt+", "wt+", "at+", "xt+",
    ]
_BinaryMode = Literal[
    "rb", "wb", "ab", "xb", "br", "bw", "ba", "bx",
    "r+b", "w+b", "a+b", "x+b", "rb+", "wb+", "ab+", "xb+",
    ]


class _StreamProxy:
    """A standard stream lent to a `with` block: everything the stream does, but closing it leaves it open."""
    __slots__ = ("_stream",)

    def __init__(self, stream: IO[Any]) -> None:
        self._stream = stream
        return

    def __getattr__(self, name: str) -> Any:
        return getattr(self._stream, name)

    def __iter__(self) -> Any:
        return iter(self._stream)

    def __next__(self) -> Any:                          # looked up on the class by Python, never through __getattr__
        return next(self._stream)

    def close(self) -> None:
        return

    def __enter__(self) -> Any:
        return self

    def __exit__(self, kind: type[BaseException] | None, error: BaseException | None, trace: TracebackType | None) -> None:
        return


class FileOrStdin(_CheckedPath):
    """
    A file that exists, or `-` for the standard input, as many tools take it. `read_text`, `read_bytes` and `open`
    (to read) read the standard input for `-`, and `with path.open()` leaves it open. An `encoding`, `errors` or
    `newline` given reads its bytes so, as it reads a file's.
    """
    words = ("file|-", "an existing file, or - for the standard input")

    def problem(self) -> str | None:
        return None if self.is_stdin else _why_not_a_file_to_read(self)

    @property
    def is_stdin(self) -> bool:
        """Whether it is `-`, the standard input."""
        return str(self) == "-"

    def read_text(self, encoding: str | None = None, errors: str | None = None, newline: str | None = None) -> str:
        if self.is_stdin:
            return _stdin_as_text(encoding, errors, newline).read()
        extra: dict[str, Any] = {} if newline is None else {"newline": newline}      # Path's from 3.13
        return super().read_text(encoding = encoding, errors = errors, **extra)

    def read_bytes(self) -> bytes:
        if self.is_stdin:
            buffer = getattr(sys.stdin, "buffer", None)
            return buffer.read() if buffer is not None else sys.stdin.read().encode()
        return super().read_bytes()

    @overload
    def open(self, mode: _TextMode = "r", *args: Any, **kwargs: Any) -> TextIO: ...
    @overload
    def open(self, mode: _BinaryMode, *args: Any, **kwargs: Any) -> BinaryIO: ...
    @overload
    def open(self, mode: str, *args: Any, **kwargs: Any) -> IO[Any]: ...

    def open(self, mode: str = "r", *args: Any, **kwargs: Any) -> Any:   # pyright: ignore[reportIncompatibleMethodOverride]
        if not self.is_stdin:
            return super().open(mode, *args, **kwargs)
        if any(letter in mode for letter in "wax+"):
            raise ValueError(f"- is the standard input, which is only read: open it with mode 'r' or 'rb', not {mode!r}")
        if "b" in mode:
            return _StreamProxy(getattr(sys.stdin, "buffer", sys.stdin))
        given = dict(zip(("buffering", "encoding", "errors", "newline"), args)) | kwargs     # as `open` takes them
        return _StreamProxy(_stdin_as_text(given.get("encoding"), given.get("errors"), given.get("newline")))


def _stdin_as_text(encoding: str | None, errors: str | None, newline: str | None) -> TextIO:
    """
    The standard input as text: Python's own stream, or its bytes read as asked. A stream of text only (a test's) has
    no bytes to read otherwise.
    """
    buffer = getattr(sys.stdin, "buffer", None)
    if buffer is None or (encoding is None and errors is None and newline is None):
        return sys.stdin
    #* Over the proxy: closing this reader, as Python does when nothing holds it, leaves the standard input open.
    return io.TextIOWrapper(
        cast(BinaryIO, _StreamProxy(buffer)),
        encoding = encoding if encoding is not None else sys.stdin.encoding,
        errors = errors if errors is not None else sys.stdin.errors,
        newline = newline,
        )


class FileOrStdout(_CheckedPath):
    """
    A file to write, existing or not (its folder must exist), or `-` for the standard output, as many tools take it.
    `write_text`, `write_bytes` and `open` (to write) write to the standard output for `-`, and `with path.open("w")`
    leaves it open. The standard output has its encoding and line endings already: `encoding`, `errors` and `newline`
    are refused for `-`.
    """
    words = ("file|-", "a file, or - for the standard output")

    def problem(self) -> str | None:
        if self.is_stdout:
            return None
        if _what_is_at(self) is _At.FOLDER:
            return "it is a folder"
        parent = Path(self).absolute().parent
        if _what_is_at(parent) is not _At.FOLDER:
            return f"its folder, {parent}, doesn't exist"
        return None

    @property
    def is_stdout(self) -> bool:
        """Whether it is `-`, the standard output."""
        return str(self) == "-"

    def write_text(self, data: str, encoding: str | None = None, errors: str | None = None, newline: str | None = None) -> int:
        if self.is_stdout:
            _refuse_options_stdout_has_already(encoding = encoding, errors = errors, newline = newline)
            return sys.stdout.write(data)
        return super().write_text(data, encoding = encoding, errors = errors, newline = newline)

    def write_bytes(self, data: Any) -> int:
        if self.is_stdout:
            buffer = getattr(sys.stdout, "buffer", None)
            if buffer is None:                              # a stream of text only (a test's): the bytes as text
                sys.stdout.write(bytes(data).decode("utf-8", errors = "backslashreplace"))
                return len(bytes(data))
            sys.stdout.flush()                              # what was printed first comes first
            return buffer.write(data)
        return super().write_bytes(data)

    @overload
    def open(self, mode: _TextMode = "r", *args: Any, **kwargs: Any) -> TextIO: ...
    @overload
    def open(self, mode: _BinaryMode, *args: Any, **kwargs: Any) -> BinaryIO: ...
    @overload
    def open(self, mode: str, *args: Any, **kwargs: Any) -> IO[Any]: ...

    def open(self, mode: str = "r", *args: Any, **kwargs: Any) -> Any:   # pyright: ignore[reportIncompatibleMethodOverride]
        if not self.is_stdout:
            return super().open(mode, *args, **kwargs)
        if "x" in mode:
            raise ValueError(
                f"- is the standard output, which can't be created: open it with mode 'w' or 'wb', not {mode!r}"
                )
        if "r" in mode or "+" in mode:
            raise ValueError(
                f"- is the standard output, which is only written: open it with mode 'w' or 'wb', not {mode!r}"
                )
        given = dict(zip(("buffering", "encoding", "errors", "newline"), args)) | kwargs     # as `open` takes them
        _refuse_options_stdout_has_already(**{name: given.get(name) for name in ("encoding", "errors", "newline")})
        if "b" in mode:
            sys.stdout.flush()                              # what was printed first comes first
        stream = getattr(sys.stdout, "buffer", sys.stdout) if "b" in mode else sys.stdout
        return _StreamProxy(stream)


def _refuse_options_stdout_has_already(**options: str | None) -> None:
    """The standard output is written as it is: an encoding, error handling or newline given for it is refused."""
    words = {"encoding": "encoding", "errors": "error handling", "newline": "line endings"}
    given = [words[name] for name, value in options.items() if value is not None]
    if given:
        pronoun = "it" if len(given) == 1 else "them"
        raise ValueError(f"- is the standard output, which has its own {' and '.join(given)}: leave {pronoun} out")
    return


class Executable(_CheckedPath):
    """
    A program to run: a path to a file the user may run, or a name found on `PATH` (`git`), held as the path found. A
    file of the current folder (`./tool`, or `tool`) is held as its whole path: without a folder, what runs a program
    would look for its name on `PATH`, and run another.
    On Windows, a file may be run when its extension is one `PATHEXT` lists (`.exe`, `.bat`, `.cmd`), as Windows
    decides; elsewhere, when its execute permission is set.
    """
    words = ("program", "a program (a file to run, or a name on PATH)")

    def __init__(self, *segments: str | os.PathLike[str]) -> None:   # pyright: ignore[reportInconsistentConstructor]
        import shutil

        given = os.fspath(segments[0]) if len(segments) == 1 else ""
        if given and len(Path(given).parts) == 1:
            #* A name with no folder (`git`) that is no file here is looked for on PATH; `./git` names the one here.
            bare = "/" not in given and os.sep not in given
            found = shutil.which(given) if bare and not Path(given).is_file() else None
            segments = (Path(found if found is not None else given).absolute(),)
        super().__init__(*segments)
        return

    def problem(self) -> str | None:
        found = _what_is_at(self)
        if found is None:
            return "there is no such file, nor a program of that name on PATH"
        if found is not _At.FILE:
            return f"it is {found}"
        if sys.platform == "win32":
            #* Windows runs a file by its extension: every file passes os.access(X_OK) there.
            runnable = _windows_extensions()
            if self.suffix.upper() not in runnable:
                ending = self.suffix or "nothing"
                return f"Windows runs a file ending in {', '.join(runnable)}, and this one ends in {ending}"
            return None
        if not os.access(self, os.X_OK):
            from shlex import quote
            here = self.parent == Path.cwd()
            return f"it may not be run. Make it runnable: chmod +x {quote(self.name if here else str(self))}"
        return None


def _windows_extensions() -> list[str]:
    """The extensions Windows runs a file by: `PATHEXT`'s, upper-case, or its usual ones when it isn't set."""
    listed = os.environ.get("PATHEXT") or ".COM;.EXE;.BAT;.CMD"
    return [extension.upper() for extension in listed.split(";") if extension]


class Dir(_CheckedPath):
    """
    A folder, existing or not; a file there is refused. Nothing is made when the word is read (a typo makes no
    folder): the command makes it with `pathlib`, when it is about to write there.

        >>> def save(*, to: Dir) -> str:
        ...     to.mkdir(parents = True, exist_ok = True)
        ...     to.chmod(0o700)                             # its mode exactly (mkdir's is masked by the umask)
    """
    words = ("dir", "a folder")

    def _empty_path_problem(self) -> str:
        return "it is empty. Write a path (. is this folder)"

    def problem(self) -> str | None:
        found = _what_is_at(self)
        return None if found in (None, _At.FOLDER) else f"it is {found}"


class ExistingDir(_CheckedPath):
    """A folder that exists."""
    words = ("dir", "an existing folder")

    def _empty_path_problem(self) -> str:
        return "it is empty. Write a path (. is this folder)"

    def problem(self) -> str | None:
        found = _what_is_at(self)
        if found is None:
            return "there is no such folder"
        return None if found is _At.FOLDER else f"it is {found}"


class Pipe(_CheckedPath):
    """
    A named pipe (a FIFO) that exists. Not on Windows, which has none in its file system: an app taking one is
    refused there.
    """
    words = ("pipe", "a named pipe")

    @classmethod
    def __kremy_unsupported__(cls) -> str | None:
        """Why an app can't take one where it runs: kremy refuses the app when it is built."""
        if sys.platform == "win32":
            return (
                "Windows has no named pipes in its file system. Take a File, which reads and writes what is there"
                )
        return None

    def problem(self) -> str | None:
        if (unsupported := self.__kremy_unsupported__()) is not None:
            return unsupported
        found = _what_is_at(self)
        if found is None:
            return f"there is no such pipe. Make one: mkfifo {self}"
        return None if found is _At.PIPE else f"it is {found}"


class Socket(_CheckedPath):
    """
    A socket file (a Unix domain socket) that exists. Not on Windows, where a socket file can't be told from another:
    an app taking one is refused there.
    """
    words = ("socket", "a socket")

    @classmethod
    def __kremy_unsupported__(cls) -> str | None:
        """Why an app can't take one where it runs: kremy refuses the app when it is built."""
        if sys.platform == "win32":
            return "Windows can't tell a socket file from another. Take a File, and connect to it in the command"
        return None

    def problem(self) -> str | None:
        if (unsupported := self.__kremy_unsupported__()) is not None:
            return unsupported
        found = _what_is_at(self)
        if found is None:
            return "there is no such socket"
        return None if found is _At.SOCKET else f"it is {found}"


# ── values read from text ────────────────────────────────────────────────────

#* A size's units: decimal (kB = 1000) and binary (KiB = 1024), read whatever their case; a bare number is bytes.
_UNITS: Final[dict[str, int]] = {
    "": 1, "b": 1,
    "kb": 1000, "mb": 1000 ** 2, "gb": 1000 ** 3, "tb": 1000 ** 4, "pb": 1000 ** 5,
    "kib": 1024, "mib": 1024 ** 2, "gib": 1024 ** 3, "tib": 1024 ** 4, "pib": 1024 ** 5,
    }
_SIZE: Final = re.compile(r"\s*(?P<number>[0-9]+(?:\.[0-9]+)?|\.[0-9]+)\s*(?P<unit>[A-Za-z]*)\s*\Z")


class DataSize(TextTransform[int]):
    """
    A size, held as a number of bytes (`.value`): `512`, `10MB` (decimal, 1000s), `2GiB` (binary, 1024s), `1.5KiB`;
    the units read whatever their case, `B` for bytes. A size that isn't a whole number of bytes is refused.
    """
    words = ("size", "a size (10MB, 2GiB)")

    @classmethod
    def transform(cls, raw: str) -> int:
        found = _SIZE.match(raw)
        if found is None:
            raise ValueError("write a number and a unit: 512, 10MB, 2GiB")
        unit = found["unit"].lower()
        if unit not in _UNITS:
            raise ValueError(
                f"{found['unit']} is no unit: B, kB, MB, GB, TB, PB (1000s) or KiB, MiB, GiB, TiB, PiB (1024s)"
                )
        with localcontext(prec = len(found["number"]) + 16):    # every digit kept: the largest unit adds 16
            size = Decimal(found["number"]) * _UNITS[unit]  # digits, as the pattern read them: always a number
        if size != size.to_integral_value():
            raise ValueError(f"it is {size} bytes, and a size is a whole number of bytes")
        return int(size)


class Regex(TextTransform[re.Pattern[str]]):
    """A regular expression, held compiled (`.value`, a `re.Pattern`): one that doesn't compile is refused."""
    words = ("regex", "a regular expression")

    @classmethod
    def transform(cls, raw: str) -> re.Pattern[str]:
        try:
            return re.compile(raw)
        except re.error as error:
            where = f" at position {error.pos}" if error.pos is not None else ""
            raise ValueError(f"{error.msg}{where}") from None


class Glob(TypeModel[str]):
    """A glob pattern (`*.py`, `src/**/*.txt`), kept as typed: text, with `matches`."""
    words = ("glob", "a glob pattern (*.py)")

    @classmethod
    def clean(cls, raw: str) -> str:
        if not raw.strip():
            raise ValueError("write a pattern: *.py")
        return raw

    def matches(self, path: str | PurePath) -> bool:
        """Whether a path matches the whole pattern (`**` for any number of folders)."""
        return _glob_matches(PurePath(path), str(self))


def _glob_matches(path: PurePath, pattern: str) -> bool:
    """`PurePath.full_match` (3.13): the whole path against a pattern, `**` for any number of folders."""
    if sys.version_info >= (3, 13):
        return path.full_match(pattern)
    return _full_match(path, PurePath(pattern))


def _full_match(path: PurePath, pattern: PurePath) -> bool:
    """
    `PurePath.full_match` before 3.13. Both are read as text split at the separator, as it does: the root of an
    absolute path is an empty first name, which only a pattern's own root or `**` takes.
    """
    windows = isinstance(path, PureWindowsPath)

    def names_of(of: PurePath) -> tuple[str, ...]:
        text = str(of) if of.parts else ""              # `.` is no name
        return tuple((text.lower() if windows else text).split("\\" if windows else "/"))

    return _names_match(names_of(path), names_of(pattern))


def _names_match(path: tuple[str, ...], pattern: tuple[str, ...]) -> bool:
    """The names of a path against a pattern's, one at a time: `**` takes any number of them."""
    if not pattern:
        return not path
    head, rest = pattern[0], pattern[1:]
    if head == "**":
        if not rest:
            return bool(path)                           # a last ** needs a separator before it (`src` is no `src/**`)
        #* The root alone is no folder: `**/b` isn't `/b`, though `**/b` is `/a/b`.
        return any(
            _names_match(path[taken:], rest) for taken in range(len(path) + 1) if path[:taken] != ("",)
            )
    if not path or (head == "*" and not path[0]):
        return False
    return fnmatch.fnmatchcase(path[0], head) and _names_match(path[1:], rest)


# ── enforced's, worded by kremy ──────────────────────────────────────────────

class Email(_enforced.Email):
    __doc__ = _enforced.Email.__doc__
    words = ("email", "an email address")


class Port(_enforced.Port):
    __doc__ = _enforced.Port.__doc__
    words = ("port", "a port (1-65535)")


class IpAddress(_enforced.IpAddress):
    __doc__ = _enforced.IpAddress.__doc__
    words = ("ip", "an IP address (10.0.0.1, ::1)")


class HostPort(_enforced.HostPort):
    __doc__ = _enforced.HostPort.__doc__
    words = ("host:port", "a host and port (db.local:5432)")


class Url(_enforced.Url):
    __doc__ = _enforced.Url.__doc__
    words = ("url", "a URL (https://example.com)")


class Slug(_enforced.Slug):
    __doc__ = _enforced.Slug.__doc__
    words = ("slug", "a slug (my-post-2)")


class PhoneNumber(_enforced.PhoneNumber):
    __doc__ = _enforced.PhoneNumber.__doc__
    words = ("phone", "a phone number (+44 20 7946 0958)")


class SecretStr(_enforced.SecretStr):
    __doc__ = _enforced.SecretStr.__doc__
    words = ("secret", "secret text")


# Wrapped enforced data types with words for documentation
Number = Annotated[_enforced.Number, Words("number", "a number (not nan, not infinite)")]
PositiveInt = Annotated[_enforced.PositiveInt, Words("int", "a positive int (1 or more)")]
NegativeInt = Annotated[_enforced.NegativeInt, Words("int", "a negative int (-1 or less)")]
NonNegativeInt = Annotated[_enforced.NonNegativeInt, Words("int", "an int, 0 or more")]
PositiveFloat = Annotated[_enforced.PositiveFloat, Words("number", "a number above 0")]
NegativeFloat = Annotated[_enforced.NegativeFloat, Words("number", "a number below 0")]
NonNegativeFloat = Annotated[_enforced.NonNegativeFloat, Words("number", "a number, 0 or more")]
PositiveNumber = Annotated[_enforced.PositiveNumber, Words("number", "a number above 0 (not infinite)")]
NegativeNumber = Annotated[_enforced.NegativeNumber, Words("number", "a number below 0 (not infinite)")]
NonNegativeNumber = Annotated[_enforced.NonNegativeNumber, Words("number", "a number, 0 or more (not infinite)")]
Probability = Annotated[_enforced.Probability, Words("number", "a number from 0 to 1")]
Percentage = Annotated[_enforced.Percentage, Words("number", "a number from 0 to 100")]
NumericalStr = Annotated[_enforced.NumericalStr, Words("digits", "text of digits only")]
AlphanumericStr = Annotated[_enforced.AlphanumericStr, Words("text", "text of letters and digits only")]
AlphabeticStr = Annotated[_enforced.AlphabeticStr, Words("text", "text of letters only")]
NonEmptyStr = Annotated[_enforced.NonEmptyStr, Words("text", "text, not empty")]
AwareDatetime = Annotated[
    _enforced.AwareDatetime, Words("datetime", "a date and time with its offset (2026-10-17T09:30+02:00)"),
    ]

