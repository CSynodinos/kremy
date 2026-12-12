"""
Calling a command once its values are bound: the objects along a class app's path made and entered (a context
manager left once the result is printed), an `async def` run to its end, a mutable default copied for each run.
"""
from .._values.bind import BoundCall
from .._classes import attach
from .._output.returns import print_result
from .._spec import CommandSpec
from collections.abc import Iterator
from contextlib import AbstractAsyncContextManager, AbstractContextManager
from typing import Final, cast
import inspect


__all__ = ["call"]


def call(spec: CommandSpec, bound: BoundCall) -> None:
    """
    Run the command and print what it returns. For a class app, the objects along the path are made first, the app
    first, each with its flags; one that is a context manager is entered as it is made, and left, in reverse, once
    the result is printed (a generator's lines may still need what it opened). An `async def` runs through
    `asyncio.run`, a fresh event loop each time; with an async context manager on the path, the whole run is one.
    """
    if not spec.layers:
        args, kwargs = _with_fresh_defaults(spec, bound.args, bound.kwargs)
        print_result(_awaited(spec.target(*args, **kwargs)), spec.target)
        return
    if any(_is_async_context(layer.cls) for layer in spec.layers):
        import asyncio
        asyncio.run(_call_async(spec, bound))
        return

    #* The ExitStack holds each synchronous context manager on the path open until the command has run and its result is
    #* printed, then exits them in reverse order (last entered, first left), even when the command raises. Entering is
    #* done as each object is made, so a manager that fails to enter stops the layers after it from being made.
    from contextlib import ExitStack
    with ExitStack() as stack:
        last: object = None
        for made in _layers_made(spec, bound):
            if _is_context(type(made)):
                stack.enter_context(cast(AbstractContextManager[object], made))
            last = made
        args, kwargs = _with_fresh_defaults(spec, _call_args(spec, last, bound.args), bound.kwargs)
        print_result(_awaited(spec.target(*args, **kwargs)), spec.target)

    return


async def _call_async(spec: CommandSpec, bound: BoundCall) -> None:
    """`call` for a path with an async context manager on it: one event loop enters, runs, prints and leaves."""
    from contextlib import AsyncExitStack
    async with AsyncExitStack() as stack:
        last: object = None
        for made in _layers_made(spec, bound):
            if _is_async_context(type(made)):
                await stack.enter_async_context(cast(AbstractAsyncContextManager[object], made))
            elif _is_context(type(made)):
                stack.enter_context(cast(AbstractContextManager[object], made))
            last = made
        args, kwargs = _with_fresh_defaults(spec, _call_args(spec, last, bound.args), bound.kwargs)
        result = spec.target(*args, **kwargs)
        if inspect.iscoroutine(result):
            result = await result
        print_result(result, spec.target)
    return


def _call_args(spec: CommandSpec, last: object, given: tuple[object, ...]) -> tuple[object, ...]:
    """What the command is called with by place: the object it is a method of first, but for a static command."""
    return given if spec.static else (last, *given)


def _layers_made(spec: CommandSpec, bound: BoundCall) -> Iterator[object]:
    """
    The objects along a class app's path, made one at a time, the app first, each with its flags (those typed,
    checked; the class's defaults for the rest) and its `self.kremy` (its root the app, its parent the group made
    before it, `None` directly under the app): yielded as made, so each is entered before the next is made.
    """
    made_so_far: list[object] = []
    for layer, values in zip(spec.layers, bound.layers):
        made = layer.cls(**values)
        app = made_so_far[0] if made_so_far else made
        parent = made_so_far[-1] if len(made_so_far) > 1 else None
        attach(made, app, parent)
        made_so_far.append(made)
        yield made


def _awaited(result: object) -> object:
    """What a command gave, run to its end when it is a coroutine (an `async def`, a wrapped one too)."""
    if inspect.iscoroutine(result):
        import asyncio                                  # only for an async command: a CLI starts for every command
        return asyncio.run(result)
    return result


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


#* The defaults copied for each run: Python's mutable containers, the ones a command appends to.
_MUTABLE_DEFAULTS: Final = frozenset({list, dict, set, bytearray})
