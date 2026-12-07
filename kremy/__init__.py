"""
kremy: a class-based command-line framework, validated by enforced.

A function app (`run(greet)`, or `cli = Main(greet)` then `cli()`) or a class app (`BaseApp`, `CommandGroup`,
`Command`, `flag`: `run(App, [Deploy, Status])`).
"""

from ._classes import BaseApp, Command, CommandGroup, flag
from ._entrypoint import Main, from_distribution, run
from ._spec import KremyDefinitionError

__version__ = "0.1.3"
__all__: list[str] = [
    "BaseApp", "Command", "CommandGroup", "KremyDefinitionError", "Main", "flag", "from_distribution", "run",
    ]
