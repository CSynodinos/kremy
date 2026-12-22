"""
Settings of the log a run writes with `--log PATH` (`Main(..., log = True)`), and kremy's logger.

Set before `run`: a run reads them when it opens its log. kremy changes no logger's level: the app's own records reach
the file as the app configured logging (Python's default lets `WARNING` and above through the root).

    >>> import kremy.log
    >>> kremy.log.set_stderr_level("WARNING")          # a line printed on stderr is a warning in the log
    >>> kremy.log.logger.info("written to the log only")
"""
from ._main_flags.run_log import Level, get_kremy_logger
from ._main_flags import run_log as _log
from enforced import validate
import logging


__all__ = ["current_path", "logger", "set_file_level", "set_format", "set_stderr_level"]


#: kremy's logger: a record sent to it is written to the log of the run, and never printed. Every level is let through
#: (`set_file_level` decides what the file keeps); it doesn't pass records up to the root logger.
logger: logging.Logger = get_kremy_logger()


def current_path() -> str:
    """
    The path of the log the run in progress writes to (`--log PATH`, made absolute), or `""` when it has none: no
    `--log` typed, or no run. A thread the app started itself gets the log when only one is open.

        >>> if kremy.log.current_path():
        ...     echo(f"logging to {kremy.log.current_path()}", err = True)
    """
    return _log.current_log_file()


@validate
def set_file_level(level: Level | None) -> None:
    """
    The least level a record must have to be written to the log (`"WARNING"`: what `echo` prints on stdout, at `INFO`,
    is left out); `None`, the default, writes every record that reaches it.

    Raises:
        InvalidDataError: A level that isn't one of `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL` or `None`.
    """
    _log.set_file_level(level)
    return


@validate
def set_stderr_level(level: Level) -> None:
    """
    The level a line printed on the standard error is logged at: `ERROR` unless set. A verbose `echo` message is logged
    at `INFO` whatever this says.

    Raises:
        InvalidDataError: A level that isn't one of `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`.
    """
    _log.set_stderr_level(level)
    return


@validate
def set_format(format: str | None) -> None:
    """
    How a record is written to the log, in `logging.Formatter`'s `%` style (`"%(levelname)s %(message)s"`); `None` for
    kremy's, the time, the level, the logger and the message: `2026-12-12 10:00:00,123 INFO kremy.log.stdout: deployed`.
    A field no record has (`%(user)s`) leaves that record out of the log.

    Raises:
        InvalidDataError: A format that isn't text or `None`.
        ValueError: A format with no field in `%` style (`"plain text"`, `"{message}"`), as `logging.Formatter` says.
    """
    if format is not None:
        logging.Formatter(format)                       # refused here, where it is set, never when a run opens its log
    _log.set_format(format)
    return
