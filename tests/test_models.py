"""
`kremy.models`: the types for what a command line types. Paths checked when the word is read and held as a `Path`;
`DataSize` and `Regex` read from text; `Glob` kept as typed; enforced's data types worded by kremy. Each is worded by
the help (`Worded`, `Words`) and refused with its reason.
"""
from collections.abc import Iterator
from pathlib import Path, PurePath, PurePosixPath, PureWindowsPath
from typing import Annotated, Any
import copy
import io
import os
import pickle
import re
import socket
import stat
import subprocess
import sys

import pytest
from enforced import InvalidDataError, data_types as enforced_types

from kremy import KremyDefinitionError, Main
from kremy._help import type_wording
from kremy._values.text_transform import words_of
from kremy.models import (
    AlphabeticStr, AlphanumericStr, AwareDatetime, DataSize, Dir, Email, Executable, ExistingDir, ExistingFile, File,
    HostPort, IpAddress,
    FileOrStdin, FileOrStdout, Glob, NegativeFloat, NegativeInt, NegativeNumber, NewFile, NonEmptyStr, NonNegativeFloat,
    NonNegativeInt, NonNegativeNumber, Number,
    NumericalStr, Percentage, PhoneNumber, Pipe, Port, PositiveFloat, PositiveInt, PositiveNumber, Probability, Regex,
    SecretStr, Slug,
    Socket, Url, Words,
    )
from kremy.testing import Runner
import kremy.models


#* A pipe or a socket file: not on Windows, where an app taking one is refused (tested by name below).
_POSIX = pytest.mark.skipif(sys.platform == "win32", reason = "no named pipes or socket files on Windows")


@pytest.fixture(autouse = True)
def _in_tmp(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Every test in a folder of its own, holding a file `a.txt` and a folder `d`, the umask 022."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "a.txt").write_bytes(b"hello\n")         # the same bytes on Windows (no \r\n)
    (tmp_path / "d").mkdir()
    old = os.umask(0o022)
    yield
    os.umask(old)


def _refusal(annotation: object, word: str) -> str:
    """The message a command taking one flag of this annotation prints for the word typed."""
    namespace: dict[str, Any] = {"T": annotation}
    exec("def take(*, value: T) -> None: ...", namespace)
    result = Runner(Main(namespace["take"]), program = "app").invoke(["--value", word], width = 1000)
    assert result.exit_code == 2, result.stdout
    return result.stderr.split("\nusage:")[0].replace("\n", " ")      # the message, as one line however wrapped


def _taken(annotation: object, word: str) -> Any:
    """What a command taking one flag of this annotation is given for the word typed."""
    given: list[Any] = []
    namespace: dict[str, Any] = {"T": annotation, "given": given}
    exec("def take(*, value: T) -> None:\n    given.append(value)", namespace)
    result = Runner(Main(namespace["take"]), program = "app").invoke(["--value", word])
    assert (result.exit_code, result.stderr) == (0, ""), result.stderr
    return given[0]


# ── paths ────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize(("annotation", "word", "message"), [
    (File, "d", 'error: --value: "d" is not a file: it is a folder'),
    (ExistingFile, "nope", 'error: --value: "nope" is not an existing file: there is no such file'),
    (ExistingFile, "d", 'error: --value: "d" is not an existing file: it is a folder'),
    (NewFile, "a.txt", 'error: --value: "a.txt" is not a new file: it exists already (a file)'),
    (ExistingDir, "nope", 'error: --value: "nope" is not an existing folder: there is no such folder'),
    (ExistingDir, "a.txt", 'error: --value: "a.txt" is not an existing folder: it is a file'),
    (Dir, "a.txt", 'error: --value: "a.txt" is not a folder: it is a file'),
    pytest.param(Pipe, "a.txt", 'error: --value: "a.txt" is not a named pipe: it is a file', marks = _POSIX),
    pytest.param(
        Pipe, "nope", 'error: --value: "nope" is not a named pipe: there is no such pipe. Make one: mkfifo nope',
        marks = _POSIX,
        ),
    pytest.param(Socket, "a.txt", 'error: --value: "a.txt" is not a socket: it is a file', marks = _POSIX),
    pytest.param(Socket, "nope", 'error: --value: "nope" is not a socket: there is no such socket', marks = _POSIX),
    (FileOrStdin, "nope", 'error: --value: "nope" is not an existing file, or - for the standard input: there is no '
                          'such file'),
    (FileOrStdin, "d", 'error: --value: "d" is not an existing file, or - for the standard input: it is a folder'),
    (FileOrStdout, "d", 'error: --value: "d" is not a file, or - for the standard output: it is a folder'),
    ])
