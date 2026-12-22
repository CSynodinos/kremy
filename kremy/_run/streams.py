"""
The standard streams when their reader has gone (`mycli | head`): whether an error is that, and what is still written
to them then goes nowhere. Loaded only when a write failed, or an error is shown.
"""
import errno
import os
import sys
from typing import TextIO


__all__ = ["flush_standard_streams", "reader_has_gone", "write_to_stderr"]


def reader_has_gone(error: OSError) -> bool:
    """
    Whether a failed write is the standard output's or the standard error's, whose reader closed it: that stream then
    goes nowhere, so Python's own flush at exit doesn't fail again. `False` for any other broken pipe (a socket or a
    subprocess of the app's own): that one is the app's to see. The error doesn't say which it was, so with one of the
    app's own broken too it is taken for that.
    """
    if not _is_broken_pipe(error):
        return False
    gone = [stream for stream in _standard_streams() if _has_no_reader(stream)]
    if gone and _app_has_a_broken_pipe():
        return False
    for stream in gone:
        _send_nowhere(stream)
    return bool(gone)


def flush_standard_streams() -> bool:
    """
    Write what is left in the buffers of the standard streams: whether that failed because nothing reads one any more
    (then it goes nowhere). Any other failure (a full disk) is Python's to report at exit.
    """
    gone = False
    for stream in _standard_streams():
        try:
            stream.flush()
        except OSError as error:
            if _is_broken_pipe(error):
                _send_nowhere(stream)
                gone = True
        except (ValueError, AttributeError):            # closed by the app; or one of its own that only writes
            pass
    return gone


def write_to_stderr(text: str) -> None:
    """Write to the standard error; nothing when it is closed (`2>&-`), or its reader has gone."""
    if sys.stderr is None:                              # pyright: ignore[reportUnnecessaryComparison]
        return
    try:
        sys.stderr.write(text)
        if hasattr(sys.stderr, "flush"):                # one of the app's own may only write, as `print` allows
            sys.stderr.flush()
    except OSError as error:
        if not _is_broken_pipe(error):
            raise
        _send_nowhere(sys.stderr)
    return


def _standard_streams() -> list[TextIO]:
    """The streams in place now: Python has `None` for one that was closed before it started."""
    return [stream for stream in (sys.stdout, sys.stderr) if stream is not None]  # pyright: ignore[reportUnnecessaryComparison]


def _is_broken_pipe(error: OSError) -> bool:
    """A write to a pipe nobody reads: `EPIPE`, which Windows may report as an invalid argument."""
    return isinstance(error, BrokenPipeError) or (sys.platform == "win32" and error.errno == errno.EINVAL)


def _has_no_reader(stream: TextIO) -> bool:
    """
    Whether the stream's reader is gone: its flush fails again (what failed to be written is still in its buffer), or,
    when nothing was kept there (a long text, `python -u`), the system says so.
    """
    try:
        stream.flush()
    except OSError as error:
        return _is_broken_pipe(error)
    except (ValueError, AttributeError):                # closed by the app; or one of its own that only writes
        return False
    return _pipe_is_broken(stream)


def _pipe_is_broken(stream: TextIO) -> bool:
    """Whether the system says the stream's pipe has no reader."""
    try:
        return bool(_broken_descriptors([stream.fileno()]))
    except (OSError, ValueError, AttributeError):       # a stream in memory, or one of the app's own
        return False


def _app_has_a_broken_pipe() -> bool:
    """Whether a pipe or a socket of the app's own, still open, has lost its other end too."""
    try:
        standard = [os.fstat(descriptor) for descriptor in (1, 2)]
        opened = [int(name) for name in os.listdir("/dev/fd")]
    except (OSError, ValueError):                       # Windows has no list of them
        return False
    own: list[int] = []
    for descriptor in opened:
        try:
            if descriptor > 2 and not any(os.path.samestat(os.fstat(descriptor), stat) for stat in standard):
                own.append(descriptor)
        except OSError:                                 # the listing's own, closed since
            pass
    return bool(_broken_descriptors(own))


def _broken_descriptors(descriptors: list[int]) -> list[int]:
    """Those of the descriptors that are written to with nobody to read; none where the system can't be asked (Windows)."""
    import select

    if not hasattr(select, "poll"):
        return []
    poll = select.poll()
    for descriptor in descriptors:
        poll.register(descriptor, select.POLLOUT)
    #* A pipe says POLLERR to its writer (on macOS POLLHUP, which is no error for a reader's end), a socket POLLHUP to both.
    return [
        descriptor for descriptor, events in poll.poll(0)
        if events & select.POLLERR
        or (events & select.POLLHUP and not events & select.POLLNVAL and _is_written_to(descriptor))
        ]


def _is_written_to(descriptor: int) -> bool:
    """Whether a descriptor is a socket, or a pipe's end that is written to."""
    import fcntl
    import stat

    mode = os.fstat(descriptor).st_mode
    if stat.S_ISFIFO(mode):
        return fcntl.fcntl(descriptor, fcntl.F_GETFL) & os.O_ACCMODE != os.O_RDONLY
    return stat.S_ISSOCK(mode)


def _send_nowhere(stream: TextIO) -> None:
    """Point the stream's descriptor at the null device, and empty its buffer there."""
    try:
        descriptor = stream.fileno()
    except (OSError, ValueError, AttributeError):       # a stream in memory, or one of the app's own
        return
    nowhere = os.open(os.devnull, os.O_WRONLY)
    try:
        os.dup2(nowhere, descriptor)
    finally:
        os.close(nowhere)
    stream.flush()
    return
