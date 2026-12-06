# Changelog

All notable changes to kremy (`kremy-cli` on PyPI). The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses [semantic versioning](https://semver.org/)
(before 1.0, a minor or patch release may still change the API; such changes are listed under **Changed** and marked
**breaking**).

## [0.1.1] - 2026-12-06

### Added

- **Mixins, in the README** ("Sharing with mixins"): a plain class's methods become commands of each class it is
  mixed into, and a keyword-only dataclass's flags become flags.

### Fixed

- **A mixin's flags in a mixin that isn't a dataclass are refused with the fix.** The refusal said the attribute had
  no annotation and printed a `dataclasses.Field`'s repr. Now it names the mixin, points at its line and says what
  to write: `Ship.retries is a flag of Retries, a mixin that isn't a dataclass, so Ship can't take its flags. Write
  @dataclass(kw_only = True) above class Retries`. Mixins themselves already worked: a plain class's methods become
  commands, a keyword-only dataclass's flags become flags (`examples/command_groups/mixins.py`).
- **The test of an app's traceback no longer fails when the checkout's path holds "kremy"** (as GitHub's does,
  `.../kremy/kremy/`): it looks for frames of kremy's own files, not for the word.

## [0.1.0] - 2026-12-06

The first working release: a command-line app from a function or from classes, every value parsed and validated by
[enforced](https://pypi.org/project/enforced/), and every mistake on the command line reported loudly, with the line
to type instead. Python 3.13 and later; depends on `enforced>=0.2.3` and `rich>=15.0.0`, nothing else.

### Added

- **A function app.** `run(greet)`, or `cli = Main(greet)` then `cli()`: the function's signature is the command
  line. Its parameters before `*` are positionals (typed by place, or by name as Python allows: `--name Ana`), after
  `*` flags; a `bool` with a default is a switch (`no_cache: bool = False` gives `--no-cache`). One dash for one
  letter, two for a word. `cli([...])` returns the exit code instead of exiting, for tests.

  ```python
  from kremy import run

  def greet(name: str, /, *, loud: bool = False) -> str:
      """Say hello."""
      return f"Hello {name}"

  run(greet)          # greet.py Ana --loud
  ```

- **A class app, in layers: an app, its groups, their commands.** `BaseApp` holds the global flags as attributes
  and the top-level commands as methods; `CommandGroup[App]` is a group, its attributes its flags and its methods
  its commands; `Command[App]` is one command run by its `__call__`. `run(App, [Deploy, Status, Build])` puts it
  together. A group or a command reaches the app as `self.kremy.parent`, typed (`kremy` is the one name kremy
  reserves); a `Protocol` parent lets a group not depend on one app.
  - **Two levels at most**, and nothing both runnable and a group: `__call__` on an app or a group, a `Command`
    without one or with public methods, are refused when the app is built.
  - **Flags after the command, in any order;** the app's global flags may also come before it. Every flag is unique
    along its path, checked when the app is built.
  - **`flag(default = ..., default_factory = ..., doc = ...)`**, every argument by keyword: an attribute's default
    and its line in the help. Each app class is a standard keyword-only dataclass, read as one by pyright.
  - **Command names** are the method's or the class's name, lowercased; `_` or `-` typed alike (`roll-back`), a
    trailing `_` dropped (`deploy_` for a name Python keeps). A leading `_` is never on the command line. A class
    takes `name = ...` (`class Build(Command[App], name = "make")`). `async def` commands are run.
- **Plugins.** `class App(BaseApp, plugins = "mycli")` reads the entry-point group `mycli.plugins`: each entry point
  gives a `Command` or a `CommandGroup` class, or a function returning one, added to the app's top level. A plugin
  that fails to load or breaks a rule is refused by name and distribution (`plugin "cache" (mycli_cache 0.3.1)`), and
  the help marks its commands with their distribution (`(mycli_cache)`). An app that names no plugins reads no entry
  points.
- **`--version`.** `Main(..., version = "1.4.0")`, or `version = from_distribution("mycli")` to read the installed
  package's version (only when `--version` is typed). Typed anywhere before `--`, it prints `mycli 1.4.0` and exits
  0, as `--help` does; the help lists it.
- **The help** (`--help` or `-h`, at every level): the usage line, the docstring's summary and description, then
  `Arguments`, `Commands`, `Flags`, the group's flags and `Global flags`. Types as the user meets them (`text`,
  `any number`, `a duration (30s, 5m, 1h30m)`, an Enum's or a `Literal`'s values listed), defaults as they are typed
  (`1m30s`, `2026-01-02`, never a `repr`), docs from `flag(doc = ...)` and the docstring's `Args:` section. Drawn by
  rich: boxed and coloured on a terminal, command names bold, plain in a log or a pipe.
- **Every problem on the command line at once, with its fix.** A mistyped flag or command names the close one
  (`--lod is not a flag of greet.py`, then `write: python3 greet.py Ana --loud`); a flag given too early, twice, without its
  value, or with one dash too many or too few, each its own sentence. A value enforced refuses is reworded in terms of
  what was typed (`--port: "http" is not a port (1-65535)`). Exit 2, before the app's code runs.
- **A mistake in the app itself is refused when it is built** (`KremyDefinitionError`): a default that doesn't fit
  its annotation, a switch defaulting to `True`, a flag typed `-h` or `--help` (kremy's), or `--version` when the app has one,
  two commands of one name, an `Enum` member whose value no command line can type. Run through `run()` it prints the
  sentence and the line of the app's code it is about, then exits 1.
- **The app's own exception** gives exit 1 and its traceback from the app's code, kremy's frames left out.
  `KREMY_DEBUG=1` shows everything a display hides: kremy's frames, a refusal's Python traceback.
- **Enum values typed as listed.** With enforced 0.2.2's reading, an `IntEnum`, `auto()` members, a mixed `Enum` or
  bool-valued members are typed by their value (`2` for `Level.HIGH`), never by name, exactly as the help lists them.
- **Typed:** `py.typed`; apps, groups and `flag()` are checked by pyright (`tests/typing_check.py`).

## [0.0.1] - 2026-11-27

### Added

- The name `kremy-cli` on PyPI, reserved: an empty package.

[0.1.1]: https://github.com/CSynodinos/kremy/releases/tag/v0.1.1
[0.1.0]: https://github.com/CSynodinos/kremy/releases/tag/v0.1.0
[0.0.1]: https://github.com/CSynodinos/kremy/releases/tag/v0.0.1