def test_a_path_is_refused_with_its_reason(annotation: object, word: str, message: str) -> None:
    assert _refusal(annotation, word) == message


@pytest.mark.skipif(sys.platform == "win32", reason = "devices")
def test_a_device_is_a_file() -> None:
    assert str(_taken(File, "/dev/null")) == "/dev/null"                 # --out /dev/null
    assert str(_taken(ExistingFile, "/dev/null")) == "/dev/null"


@pytest.mark.skipif(sys.platform == "win32", reason = "links")
def test_a_new_file_is_no_link_to_nothing() -> None:
    os.symlink("nowhere", "dangling")
    assert _refusal(NewFile, "dangling") == (
        'error: --value: "dangling" is not a new file: it exists already (a link to nothing, which writing would '
        "follow)"
        )


def test_a_new_file_needs_its_folder() -> None:
    assert _refusal(NewFile, "no/x") == (
        f'error: --value: "no/x" is not a new file: its folder, {Path.cwd() / "no"}, doesn\'t exist'
        )


@pytest.mark.parametrize(("annotation", "word"), [
    (File, "a.txt"), (File, "later.txt"), (ExistingFile, "a.txt"), (NewFile, "fresh.txt"), (ExistingDir, "d"),
    (FileOrStdin, "a.txt"), (FileOrStdin, "-"), (FileOrStdout, "a.txt"), (FileOrStdout, "new.txt"), (FileOrStdout, "-"),
    ])
def test_a_path_taken_is_its_class_and_a_path(annotation: type, word: str) -> None:
    value = _taken(annotation, word)
    assert (type(value), str(value), isinstance(value, Path)) == (annotation, word, True)


def test_the_reason_of_an_item_of_a_list_and_of_an_optional() -> None:
    def take(*, files: list[ExistingFile] = [], out: File | None = None) -> None: ...

    runner = Runner(Main(take), program = "app")
    assert runner.invoke("--files a.txt --files d").stderr.splitlines()[0] == (
        'error: --files (the second): "d" is not an existing file: it is a folder'
        )
    assert runner.invoke("--out d").stderr.splitlines()[0] == 'error: --out: "d" is not a file: it is a folder'


def test_a_positional_path() -> None:
    def show(source: ExistingFile) -> str:
        return source.read_text().strip()

    runner = Runner(Main(show), program = "app")
    assert runner.invoke("a.txt").stdout == "hello\n"
    assert runner.invoke("d").stderr.splitlines()[0] == 'error: <source>: "d" is not an existing file: it is a folder'


def test_what_is_made_from_one_is_a_plain_path() -> None:
    made = ExistingFile("a.txt")
    for derived in (made.parent, made / "x", made.with_suffix(".md"), Path.cwd() / made, File.cwd(), File.home()):
        assert type(derived) is type(Path())                    # never checked again (`.parent` is no file)


def test_made_in_code_it_is_checked_too() -> None:
    with pytest.raises(ValueError, match = "^it is a folder$"):
        File("d")


_EMPTY = "it is empty. Write a path"

@pytest.mark.parametrize(("annotation", "message"), [
    (File, f"a file: {_EMPTY}"),
    (ExistingFile, f"an existing file: {_EMPTY}"),
    (NewFile, f"a new file: {_EMPTY}"),
    (FileOrStdin, f"an existing file, or - for the standard input: {_EMPTY}"),
    (FileOrStdout, f"a file, or - for the standard output: {_EMPTY}"),
    (Executable, f"a program (a file to run, or a name on PATH): {_EMPTY}"),
    (Dir, f"a folder: {_EMPTY} (. is this folder)"),
    (ExistingDir, f"an existing folder: {_EMPTY} (. is this folder)"),
    pytest.param(Pipe, f"a named pipe: {_EMPTY}", marks = _POSIX),
    pytest.param(Socket, f"a socket: {_EMPTY}", marks = _POSIX),
    ])
def test_an_empty_path_is_refused_and_never_the_current_folder(annotation: object, message: str) -> None:
    assert _refusal(annotation, "") == f'error: --value: "" is not {message}'


