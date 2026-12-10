"""
Where the code is: a refused definition's place (`examples/app.py:5, in wait`), and the app's own traceback, from
the app's function down, kremy's frames above it left out.
"""
from collections.abc import Callable
from typing import Final


__all__ = [
    "app_traceback",
    "code_place",
    "definition_place",
    ]


def definition_place(target: Callable[..., object]) -> str:
    """
    Where a function or class is defined, as a developer looks it up: `examples/app.py:5, in wait` (the file relative
    to the working directory when it is under it). Empty for what has none (a builtin, a `functools.partial`).
    """
    import inspect
    from pathlib import Path

    function = inspect.unwrap(target) if callable(target) else target
    if isinstance(function, type):
        try:
            file, line = Path(inspect.getsourcefile(function) or ""), inspect.getsourcelines(function)[1]
        except (OSError, TypeError):
            return ""
        name = function.__qualname__
    else:
        code = getattr(function, "__code__", None)
        if code is None:
            return ""
        file, line, name = Path(code.co_filename), code.co_firstlineno, getattr(function, "__qualname__", code.co_name)
    return code_place(str(file), line, name)


def code_place(file: str, line: int, name: str) -> str:
    """A place in the code, as a developer looks it up: the file relative to the working directory when it is under it."""
    from pathlib import Path

    try:
        shown = Path(file).resolve().relative_to(Path.cwd().resolve()).as_posix()
    except ValueError:
        shown = file
    return f"{shown}:{line}, in {name}"


def _own_codes(target: Callable[..., object]) -> tuple[object, ...]:
    """
    The code of every layer of the app's function, outermost first, through `__wrapped__` (an app's own decorator
    included: the traceback then starts at it), except the wrapper enforced generates for a checked function (its
    frame isn't the app's).
    """
    codes: list[object] = []
    layer: object = target
    for _ in range(64):                                 # a __wrapped__ chain that loops ends here
        code = getattr(layer, "__code__", None)
        if code is not None and getattr(code, "co_filename", "") != _ENFORCED_WRAPPER:
            codes.append(code)
        layer = getattr(layer, "__wrapped__", None)
        if layer is None:
            break
    return tuple(codes)


#* The file name enforced compiles its generated wrappers under.
_ENFORCED_WRAPPER: Final = "<enforced wrapper>"


def app_traceback(error: BaseException, target: Callable[..., object], *, debug: bool) -> str:
    """
    The traceback of the app's exception in Python's format, from the first frame of the app's function down: kremy's
    frames above it are left out. Where the app's function has no frame in it (the app's object raised in its
    `__str__`, called by kremy to print it), from the first frame that isn't kremy's. With `debug`, whole. Chained
    exceptions are kept, as Python prints them.
    """
    import traceback
    from pathlib import Path

    start = error.__traceback__
    if not debug:
        code = _own_codes(target)
        kremy = Path(__file__).resolve().parents[1]         # the package's folder: this file is in kremy/_errors
        node, outside = start, None
        while node is not None:
            if node.tb_frame.f_code in code:
                break
            if outside is None and not Path(node.tb_frame.f_code.co_filename).resolve().is_relative_to(kremy):
                outside = node
            node = node.tb_next
        start = node if node is not None else (outside or start)

    return "".join(traceback.TracebackException(type(error), error, start).format())
