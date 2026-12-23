"""
Calling a command once its values are bound: the objects along a class app's path made and entered (a context
manager left once the result is printed), an `async def` run to its end, a mutable default copied for each run.
"""
from .._values.bind import BoundCall
from .._printing.returns import print_result
from .strict import check_result_if_strict
from .._spec import CommandSpec
from collections.abc import Callable, Coroutine, Iterator
from contextlib import AbstractAsyncContextManager, AbstractContextManager
from typing import Final, cast
import inspect


__all__ = ["run_command"]


def run_command(spec: CommandSpec, bound: BoundCall) -> None:
    """
    Run the command and print what it returns. For a class app, the objects along the path are made first, the app
    first, each with its flags; one that is a context manager is entered as it is made, and left, in reverse, once
    the result is printed (a generator's lines may still need what it opened). An `async def` runs through
    `asyncio.run`, a fresh event loop each time; with an async context manager on the path, the whole run is one. When
    the caller has an event loop running already, that run is in a thread of its own (`_run_to_end`).
    """
    if not spec.layers:
        args, kwargs = _with_fresh_defaults(spec, bound.args, bound.kwargs)
        print_result(check_result_if_strict(_await_if_coroutine(spec.target(*args, **kwargs)), spec.target), spec.target)
        return
    if any(_is_async_context(layer.cls) for layer in spec.layers):
        _run_to_end(_call_async(spec, bound))
        return

    #* The ExitStack holds each synchronous context manager on the path open until the command has run and its result is
    #* printed, then exits them in reverse order (last entered, first left), even when the command raises. Entering is
    #* done as each object is made, so a manager that fails to enter stops the layers after it from being made.
    from contextlib import ExitStack
    with ExitStack() as stack:
        last: object = None
        for made in _make_layers(spec, bound):
            if _is_context(type(made)):
                stack.enter_context(cast(AbstractContextManager[object], made))
            last = made
        args, kwargs = _with_fresh_defaults(spec, _call_args(spec, last, bound.args), bound.kwargs)
        print_result(check_result_if_strict(_await_if_coroutine(spec.target(*args, **kwargs)), spec.target), spec.target)

    return


async def _call_async(spec: CommandSpec, bound: BoundCall) -> None:
    """`run_command` for a path with an async context manager on it: one event loop enters, runs, prints and leaves."""
    from contextlib import AsyncExitStack
    async with AsyncExitStack() as stack:
        last: object = None
        for made in _make_layers(spec, bound):
            if _is_async_context(type(made)):
                await stack.enter_async_context(cast(AbstractAsyncContextManager[object], made))
            elif _is_context(type(made)):
                stack.enter_context(cast(AbstractContextManager[object], made))
            last = made
        args, kwargs = _with_fresh_defaults(spec, _call_args(spec, last, bound.args), bound.kwargs)
        result = spec.target(*args, **kwargs)
        if inspect.iscoroutine(result):
            result = await result
        print_result(check_result_if_strict(result, spec.target), spec.target)
    return


def _call_args(spec: CommandSpec, last: object, given: tuple[object, ...]) -> tuple[object, ...]:
    """What the command is called with by place: the object it is a method of first, but for a static command."""
    return given if spec.static else (last, *given)


def _make_layers(spec: CommandSpec, bound: BoundCall) -> Iterator[object]:
    """
    The objects along a class app's path, made one at a time, the app first, each with its flags (those typed,
    checked; the class's defaults for the rest) and its `self.kremy` (its root the app, its parent the group made
    before it, `None` directly under the app): yielded as made, so each is entered before the next is made.

    Each is made in two steps, `self.kremy` given between them: created (`__new__`), then initialised (`__init__`, the
    dataclass's, which ends with the class's `__post_init__`), so a `__post_init__` already reaches the app and the
    group above. Nothing of the class is changed: an object made outside a run (`Deploy()` in a test) is as before.
    """
    from .._classes import attach                       # only for a class app: a function app never loads the classes

    made_so_far: list[object] = []
    for layer, values in zip(spec.layers, bound.layer_values):
        made = cast("Callable[[type], object]", layer.cls.__new__)(layer.cls)
        app = made_so_far[0] if made_so_far else made
        parent = made_so_far[-1] if len(made_so_far) > 1 else None
        attach(made, app, parent)
        layer.cls.__init__(made, **values)
        made_so_far.append(made)
        yield made