def test_a_path_is_copied_and_pickled_as_it_was_checked() -> None:
    new = NewFile("out.txt")
    new.write_text("written")                           # there now: checked again, it would be refused
    for again in (copy.copy(new), copy.deepcopy(new), pickle.loads(pickle.dumps(new))):
        assert (type(again), again, again.read_text()) == (NewFile, new, "written")
    with pytest.raises(ValueError, match = "it exists already"):
        NewFile("out.txt")
    program = Executable(sys.executable)
    assert (type(copy.deepcopy(program)), copy.deepcopy(program)) == (Executable, program)


def test_a_union_of_two_checked_paths_says_only_that_neither_took_it() -> None:
    assert _refusal(ExistingFile | ExistingDir, "nope") == (
        'error: --value: "nope" is not one of an existing file | an existing folder'
        )


# ── Dir ──────────────────────────────────────────────────────────────────────

def test_a_dir_is_read_and_nothing_is_made() -> None:
    made = _taken(Dir, "out/2026")
    assert (type(made), made, Path("out").exists()) == (Dir, Path("out/2026"), False)   # a typo makes no folder
    assert type(_taken(Dir, "d")) is Dir
    if sys.platform != "win32":
        assert _refusal(Dir, os.devnull) == 'error: --value: "/dev/null" is not a folder: it is a device'
    assert not hasattr(Dir, "make")                     # pathlib's mkdir and chmod make it, in the command


# ── Executable ───────────────────────────────────────────────────────────────

@pytest.mark.skipif(sys.platform == "win32", reason = "file modes")
def test_an_executable_by_path_or_by_name_on_path(monkeypatch: pytest.MonkeyPatch) -> None:
    tool = Path("bin/tool")
    tool.parent.mkdir()
    tool.write_text("#!/bin/sh\n")
    tool.chmod(0o755)
    monkeypatch.setenv("PATH", str(tool.parent.absolute()))
    assert str(_taken(Executable, "bin/tool")) == "bin/tool"
    assert str(_taken(Executable, "tool")) == str(tool.absolute())       # held as the path found
    assert _refusal(Executable, "a.txt") == (
        'error: --value: "a.txt" is not a program (a file to run, or a name on PATH): it may not be run. Make it '
        "runnable: chmod +x a.txt"
        )
    assert _refusal(Executable, "nosuch") == (
        'error: --value: "nosuch" is not a program (a file to run, or a name on PATH): there is no such file, nor a '
        "program of that name on PATH"
        )
    assert _refusal(Executable, "d") == (
        'error: --value: "d" is not a program (a file to run, or a name on PATH): it is a folder'
        )


def test_an_executable_named_in_this_folder_is_never_one_of_that_name_on_path(monkeypatch: pytest.MonkeyPatch) -> None:
    for folder in ("bin", "."):
        Path(folder).mkdir(exist_ok = True)
        tool = Path(folder, "tool")
        tool.write_text(f"#!/bin/sh\necho from {folder}\n")
        tool.chmod(0o755)
    monkeypatch.setenv("PATH", f"{Path('bin').absolute()}{os.pathsep}{os.environ['PATH']}")
    for word in ("./tool", "tool"):                     # what a program is started by: never the name alone
        assert _taken(Executable, word) == Path("tool").absolute()
    if sys.platform != "win32":
        started = subprocess.run([_taken(Executable, "./tool")], capture_output = True, text = True)
        assert started.stdout == "from .\n"


def test_a_folder_of_a_program_s_name_doesn_t_hide_it(monkeypatch: pytest.MonkeyPatch) -> None:
    Path("bin").mkdir()
    Path("bin/d").write_text("#!/bin/sh\n")
    Path("bin/d").chmod(0o755)
    monkeypatch.setenv("PATH", str(Path("bin").absolute()))
    assert _taken(Executable, "d") == Path("bin/d").absolute()


def test_the_fix_of_a_file_that_may_not_be_run_is_quoted() -> None:
    Path("d/my tool").write_text("")
    if sys.platform != "win32":
        assert _refusal(Executable, "d/my tool").endswith("Make it runnable: chmod +x 'd/my tool'")


@pytest.mark.parametrize(("pathext", "name", "message"), [
    (".COM;.EXE;.BAT;.CMD", "run.bat", None),
    (".COM;.EXE;.BAT;.CMD", "run.BAT", None),
    (".COM;.EXE;.BAT;.CMD", "a.txt", "Windows runs a file ending in .COM, .EXE, .BAT, .CMD, and this one ends in .txt"),
    ("", "notes", "Windows runs a file ending in .COM, .EXE, .BAT, .CMD, and this one ends in nothing"),
    (".PY;.EXE", "tool.py", None),
    ])
