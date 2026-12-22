"""
kremy: a class-based command-line framework, validated by enforced.

A function app (`run(greet)`, or `cli = Main(greet)` then `cli()`) or a class app (`BaseApp`, `CommandGroup`,
`flag`: `class App(BaseApp, groups = [Deploy, Status])`, then `run(App)`).

`import kremy` loads nothing else: each name is imported from its module the first time it is asked for
(`from kremy import Main`, `kremy.Main`), so an app pays only for what it uses. A CLI is started for every command.
"""
TYPE_CHECKING = False                                   # not typing's: `import kremy` loads no module
if TYPE_CHECKING:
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


__version__ = "0.7.0"
__all__ = [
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

#* Which module each public name comes from, for `__getattr__`.
_MODULE_OF = {
    "AppParent": "._classes",
    "BaseApp": "._classes",
    "CommandGroup": "._classes",
    "flag": "._classes",
    "flags": "._classes",
    "echo": "._printing.echo",
    "Main": "._run.main",
    "run": "._run.main",
    "from_distribution": "._main_flags.version",
    "Fail": "._errors",
    "UsageError": "._errors",
    "hide": "._hide",
    "hide_flags": "._hide",
    "JsonOut": "._printing.json_out",
    "JsonIn": "._values.json_in",
    "TextTransform": "._values.text_transform",
    "verbosity_level": "._main_flags.verbosity",
    "KremyDefinitionError": "._spec",
    }


def __getattr__(name: str) -> object:
    """A public name, imported from its module the first time it is asked for, then kept as the package's own."""
    module = _MODULE_OF.get(name)
    if module is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    from importlib import import_module
    value = getattr(import_module(module, __name__), name)
    globals()[name] = value
    return value


def __dir__() -> list[str]:
    """The package's names, the public ones not imported yet among them."""
    return sorted({*globals(), *__all__})
