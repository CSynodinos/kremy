"""
`hide` and `hide_flags`: what the command line still takes, but kremy never lists or suggests. They only leave a mark on
what they decorate (a group, a method, an app class, a function); the app's build reads it.
"""
from ._spec import KremyDefinitionError, describe_object
from ._spec.hiding import mark_hidden, mark_hidden_flags
from collections.abc import Callable
from types import FunctionType
from typing import Final, TypeVar, cast


__all__ = [
    "hide",
    "hide_flags",
    ]


#* What a decorator marks and returns as it was: a class or a function.
T = TypeVar("T", bound = "type | Callable[..., object]")


#* What each decorator marks, as its refusal says it.
_TARGETS: Final = {
    "hide": "a group or a method",
    "hide_flags": "an app, a group, a method or a function",
    }


def _refusal(message: str) -> KremyDefinitionError:
    """A refusal met while the app's module is imported, shown as `run` shows one when nothing catches it."""
    from ._errors.at_import import import_time_refusal      # only once something is refused: a run never pays for it

    return import_time_refusal(KremyDefinitionError(message))


def _check_target(decorator: str, target: object) -> None:
    """
    Refuse what a decorator can't mark: only a class or a def can be.

    Raises:
        KremyDefinitionError: Anything else, with how to write it.
    """
    if isinstance(target, classmethod | property):
        kind = type(cast(object, target)).__name__
        raise _refusal(
            f"@{decorator} is above a {kind}, which is no command: a command is a method, def name(self, ...), or a "
            "staticmethod"
            )
    if isinstance(target, staticmethod):
        return
    if not isinstance(target, type | FunctionType):
        raise _refusal(f"@{decorator} decorates {_TARGETS[decorator]}, got {describe_object(target)}")
    return


def _function_to_mark(target: object) -> object:
    """What carries a mark: the target, or a staticmethod's own function (read the same, whichever decorator is outer)."""
    return target.__func__ if isinstance(target, staticmethod) else target


def hide(target: T) -> T:
    """
    Hide a group or a method: it is typed and checked as any other, and never listed or suggested
    (not in `--help`, not in the usage lines, not as a "did you mean"). Written bare, above the definition.

    ```python
    @hide
    class HiddenSubcommand(CommandGroup[App]):
        ...

    class Debugger(CommandGroup[App]):
        def debug(self):
            ...

        @hide
        def internal_tool(self):
            ...
    ```

    Args:
        target (T): The class or method.

    Returns:
        T: The same class or method, marked.

    Raises:
        KremyDefinitionError: Given names (`@hide("trace")`), which hide flags: that is `hide_flags`; or given
            anything but a class or a method.
    """
    if isinstance(target, str):
        raise _refusal(
            f'@hide takes no names: it hides the group or method it decorates. To hide flags write '
            f'@hide_flags("{target}")'
            )
    _check_target("hide", target)
    mark_hidden(_function_to_mark(target))
    return target


def hide_flags(*names: str) -> Callable[[T], T]:
    """
    Hide flags of what it decorates (an app, a group, a method, a function): they are typed and
    checked as any flag, and never listed or suggested. Each needs a default.

    ```python
    @hide_flags("trace")
    class Deploy(CommandGroup[App]):
        trace: bool = False
    ```

    Args:
        *names (str): The flags' Python names (`dry_run`, not `--dry-run`).

    Returns:
        Callable[[T], T]: The decorator, which marks and returns what it decorates.

    Raises:
        KremyDefinitionError: No names, or a name that isn't text.
    """

    if not names:
        raise _refusal('@hide_flags takes the names of the flags to hide: @hide_flags("trace")')
    for name in names:
        if not isinstance(name, str):  # pyright: ignore[reportUnnecessaryIsInstance]
            raise _refusal(f"@hide_flags takes flag names in text, got {describe_object(name)}")

    def decorate(target: T) -> T:
        _check_target("hide_flags", target)
        mark_hidden_flags(_function_to_mark(target), names)
        return target

    return decorate