def test_an_executable_on_windows_is_one_its_extension_says(
    pathext: str, name: str, message: str | None, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
    Path(name).write_text("x")                          # no execute permission: Windows doesn't read it
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("PATHEXT", pathext)
    if message is None:
        assert _taken(Executable, f"./{name}") == Path(name).absolute()
    else:
        assert _refusal(Executable, f"./{name}") == (
            f'error: --value: "./{name}" is not a program (a file to run, or a name on PATH): {message}'
            )


# ── pipes and sockets ────────────────────────────────────────────────────────

@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason = "no named pipes")
def test_a_named_pipe() -> None:
    os.mkfifo("fifo")
    assert type(_taken(Pipe, "fifo")) is Pipe
    assert type(_taken(ExistingFile, "fifo")) is ExistingFile            # read as a file is (`<(curl ...)`)
    assert _refusal(ExistingDir, "fifo") == 'error: --value: "fifo" is not an existing folder: it is a named pipe'


@pytest.mark.skipif(not hasattr(socket, "AF_UNIX"), reason = "no Unix sockets")
def test_a_socket() -> None:
    with socket.socket(socket.AF_UNIX) as server:
        server.bind("s.sock")
        assert type(_taken(Socket, "s.sock")) is Socket
        assert _refusal(Pipe, "s.sock") == 'error: --value: "s.sock" is not a named pipe: it is a socket'


@pytest.mark.parametrize(("annotation", "message"), [
    ("Pipe", "listen: fifo is a Pipe, and Windows has no named pipes in its file system. Take a File, which reads and "
             "writes what is there"),
    ("list[Pipe]", "listen: fifo is a Pipe, and Windows has no named pipes in its file system. Take a File, which "
                   "reads and writes what is there"),
    ("Socket | None", "listen: fifo is a Socket, and Windows can't tell a socket file from another. Take a File, and "
                    "connect to it in the command"),
    ])
def test_an_app_taking_a_pipe_or_a_socket_is_refused_on_windows(
    annotation: str, message: str, monkeypatch: pytest.MonkeyPatch,
    ) -> None:
    namespace: dict[str, Any] = {"Pipe": Pipe, "Socket": Socket}
    exec(f"def listen(*, fifo: {annotation}) -> None: ...", namespace)
    if sys.platform != "win32":
        Main(namespace["listen"])                       # elsewhere: built
    monkeypatch.setattr(sys, "platform", "win32")
    with pytest.raises(KremyDefinitionError) as caught:
        Main(namespace["listen"])
    assert str(caught.value) == message


def test_a_pipe_or_a_socket_made_in_code_on_windows_says_why(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "win32")
    with pytest.raises(ValueError, match = "^Windows has no named pipes in its file system. Take a File"):
        Pipe("fifo")
    with pytest.raises(ValueError, match = "^Windows can't tell a socket file from another. Take a File"):
        Socket("s.sock")


# ── FileOrStdin ──────────────────────────────────────────────────────────────

def test_a_file_or_the_standard_input() -> None:
    def cat(source: FileOrStdin) -> str:
        with source.open() as stream:
            return f"{source.is_stdin} {stream.read().strip()} {source.read_text().strip()!r}"

    runner = Runner(Main(cat), program = "app")
    assert runner.invoke(["a.txt"]).stdout == "False hello 'hello'\n"
    assert runner.invoke(["-"], stdin = "piped\n").stdout == "True piped ''\n"       # read once: then it is empty


def test_the_standard_input_as_bytes_and_open_to_write_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "stdin", io.StringIO("text in"))
    stdin = FileOrStdin("-")
    assert stdin.read_bytes() == b"text in"
    with pytest.raises(ValueError, match = "only read: open it with mode 'r' or 'rb', not 'w'"):
        stdin.open("w")
    with pytest.raises(ValueError, match = "only read: open it with mode 'r' or 'rb', not 'r\\+'"):
        stdin.open("r+")
    with stdin.open() as stream:
        stream.close()
    assert not sys.stdin.closed                         # lent, never closed
    monkeypatch.setattr(sys, "stdin", io.StringIO("one\ntwo\n"))
    assert list(FileOrStdin("-").open()) == ["one\n", "two\n"]
    assert FileOrStdin("a.txt").read_bytes() == b"hello\n"


