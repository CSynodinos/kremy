"""
The log: `Main(..., log = True)` gives an app `--log PATH`, kremy's, and a run with it appends to that file what `echo`
prints, kremy's own errors, and the log records that reach the root logger.

`print` stays Python's: what it writes is never logged, so a command's data (a FASTA printed on stdout) costs nothing
and never fills the log. `echo` is how a message is also logged: a stdout message at `INFO`, a stderr one at `ERROR`
(`kremy.log.set_stderr_level`), a verbose one at `INFO`, colour codes and markup stripped. kremy changes no logger's
level: the root's records reach the file as the app configured them (Python's default lets `WARNING` and above through).

Each record goes to the log of the run it comes from (a context variable, as the verbosity level), or to every log open
when it comes from no run (a thread of the app's own). The file is written through a buffer, flushed about every second
while records come, at once for `ERROR` and above, and when the run ends. A log that can't be written during a run is
ignored: logging never stops the app.

`logging` is imported only when a run has a log: a CLI is started for every command.
"""
from .._spec import (
    AppSpec,
    CommandSpec,
    Flag,
    GroupSpec,
    KremyDefinitionError,
    Positional,
    every_command,
    function_label,
    )
from .added import with_kremy_flag
from contextvars import ContextVar, Token
from pathlib import Path
from typing import TYPE_CHECKING, Any, Final, Literal
import re
import threading
import time

if TYPE_CHECKING:
    import logging


__all__ = [
    "DEFAULT_FORMAT",
    "LOGGER_NAME",
    "RunLog",
    "Level",
    "check_flags_log_free",
    "check_log_free",
    "check_node_log_free",
    "current_log_file",
    "any_run_has_a_log",
    "get_kremy_logger",
    "log_echo",
    "log_kremy_error",
    "log_kremy_note",
    "set_file_level",
    "set_format",
    "set_stderr_level",
    "open_run_log",
    "with_log_flag",
    ]


type Level = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]

#* The logger kremy writes what is printed to: its own, never passed up to the root (the root's handlers are the app's).
LOGGER_NAME: Final = "kremy.log"
DEFAULT_FORMAT: Final = "%(asctime)s %(levelname)s %(name)s: %(message)s"
_FLAG_DOC: Final = "Append what echo prints, errors and log records to this file."
#* A terminal's escape sequences, as `echo` strips them: the log is plain text.
_ANSI: Final = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")


# ── the flag ─────────────────────────────────────────────────────────────────

def _log_flag(of_class: type | None) -> Flag:
    from ..models import File

    return Flag(
        name = "log",
        form = "--log",
        annotation = File,
        kind = "value",
        default = None,
        declared_by = "kremy",
        doc = _FLAG_DOC,
        layer_class = of_class,
        )


def with_log_flag(spec: CommandSpec | AppSpec) -> CommandSpec | AppSpec:
    """The spec with kremy's `--log` among its flags: a function app's own, a class app's global."""
    return with_kremy_flag(spec, _log_flag)


def check_log_free(spec: CommandSpec | AppSpec) -> None:
    """
    Refuse a flag or a positional that would be typed `--log`, or is named `log`, at any level of the app. A command or
    a group may be named `log` (`app log`): only the flag is kremy's.

    Raises:
        KremyDefinitionError: Naming it, with the fix.
    """
    if isinstance(spec, CommandSpec):
        _check_entries(spec.flags, spec.positionals, function_label(spec.target))
        return
    check_flags_log_free(spec.flags, spec.target.__name__)
    for name, node in spec.children.items():
        if name not in spec.plugins:                    # a plugin's were checked when it was added
            check_node_log_free(node)
    return


def check_flags_log_free(flags: tuple[Flag, ...], owner: str) -> None:
    """
    `check_log_free` for one class's flags (the app's, checked before any plugin is added).

    Raises:
        KremyDefinitionError: Naming it, with the fix.
    """
    _check_entries(flags, (), owner)
    return


def check_node_log_free(node: CommandSpec | GroupSpec) -> None:
    """
    `check_log_free` for one command or group of a class app: what a plugin must pass on its own.

    Raises:
        KremyDefinitionError: Naming it, with the fix.
    """
    for command in (every_command(node.children) if isinstance(node, GroupSpec) else (node,)):
        owner = command.layers[-1].cls.__name__
        _check_entries(command.flags, command.positionals, f"{owner}.{command.target.__name__}")
    return


