"""
kremy: a class-based command-line framework, validated by enforced.

A function app (`run(greet)`, or `cli = Main(greet)` then `cli()`) or a class app (`BaseApp`, `CommandGroup`,
`Command`, `flag`: `run(App, [Deploy, Status])`).
"""

from ._classes import AppParent, BaseApp, Command, CommandGroup, flag, flags
from ._output.echo import echo
from ._run.main import Main, run
from ._main_flags.version import from_distribution
from ._errors import Fail, UsageError
from ._hide import hide, hide_flags
from ._output.json_out import JsonOut
from ._values.text_transform import TextTransform
from ._main_flags.verbosity import verbosity_level
from ._spec import KremyDefinitionError


__version__ = "0.4.1"
__all__: list[str] = [
    "AppParent",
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
    "hide",
    "hide_flags",
    "run",
    "verbosity_level",
    ]
