<div align="center">

# kremy

**CLI component-based apps validated from annotated Python.**

[![PyPI](https://img.shields.io/pypi/v/kremy-cli)](https://pypi.org/project/kremy-cli/)
[![tests](https://github.com/CSynodinos/kremy/actions/workflows/tests.yml/badge.svg)](https://github.com/CSynodinos/kremy/actions/workflows/tests.yml)
[![codecov](https://codecov.io/gh/CSynodinos/kremy/graph/badge.svg)](https://codecov.io/gh/CSynodinos/kremy)
![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-3776ab)
![Dependencies: enforced, rich](https://img.shields.io/badge/dependencies-enforced%20%7C%20rich-2ea44f)
![Typed](https://img.shields.io/badge/typed-pyright-blue)
![License: MIT](https://img.shields.io/badge/license-MIT-lightgrey)
![Status: work in progress](https://img.shields.io/badge/status-work%20in%20progress-orange)

</div>

Write a function, or a few classes, with type hints. kremy turns them into a command line: it reads what the user
typed, checks every value against your annotations through [enforced](https://pypi.org/project/enforced/), and
writes the help. The name is short for κρεμμύδι, Greek for onion: an app in layers, app, group and command.

<!-- file: greet -->
```python
from kremy import run


def greet(name: str, times: int = 1, loud: bool = False) -> str:
    """
    Say hello.

    Args:
        name: Who to greet.
        times: How many times to say it.
        loud: Shout it.
    """
    words = " ".join([f"Hello, {name}!"] * times)
    return words.upper() if loud else words


run(greet)
```

<!-- render: hero -->
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/CSynodinos/kremy/main/assets/readme/hero-dark.svg">
  <img alt="greet --help shows the usage, the arguments name and times, which can also be typed by name, and the flag --loud, with their types and docs; greet Ana --tims 2 says: error: --tims is not a flag of greet, write: greet Ana --times 2" src="https://raw.githubusercontent.com/CSynodinos/kremy/main/assets/readme/hero-light.svg">
</picture>

<details>
<summary>The same, as text</summary>

```console
$ greet --help
usage: greet <name: text> [<times: int>] [--loud]

Say hello.

Arguments
  <name>, --name    text  Who to greet. (required)
  <times>, --times  int   How many times to say it. (default: 1)

Flags
  --loud    Shout it.
$ greet Ana --tims 2
error: --tims is not a flag of greet
write: greet Ana --times 2
usage: greet <name: text> [<times: int>] [--loud]
see: greet --help
```

</details>

- 🎯 **No guessing.** Every value is read as its annotation says, or refused: `--times two` is an error, never
  text slipped into an `int`. An ambiguity is an error too, never a silent pick.
- 🩹 **Every mistake at once, with the line to type.** A typo, a flag in the wrong place, a value that doesn't fit:
  all reported together, each with its fix, before your code runs.
- 📖 **A help worth reading.** Types as users meet them (`a duration (30s, 5m, 1h30m)`), defaults as they're
  typed, your docstrings as the docs. Boxed and coloured on a terminal, plain in a log.
- 🧅 **Components in layers.** An app, its groups and their commands are plain classes: shared flags are attributes,
  commands are methods, state lives on `self`. Share code by inheritance and mixins, and test a class like any other.
- 🔌 **Plugins** from other installed packages, through entry points, checked like your own commands.
- 📦 **Two dependencies:** enforced and rich, and rich is only imported when something is shown.

**Contents:** [Install](#install) · [A function app](#a-function-app) · [A class app](#a-class-app) ·
[Flags](#flags) · [Values](#values) · [When it goes wrong](#when-it-goes-wrong) · [Version](#version) ·
[Verbose output](#verbose-output) · [Plugins](#plugins) · [Testing an app](#testing-an-app) · [Compared](#compared-with-typer-click-and-fire)

## Install

kremy needs Python 3.12 or later. It installs as `kremy-cli` and imports as `kremy`:

```bash
pip install kremy-cli
```

The examples import each name (`from kremy import run`). To keep kremy's names under one, import it as `km`, so the
module never reads like `self.kremy`, the attribute every class has:

<!-- not run -->
```python
import kremy as km


class Shop(km.BaseApp):
    verbose: bool = km.flag(default = False)

```

The examples below are shown as installed scripts (`greet`); a file run by hand is `python3 greet.py`, and kremy
names it that way in its messages.

## A function app

The function's signature is the command line. `run(greet)` reads `sys.argv`, runs the function, prints what it
returns, and exits:

```console
$ greet Ana --times 2
Hello, Ana! Hello, Ana!
$ greet Ana --loud
HELLO, ANA!
```

| In the signature | On the command line |
|---|---|
| `name: str, /` (before `/`) | `Ana`, by place |
| `name: str` (plain) | `Ana`, or `--name Ana` |
| `*, region: str = "eu"` (after `*`) | `--region us` |
| `dry_run: bool = False` | `--dry-run`, a switch |
| `*, tag: list[str] = []` | `--tag a --tag b` |
| `*files: Path` | `a.txt b.txt` |
| `*, n: int = 1` (one letter) | `-n 3` |

Flags go anywhere among the positionals, in any order. One dash for one letter, two for a word; `_` in a
name is typed `-`. `-h` and `--help` show the help, and `--` ends the flags: what follows is a positional, even
`--help`.

**What a command returns is printed:** nothing for `None`, a `str` as it is, a number, path, `Enum`, duration or date
as the help writes it (`1h30m`, never `1:30:00`), a list, tuple, set or generator one item per line (a generator's
as it yields them, so long work streams), anything else by its own `__str__`. A value whose text would be its repr
(a `dict`, a dataclass) is refused, with the fix: when the app is built if the return annotation says so
(`-> dict[str, int]`), else when it is returned.

**To print a `dict`, a dataclass or a list as data, return `JsonOut(value)`:** one line of JSON, the same on a
terminal and in a pipe, ready for `jq`. A list or a generator of them is JSON Lines, one object a line. Secrets are
always masked (`"**********"`; to print one, unwrap it yourself with `.get_secret_value()`); dates are ISO 8601, an `Enum` its
value:

<!-- file: stats -->
```python
from collections.abc import Iterator

from kremy import JsonOut, run


def stats(by_day: bool = False) -> JsonOut[dict[str, int]] | Iterator[JsonOut[dict[str, object]]]:
    """
    Count the tasks.

    Args:
        by_day: One line of JSON per day.
    """
    if not by_day:
        return JsonOut({"open": 3, "done": 12})
    return (JsonOut({"day": day, "done": done}) for day, done in (("mon", 5), ("tue", 7)))


run(stats)
```

```console
$ stats
{"open": 3, "done": 12}
$ stats --by-day
{"day": "mon", "done": 5}
{"day": "tue", "done": 7}
```

A value JSON can't hold (`bytes`, a `timedelta`, NaN) is refused at the line that made the `JsonOut`, naming where
it is (`JsonOut can't write orders[2].total: a timedelta has no JSON form`), exit 1.

The exit code says what happened: **0** it ran, **2** the command line was wrong (your code never ran), **1** your
code raised, or kremy refused the app itself, **130** Ctrl-C. An `int` a command returns is printed, never taken for
the code: `sys.exit(code)` sets it, as anywhere in Python.

## A class app

For more than one command, each part of the app is a class. **`BaseApp`** is the app: its attributes are global
flags, its methods top-level commands. A **`CommandGroup`** is a group of commands: its attributes are its flags, its
methods its commands. **Every command is a method**, whose parameters are its arguments and flags, as a function's.
The app lists the groups under it, `groups = [...]`, so they are written first; `Main` and `run` take the app alone.
Each class reaches the app as `self.kremy.root` (the app's own `root` is itself), typed when a group names the app:
as text, `CommandGroup["Shop"]`, since the app comes after it.

<!-- file: shop -->
```python
from pathlib import Path
from typing import Literal
from kremy import BaseApp, CommandGroup, flag, run


class Deploy(CommandGroup["Shop"]):
    """Put a release on the servers."""

    region: Literal["eu", "us"] = flag(default = "eu", doc = "Where to deploy.")

    def run(self, release: str, /, *, dry_run: bool = False) -> str:
        """
        Deploy a release.

        Args:
            release: The release's tag.
            dry_run: Change nothing; say what would be done.
        """
        done = "would deploy" if dry_run else "deployed"
        return f"{done} {release} to {self.region}"

    def roll_back(self, *, steps: int = 1) -> str:
        """Go back a number of releases."""
        if self.kremy.root.verbose:
            print(f"rolling back {self.region}...")
        return f"rolled {self.region} back by {steps}"


class Shop(BaseApp, groups = [Deploy], plugins = "shop"):
    """Run the shop's services."""

    verbose: bool = flag(default = False, doc = "Print every step.")

    def status(self) -> str:
        """Show what is running."""
        return "web: up, api: up"

    def build(self, target: Path = Path("site"), /, *, fast: bool = False) -> str:
        """
        Build the site.

        Args:
            target: Where the site is written.
            fast: Skip the image optimisation.
        """
        return f"built {target}" + (" (fast)" if fast else "")


run(Shop, version = "1.4.0")
```

```console
$ shop status
web: up, api: up
$ shop deploy run v1.4 --region us --dry-run
would deploy v1.4 to us
$ shop --verbose deploy roll-back --steps 2
rolling back eu...
rolled eu back by 2
$ shop build out --fast
built out (fast)
```

<!-- render: shop -->
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/CSynodinos/kremy/main/assets/readme/shop-dark.svg">
  <img alt="shop deploy --help shows deploy's commands run and roll-back, its flag --region, and the global flags --verbose and --version" src="https://raw.githubusercontent.com/CSynodinos/kremy/main/assets/readme/shop-light.svg">
</picture>

<details>
<summary>The same, as text</summary>

```console
$ shop deploy --help
usage: shop deploy <command> [--region <eu|us>] [--verbose]

Put a release on the servers.

Commands
  run          Deploy a release.
  roll-back    Go back a number of releases.

Flags
  --region  eu | us  Where to deploy. (default: eu)

Global flags
  --verbose    Print every step.
  --version    Print the version.
```

</details>

The rules, each checked when the app is built:

- **Groups nest,** to three command words by default (`shop deploy run`; below, [Groups inside groups](#groups-inside-groups)).
  Nothing is both a group and a command.
- **A command's flags go after it, in any order.** The app's global flags may also come before the command.
- **Every flag is unique along its path**, so `--verbose` always means one thing.
- **Names are lowercase,** `_` typed as `-`: the method `roll_back` is `roll-back`, the class `Deploy` is `deploy`.
  A group takes another name with `name = ...` (`class Deploy(CommandGroup[Shop], name = "ship")`). A command named
  like a builtin is written with a trailing `_`, which isn't typed: `def list_(self) -> list[str]` is `list`, where
  `def list` would make `list[str]` in the class's annotations mean the method.
- **Every path ends at a method.** A group is never run itself (`__call__` on it is refused): its flags are state
  shared by every command under it, a method's parameters the inputs of one call.
  A `staticmethod` is a command too, called without the object (its group is still made, its flags checked); a
  `classmethod` is refused, since a command runs on the objects kremy makes.
- A name starting with `_` is never on the command line: keep the app's own state and helpers there.
- `async def` commands are run, too.

### Naming the app once

With several groups, `CommandGroup["Shop"]` is written in each. Name it once, as an alias, and every group reads as
part of the app; `self.kremy.root` is still typed:

<!-- file: store -->
```python
from kremy import BaseApp, CommandGroup, flag, run


StoreGroup = CommandGroup["Store"]


class Orders(StoreGroup):
    """Look after the orders."""

    def count(self) -> str:
        """How many orders are open."""
        return "3 open" + (" (of 10)" if self.kremy.root.verbose else "")


class Stock(StoreGroup):
    """Look after the stock."""

    def low(self) -> list[str]:
        """What is running out."""
        return ["onions", "garlic"]


class Store(BaseApp, groups = [Orders, Stock]):
    """Run the store."""

    verbose: bool = flag(default = False, doc = "Print every step.")

    def ping(self) -> str:
        """Check that the store answers."""
        return "pong"


run(Store)
```

```console
$ store orders count --verbose
3 open (of 10)
$ store stock low
onions
garlic
$ store ping
pong
```

When the groups share more than their parent, make the alias a class of its own, and put what they share there:
`class StoreGroup(CommandGroup["Store"])`, with a private helper (`def _say(self, text: str) -> str`) every group can
call. Write the alias as a plain assignment: one made with `type` (`type StoreGroup = CommandGroup["Store"]`) can't
be a base class, and Python says so with an unhelpful `TypeError`.

### Sharing with mixins

Because each part is a class, what several of them share is written once, in a mixin listed before kremy's base. A
mixin's methods become commands of every class it is mixed into. Its flags do too, when the mixin is written `@flags`
(Python's dataclasses take fields from dataclass bases only; kremy refuses a plain one, with that fix):

<!-- file: ops -->
```python
from kremy import BaseApp, CommandGroup, flag, flags, run


class Health:
    def check(self) -> str:
        """Check that the service answers."""
        return f"{type(self).__name__.lower()}: healthy"


@flags
class Retries:
    retries: int = flag(default = 0, doc = "How often to retry a failed step.")


class Deploy(Retries, Health, CommandGroup):
    """Put a release on the servers."""

    def run(self, release: str, /) -> str:
        """Deploy a release."""
        return f"deployed {release} with {self.retries} retries"


class Backup(Retries, Health, CommandGroup):
    """Back up the database."""

    def now(self) -> str:
        """Back up now."""
        return f"backed up with {self.retries} retries"


class Ops(BaseApp, groups = [Deploy, Backup]):
    """Run the services."""


run(Ops)
```

```console
$ ops deploy run v1.4 --retries 2
deployed v1.4 with 2 retries
$ ops backup check
backup: healthy
$ ops backup --help
usage: ops backup <command> [--retries <int>]

Back up the database.

Commands
  check    Check that the service answers.
  now      Back up now.

Flags
  --retries  int  How often to retry a failed step. (default: 0)
```

`@flags` is a keyword-only dataclass that checks its flags where it is written, so a wrong one is reported at its own
line, not when the app is built: a flag kremy refuses, a public method (put it in a plain class like `Health`, and mix
both in), a base that is already a `@flags` class. A flag is documented by `flag(doc = ...)`, else by the class's
`Args:`. A plain `@dataclass(kw_only = True)` mixin still works.

A flag is still unique along its path: mix `Retries` into sibling groups, as here, not into the app as well.

### Setting up and tearing down

A class that opens something for its commands (a connection, a file, a lock) is a context manager: kremy enters each
object as it makes it, the app first, and leaves them in reverse once the command's output is printed, whatever
happened. `self.kremy.root` is there already. `--help`, `--version` and a wrong command line make nothing, so they
open nothing. An `async` pair (`__aenter__`, `__aexit__`) is entered in the same event loop as the command.

<!-- file: notes -->
```python
from dataclasses import field
from typing import Self

from kremy import BaseApp, CommandGroup, flag, run


class Db(CommandGroup["Notes"]):
    """The notes' database."""

    path: str = flag(default = "notes.db", doc = "Where it is.")
    _rows: list[str] = field(default_factory = list)

    def __enter__(self) -> Self:
        if self.kremy.root.verbose:
            print(f"opening {self.path}")
        self._rows = ["buy onions", "water the basil"]
        return self

    def __exit__(self, *exc: object) -> None:
        if self.kremy.root.verbose:
            print(f"closing {self.path}")

    def show(self) -> list[str]:
        """Show every note."""
        return self._rows


class Notes(BaseApp, groups = [Db]):
    """Keep notes."""

    verbose: bool = flag(default = False, doc = "Print every step.")


run(Notes)
```

```console
$ notes db show
buy onions
water the basil
$ notes --verbose db show
opening notes.db
buy onions
water the basil
closing notes.db
```

To check flags against each other, or to work out state every command of a class shares, write `__post_init__`, the
dataclass hook: it runs as soon as the object's flags are set, the app first, before the object is entered, and
`self.kremy` (the app, the group above) is already there. A `UsageError` raised in it is the command line's mistake
(exit 2, with the usage line); `Fail`, the app's (exit 1). `--help` makes nothing, so it runs none:

<!-- file: rollout -->
```python
from kremy import BaseApp, UsageError, flag, run


class Rollout(BaseApp):
    """Ship the shop."""

    region: str = flag(default = "eu", doc = "Where to ship.")
    canary: bool = flag(default = False, doc = "Ship to part of the servers first.")

    def __post_init__(self) -> None:
        if self.canary and self.region == "all":
            raise UsageError("--canary needs one region, not --region all")

    def go(self) -> str:
        """Ship it."""
        return f"shipped to {self.region}" + (" (canary)" if self.canary else "")


run(Rollout)
```

```console
$ rollout go --region us --canary
shipped to us (canary)
$ rollout go --region all --canary
error: --canary needs one region, not --region all
usage: rollout go [--region <text>] [--canary]
see: rollout go --help
```

### Groups inside groups

A group lists the groups under it as the app does, `groups = [...]`, so the classes are written innermost first, the
app last. Every level's flags are typed after the command, the app's also before it. `self.kremy.find(Deploy)` reaches
the nearest group above that is that class, typed. Three command words are allowed by default; `Main(Shop, depth = 4)`
allows more (up to 8).

<!-- file: ship -->
```python
from typing import Any

from kremy import BaseApp, CommandGroup, flag, run


ShipGroup = CommandGroup["Ship", Any]       # types self.kremy.root; the parent is where the class is listed


class Canary(ShipGroup):
    """Send a release to part of the servers first."""

    percent: int = flag(default = 10, doc = "How much of the traffic.")

    def start(self) -> str:
        """Start a canary."""
        return f"canary of {self.percent}% in {self.kremy.find(Deploy).region}"


class Deploy(ShipGroup, groups = [Canary]):
    """Put a release on the servers."""

    region: str = flag(default = "eu", doc = "Where to deploy.")

    def plan(self) -> str:
        """Show what a deploy would do."""
        return f"plan for {self.region}"


class Ship(BaseApp, groups = [Deploy]):
    """Ship the shop."""


run(Ship)
```

```console
$ ship deploy plan --region us
plan for us
$ ship deploy canary start --percent 20 --region us
canary of 20% in us
```

A larger app keeps each group in a module of its own, and the app in one that imports them; a group names the app as
text, or as a `Protocol` of what it needs, so no module imports the app's. `examples/project_layout/` in the repository
is that layout.

### Hidden commands and flags

`@hide` keeps a group or a command out of the help, the usage lines and every "did you mean"; `@hide_flags("trace")`
does the same for flags of what it decorates. They are typed and checked as any other. `--help-all` lists them too,
each marked.

<!-- file: tidy -->
```python
from kremy import BaseApp, hide, hide_flags, run


@hide_flags("trace")
class Tidy(BaseApp):
    """Tidy the servers."""

    trace: bool = False

    def status(self) -> str:
        """Show what is deployed."""
        return f"all good (trace {self.trace})"

    @hide
    def reset(self) -> str:
        """Put the servers back as they were."""
        return "servers reset"


run(Tidy)
```

```console
$ tidy reset
servers reset
$ tidy --trace status
all good (trace True)
```

## Flags

The app's and a group's flags are their attributes, declared with `flag()`. Its arguments are all keywords:

<!-- not run -->
```python
class Deploy(CommandGroup[Shop]):
    token: str = flag(doc = "The deploy token.")                     # no default: a required flag
    region: str = flag(default = "eu", doc = "Where to deploy.")
    tag: list[str] = flag(default_factory = list, doc = "A label; repeat to add several.")
    _client: object = None                                            # private: never a flag
```

A function's or a method's parameters are documented in its docstring's `Args:` section, a class's flags by
`doc = ...`. Both are shown in the help. A `bool` flag is a switch: typing it sets it, so its default is `False`
(`no_cache: bool = False` is `--no-cache`). Each class is a standard keyword-only dataclass, so pyright and your
editor read its flags as fields.

**A short name** is one letter, typed with one dash as well as the long form: `flag(short = "v")` on an attribute,
and the same marker in a signature, where the parameter keeps its own default and doc:

<!-- not run -->
```python
class Shop(BaseApp):
    verbose: bool = flag(default = False, doc = "Print every step.", short = "v")


def greet(name: str, /, *, loud: Annotated[bool, flag(short = "l")] = False) -> str: ...
```

The help shows `-v, --verbose`. A mistake's fix keeps the form you typed (`-t` with no value gives `write: ... -t
<int>`). Checked when the app is built: one letter, never `h`, and unique along each path, one-letter names
included.

Short switches bundle: `-lq` is `-l -q`, in any order, before the command or after it. Only switches bundle. A value
flag ends a bundle with the fix that writes it apart (`-qn 3` gives `write: ... -q -n 3`), and a switch typed twice is
still refused, a letter of a bundle included.

No flag counts (`-nn` is never 2). A level is a value: give the flag a `Literal` or an `Enum` (`--level 2`, checked and
shown in the help). Only the verbosity flag counts, `-v`, `-vv`, `-vvv`.

## Values

Every value is parsed and checked by [enforced](https://pypi.org/project/enforced/), against the annotation as
written: the annotation is the validation.

| Annotation | The user types | The help says |
|---|---|---|
| `str` | `Ana` | `text` |
| `int`, `float` | `3`, `2.5` | `int`, `number` |
| `bool` | `true`, `yes`, `on`, `1` ... | `True \| False \| yes \| no` |
| `Path` | `data/in.csv` | `a path` |
| `timedelta` | `90s`, `1h30m` | `a duration (30s, 5m, 1h30m)` |
| `date`, `datetime` | `2026-10-17`, `2026-10-17T09:30` | `a date (2026-10-17)` ... |
| `Literal["eu", "us"]` | `eu` | `eu \| us` |
| an `Enum`, `IntEnum` | a member's value: `9` | `1 \| 9` |
| `list[str]` | `--tag a --tag b` | `repeatable text` |
| `X \| None` | `X`, or nothing | as `X` |
| enforced's `Port`, `SecretStr` ... | `8080`, `s3cret` | `a port (1-65535)`, `secret text` |

<!-- file: backup -->
```python
from datetime import date, timedelta
from enum import IntEnum
from pathlib import Path

from enforced.data_types import Port, SecretStr

from kremy import run


class Level(IntEnum):
    FAST = 1
    BEST = 9


def backup(
    source: Path,
    /,
    *,
    password: SecretStr,
    every: timedelta = timedelta(hours = 1),
    since: date | None = None,
    port: Port = Port(5432),
    level: Level = Level.FAST,
    exclude: list[str] = [],
) -> str:
    """
    Back up a database.

    Args:
        source: The folder to back up.
        password: The database's password.
        every: How often to run.
        since: Only what changed since then.
        port: The database's port.
        level: How hard to compress.
        exclude: A folder to leave out; repeat for several.
    """
    return f"backing up {source} every {every}, level {level.name}, without {', '.join(exclude)}"


run(backup)
```

```console
$ backup --help
usage: backup <source: path> --password <secret> [flags]

Back up a database.

Arguments
  <source>  a path  The folder to back up. (required)

Flags
  --password  secret text                  The database's password. (required)
  --every     a duration (30s, 5m, 1h30m)  How often to run. (default: 1h)
  --since     a date (2026-10-17)          Only what changed since then.
  --port      a port (1-65535)             The database's port. (default: 5432)
  --level     1 | 9                        How hard to compress. (default: 1)
  --exclude   repeatable text              A folder to leave out; repeat for
                                           several.
$ backup /data --password s3cret --every 90m --level 9 --exclude tmp --exclude cache
backing up /data every 1:30:00, level BEST, without tmp, cache
```

A secret's value is never shown, not even its default. A default of a refined type is written as that type,
`Port(5432)`, so type checkers agree with the annotation.

### Pairs: a `dict` flag

A flag annotated `dict` is typed as `KEY=VALUE` pairs, one a word, the flag repeated for each. Keys are text; the
value is read as the annotation says (`dict[str, int]`), text for a bare `dict`. A pair is split at the first `=`, so
a value may hold more of them, or be empty (`--env DEBUG=` is `""`):

<!-- file: pairs -->
```python
from kremy import run


def show(*, env: dict[str, str] = {}, limit: dict[str, int] = {"cpu": 1}) -> str:
    """
    Show what was given.

    Args:
        env: A variable; repeat to add several.
        limit: A limit, as a number.
    """
    variables = ", ".join(f"{key}={value!r}" for key, value in env.items()) or "none"
    return f"env: {variables}; limits: {limit}"


run(show)
```

```console
$ pairs --env REGION=eu --env URL=https://x.io/?a=b --limit mem=512
env: REGION='eu', URL='https://x.io/?a=b'; limits: {'mem': 512}
$ pairs --env REGION
error: --env needs KEY=VALUE: "REGION" has no =
write: pairs --env REGION=VALUE
usage: pairs [--env <KEY=VALUE>]... [--limit <KEY=int>]...
see: pairs --help
$ pairs --env A=1 --env A=2
error: --env gives A twice: type it once
usage: pairs [--env <KEY=VALUE>]... [--limit <KEY=int>]...
see: pairs --help
$ pairs --limit cpu=many
error: --limit cpu: "many" is not an int
usage: pairs [--env <KEY=VALUE>]... [--limit <KEY=int>]...
see: pairs --help
```

A key typed twice is refused, since which value was meant is yours to say. Only `dict` is read (not `Mapping`, not
`defaultdict`), only as a flag (a positional is one word), and a value is one thing, never a list. A command that
wants to print a `dict` returns `JsonOut(value)`.

### JSON in: `JsonIn[T]`

When one word should carry more than flat pairs (nesting, numbers, lists), the flag or argument is `JsonIn[T]`: JSON
text, read as a `T` and held in `.value`. It is the pair of `JsonOut`: what one prints, the other reads back. With no
`T` it is a `dict[str, str]`:

<!-- file: apply -->
```python
from kremy import JsonIn, run


def apply(limits: JsonIn[dict[str, int]], *, labels: JsonIn = JsonIn("{}")) -> str:
    """
    Apply limits.

    Args:
        limits: The limits, as a JSON object of numbers.
        labels: Labels, as a JSON object of text.
    """
    return f"{sum(limits.value.values())} in all, labels {labels.value}"


run(apply)
```

```console
$ apply '{"cpu": 2, "memory": 8}' --labels '{"team": "ops"}'
10 in all, labels {'team': 'ops'}
$ apply '{"cpu": 2, "memory": "lots"}'
error: <limits>: "{"cpu": 2, "memory": "lots"}" is not a JSON text: $["memory"]:
expected a whole number, found text ("lots")
usage: apply <limits: json> [--labels <json>]
see: apply --help
$ apply '{"cpu": 2, "cpu": 4}'
error: <limits>: "{"cpu": 2, "cpu": 4}" is not a JSON text: the key "cpu" is
written twice: keep one
usage: apply <limits: json> [--labels <json>]
see: apply --help
```

JSON that doesn't parse says where it breaks (`line 1, column 2`) and how to write it; JSON of another shape than `T`
names the place (`$["memory"]`, `$` is the top) and what was found there, and when the mistake is only the quotes, how
to write it (`found a whole number (7): write it in quotes: "7"`). Every wrong value is listed, up to five, then
`and N more`; on a terminal each place is bold, each value found red, and so is the number left out. Nothing is converted: a `7` where text is expected is an error, since `7` and `"7"` are different JSON (write
`JsonIn[dict[str, str | int]]` to take both). A key written twice is refused (JSON allows it
and Python keeps the last, silently), and so are `NaN` and `Infinity`, which JSON doesn't have. `JsonIn[T]` can be any
type JSON can hold: `list[int]`, `dict[str, list[str]]`, `object` for anything. Outside a command line, `JsonIn[T](text)`
reads text the same way and raises `ValueError` with the reason. Quote the JSON in the shell; for a long document, read it
from a file or the standard input with `FileOrStdin` and give the text to `JsonIn[T](...)`.

### Your own types

A value typed as one word but read as something of your own is a `TextTransform`: `transform` makes it from the word,
or raises `ValueError` with the reason, and `words` is how the help names it. The command is given the object, and
reads `.value`:

<!-- file: release -->
```python
from kremy import TextTransform, run


class KeyValueFlag(TextTransform[tuple[str, str]]):
    words = ("key=value", "a KEY=VALUE pair")

    @classmethod
    def transform(cls, raw: str) -> tuple[str, str]:
        key, sep, value = raw.partition("=")
        if not sep or not key:
            raise ValueError("write it as KEY=VALUE")
        return key, value


def release(*, env: list[KeyValueFlag] = []) -> str:
    """
    Release, with the variables given.

    Args:
        env: A variable; repeat to add several.
    """
    return ", ".join(f"{key} is {value}" for key, value in (pair.value for pair in env))


run(release)
```

```console
$ release --env REGION=eu --env MODE=fast
REGION is eu, MODE is fast
$ release --env REGION=eu --env oops
error: --env (the second): "oops" is not a KEY=VALUE pair: write it as KEY=VALUE
usage: release [--env <key=value>]...
see: release --help
```

## Data types

`kremy.models` has the types a command line needs. Each one is worded in the help and refused with its reason,
and is imported only by an app that uses it.

- **Paths**, checked when the word is read: `File` (a file, existing or not), `ExistingFile`, `NewFile` (must not
  exist, its folder must), `FileOrStdin` (`-` is the standard input), `FileOrStdout` (a file to write, its folder must
  exist, or `-` for the standard output), `Executable` (a path, or a name on `PATH`),
  `Dir` (a folder, existing or not, made by the command), `ExistingDir`, `Pipe` and `Sock`. Each is a `Path`.
- **Values**: `DataSize` (`10MB`, `2GiB`, held as bytes), `Regex` (held compiled), `Glob` (kept as typed, with
  `matches`), `Port`, `Email`, `Url`, `Slug`, `PhoneNumber`, `SecretStr`, `IpAddress`, `HostPort`, and the checked numbers and text
  (`PositiveInt`, `Probability`, `NonEmptyStr`, ...), as enforced has them, worded by kremy.

`Dir` makes nothing when the value is read, so a typo makes no folder. The command makes it, with `pathlib`:

<!-- file: transfer -->
```python
from kremy import run
from kremy.models import DataSize, Dir, ExistingFile, Port


def transfer(source: ExistingFile, *, to: Dir, limit: DataSize | None = None, port: Port = Port(8080)) -> str:
    """
    Back up a file to a folder.

    Args:
        source: The file to back up.
        to: The folder to write to, made if it is missing.
        limit: The most bytes to copy.
        port: Where to report progress.
    """
    to.mkdir(parents = True, exist_ok = True)
    return f"{source} to {to} (limit {limit and limit.value} bytes, progress on port {port})"


run(transfer)
```

```console
$ transfer --help
usage: transfer <source: file> --to <dir> [--limit <size>] [--port <port>]

Back up a file to a folder.

Arguments
  <source>, --source  an existing file  The file to back up. (required)

Flags
  --to     a folder             The folder to write to, made if it is missing.
                                (required)
  --limit  a size (10MB, 2GiB)  The most bytes to copy.
  --port   a port (1-65535)     Where to report progress. (default: 8080)
$ transfer missing.txt --to out
error: <source>: "missing.txt" is not an existing file: there is no such file
usage: transfer <source: file> --to <dir> [--limit <size>] [--port <port>]
see: transfer --help
```

## When it goes wrong

**The user's mistakes** are found before your code runs, every one of them, each said in terms of what was typed:

<!-- render: mistakes -->
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/CSynodinos/kremy/main/assets/readme/mistakes-dark.svg">
  <img alt="backup /data --every soon --port 99999 --level 3 reports four errors at once: --password is required, soon is not a duration, 99999 is not a port, 3 is not one of 1 | 9" src="https://raw.githubusercontent.com/CSynodinos/kremy/main/assets/readme/mistakes-light.svg">
</picture>

<details>
<summary>The same, as text</summary>

```console
$ backup /data --every soon --port 99999 --level 3
error: --password is required
error: --every: "soon" is not a duration (30s, 5m, 1h30m): write it as "30s",
"1h30m", "PT30S" or "0:00:30"
error: --port: "99999" is not a port (1-65535): must be between 1 and 65535
error: --level: "3" is not one of 1 | 9
usage: backup <source: path> --password <secret> [flags]
see: backup --help
```

</details>

A mistyped command or flag, or one in the wrong place, comes with the line to type instead:

```console
$ shop deploy rn v1.4
error: "rn" is not a command of "shop deploy"
write: shop deploy run v1.4
usage: shop deploy <command> [--region <eu|us>] [--verbose]
see: shop deploy --help
$ shop deploy --region us run v1.4
error: --region must come after the command
write: shop deploy run v1.4 --region us
usage: shop deploy <command> [--region <eu|us>] [--verbose]
see: shop deploy --help
```

**Your app's own mistakes** are refused when it is built, before any command line is read: a default that doesn't
fit its annotation, a switch defaulting to `True`, two commands of one name, a flag used twice along a path. The
message points at the line:

<!-- file: wait.py -->
```python
from kremy import run


def wait(*, seconds: int = "ten") -> None:
    """Wait a while."""


run(wait)
```

```console
$ python3 wait.py
KremyDefinitionError: wait: the default of seconds doesn't fit its annotation: expected type: 'int', got type 'str'. Fix the default
  at wait.py:4, in wait
```

**An exception your code raises** is shown with its traceback from your code down, without kremy's frames, and
exits 1. Set `KREMY_DEBUG=1` to see everything, kremy's frames included.

<!-- file: fetch.py -->
```python
from kremy import run


def fetch(url: str, /) -> str:
    """Fetch a page."""
    return download(url)


def download(url: str) -> str:
    raise ConnectionError(f"{url} didn't answer")


run(fetch)
```

```console
$ python3 fetch.py example.org
Traceback (most recent call last):
  File "fetch.py", line 6, in fetch
    return download(url)
  File "fetch.py", line 10, in download
    raise ConnectionError(f"{url} didn't answer")
ConnectionError: example.org didn't answer
```

**A failure your code expects** is raised as `Fail`: its message, no traceback, exit 1. **A command line only
your code can see is wrong** (two flags that can't go together, dates the wrong way round) is a `UsageError`: worded
as kremy's own mistakes are, with the usage line, exit 2.

<!-- file: report.py -->
```python
from datetime import date

from kremy import Fail, UsageError, run


def report(*, since: date, until: date) -> str:
    """Report what happened between two dates."""
    if since > until:
        raise UsageError("--since is after --until: swap them")
    if since.year < 2020:
        raise Fail("no records before 2020")
    return f"{since} to {until}"


run(report)
```

```console
$ python3 report.py --since 2026-12-07 --until 2026-12-01
error: --since is after --until: swap them
usage: python3 report.py --since <date> --until <date>
see: python3 report.py --help
$ python3 report.py --since 2019-01-01 --until 2019-02-01
error: no records before 2020
```

## Version

Give `Main` or `run` the version, and `--version` prints it, anywhere on the command line, as `--help` does:

```console
$ shop --version
shop 1.4.0
```

An installed app reads it from its own package, so it is written once, in `pyproject.toml`:

<!-- not run -->
```python
from kremy import from_distribution, run

run(Shop, version = from_distribution("shop"))
```

Without a name, `from_distribution()` reads the distribution that provides the package the app is defined in: the
app's class in `shop/app.py` gives the `shop` package's distribution, whichever file calls `run`. If the app's class
lives in a package other than the one you ship (a shared `shop_core` in the `shop-cli` distribution), name yours. Both
are read only when `--version` is typed; an app defined in the script that is run, a package no distribution
installs, and one that several provide are refused then, each with its fix.

## Verbose output

Give `Main` or `run` `verbosity = True`, and the app takes `-v`, `-vv`, `-vvv` and `--verbose` (the same as `-v`),
anywhere on the command line, listed in the help with the global flags. `echo` prints a message always, or only at a
level: a verbose message goes to stderr, and shows when the user asked for that level or more.

<!-- file: sync -->
```python
from kremy import echo, run


def sync(folder: str, /) -> str:
    """Sync a folder."""
    echo("reading the file list", verbose = 1)
    echo("a.txt b.txt", verbose = 2)
    return f"synced {folder}"


run(sync, verbosity = True)
```

```console
$ sync docs
synced docs
$ sync docs -v
reading the file list
synced docs
$ sync docs -vv
reading the file list
a.txt b.txt
synced docs
```

- `echo(message)` always prints, on stdout. `err = True` sends it to stderr, `nl = False` leaves the line open, and
  colour codes in the message are kept on a terminal and removed in a pipe or a log (`color = True` or `False` to
  choose). `markup = True` reads the message as rich markup instead (`echo("[bold green]done[/]", markup = True)`),
  coloured on a terminal and plain elsewhere; brackets that are no tag are written `\\[`. It writes only to stdout and stderr; a file of your own is your own `print` or `write`.
- `verbosity_level()` is the level of the run, 0 to 3, for what `echo` doesn't do; a class app's command also reads it
  as `self.kremy.verbose`. Outside a run, and in an app without verbosity, it is 0. The level belongs to the run in
  progress, in its own thread: runs in threads at the same time each have their own (a run inside a run gives it back as
  it found it).
- With verbosity on, `-v` and `--verbose` are kremy's: a flag or positional typed either (or named `v` or `verbose`),
  and a command or group named `verbose`, are refused when the app is built, with the fix. `-v -v` is refused too:
  type `-vv`. Off (the default), nothing is reserved.

## Logging to a file

Give `Main` or `run` `log = True`, and the app takes `--log PATH`, listed with the global flags. A run with it appends to
that file what `echo` prints, the command's errors, and the log records that reach the root logger. `print` stays
Python's: it is never logged, so a command's data (a FASTA or a table on stdout) never fills the log. `echo` is the
layer for what should also be logged.

<!-- file: deploy -->
```python
import logging

import kremy.log
from kremy import echo, run

kremy.log.set_format("%(levelname)s %(name)s: %(message)s")      # no time: this README shows the file


def deploy(service: str, /) -> None:
    """Deploy a service."""
    echo(f"building {service}", verbose = 1)
    logging.getLogger("deploy").warning("the cache is cold")
    echo("pushed the image", log_only = True)
    echo(f"deployed {service}")
    print("not in the log")


run(deploy, verbosity = True, log = True)
```

```console
$ deploy web -v --log logs/deploy.log
building web
the cache is cold
deployed web
not in the log
```

(The warning is on the terminal as Python shows one when the app has set up no logging: the log changes nothing there.)

`logs/deploy.log` then holds:

```text
INFO kremy.log.stderr: building web
WARNING deploy: the cache is cold
INFO kremy.log: pushed the image
INFO kremy.log.stdout: deployed web
```

- **The file** is made, with its folders, the first time, then always appended to: clearing it is yours. A folder
  typed as the log is refused, and one that can't be made or opened is refused before the command runs.
- **What is logged:** what `echo` prints on stdout at `INFO`, on stderr at `ERROR` (`kremy.log.set_stderr_level` to
  change it), a verbose message at `INFO`, a record a line, colour codes and markup stripped; and the command's errors
  and tracebacks, at `ERROR`. What `print` writes and what the command returns are not: they are the command's own
  output. A wrong command line is shown and not logged: the log opens once the line is read.
- **`echo(..., log_only = True)`** logs a message without printing it, at its level as any `echo`;
  `kremy.log.logger.info(...)` does the same anywhere. What isn't printed (a level not reached) isn't logged.
  `kremy.log.file()` is the run's log path, `""` when `--log` wasn't typed.
- **Levels are yours:** kremy changes no logger's level. The root lets `WARNING` and above through, as Python does,
  until the app sets a level (`logging.getLogger("deploy").setLevel(logging.INFO)`). `kremy.log.set_level("WARNING")`
  keeps only records of that level or above in the file; `kremy.log.set_format(...)` writes them another way (the
  default has the time: `2026-12-12 10:00:00,123 INFO kremy.log.stdout: deployed web`; `"%(message)s"` writes the
  message alone, the fastest). The app's own logging (`basicConfig`, `dictConfig`, its handlers) works as without
  `--log`: kremy puts no handler on the root.
- **Written through a buffer:** flushed within a second, at once for `ERROR` and above, and when the run ends; a process
  killed outright (`kill -9`, `os._exit`) can lose that last second. Ctrl-C and `sys.exit` with a failure code are
  logged as what stopped the run. A log that can't be written during the run is ignored: a file deleted or a disk full
  never stops the app.
- **Runs at once:** runs in threads each write their own log. A thread the app starts itself has no run of its own on
  Python's usual build, so what it logs goes to every log open then (on a free-threaded build it inherits its run).
- With the log on, `--log` is kremy's: a flag or positional typed `--log` (or named `log`) is refused when the app is
  built. A command named `log` is fine.

## Progress, status and tables

`kremy.display` has what shows work at a terminal. Each draws only on a terminal, and is plain or nothing in a pipe, so
what a command prints stays data:

<!-- file: servers -->
```python
from kremy import run
from kremy.display import TableOut, progress, status


def servers() -> TableOut:
    """List the servers and their load."""
    with status("Connecting..."):
        names = ["web", "db"]
    rows = [{"name": name, "load": len(name)} for name in progress(names, label = "Asking")]
    return TableOut(rows)


run(servers)
```

```console
$ servers
name	load
web	3
db	2
```

- **`progress(items, label = "")`** loops over the items with a bar on stderr; **`status(message)`** shows a spinner on
  stderr while its block runs. With `--log`, each logs a line when it starts and when it ends, never the bar itself.
- **`TableOut(rows, columns = [...])`** is a table a command returns: drawn on a terminal, a header and tab-separated
  rows anywhere else (`cut` and `awk` read it). Rows are lists, or dicts, whose keys then name the columns. A cell is
  shown as text, as a result is: a list in a cell is refused, with the fix.

## Plugins

An app that names its plugins, `class Shop(BaseApp, plugins = "shop")`, takes commands from other installed
packages: every entry point of the group `shop.plugins`. A plugin is a class from **`kremy.plugins`**: a
**`PluginGroup`**, a group of commands as any other, or a **`PluginCommand`**, one command run by its `__call__` (its
inputs `__call__`'s parameters, its doc the class's docstring, whose `Args:` describe them). An entry point names the
class, or a function with no arguments that returns one. A plugin is never listed in a `groups = [...]`, and it
doesn't need to import the app: its root can be a `Protocol` of what it uses.

<!-- file: shop_cache.py -->
```python
from typing import Protocol

from kremy import flag
from kremy.plugins import PluginGroup


class AppInterface(Protocol):
    """What the cache uses of the app it plugs into: kremy checks the app has it."""

    verbose: bool

    def status(self) -> str: ...


class Cache(PluginGroup[AppInterface]):
    """Manage the shop's cache."""

    size: int = flag(default = 64, doc = "Its size, in MB.")

    def clear(self) -> str:
        """Empty it."""
        loud = " (verbose)" if self.kremy.root.verbose else ""
        return f"cache cleared{loud} | status: {self.kremy.root.status()}"     # the app's method, typed

    def stats(self) -> str:
        """Show how full it is."""
        return f"12 of {self.size} MB used"
```

The plugin package declares it in its `pyproject.toml`:

<!-- install -->
```toml
[project]
name = "shop-cache"
version = "0.3.1"

[project.entry-points."shop.plugins"]
cache = "shop_cache:Cache"
```

Once it is installed, the app has a `cache` group, listed in the help under **Plugins**, apart from the app's own commands:

<!-- render: plugins -->
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/CSynodinos/kremy/main/assets/readme/plugins-dark.svg">
  <img alt="shop --help lists the commands status, build and deploy, and under Plugins the cache group" src="https://raw.githubusercontent.com/CSynodinos/kremy/main/assets/readme/plugins-light.svg">
</picture>

<details>
<summary>The same, as text</summary>

```console
$ shop --help
usage: shop <command> [--verbose]

Run the shop's services.

Commands
  status    Show what is running.
  build     Build the site.
  deploy    Put a release on the servers.

Plugins
  cache    Manage the shop's cache.

Global flags
  --verbose    Print every step.
  --version    Print the version.
$ shop cache stats --size 128
12 of 128 MB used
$ shop --verbose cache clear
cache cleared (verbose) | status: web: up, api: up
```

</details>

A single job done in steps is a `PluginCommand`: `class Warm(PluginCommand[AppInterface])` with
`def __call__(self, *, size: int = 64) -> str` and its steps as private methods is `shop warm --size 128`.

A plugin is checked as your own commands are, each on its own, and added to the app's top level only, never into one
of the app's groups. **A broken plugin never breaks the app:** one that can't be imported, or breaks any rule (a name
or a flag that clashes with the app's, a default that doesn't fit), is disabled whole. The help lists it under
Plugins with `broken:` and why (in red on a terminal), and typing its name is refused with the reason, the plugin
author's fix, and what the app's user can do:

```text
error: plugin "cache" (shop-cache 0.3.1) is disabled: --verbose is declared by Shop and by plugin "cache"
(shop-cache 0.3.1). Rename one of them. If it is not yours, update or uninstall shop-cache
```

`app cache --version` prints the plugin's own version (`shop-cache 0.3.1`, its package's) when the package has one, and
`app --version` the app's. Plugins are found in the order of their names, so when two clash the same one wins in every
environment. A plugin is
Python code that runs when the app starts: any installed package that declares one in the app's group is loaded, so
install only what you trust. (Choosing which plugins may load is planned for after 1.0.)

A plugin's own tests run it under an app with nothing installed: [Testing a plugin](#testing-a-plugin).

## Testing an app

`kremy.testing.Runner` runs a command line as a user would type it, in the test's own process, and returns what
happened: the exit code and what was written to `stdout` and `stderr`. Keep `run(...)` under `if __name__ ==
"__main__":`, so a test can import the app without running it (here the app is written in the test, to stay short):

<!-- test: test_greet.py -->
```python
from kremy import Main
from kremy.testing import Runner, plain_text


def greet(name: str, /, *, times: int = 1) -> str:
    """Say hello."""
    return " ".join([f"Hello, {name}!"] * times)


runner = Runner(Main(greet), program = "greet")


def test_greet():
    result = runner.invoke(["Ana", "--times", "2"])
    assert result.exit_code == 0
    assert result.stdout == "Hello, Ana! Hello, Ana!\n"


def test_a_typo():
    result = runner.invoke("Ana --tims 2")                   # a text is split as a shell splits it
    assert result.exit_code == 2
    assert result.stderr.splitlines()[:2] == ["error: --tims is not a flag of greet", "write: greet Ana --times 2"]


def test_on_a_terminal():
    result = runner.invoke("Ana --tims 2", terminal = True, width = 60)
    assert plain_text(result.stderr).startswith("╭─ Error ─")    # boxed and coloured; plain_text() takes the colours out
```

For one run, `stdout`, `stderr`, `stdin` (`stdin = "Ana\n"`), the environment (`env = {"KREMY_DEBUG": "1"}`; a value
of `None` removes a variable) and the program's name are the run's own, and are put back afterwards. A run is a pipe
unless `terminal = True`: plain text, as a log shows it, whatever the shell running the tests has set. `result.output`
is both streams in the order they were written; `sys.exit(3)` in the app is the exit code 3. It needs no test
framework (pytest, `unittest` or a script), and it isn't thread-safe: the streams belong to the process.

**`strict = True` also checks what each command returns** against its return annotation, after the call (a generator's
items as they are printed): a command that returns `"5"` for `-> int` makes `invoke` raise enforced's
`InvalidDataError`, so the test fails. Only a run in the runner is checked; the app run from a terminal never pays for
it. A fixture parametrised on it runs every test both ways:

<!-- not run -->
```python
import pytest

from kremy import Main
from kremy.testing import Runner


def add(x: int, y: int) -> int:
    return x + y


@pytest.fixture(params = [False, True], ids = ["plain", "strict"])
def runner(request: pytest.FixtureRequest) -> Runner:
    return Runner(Main(add), strict = request.param)


def test_add(runner: Runner):
    assert runner.invoke("2 3").stdout == "5\n"
```

### Testing a plugin

`plugin_runner(App, [Plugin, ...])` gives a `Runner` for the app with those plugins added as their entry points would
add them, with nothing installed, so a plugin's tests need no packaging. Each is checked exactly as an installed one
is: `runner.broken_plugs` lists the plugins the app disabled, each with the word it would be typed as and its reason, so a
test can assert that a plugin loads, or why it doesn't. A plugin is given as its class, a factory that returns one, or
`(name, plugin)` when its entry point's name matters; `version`, `verbosity`, `depth` and `strict` are passed on.

<!-- test: test_plugin.py -->
```python
from typing import Protocol

from kremy import BaseApp
from kremy.plugins import PluginCommand
from kremy.testing import plugin_runner


class AppInterface(Protocol):                   # what the plugin needs of the app
    verbose: bool


class Ping(PluginCommand[AppInterface]):
    """Answer."""

    def __call__(self) -> str:
        return "pong" + (" (verbose)" if self.kremy.root.verbose else "")


class Shop(BaseApp):                            # a stand-in for the app the plugin is for
    verbose: bool = False

    def status(self) -> str:
        return "up"


def test_it_loads_and_runs():
    runner = plugin_runner(Shop, [Ping])
    assert runner.broken_plugs == ()
    assert runner.invoke("--verbose ping").stdout == "pong (verbose)\n"
```

## Compared with Typer, Click and Fire

kremy's aim is a command line where nothing is guessed and every mistake is caught, said clearly, and fixed in
one go. Here is how the four compare, as of Typer 0.29, Click 8.5 and Fire 0.7 (December 2026; each row checked
against their docs, or by running them):

| | kremy | Typer | Click | Fire |
|---|---|---|---|---|
| An app is | a function (`run(f)`), or classes in layers | annotated functions, registered by decorator (`@app.command()`) or `typer.run(f)` | functions decorated with `@click.command()`, `@click.option(...)` | any function, class or object |
| A value's type from | its annotation | its annotation | `type = ...`, or the default | guessed from the text |
| Checks beyond the type | anything enforced checks (`Port`, `Annotated` rules, every item of a list) | `min`, `max`, choices, paths | `IntRange`, `Choice`, `Path(exists = True)` | none: `--times two` for `times: int` gives `'two'` |
| Two bad values on one line | both reported | the first | the first | not checked |
| A mistyped flag | the close one, and the whole line to type | the possible flags listed | "Did you mean" | `Could not consume arg` |
| An app's or group's flags as attributes | yes | no | no | `__init__`'s parameters |
| Plugins through entry points | built in | no | the separate `click-plugins` | no |
| `--version` | `version = ...` | a callback you write | `@click.version_option` | no |
| Shell completion | not yet | yes | yes | yes |
| Dependencies | enforced, rich | rich, pydantic, shellingham, annotated-doc (Click is included) | none | termcolor |

**Objects, like Fire, but checked.** Typer and Click build an app from functions, wired together by decorators;
kremy, like Fire, builds it from objects: the app is classes, with their state on `self`, shared by inheritance and
mixins. Where Fire walks whatever object it is given while the command runs, so every public member is reachable
(even the methods of a returned string: `capitalize | casefold | ...`) and no annotation is checked, kremy reads the
classes once, when the app is built: what may be a command or a flag, the parents, every flag unique along its path,
every default against its annotation. A mistake in the app is refused before any user meets it, and only what you
declared is on the command line, typed as you annotated it.

Typer and Click are mature, widely used and have far more features (prompts, colour and pager helpers for your own
output); Fire turns any object into a command line with no code at all. kremy is younger, and narrower on purpose: a
class app with validated values and a help that says exactly what can be typed.

## More

- [The documentation site](https://csynodinos.github.io/kremy/): this page and the changelog.
- [CHANGELOG](https://github.com/CSynodinos/kremy/blob/main/CHANGELOG.md): what changed in each release.
- [enforced](https://pypi.org/project/enforced/): the validation underneath, usable on its own.
- MIT license.