def _check_entries(flags: tuple[Flag, ...], positionals: tuple[Positional, ...], owner: str) -> None:
    for entry in (*flags, *positionals):
        if entry.form == "--log" or entry.name == "log":
            shown = entry.declared_by if isinstance(entry, Flag) and entry.declared_by else owner
            raise KremyDefinitionError(
                f"{shown}: {entry.name} would be typed --log, which kremy keeps for the log (Main(..., log = True)). "
                "Rename it, or leave the log off"
                )
    return


# ── the settings (`kremy.log`) ───────────────────────────────────────────────

_LEVEL_NUMBERS: Final[dict[str, int]] = {"DEBUG": 10, "INFO": 20, "WARNING": 30, "ERROR": 40, "CRITICAL": 50}
#* Read when a run opens its log: set before `run`.
_log_settings: dict[str, Any] = {"file_level": 0, "stderr_level": _LEVEL_NUMBERS["ERROR"], "format": DEFAULT_FORMAT}


def set_file_level(level: Level | None) -> None:
    """The least level a record must have to be written to the log; `None` writes every record that reaches it."""
    _log_settings["file_level"] = 0 if level is None else _LEVEL_NUMBERS[level]
    return


def set_stderr_level(level: Level) -> None:
    """The level a line printed on the standard error is logged at (`ERROR` unless set)."""
    _log_settings["stderr_level"] = _LEVEL_NUMBERS[level]
    return


def set_format(format: str | None) -> None:
    """How a record is written to the log (`logging.Formatter`'s); `None` for kremy's: time, level, logger, message."""
    _log_settings["format"] = DEFAULT_FORMAT if format is None else format
    return


# ── a run's log ──────────────────────────────────────────────────────────────

#* The file is flushed at most this often (seconds) while records come, and at once from `ERROR` up.
_FLUSH_EVERY: Final = 1.0
_ERROR_LEVEL: Final = 40
_MESSAGE_ONLY: Final = "%(message)s"


class RunLog:
    """One run's log: its file handler, while the run lasts."""
    __slots__ = ("handler", "message_only", "token")

    def __init__(self, handler: "logging.FileHandler", message_only: bool) -> None:
        self.handler = handler
        self.message_only = message_only                # kremy's own lines skip the record and the formatter
        self.token: Token[RunLog | None] | None = None
        return

    def __enter__(self) -> "RunLog":
        return self

    def __exit__(self, *_: object) -> None:
        _close_run_log(self)
        return


_run_of_this_context: ContextVar[RunLog | None] = ContextVar("kremy_log_run", default = None)
_OPEN_RUNS_LOCK: Final = threading.RLock()
_open_runs: list[RunLog] = []
#* While kremy's wrapper of `logging.Logger.callHandlers` is installed: what it wrapped, then the wrapper itself, the
#* one object kremy compares by identity (a hook made with `functools.wraps` copies a function's attributes, so no
#* marker tells kremy's from another's).
_call_handlers_wrapping: list[Any] = []


def any_run_has_a_log() -> bool:
    """Whether any run has a log open now: what has nothing to log costs nothing (no `logging` imported)."""
    return bool(_open_runs)


def current_log_file() -> str:
    """The path of the log this context writes to (its run's, or the only one open), or `""` when there is none."""
    runs = _runs_for_this_context()
    return runs[0].handler.baseFilename if len(runs) == 1 else ""


def open_run_log(path: Path) -> RunLog:
    """
    Open the log of a run: its folders made, the file opened to append, records copied from the root (by the first run
    with a log), and the run's context marked, so what this run logs goes to this file.

    Raises:
        OSError: The file or a folder above it can't be made or opened.
    """
    import logging

    formatter = logging.Formatter(_log_settings["format"])  # checked when set: made before the file is opened
    path.parent.mkdir(parents = True, exist_ok = True)
    handler = _make_quiet_file_handler(path)
    handler.setFormatter(formatter)
    handler.setLevel(_log_settings["file_level"])
    run = RunLog(handler, message_only = _log_settings["format"] == _MESSAGE_ONLY)
    with _OPEN_RUNS_LOCK:
        if _call_handlers_needs_wrapping():
            _wrap_call_handlers_to_copy_records()
        _open_runs.append(run)
    run.token = _run_of_this_context.set(run)
    return run


