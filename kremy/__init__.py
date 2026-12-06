"""
kremy: a class-based command-line framework, validated by enforced.

In development: a function app runs (`run(greet)`, or `cli = Main(greet)` then `cli()`); the class app
(`BaseApp`, `CommandGroup`, `Command`, `flag`) is the third slice, `PLAN_classes.md`.
"""

from ._classes import BaseApp, Command, CommandGroup, flag
from ._entrypoint import Main, from_distribution, run
from ._spec import KremyDefinitionError

__version__ = "0.0.1"
__all__: list[str] = [
    "BaseApp", "Command", "CommandGroup", "KremyDefinitionError", "Main", "flag", "from_distribution", "run",
    ]
