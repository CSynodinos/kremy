# Class apps

An app of several commands: the app, its groups, their commands, as classes.

For more than one command, each part of the app is a class. **`BaseApp`** is the app: its attributes are global
flags, its methods top-level commands. A **`CommandGroup`** is a group of commands: its attributes are its flags, its
methods its commands. **Every command is a method**, whose parameters are its arguments and flags, as a function's.
The app lists the groups under it, `groups = [...]`, so they are written first; `Main` and `run` take the app alone.
Each class reaches the app as `self.kremy.root` (the app's own `root` is itself), typed when a group names the app:
as text, `CommandGroup["Shop"]`, since the app comes after it.

The examples import each name (`from kremy import run`). To keep kremy's names under one, import it as `km`, so the
module never reads like `self.kremy`, the attribute every class has:

<!-- not run -->
```python
import kremy as km


class Shop(km.BaseApp):
    verbose: bool = km.flag(default = False)
```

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
(exit 2, with the usage line); `Fail`, the app's (exit 1). `--help` makes nothing, so it runs none. It is for the
layers whose flags are attributes, the app and its groups (a `PluginGroup` too): a `PluginCommand`'s inputs are its
`__call__`'s parameters, which `__post_init__` can't see, so a `__post_init__` on one is refused, its work done at the
top of `__call__`:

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

`self.kremy.parent` is the group directly above (`None` under the app itself), and its generic types it. An app's groups
can share one template, the app named once and the parent left to each with `AppParent`:

<!-- file: depot -->
```python
from kremy import AppParent, BaseApp, CommandGroup, flag, run


DepotGroup = CommandGroup["Depot", AppParent]           # DepotGroup: under the app. DepotGroup["Stock"]: under Stock


class Shelf(DepotGroup["Stock"]):
    """The shelves of a room."""

    def count(self) -> str:
        """Count a room's shelves."""
        return f"12 shelves in {self.kremy.parent.room}, {self.kremy.root.city}"


class Stock(DepotGroup, groups = [Shelf]):
    """What is in the rooms."""

    room: str = flag(default = "A", doc = "Which room.")


class Depot(BaseApp, groups = [Stock]):
    """Run the depot."""

    city: str = flag(default = "Athens", doc = "Which depot.")


run(Depot)
```

```console
$ depot stock shelf count --room B
12 shelves in B, Athens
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