@pytest.mark.parametrize("named", ["-", "latin.txt"])
def test_the_standard_input_is_read_as_a_file_is(named: str, monkeypatch: pytest.MonkeyPatch) -> None:
    data = b"caf\xe9\r\nth\xe9\r\n"
    Path("latin.txt").write_bytes(data)

    def source() -> FileOrStdin:
        """The file, or the standard input holding the same bytes, not read yet."""
        monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(data), encoding = "utf-8"))
        return FileOrStdin(named)

    assert source().read_text(encoding = "latin-1") == "caf\xe9\nth\xe9\n"
    assert source().read_text(encoding = "utf-8", errors = "ignore") == "caf\nth\n"
    with source().open(encoding = "latin-1", newline = "") as stream:
        assert next(stream) == "caf\xe9\r\n"           # a CSV's header, skipped
        assert list(stream) == ["th\xe9\r\n"]
    with source().open("r", -1, "latin-1") as stream:
        assert stream.read() == "caf\xe9\nth\xe9\n"
    with source().open("rb") as stream:
        assert next(stream) == b"caf\xe9\r\n"
    del stream
    assert not sys.stdin.buffer.closed                  # lent, never closed


def test_the_first_line_of_the_standard_input_can_be_skipped(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "stdin", io.StringIO("name,size\na,1\n"))
    with FileOrStdin("-").open(encoding = "latin-1") as stream:          # text only: it has no bytes to read otherwise
        assert next(stream) == "name,size\n"
        assert list(stream) == ["a,1\n"]


# ── FileOrStdout ─────────────────────────────────────────────────────────────

def test_a_file_or_the_standard_output() -> None:
    def save(target: FileOrStdout) -> str:
        target.write_text("text\n")
        with target.open("a" if not target.is_stdout else "w") as stream:
            stream.write("more\n")
        return f"{target.is_stdout}"

    runner = Runner(Main(save), program = "app")
    assert runner.invoke(["-"]).stdout == "text\nmore\nTrue\n"
    assert runner.invoke(["out.txt"]).stdout == "False\n"
    assert Path("out.txt").read_text() == "text\nmore\n"


def test_bytes_go_to_the_standard_output_or_the_file(monkeypatch: pytest.MonkeyPatch, capsysbinary: pytest.CaptureFixture[bytes]) -> None:
    assert FileOrStdout("-").write_bytes(b"raw") == 3
    sys.stdout.flush()
    assert capsysbinary.readouterr().out == b"raw"
    FileOrStdout("out.bin").write_bytes(b"\x00\x01")
    assert Path("out.bin").read_bytes() == b"\x00\x01"
    written = io.StringIO()
    monkeypatch.setattr(sys, "stdout", written)                    # no buffer: written as text
    assert FileOrStdout("-").write_bytes(b"text") == 4
    assert written.getvalue() == "text"


def test_bytes_come_after_the_text_printed_before_them(tmp_path: Path) -> None:
    script = tmp_path / "order.py"
    script.write_text(
        "from kremy import run\n"
        "from kremy.models import FileOrStdout\n"
        "def save(target: FileOrStdout) -> str:\n"
        "    print('header')\n"
        "    target.write_bytes(b'BYTES\\n')\n"
        "    with target.open('wb') as stream:\n"
        "        stream.write(b'MORE\\n')\n"
        "    return 'footer'\n"
        "run(save)\n"
        )
    done = subprocess.run([sys.executable, str(script), "-"], capture_output = True, timeout = 60)
    assert (done.returncode, done.stdout.replace(b"\r\n", b"\n")) == (0, b"header\nBYTES\nMORE\nfooter\n")


def test_a_file_in_a_folder_that_is_not_there_is_refused_with_its_folder() -> None:
    assert _refusal(FileOrStdout, "no/x.txt") == (
        f'error: --value: "no/x.txt" is not a file, or - for the standard output: its folder, {Path.cwd() / "no"}, '
        "doesn't exist"
        )


def test_encoding_errors_and_newline_are_refused_for_the_standard_output(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "stdout", io.StringIO())
    stdout = FileOrStdout("-")
    with pytest.raises(ValueError, match = "^- is the standard output, which has its own encoding: leave it out$"):
        stdout.write_text("x", encoding = "utf-16")
    with pytest.raises(ValueError, match = "^- is the standard output, which has its own error handling and line endings: leave them out$"):
        stdout.open("w", errors = "strict", newline = "\r\n")
    assert FileOrStdout("a.txt").write_text("x", encoding = "utf-16") == 1       # a file takes them


