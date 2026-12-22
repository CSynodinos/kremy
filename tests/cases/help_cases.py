"""
What the help tests share: a display read from a function.
"""
from collections.abc import Callable

from kremy._help import HelpDisplay, get_help_display
from kremy._spec import build_function_spec


def display(fn: Callable[..., object], program: str = "mycli") -> HelpDisplay:
    return get_help_display(build_function_spec(fn), program = program)