def _close_run_log(run: RunLog) -> None:
    """Close a run's log: its context unmarked, the records no longer copied after the last run, the file closed."""
    if run.token is not None:
        try:
            _run_of_this_context.reset(run.token)       # opened and closed by one `Main` call, in one context
        except ValueError:
            pass                                        # closed from another context: that one was never marked
    with _OPEN_RUNS_LOCK:
        if run in _open_runs:
            _open_runs.remove(run)
        if not _open_runs:
            _restore_call_handlers()
    run.handler.close_for_good()                        # type: ignore[attr-defined]  # pyright: ignore[reportAttributeAccessIssue]
    return


def _call_handlers_needs_wrapping() -> bool:
    """
    Whether kremy's wrapper is missing: never installed, or taken out with what was over it (the original put back by
    whoever hooked logging over kremy's).
    """
    import logging

    if not _call_handlers_wrapping:
        return True
    return logging.Logger.callHandlers is _call_handlers_wrapping[0]


def _wrap_call_handlers_to_copy_records() -> None:
    """
    Send every record that reaches the root logger to the open logs too, without a handler on the root: the app's
    logging stays as it configured it (`basicConfig`, Python's last resort, `dictConfig` all see the root they would).
    """
    import logging

    original_call_handlers = logging.Logger.callHandlers

    def call_handlers_and_copy_to_logs(self: logging.Logger, record: logging.LogRecord) -> None:
        """Call the logger's handlers as Python would, then write the record to the log if this logger's reach it."""
        original_call_handlers(self, record)
        if _logger_feeds_the_log(self):
            _write_record_to_open_logs(record)
        return

    _call_handlers_wrapping[:] = [original_call_handlers, call_handlers_and_copy_to_logs]
    logging.Logger.callHandlers = call_handlers_and_copy_to_logs         # type: ignore[method-assign]
    return


def _restore_call_handlers() -> None:
    import logging

    #* Put back only over kremy's own wrapper: a library that wrapped it since keeps its hook, and calls kremy's, which
    #* copies nothing with no run open (and stays installed, so the next run doesn't wrap it twice).
    if _call_handlers_wrapping and logging.Logger.callHandlers is _call_handlers_wrapping[1]:
        logging.Logger.callHandlers = _call_handlers_wrapping[0]                 # type: ignore[method-assign]
        _call_handlers_wrapping.clear()
    return


def _logger_feeds_the_log(logger: "logging.Logger") -> bool:
    """Whether a logger's records reach the log: kremy's own, and any whose records pass up to the root."""
    if logger.name == LOGGER_NAME or logger.name.startswith(LOGGER_NAME + "."):
        return True
    import logging

    current: logging.Logger | None = logger
    while current is not None and not isinstance(current, logging.RootLogger):
        if not current.propagate:
            return False
        current = current.parent

    return True


def _runs_for_this_context() -> list[RunLog]:
    """The run this context belongs to, or every open run when it belongs to none (a thread of the app's own)."""
    current = _run_of_this_context.get()
    if current is None:
        return list(_open_runs)
    return [current] if current in _open_runs else []         # its run has ended: nowhere, never another run's log


def _write_record_to_open_logs(record: "logging.LogRecord") -> None:
    """A record written to the log of the run it comes from, or to every open log when it comes from no run."""
    for run in _runs_for_this_context():
        if record.levelno >= run.handler.level:
            run.handler.handle(record)
    return


def get_kremy_logger() -> "logging.Logger":
    """kremy's logger, set up once: every level let through (the file's level decides), never passed up to the root."""
    import logging

    logger = logging.getLogger(LOGGER_NAME)
    with _OPEN_RUNS_LOCK:
        has_null_handler = any(isinstance(handler, logging.NullHandler) for handler in logger.handlers)
        if not has_null_handler:
            logger.addHandler(logging.NullHandler())    # never Python's last resort (stderr), with no log open
            logger.setLevel(logging.DEBUG)
            logger.propagate = False
    return logger


def log_echo(text: str, to_stderr: bool, verbose: bool, printed: bool) -> None:
    """
    Log what `echo` said, a record a line, colour codes stripped: a stdout message at `INFO`, a stderr one at the stderr
    level, a verbose one at `INFO`. By `kremy.log.stdout` or `kremy.log.stderr` when it was printed, by `kremy.log`
    when it was only logged. Nothing when no run has a log.
    """
    if not _open_runs:
        return
    stream = "stderr" if to_stderr else "stdout"
    if verbose or not to_stderr:
        level = _LEVEL_NUMBERS["INFO"]
    else:
        level = int(_log_settings["stderr_level"])
    name = f"{LOGGER_NAME}.{stream}" if printed else LOGGER_NAME
    for line in _ANSI.sub("", text).splitlines():
        _write_line_as_record(name, level, line)
    return