def test_a_file_is_never_opened_to_create_exclusively_on_the_standard_output(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "stdout", io.StringIO())
    with pytest.raises(ValueError, match = "which can't be created: open it with mode 'w' or 'wb', not 'x'"):
        FileOrStdout("-").open("x")


def test_an_encoding_given_by_position_is_refused_too(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "stdout", io.StringIO())
    with pytest.raises(ValueError, match = "^- is the standard output, which has its own encoding: leave it out$"):
        FileOrStdout("-").open("w", -1, "utf-16")


def test_bytes_that_are_no_text_are_written_as_escapes_and_counted_as_bytes(monkeypatch: pytest.MonkeyPatch) -> None:
    written = io.StringIO()
    monkeypatch.setattr(sys, "stdout", written)
    assert FileOrStdout("-").write_bytes("é".encode()) == 2
    assert FileOrStdout("-").write_bytes(b"\xff\xfe") == 2
    assert written.getvalue() == "é\\xff\\xfe"
    assert FileOrStdout("-").write_bytes(memoryview(b"abcd").cast("H")) == 4       # bytes, not items


def test_open_to_write_bytes_lends_the_byte_buffer_after_the_text_printed_before(monkeypatch: pytest.MonkeyPatch) -> None:
    raw = io.BytesIO()
    monkeypatch.setattr(sys, "stdout", io.TextIOWrapper(raw, encoding = "utf-8", write_through = False))
    print("text", end = "")
    with FileOrStdout("-").open("wb") as stream:
        stream.write(b"BYTES")
    assert raw.getvalue() == b"textBYTES"


def test_the_standard_output_is_only_written_and_never_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    written = io.StringIO()
    monkeypatch.setattr(sys, "stdout", written)
    stdout = FileOrStdout("-")
    for mode in ("r", "r+", "w+"):
        with pytest.raises(ValueError, match = re.escape(
            f"- is the standard output, which is only written: open it with mode 'w' or 'wb', not '{mode}'"
            )):
            stdout.open(mode)
    with stdout.open("w") as stream:
        stream.write("one")
        stream.close()
    assert not written.closed
    assert stdout.write_text("two") == 3
    assert written.getvalue() == "onetwo"


def test_a_file_written_by_open_and_a_new_line_chosen() -> None:
    target = FileOrStdout("out.txt")
    assert target.write_text("a\nb", newline = "\n") == 3
    with target.open("a", newline = "\n") as stream:
        stream.write("\nc")
    assert Path("out.txt").read_bytes() == b"a\nb\nc"


# ── values read from text ────────────────────────────────────────────────────

@pytest.mark.parametrize(("word", "size"), [
    ("512", 512), ("512B", 512), ("10MB", 10_000_000), ("10mb", 10_000_000), ("2GiB", 2 * 1024 ** 3),
    ("1.5KiB", 1536), (" 3 kB ", 3000), (".5kB", 500), ("1PB", 10 ** 15), ("0", 0),
    ("12345678901234567890123456789012", 12345678901234567890123456789012),         # more digits than Decimal keeps
    ("12345678901234567890123456789012.5kB", 12345678901234567890123456789012500),
    ])
def test_a_size_is_held_as_bytes(word: str, size: int) -> None:
    assert _taken(DataSize, word).value == size


@pytest.mark.parametrize(("word", "reason"), [
    ("lots", "write a number and a unit: 512, 10MB, 2GiB"),
    ("-1MB", "write a number and a unit: 512, 10MB, 2GiB"),
    ("10XB", "XB is no unit: B, kB, MB, GB, TB, PB (1000s) or KiB, MiB, GiB, TiB, PiB (1024s)"),
    ("0.1B", "it is 0.1 bytes, and a size is a whole number of bytes"),
    ])
def test_a_size_refused(word: str, reason: str) -> None:
    assert _refusal(DataSize, word) == f'error: --value: "{word}" is not a size (10MB, 2GiB): {reason}'


def test_a_regex_is_held_compiled() -> None:
    assert _taken(Regex, "a+b").value.fullmatch("aab") is not None
    assert _refusal(Regex, "(") == (
        'error: --value: "(" is not a regular expression: missing ), unterminated subpattern at position 0'
        )


