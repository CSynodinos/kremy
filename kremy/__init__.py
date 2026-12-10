"""
kremy: a class-based command-line framework, validated by enforced.

A function app (`run(greet)`, or `cli = Main(greet)` then `cli()`) or a class app (`BaseApp`, `CommandGroup`,
`Command`, `flag`: `run(App, [Deploy, Status])`).
"""

from ._classes import BaseApp, Command, CommandGroup, flag, flags
from ._echo import echo
from ._entrypoint import Main, from_distribution, run
from ._failures import Fail, UsageError
from ._json_out import JsonOut
from ._text_transform import TextTransform
from ._verbosity import verbosity_level
from ._spec import KremyDefinitionError


__version__ = "0.3.2"
__all__: list[str] = [
    "BaseApp",
    "Command",
    "CommandGroup",
    "Fail",
    "JsonOut",
    "KremyDefinitionError",
    "Main",
    "TextTransform",
    "UsageError",
    "echo",
    "flag",
    "flags",
    "from_distribution",
    "run",
    "verbosity_level",
    ]