def log_kremy_error(text: str) -> None:
    """An error kremy showed for the command (its message, or its traceback), at `ERROR`, colour codes stripped."""
    if not _open_runs:
        return
    for line in _ANSI.sub("", text).splitlines():
        _write_line_as_record(f"{LOGGER_NAME}.stderr", _ERROR_LEVEL, line)
    return


def log_kremy_note(text: str) -> None:
    """A line of kremy's own in the log (a progress bar's start and end), at `INFO`; nothing when no run has a log."""
    if _open_runs:
        _write_line_as_record(LOGGER_NAME, _LEVEL_NUMBERS["INFO"], text)
    return


def _write_line_as_record(name: str, level: int, line: str) -> None:
    """
    One line of kremy's, straight to the log, never through a logger the app's config could turn off: as the line alone
    when the format is the message alone (no record made), else as a record.
    """
    import logging

    record: logging.LogRecord | None = None
    for run in _runs_for_this_context():
        if level < run.handler.level:
            continue
        if run.message_only:
            run.handler.write_line(line, level)         # type: ignore[attr-defined]  # pyright: ignore[reportAttributeAccessIssue]
            continue
        if record is None:
            record = logging.LogRecord(name, level, __file__, 0, line, None, None)
        run.handler.handle(record)
    return


def _make_quiet_file_handler_class() -> type:
    import logging

    class QuietFileHandler(logging.FileHandler):
        """
        A file appended to through a buffer: flushed about every second while records come, at once from `ERROR` up, and
        when closed. Its failures are ignored: a log that can't be written never stops the app.
        """

        def __init__(self, path: Path) -> None:
            super().__init__(path, mode = "a", encoding = "utf-8")
            self._flushed_at = time.monotonic()
            self._timer: threading.Timer | None = None
            return

        def emit(self, record: logging.LogRecord) -> None:
            try:
                self._write(self.format(record), record.levelno)
            except Exception:
                pass                                    # a record that can't be formatted or written: left out
            return

        def write_line(self, line: str, level: int) -> None:
            """A line written as it is, under the handler's lock: the record and the formatter skipped."""
            with self.lock:                             # pyright: ignore[reportOptionalContextManager]
                try:
                    self._write(line, level)
                except Exception:
                    pass
            return

        def _write(self, text: str, level: int) -> None:
            if self.stream is None:                     # pyright: ignore[reportUnnecessaryComparison]
                return
            self.stream.write(text + self.terminator)
            if level >= _ERROR_LEVEL or time.monotonic() - self._flushed_at >= _FLUSH_EVERY:
                self.flush()
            elif self._timer is None:
                #* A quiet stretch never holds lines back: what was written is flushed within a second anyway.
                self._timer = threading.Timer(_FLUSH_EVERY, self.flush)
                self._timer.daemon = True
                self._timer.start()
            return

        def handleError(self, record: logging.LogRecord) -> None:
            return

        def flush(self) -> None:
            self._flushed_at = time.monotonic()
            timer, self._timer = self._timer, None
            if timer is not None and timer is not threading.current_thread():
                timer.cancel()
            try:
                super().flush()
            except (OSError, ValueError):                # closed, or the disk full: as a failed write, ignored
                pass
            return

        def close(self) -> None:
            """
            Flushed only: `logging.config.dictConfig` and `logging.shutdown` close every handler Python knows of, and
            this one belongs to the run, which closes it when it ends (`close_for_good`).
            """
            self.flush()
            return

        def close_for_good(self) -> None:
            try:
                super().close()
            except (OSError, ValueError):                # its file closed under it: nothing left to close
                pass
            return

    return QuietFileHandler


def _make_quiet_file_handler(path: Path) -> "logging.FileHandler":
    """kremy's file handler (its class made on first use, so `logging` is imported only with a log)."""
    global _cached_quiet_file_handler_class
    if _cached_quiet_file_handler_class is None:
        _cached_quiet_file_handler_class = _make_quiet_file_handler_class()
    return _cached_quiet_file_handler_class(path)


_cached_quiet_file_handler_class: Any = None