@pytest.mark.parametrize(("path", "pattern", "matches"), [
    ("src/a/b/c.py", "src/**/*.py", True), ("src/c.py", "src/**/*.py", True), ("lib/c.py", "src/**/*.py", False),
    ("a.py", "*.py", True), ("d/a.py", "*.py", False), ("src", "src/**", False), ("src/a/b", "src/**", True),
    ("x/a.py", "**/*.py", True), ("a.txt", "**/*.py", False), ("ab.py", "?.py", False), ("a/c", "a/*/c", False),
    ])
def test_a_glob_matches_as_pathlib_does_from_3_13(path: str, pattern: str, matches: bool) -> None:
    from kremy.models import _full_match

    assert _full_match(PurePath(path), PurePath(pattern)) is matches     # the fallback, on every Python
    assert Glob(pattern).matches(path) is matches


@pytest.mark.parametrize(("path", "pattern", "matches"), [
    #* The root is no folder a pattern without one takes.
    ("/b", "?/[ab]", False), ("/b", "**/b", False), ("/a/b", "**/b", True), ("/b", "*/b", False), ("/b", "/*", True),
    ("/", "/**", True), ("/b", "/**", True), ("/b", "**", True),
    (".", "**", True), (".", "*", False), (".", ".", True), ("a", ".", False),
    ])
def test_a_glob_reads_an_absolute_path_and_this_folder_as_3_13_does(path: str, pattern: str, matches: bool) -> None:
    from kremy.models import _full_match

    assert _full_match(PurePosixPath(path), PurePosixPath(pattern)) is matches
    if sys.version_info >= (3, 13):
        assert PurePosixPath(path).full_match(pattern) is matches


def test_a_glob_on_windows_reads_its_drive_and_either_case() -> None:
    from kremy.models import _full_match

    for path, pattern, matches in (
        (r"C:\Src\A.PY", "c:/src/*.py", True), (r"C:\a.py", "*.py", False), (r"C:\a.py", r"C:\**", True),
        ):
        assert _full_match(PureWindowsPath(path), PureWindowsPath(pattern)) is matches


def test_a_glob_is_text_kept_as_typed() -> None:
    pattern = _taken(Glob, "src/**/*.py")
    assert (type(pattern), pattern, isinstance(pattern, str)) == (Glob, "src/**/*.py", True)
    assert pattern.matches("src/a/b/c.py") and pattern.matches(PurePath("src/c.py"))
    assert not pattern.matches("lib/c.py")
    assert _refusal(Glob, " ") == 'error: --value: " " is not a glob pattern (*.py): write a pattern: *.py'


# ── enforced's, worded by kremy ──────────────────────────────────────────────

_MODELS: dict[str, type] = {
    "Email": Email, "Port": Port, "Url": Url, "Slug": Slug, "PhoneNumber": PhoneNumber, "SecretStr": SecretStr,
    "IpAddress": IpAddress, "HostPort": HostPort,
    }
_ALIASES: dict[str, object] = {
    "Number": Number, "PositiveInt": PositiveInt, "NegativeInt": NegativeInt, "NonNegativeInt": NonNegativeInt,
    "PositiveFloat": PositiveFloat, "NegativeFloat": NegativeFloat, "NonNegativeFloat": NonNegativeFloat,
    "PositiveNumber": PositiveNumber, "NegativeNumber": NegativeNumber, "NonNegativeNumber": NonNegativeNumber,
    "Probability": Probability, "Percentage": Percentage, "NumericalStr": NumericalStr,
    "AlphanumericStr": AlphanumericStr, "AlphabeticStr": AlphabeticStr, "NonEmptyStr": NonEmptyStr,
    "AwareDatetime": AwareDatetime,
    }


def test_every_data_type_of_enforced_is_wrapped() -> None:
    from typing import get_origin

    theirs = {
        name for name, value in vars(enforced_types).items()
        if not name.startswith("_") and name not in {"TypeModel", "Check", "Annotated", "Any"}
        and ((isinstance(value, type) and value.__module__ == enforced_types.__name__) or get_origin(value) is Annotated)
        }
    assert theirs == set(_MODELS) | set(_ALIASES)       # a type added to enforced fails here until kremy words it


@pytest.mark.parametrize("name", sorted(_MODELS))
def test_a_wrapped_model_is_enforced_s_and_worded(name: str) -> None:
    ours = _MODELS[name]
    assert issubclass(ours, getattr(enforced_types, name))
    assert words_of(ours) is not None


