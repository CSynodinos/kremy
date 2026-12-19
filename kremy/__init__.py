"""
kremy: a class-based command-line framework, validated by enforced.

A function app (`run(greet)`, or `cli = Main(greet)` then `cli()`) or a class app (`BaseApp`, `CommandGroup`,
`flag`: `class App(BaseApp, groups = [Deploy, Status])`, then `run(App)`).
"""

from ._classes import AppParent, BaseApp, CommandGroup, flag, flags
from ._printing.echo import echo
from ._run.main import Main, run
from ._main_flags.version import from_distribution
from ._errors import Fail, UsageError
from ._hide import hide, hide_flags
from ._printing.json_out import JsonOut
from ._values.json_in import JsonIn
from ._values.text_transform import TextTransform
from ._main_flags.verbosity import verbosity_level
from ._spec import KremyDefinitionError


__version__ = "0.6.1"
__all__: list[str] = [
    "AppParent",
    "BaseApp",
    "CommandGroup",
    "Fail",
    "JsonIn",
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
