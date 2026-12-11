"""
`hide` and `hide_flags`: what the command line still takes, but kremy never lists or suggests. They only leave a mark on
what they decorate (a group or command class, a method, an app class, a function); the app's build reads it.
"""
from ._spec import KremyDefinitionError, describe_object, mark_hidden, mark_hidden_flags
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
    "hide": "a group or command class or a method",
    "hide_flags": "an app, a group or command class, a method or a function",
    }


def _check_target(decorator: str, target: object) -> None:
    """
    Refuse what a decorator can't mark: only a class or a def can be.

    Raises:
        KremyDefinitionError: Anything else, with how to write it.
    """
    if isinstance(target, staticmethod | classmethod | property):
        kind = type(cast(object, target)).__name__
        raise KremyDefinitionError(
            f"@{decorator} is above a {kind}, which is no command: a command is a plain method, "
            "def name(self, ...)"
            )
    if not isinstance(target, type | FunctionType):
        raise KremyDefinitionError(f"@{decorator} decorates {_TARGETS[decorator]}, got {describe_object(target)}")
    return


def hide(target: T) -> T:
    """
    Hide a group, a command class or a method: it is typed and checked as any other, and never listed or suggested
    (not in `--help`, not in the usage lines, not as a "did you mean"). Written bare, above the definition.

    ```python
    @hide
    class HiddenSubcommand(CommandGroup[App]):
        ...

    @hide
    class HiddenCommand(Command[App]):
        def __call__(self):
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
        raise KremyDefinitionError(
            f'@hide takes no names: it hides the group, command or method it decorates. To hide flags write '
            f'@hide_flags("{target}")'
            )
    _check_target("hide", target)
    return mark_hidden(target)


def hide_flags(*names: str) -> Callable[[T], T]:
    """
    Hide flags of what it decorates (an app, a group, a command class, a method, a function): they are typed and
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
        raise KremyDefinitionError('@hide_flags takes the names of the flags to hide: @hide_flags("trace")')
    for name in names:
        if not isinstance(name, str):  # pyright: ignore[reportUnnecessaryIsInstance]
            raise KremyDefinitionError(f"@hide_flags takes flag names in text, got {describe_object(name)}")

    def decorate(target: T) -> T:
        _check_target("hide_flags", target)
        return mark_hidden_flags(target, names)

    return decorate