@pytest.mark.parametrize("name", sorted(_ALIASES))
def test_a_wrapped_alias_is_enforced_s_and_worded(name: str) -> None:
    ours = _ALIASES[name]
    assert getattr(ours, "__origin__") is getattr(getattr(enforced_types, name), "__origin__")
    assert sum(isinstance(item, Words) for item in getattr(ours, "__metadata__")) == 1


def test_every_type_of_the_module_is_worded() -> None:
    for name in kremy.models.__all__:
        value = getattr(kremy.models, name)
        if name in {"Worded", "Words"} or name in _ALIASES:
            continue
        assert words_of(value) is not None, name


@pytest.mark.parametrize(("annotation", "word", "message"), [
    (PositiveInt, "0", 'error: --value: "0" is not a positive int (1 or more)'),
    (PositiveNumber, "inf", 'error: --value: "inf" is not a number above 0 (not infinite)'),
    (NonNegativeNumber, "-1", 'error: --value: "-1" is not a number, 0 or more (not infinite)'),
    (Probability, "2", 'error: --value: "2" is not a number from 0 to 1: must be between 0 and 1'),
    (NonEmptyStr, " ", 'error: --value: " " is not text, not empty: must not be empty or only whitespace'),
    (NumericalStr, "12a", 'error: --value: "12a" is not text of digits only'),
    (Email, "x", 'error: --value: "x" is not an email address: must contain exactly one \'@\''),
    (Port, "0", 'error: --value: "0" is not a port (1-65535): must be between 1 and 65535'),
    (IpAddress, "10.0.0.0/8", 'error: --value: "10.0.0.0/8" is not an IP address (10.0.0.1, ::1): must be one address, not a network (10.0.0.0/8)'),
    (HostPort, "db.local", 'error: --value: "db.local" is not a host and port (db.local:5432): must have a port (host:port)'),
    ])
def test_a_wrapped_type_is_refused_in_kremy_s_words(annotation: object, word: str, message: str) -> None:
    assert _refusal(annotation, word) == message


def test_a_wrapped_type_is_taken() -> None:
    assert (_taken(PositiveInt, "3"), _taken(Port, "8080"), _taken(Email, "Ana@Example.com")) == (
        3, 8080, "Ana@example.com"
        )
    assert type(_taken(Port, "8080")) is Port


def test_an_address_and_an_endpoint_are_taken_in_their_canonical_form() -> None:
    address, endpoint = _taken(IpAddress, "::0001"), _taken(HostPort, "DB.local:5432")
    assert (address, address.version, address.is_private) == ("::1", 6, True)
    assert (endpoint, endpoint.host, endpoint.port) == ("db.local:5432", "db.local", 5432)
    assert (type(address), type(endpoint)) == (IpAddress, HostPort)
    assert str(_taken(HostPort, "[::0001]:080")) == "[::1]:80"


@pytest.mark.parametrize(("annotation", "short", "long"), [
    (File, "file", "a file"), (Dir, "dir", "a folder"),
    (DataSize, "size", "a size (10MB, 2GiB)"), (Port, "port", "a port (1-65535)"),
    (PositiveInt, "int", "a positive int (1 or more)"), (list[ExistingFile], "file", "an existing file"),
    (Annotated[int, Words("n", "a count")], "n", "a count"),
    ])
def test_the_help_s_wording(annotation: object, short: str, long: str) -> None:
    assert (type_wording(annotation, short = True), type_wording(annotation)) == (short, long)


# ── wording a type of your own ───────────────────────────────────────────────

def test_any_class_with_words_is_worded_and_others_are_left_alone() -> None:
    class Mine:
        words = ("mine", "one of mine")

    class Other:
        words = ["not", "a tuple"]

    assert (words_of(Mine), words_of(Other), words_of(int)) == (("mine", "one of mine"), None, None)


def test_words_are_two_texts_checked_by_enforced() -> None:
    assert Words("n", "a count") == ("n", "a count")
    with pytest.raises(InvalidDataError) as caught:
        Words("", "a count")
    assert "parameter short" in str(caught.value)


# ── loaded only when used ────────────────────────────────────────────────────

def test_import_kremy_doesn_t_load_the_models() -> None:
    code = "import sys, kremy; print('kremy.models' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", code], capture_output = True, text = True).stdout == "False\n"