def _await_if_coroutine(result: object) -> object:
    """What a command gave, run to its end when it is a coroutine (an `async def`, a wrapped one too)."""
    if inspect.iscoroutine(result):
        return _run_to_end(cast("Coroutine[object, object, object]", result))
    return result


def _run_to_end[T](coroutine: Coroutine[object, object, T]) -> T:
    """
    Run a coroutine to its end in a fresh event loop, and return what it returns (or raise what it raises).

    `asyncio.run` refuses to start inside a running loop, which is where an app is called from an async test, a
    notebook or an async program: there the coroutine runs in a thread of its own, with its own loop and a copy of the
    caller's context (the verbosity level, the test runner's strict mode), and the caller waits for it, as it waits
    for a plain command. The caller's loop is blocked meanwhile: the command must not await what only that loop runs.
    """
    import asyncio                                      # only for an async command: a CLI starts for every command

    #* Asked apart from running: run inside the `except`, the command's own error would be chained to "no running
    #* event loop", and its traceback would show it.
    try:
        asyncio.get_running_loop()
        running = True
    except RuntimeError:
        running = False
    if not running:
        return asyncio.run(coroutine)                   # the usual case: no loop yet
    import contextvars
    import threading

    context = contextvars.copy_context()
    outcome: list[tuple[bool, object]] = []

    def run() -> None:
        try:
            outcome.append((True, context.run(asyncio.run, coroutine)))
        except BaseException as error:                  # every exit, Ctrl-C and SystemExit too: the caller re-raises it
            outcome.append((False, error))

    thread = threading.Thread(target = run, name = "kremy-command", daemon = True)
    thread.start()
    while thread.is_alive():
        thread.join(_JOIN_STEP)                         # in steps, so Ctrl-C still reaches the caller on every platform
    finished, value = outcome[0]
    if not finished:
        raise cast(BaseException, value)
    return cast(T, value)


def _is_context(cls: type) -> bool:
    """Whether a class is a context manager (`__enter__` and `__exit__`)."""
    return hasattr(cls, "__enter__") and hasattr(cls, "__exit__")


def _is_async_context(cls: type) -> bool:
    """Whether a class is an async context manager (`__aenter__` and `__aexit__`)."""
    return hasattr(cls, "__aenter__") and hasattr(cls, "__aexit__")


def _with_fresh_defaults(
    spec: CommandSpec,
    args: tuple[object, ...],
    kwargs: dict[str, object],
    ) -> tuple[tuple[object, ...], dict[str, object]]:
    """
    The arguments of a call with a copy of each mutable default not typed: left out, Python hands every run of one
    `Main` the same object, so `tags: list[str] = []` appended to in one run held it in the next.

    Only a `list`, `dict`, `set` or `bytearray` default is copied, and only a positional's or a flag's: a private
    parameter's default (a sentinel, a client) is the app's own. An optional positional before a copied one is given
    its own default, so the copy keeps its place. A class's flags need none of this: dataclasses refuse such a default.
    """
    public = {entry.name for entry in (*spec.positionals, *spec.flags)}
    try:
        bound = inspect.signature(spec.target).bind_partial(*args, **kwargs)
    except (TypeError, ValueError):
        return args, kwargs                             # no signature to read: called as typed
    parameters = list(bound.signature.parameters.values())
    fresh = {
        parameter.name for parameter in parameters
        if parameter.name in public and parameter.name not in bound.arguments
        and type(parameter.default) in _MUTABLE_DEFAULTS
        }
    if not fresh:
        return args, kwargs
    import copy

    by_place = (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
    last_placed = max((index for index, p in enumerate(parameters) if p.name in fresh and p.kind in by_place), default = -1)
    for index, parameter in enumerate(parameters):
        if parameter.name in bound.arguments or parameter.default is parameter.empty:
            continue
        if parameter.name in fresh:
            bound.arguments[parameter.name] = copy.deepcopy(parameter.default)
        elif parameter.kind in by_place and index < last_placed:
            bound.arguments[parameter.name] = parameter.default     # before a copied positional: its own default

    return bound.args, bound.kwargs


#* How long the caller waits at a time for a command run in a thread of its own (seconds).
_JOIN_STEP: Final = 0.05

#* The defaults copied for each run: Python's mutable containers, the ones a command appends to.
_MUTABLE_DEFAULTS: Final = frozenset({list, dict, set, bytearray})
