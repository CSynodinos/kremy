"""
A refusal met while the app's own module is imported (`flag(short = "vv")`, `@hide` above a property, a class keyword
kremy doesn't take): no `run` is there yet to show it, so it is given its place and shown by `sys.excepthook`.
"""
from .choose_display import show_uncaught_refusals
from .._spec import KremyDefinitionError
import inspect
import sys


__all__ = ["import_time_refusal"]


#* The packages whose frames are never the line that is wrong.
_NOT_THE_APP_S = ("kremy", "enforced")


def import_time_refusal(refusal: KremyDefinitionError) -> KremyDefinitionError:
    """
    A refusal, ready to be raised while a module is imported: shown as `run` shows one if nothing catches it. Its place
    is read now: once the module has failed, Python no longer tells where its classes are.

    Args:
        refusal (KremyDefinitionError): What was refused; its place is the class it is about, else the app's line that
            is running.
    """
    if refusal.at is None:
        refusal.at = _class_place(refusal.about) if isinstance(refusal.about, type) else _running_line()
    show_uncaught_refusals()
    return refusal


def _class_place(cls: type) -> tuple[str, int, str] | None:
    """Where a class is written; `None` when Python can't tell (made in a prompt)."""
    try:
        file, line = inspect.getsourcefile(cls), inspect.getsourcelines(cls)[1]
    except (OSError, TypeError):
        return None
    return None if file is None else (file, line, cls.__qualname__)


def _running_line() -> tuple[str, int, str] | None:
    """The innermost line running that is the app's: neither kremy's nor enforced's."""
    frame = sys._getframe(1)  # pyright: ignore[reportPrivateUsage]
    while frame is not None:
        module = str(frame.f_globals.get("__name__", "")).partition(".")[0]
        if module not in _NOT_THE_APP_S and not frame.f_code.co_filename.startswith("<enforced"):
            return frame.f_code.co_filename, frame.f_lineno, _name_of(frame.f_code.co_qualname)
        frame = frame.f_back
    return None


def _name_of(qualname: str) -> str:
    """
    What a line running is in, as the app's code names it. From 3.14 an annotation is evaluated in a function of Python's
    own, `__annotate__`: the line is then in what holds that.
    """
    if qualname.rpartition(".")[2] == "__annotate__":
        qualname = qualname.removesuffix("__annotate__").removesuffix(".").removesuffix(".<locals>") or "<module>"
    return qualname.rsplit("<locals>.", 1)[-1]
