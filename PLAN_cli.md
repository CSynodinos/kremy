# CLI framework: the plan

What has been decided for the CLI framework built on enforced, and what is still open. It replaces the design parts of
`cli-framework-notes.md` (2026-11-16): those notes are the history (the survey of libraries, the Typer comparison, the
first sketch), this is what to build. **The library is named kremy** (short for κρεμμύδι, Greek for onion: an app in layers). Its folder is
`/mnt/d/dev/kremy-cli`, a git repository of its own (2026-11-27; it was enforced's `prototypes/kremy_cli`): the
package `kremy`, published as **`kremy-cli`** on PyPI (0.0.1 holds the name; nothing in it yet). **kremy 0.1.0 is
built on enforced 0.2 and doesn't wait for 0.3.0** (the owner, 2026-11-27; it replaces "work starts after enforced
0.3.0 and cfgcast 0.1.0", `PLAN_0.3.0.md`): what needs 0.3.0 (`with_options`, the Transform question, "Values:
enforced") and sharing cfgcast's core ("Still open") are for kremy 0.2.0. **`example.py` is how an app looks** (the owner, 2026-11-27): where it and this
plan differ, the example is the newer.

## Goal

A class-based CLI framework in which enforced does all parsing of values and all validation. Its reason to exist:
Google Fire guesses types and lets ambiguities through silently. Here every ambiguity is a loud error, as early as
possible, and every message says how to fix the command line.

## Dependencies

The owner's decision, 2026-11-27: **enforced and rich, nothing else.**

- **enforced** (`>=0.2.1`, for the item-level problems of a set or tuple flag: "A list flag", 2026-11-28) parses and
  validates every value (see "Values: enforced"). It is installed *without* its `colour`
  extra: kremy never prints enforced's coloured messages. It rewrites each value error from `e.errors()` (the
  structured problems: `loc`, `type`, `msg`, `input`) in terms of what the user typed, and styles it itself.
- **rich** draws everything kremy prints: the help, the error displays, the tracebacks. It handles colour, widths,
  wrapping and Windows consoles (the modern terminal and the legacy one), so kremy has no display code of its own to
  maintain: the effort goes into *what* the help says (see "The help message"), not how it is laid out.
- **No clitint.** It decides whether to colour and writes ANSI codes; rich does that and more, and two colour
  engines would mean two sets of rules and output that differs by platform. clitint has no Windows-specific code, so
  a Windows-only dependency on it would bring nothing.
- **rich is imported only when something is displayed.** A command that runs and prints its result (`str()`, see
  "Running a command") never imports it; `HelpDisplay`, `ErrorDisplay` and the traceback displays import it when they
  render. `import rich.console` costs about 35 ms on the dev machine: a normal run shouldn't pay it (see "Later",
  start-up time). A test holds that running a command imports no `rich` module (`tests/test_imports.py`, 2026-11-29:
  a run and a usage problem load neither rich nor `kremy._help`; `--help` loads both). `rich>=15.0.0`, the version
  kremy is tested with. Measured with M5 (`PLAN_function_app.md`): a run about 43 ms of wall time, `--help` about
  58 ms, `import enforced` alone 32 ms.
- **Fewer than Typer, honestly counted:** kremy installs 5 packages (enforced, rich, and rich's `markdown-it-py`,
  `mdurl`, `pygments`); Typer installs 7 (click, typing-extensions, shellingham, rich and the same three). Not the
  headline: Typer also ships `typer-slim` without rich. kremy's lead is validation, every problem at once, the help,
  and plugins.

## The app model

- **Two levels, no more:** `app subcommand command [flags and arguments]` (or `app command [...]` for a command of the
  app itself). The path to the command comes first, everything else after it (see "Flags after the command").
  - The **app** is a class derived from `BaseApp`. Its class attributes are global flags, its methods are top-level
    commands.
  - A **subcommand** is a class derived from `CommandGroup[ParentT]` (the owner's name, 2026-11-20, in
    `example.py`: it was `Command[ParentT]`. A *command* is a method, so the class that holds
    several is a group). Its class attributes are its flags, its methods are
    its commands.
  - A **command class** is a class derived from `Command[ParentT]` (the owner's decision, 2026-11-27): one command,
    run by its `__call__`. Its class attributes are its flags, `__call__`'s parameters its positionals only. It
    stands under the app, next to the groups: `mycli build out --fast`. See "Commands: a method, or a
    `Command` class".
  - **Nothing below a subcommand.** A sub-subcommand, or a plugin attached to a subcommand, is refused.
- **A plugin is a `Command`, never a `CommandGroup`** (the owner's decision, 2026-11-27). It comes from another
  package, found through an entry point (`[project.entry-points."<app>.plugins"]`), and adds one command to the app.
  A package that brings several commands declares one entry point per command: plugins are added one at a time, and
  each one is checked, named and reported on its own. There is no separate plugin concept, decorator or base class.
  **A plugin can't add a command to an existing group** (`mycli deploy notify` from a plugin): it adds a command to
  the app, next to the groups. The documentation for plugin authors says so in one line.
- **Commands and groups can be made by a factory** (the owner, 2026-11-27). Where a class is expected, a callable with
  no arguments that returns one may stand instead; a class is used as it is (a class is callable too, so this is
  asked first), anything else callable is called, once, when `Main` loads the app:
  - **an item of `Main`'s list:** a `Command` or a `CommandGroup` class, or a factory that returns either;
  - **an entry point:** a `Command` class, or a factory that returns one.

  The point is that kremy is the *last* step of any plugin system built above it: a more complex system (versioned
  plugins, plugins switched on by configuration, commands generated from a description) only has to end by returning
  a class, and its builder runs exactly at attach time. What a factory returns is checked as anything given directly:
  the right kind of class (anything else is a crash that names the entry point or list item and what it returned;
  a factory behind an entry point that returns a `CommandGroup` is refused as a plugin), its parent type, unique names
  and flags. A factory that raises stops the app like a plugin that fails to import (`LibTracebackDisplay`, naming
  the distribution).
- **The parent is typed by the generic:** `class Deploy(CommandGroup[App])` and `class Build(Command[App])` give
  `self.parent: App`. A plugin that should not depend on the concrete app class uses a `Protocol` instead
  (`Command[AppLike]`). When the app is put together, it is checked against each command class's and group's parent
  type (a runtime-checkable Protocol checks member names only).

## Putting an app together: `Main`

```python
cli = Main(App, [Deploy, Status])          # [project.scripts] mycli = "mycli.app:cli"
cli(["deploy", "run", "v1"])               # tests: argv as a list, a return code back, no sys.exit
```

- **`Main` takes the app class and its subcommands as a list**, and keeps them on the object it returns. There is no
  module-level registry, so two apps can live in one test run.
- **Building is separate from running.** `Main(...)` builds: it loads the plugins, checks uniqueness (below) and
  checks the parent types. Calling the result reads argv and runs a command. Nothing reads argv at import.
- **What `Main` guarantees, in this order** (the owner, 2026-11-27; documented for anyone building on it):
  1. the subcommands in its list, and then the plugins' entry points in the order `importlib.metadata` gives them,
     are resolved (a factory is called here, once);
  2. everything is checked: each list item a `Command` or `CommandGroup` class, each plugin a `Command` class, the
     rules of each kind (see "Commands: a method, or a `Command` class"), its parent type against the app, its names;
  3. the uniqueness of flags and names is checked along every path, with everything known;
  4. only then is the app ready. Nothing reads argv, and no command runs, before calling the result.

  A plugin builder above the library can rely on this: by the time its factory is called, the app class exists;
  nothing it returns is used before it has been checked. Tests can put an app together from a list alone, with fake
  plugins and no entry points.
- **A group's or command class's name** is its class name in lower case (`Deploy` -> `deploy`, `Build` -> `build`);
  a class keyword overrides it (`class Deploy(CommandGroup[App], name = "ship")`). Names are unique like flags: the
  app's own commands, its groups and its command classes share one set of names.
- **No import cycle:** `app.py` doesn't import the subcommands, so a subcommand can import the app for
  `CommandGroup[App]`. Only the module that calls `Main` imports both.
- **The name is `Main`** (the owner's decision, 2026-11-16).
- **A single-command app is a function** (the owner's decision, 2026-11-16): `Main(greet)`. The program is the
  command, so nothing is named after it: `mycli Alice --loud`. Its parameters follow the method rules (positional ->
  positional, keyword-only -> flag, `*args` variadic, a leading `_` private), its result is printed as a command's,
  `async def` runs. No subcommands, no globals (`Main(greet, [Deploy])` is refused: an app with subcommands is a
  class), and `Main` refuses anything else that isn't a function or a `BaseApp` class.

  ```python
  def greet(name: str, /, *, loud: bool = False) -> str:
      """Say hello to NAME."""
      return f"HELLO {name.upper()}!" if loud else f"Hello {name}"

  cli = Main(greet)          # mycli Alice --loud  ->  HELLO ALICE!
  ```

  **What `Main` accepts as a function, and the parameters it refuses** (the owner, 2026-11-27,
  `PLAN_function_app.md`):
  - only a `def` or an `async def`, also one wrapped with `functools.wraps` (read through `__wrapped__`); a lambda,
    a `functools.partial`, a builtin, a bound method or an object with `__call__` is refused;
  - `**kwargs` is refused: no command line could name what it takes;
  - a plain `bool` parameter with a default is a switch, no `*` needed (2026-11-29, "A `bool` flag is a switch");
    before `/` it is refused; a required `bool` positional and `*args: bool` are accepted, read from text
    (2026-11-28 and 2026-11-29);
  - a private positional is refused, loudly, with the fix to make it keyword-only;
  - **a parameter with no annotation is `str`, left untouched:** the text as typed, never checked or converted, its
    default passed as written. So it is never a switch: `*, loud = False` takes a value; only exactly `bool` makes a
    switch.
- **`run(app, commands = None)` builds and runs at once** (the owner, 2026-11-29): `Main(app, commands)()`, for a
  script (`if __name__ == "__main__": run(greet)`), because `Main(greet)` alone only builds, which reads as if it
  ran. `Main` stays the object for an entry point (`cli = Main(greet)`), tests (`cli([...])` returns the code) and
  a class app's plugins (built and checked without running).
- **The program's name is how it was started** (the owner, 2026-11-27; it replaces `Main(..., name = "mycli")`,
  decided earlier the same day): `Main` takes no name. A message tells the user what to write, so it shows what they
  would type: a script as `python3 app.py` (`python app.py` on Windows), a package as `python3 -m mytool`, an
  installed script by its file name (`mycli`). **Never the interpreter's full path** (the owner, 2026-11-29; it
  replaces `<sys.executable> app.py`, "so users see which Python they call", 2026-11-27): it made every usage line
  long, and a venv's path is noise to whoever reads the help. When `sys` can't
  tell (`python -c`, an embedded interpreter, an empty `sys.argv[0]`), the function's name, or the app class's in
  lower case. Read when the result is called, not when `Main` builds.

## No built-in `version`

The owner's decision, 2026-11-16: kremy has no version command or flag. An app that wants one writes it, as any
command, keeping the number wherever it likes (a private attribute, `importlib.metadata`):

```python
class App(BaseApp):
    _version: str = "1.4.0"                 # private: never a flag (see "Private names")

    def version(self) -> None:
        """Print the version."""
        print(f"mycli {self._version}")
```

## Flags: `flag(...)`

```python
class App(BaseApp):
    verbose: bool = flag(False, doc = "Print more.")
    tags: list[str] = flag(default_factory = list, doc = "Repeat to add several.")
    token: SecretStr = flag(doc = "Required: no default.")
```

- **`flag(default, *, default_factory, doc)`** returns a real `dataclasses.Field` with the doc in its `metadata`. So
  enforced's `dataclass` builds the class unchanged and checks each default once.
- **`BaseApp`, `CommandGroup` and `Command` carry `@dataclass_transform(kw_only_default = True, field_specifiers = (flag,))`**, so an
  editor and a type checker know the flags and their defaults. Keep the parameter names `default` and
  `default_factory` exactly: they are the ones the standard defines.
- **A `bool` flag is a switch** (the owner's decision, 2026-11-16): `--verbose` (or its short `-v`) alone, with no
  value, makes it `True`. Given a value, it is refused: `--verbose=yes`, `--verbose=1`, `--verbose=` all get
  `--verbose is a switch: write "--verbose" alone`. No `--no-verbose` form exists, and a single bool is never read
  from text (`"yes"`, `"false"`): a flag that needs a value is typed as what that value is. Only an annotation that is
  exactly `bool` makes a switch (`bool | None` is refused by `Main`: a switch has two states).
  - **Text is read as a bool only where a switch can't say it** (the owner, 2026-11-28; it narrows "no text is ever
    read as a bool"): an item of a list flag (`mask: list[bool]`: `--mask yes --mask 0`) or of `*args`
    (`*bits: bool`: `mycli 1 0 1 1`), for masks typed on the command line. A single bool stays a switch, and a single
    `bool` positional with a default is a switch (below). **A required `bool` positional is accepted** (the owner,
    2026-11-29; it replaces "a single `bool` positional stays refused"): a switch is always optional, so it can't
    make the user choose, and a required positional can (`deploy v1 yes`). Two of them could be swapped silently
    (`yes no` for `no yes`): accepted for now, the help shows each one's name; a `Literal` or an `Enum` reads
    better for a forced choice. **All eight of enforced's spellings are accepted** (`yes/no`, `on/off`,
    `true/false`, `1/0`), in line with enforced; the README says so.
  - **A plain `bool` parameter with a default is a switch, no `*` needed** (the owner, 2026-11-29; it replaces
    "a `bool` positional with a default is refused, with the fix to make it a keyword-only switch", decided the same
    day): `def main_app(x: str, switch: bool = False)` gives `--switch`. It has one reading only (an optional bool
    positional is what a switch says, and only exactly `bool` makes a switch), and a plain parameter can be passed
    by name. It is checked as any switch: `True` refused with the `no_` rename, `Annotated[bool]` and `bool | None`
    refused. What follows from it:
    - **a positional after it is passed by name** (`Positional.by_name`), since the switch holds the place it would
      take: in `def deploy(tag, dry_run: bool = False, replicas: int = 1)`, `deploy v1 3` gives `replicas = 3`;
    - **before `/` it is refused** (positional-only can't be passed by name): `Move it after the /, or make it
      keyword-only`;
    - **before `*args` it is refused** (Python fills `*args` only once every parameter before it is given by place):
      `Move it after *rest, where it is keyword-only`;
    - only for `bool`: another type with a default stays an optional positional (`times: int = 1`), as an
      unannotated `loud = False` does (decision 3: text, never a switch). Every other flag is still keyword-only.
    - The cost, accepted: the signature no longer maps one to one onto the command line (a plain parameter is a
      positional, except a `bool` with a default).
  - **A switch's default is `False`** (the owner's decision, 2026-11-16): typing it always sets `True`, so `Main`
    refuses `True` (and no default), with the fix: `App.cache: a switch's default must be False (typing it always
    sets True): no_cache: bool = False` (shortened on 2026-11-29, the owner: it was "... sets True). Name what it
    changes instead: no_cache: bool = False"; the fix still renames, never flips the default). A command line then says what it does
    (`--no-cache`), and changing a default is a rename that breaks scripts loudly, never a flip that reverses them.
  - **Given twice** (`--verbose --verbose`) it is refused, as any flag given twice that isn't a list.
  - **A word after a switch is not its value** but the next positional (`run --verbose v1` gives `v1` to `tag`):
    otherwise flags in any order would break. The value refused is `--verbose=...`.
- **No default means a required flag**, and the help says so. A required flag of the app or a subcommand is
  required by every command under it (the owner: it is what it is; it makes an app think about its defaults).
- **Later, in the same function:** `short = "v"`, `env = "APP_X"`.
- **One dash for one letter, two for a word, always** (the owner's decision, 2026-11-16). A name of one letter is
  typed `-x`, a longer one `--name`, whether it is an attribute, a keyword-only parameter or a `short` name. The
  other form is refused with the fix: `--x` -> `x is one letter: write -x`; `-verbose` -> `verbose is a word: write
  --verbose`. So `short` takes one letter only (`short = "v"`), and a one-letter attribute needs no `short`: it is one.
  Short switches are not bundled (`-vq` is refused: `write -v -q`), and a short flag's value is never glued to it
  (`-n5` is refused: `write -n 5`), so that every word on the line has one reading.
- **Reserved names:** `--help` and `-h` belong to kremy. A flag, short name or keyword-only parameter that would
  take one of them is refused by `Main`.
- **Never put a callable in `Annotated` metadata to describe a flag:** enforced runs such a callable as a check.
  `flag(...)` avoids the question.

### Private names: a leading `_` is never on the command line

The owner's decision, 2026-11-16. A name that starts with `_` is the app's own state, never read from argv:
- **a class attribute** (`_version`, `_client`, a dunder) is no flag, at any level;
- **a keyword-only parameter** of a method is no flag;
- **a method** is no command.

So they are left out of the scanner's spec, the help and the uniqueness check (two subcommands may each have a `_cache`).
The two kinds are answered differently on the command line (the owner's decision, 2026-11-16):
- **A private method that exists is named as private** (`ErrorDisplay`, exit 2): `mycli deploy _cleanup` ->
  `"_cleanup" is a private method of "deploy": it can't be run from the command line`. One that doesn't exist is
  an unknown command as any other.
- **A private flag is not acknowledged at all:** `--_version` is an unknown flag, worded exactly as `--nonsense`
  would be, whether or not `_version` exists. Nor is it ever offered by "did you mean". Telling the user an attribute
  exists says nothing they can use. What argv can't give must have a value: a private attribute
or parameter without a default is refused by `Main` (`App._client has no default, and a private name is never read
from the command line`). Annotated, a private attribute is still a dataclass field, checked by enforced as any other.

## Every flag unique along its path

The rule that answers Fire: **a flag may mean only one thing wherever it can be typed.** Since flags come after the
command (below), what can be typed after `mycli deploy run` is exactly the flags of its path, and those must be unique:
- the app's globals;
- the subcommand's flags;
- the command's keyword-only parameters;
- their short names.

**Siblings may share a name** (the owner's decision, 2026-11-16; it was app-wide until then): `deploy --force` and
`clean --force` are two flags, never typed in the same place. So common names (`--force`, `--dry-run`, `--format`)
need no prefixes, and two unrelated plugins can't break each other. A global still clashes with every flag below it,
and a subcommand's flag with its commands' parameters.

Private names (a leading `_`, below) are in none of them.

Names are compared in their flag form (`global_var` and `global-var` are both `--global-var`). The check runs in
`Main`, after the plugins are loaded: the only moment everything is known. A clash is a crash that names both owners,
e.g. `--verbose is declared by App and by plugin "cache" (mycli_cache)`. Subcommand names are unique in the app, and
command names in their subcommand (a command of the app can't share a subcommand's name).

**A new global flag can break a plugin** that already has a flag of that name (the owner, 2026-11-16: accepted). The
app refuses to start until one of them is changed; a plugin's user chooses whether to upgrade. The documentation for
app authors says so: adding a global is a breaking change for plugins. A plugin that clashes, or fails to import, stops
the whole app (`LibTracebackDisplay`), and the message names the distribution to uninstall or pin.

### Commands: a method, or a `Command` class

The owner's decision, 2026-11-27. It replaces the rule of 2026-11-16 ("a command is always named": `__call__` meant
nothing). **A line runs only when it ends at a command**, and a command is one of two things:

- **a method** of the app or of a `CommandGroup` (`mycli check`, `mycli deploy run v1`);
- **a `Command` class**, under the app, run by its `__call__` (`mycli build out --fast`).

```python
class Build(Command[App]):
    """Build the site."""

    fast: bool = flag(False, doc = "Skip the image optimisation.")

    def __call__(self, target: str = "site", /) -> None:
        """
        Args:
            target: Where the site is written.
        """
        ...

app = Main(App, [Deploy, Status, Build])
```

The difference from Fire is that nothing is both: a `Command` *is* one command and can hold no others, a
`CommandGroup` holds commands and can't be run itself. So a line that stops early is never silently something else.

**The rules** (`Main` checks them all before the app runs; each breach is a crash naming the class):

1. **A `Command` has `__call__` and no public methods.** A public method on a `Command` is refused, with a pointer to
   `CommandGroup`: left in as "not a command" it would be exactly Fire's confusion. Private helpers (`_render`) are
   welcome. A `Command` without `__call__` is refused (nothing could run).
2. **`__call__` on a `BaseApp` or a `CommandGroup` is refused**, not ignored: whoever wrote it expects it to run, and
   an ambiguity is an error. The message says to make the class a `Command`, or to name the command as a method.
   Any other dunder stays a private name, never a command.
3. **A `Command`'s flags are its class attributes, and only those; `__call__` takes positionals only** (the owner,
   2026-11-27). In a `CommandGroup` the two places mean different things (an attribute is the group's flag, shared by
   its commands; a keyword-only parameter belongs to one command), but in a `Command` they would have the same scope:
   two ways to write one thing, and a help that has to merge them. So a keyword-only parameter of `__call__` is
   refused, with the fix: `Build.__call__: fast is keyword-only; a Command's flags are its attributes: fast: bool =
   flag(False, doc = ...)`. Its parameters are positional (before `/`, or plain), and `*args` is a variadic
   positional, documented in the docstring's `Args:` section. A leading `_` is private, as everywhere.
4. **Where a `Command` stands:** under the app, next to the groups, and as a plugin. **Open:** a `Command` inside a
   `CommandGroup` (`mycli deploy run` with `run` a class). It is the same depth as a method, so it wouldn't break "two
   levels", but where its flags sit next to the group's needs answers that are easier once the first version runs.
   Not in the first version.
   - **It is not a plugin in a group** (2026-11-27, the owner unsure; still open). A `Command` in a group would be
     the app author's own layout; a plugin in a group would be a third party's command in a group it doesn't own
     (its flags against the group's, its names in the group's set, unseen by the group's tests), and an entry point
     names no place today. Two decisions: the first doesn't make the second, and "a plugin can't add a command to an
     existing group" (above) stands until it is decided on its own.
   - **If it comes, how a `Command` is placed in a group** is the first question. `Main`'s list can't say it. The
     parent type could (`Command[Deploy]` goes under `Deploy`), but a `Protocol` parent names no class; an explicit
     list on the group (`class Deploy(CommandGroup[App], commands = [Run])`) keeps placing apart from typing. Its
     parent is the group, so the app is `self.parent.parent`. The flags are easy: the group's and the class's
     attributes are the scope a method's keyword-only parameters have now, and the check along the path covers them.

**What still holds** from the rule it replaces:
- `mycli` alone and `mycli deploy` alone are errors (`ErrorDisplay`, exit 2), listing what can follow:
  `"mycli deploy" needs a command: run, rollback`. Never the help by default, never a default command.
- A group with no commands is refused by `Main` (nothing could ever run), and so is an app with no commands, groups
  or command classes. Private methods (`_load`) are helpers, never commands, and don't count as one.

### Flags after the command, in any order

The owner's decision, 2026-11-16, eased on 2026-11-27. **The path to the command comes first**, with nothing between
its words: `mycli deploy run`. **Every flag goes after it**, whichever level declares it (the app's `--verbose`,
deploy's `--region`, run's own keyword-only parameters), **in any order**, mixed with the command's positionals.
**The one exception: the app's global flags may also come before the path** (the owner, 2026-11-27), so that an
alias can carry them: `alias mp="mycli --config prod.toml"`, then `mp deploy run v1`.

```
mycli deploy run v1 --verbose --region eu
mycli deploy run --region eu v1 --verbose      # the same call
mycli --verbose deploy run v1                  # the same: --verbose is the app's, before the path
mycli --region eu deploy run v1                # refused: --region is deploy's, it goes after the command
mycli deploy --verbose run v1                  # refused: nothing inside the path
```

- **Why the app's flags are safe there:** a global is unique across the whole app (it clashes with every flag below
  it, see "Every flag unique along its path"), so before the path it can still only mean one thing. A group's or a
  command's flag isn't known until the path says which group: before it, it is refused.
- **Before the path, then the path, then everything else.** Globals come between the program's name and the first
  word of the path, never between two words of the path. A global given both before and after the path counts as
  given twice (refused, as any flag that isn't a list).

- Unique names along the path are what make this safe: after it, a flag can only mean one thing.
- **Only flags move.** The positionals keep their order among themselves (`v1 v2` is not `v2 v1`).
- **A flag that isn't the app's, before the path, or any flag inside the path, is refused**, with the fix:
  `--region must come after the command: write "mycli deploy run v1 --region eu"`.
- **A flag of another branch is refused**, naming where it belongs: `--region is a flag of "deploy", not of "status"`
  (where siblings share the name, the message lists them all).
- **`--help` / `-h` is the one exception** (the owner's decision, 2026-11-16): anywhere on the line, before the
  command, inside its path or after it, it goes straight to `HelpDisplay` for as much of the path as was typed
  (`mycli --help`, `mycli deploy -h`, `mycli deploy run v1 --help`), shows it and exits 0. Nothing else on the line is
  parsed or checked.
- The help of a command lists every flag it accepts, grouped by owner (the app's, the subcommand's, its own).

## Positionals: only in a command's signature

- **Class attributes are always flags**, at every level, never positionals.
- **A command's signature decides the rest** (a method's, or a `Command`'s `__call__`, which takes positionals
  only: see "Commands: a method, or a `Command` class"):
  - a positional parameter (before `/`, or plain) is a positional argument, **except a plain `bool` with a default,
    which is a switch** (2026-11-29, "A `bool` flag is a switch");
  - a keyword-only parameter (after `*`) is a flag;
  - `*args` is a variadic positional.
- **A plain positional is typed by place or by name** (the owner, 2026-11-29; it replaces "a positional is typed by
  place only: `--tag v1` is refused", 2026-11-16): Python's own rule. `deploy v1`, `deploy --tag v1` and any mix.
  **Before `/`, and `*args`, by place only**, as in Python: the developer chooses with `/`. What follows from it:
  - **the words typed by place fill the positionals not typed by name, in order** (`greet --name Ana 3` gives
    `times` 3). Not Python's order (words from the first, so `3` would land on `name` and be given twice): on a
    command line that is a trap, and kremy builds the call itself, so it only needs to give Python a valid one
    (by place while it can, by name after a default left out or after a plain switch, and every parameter before
    `*args` by place);
  - **named twice** (`--name a --name b`) is `given_twice`; named and by place can't both happen (the words skip
    what was named);
  - **a positional typed by name takes a value as a value flag does** (`-x -5`, `--name=Ana`); a required `bool`
    positional too (`--force yes`), never a switch;
  - **positionals typed by name share the flags' names**: a positional and a flag typed the same (`type` and
    `type_`) are refused as two flags are, and a plain positional named `h` or `help` is refused (`Rename it, or put
    it before / to type it by place only`); before `/`, `h` and `help` stay accepted;
  - a positional's form is `Positional.form` (`--name`, `-x`), empty before `/` and for `*args`; "did you mean" and the
    dash-count fixes offer positionals' names as flags'; a value problem names it as typed (`--times` or `TIMES`);
  - **the cost:** a plain positional's name is part of the command line, so renaming it breaks a script that types
    it, as for a flag. `/` keeps a name free to change.
- **Every mistake gets its own sentence, with the fix in it.** These are found by the scanner (see "The scanner"),
  before enforced is called:
  - a positional typed by place only (before `/`, or `*args`) given as a flag: `tag is a positional argument of
    "deploy run": write "mycli deploy run v1", not "--tag v1"`;
  - a missing positional: `"deploy run" needs TAG`, then the usage line;
  - too many: `"deploy run" takes 1 positional argument (TAG), got 2: v1 v2`;
  - an unknown flag: `--regoin is not a flag of "deploy run"; did you mean --region?` (`difflib.get_close_matches`).

## Values: enforced

- **Every value arrives as text, and enforced makes it typed:** `coerce = True` for parsing, `deep = True` for the
  items of collections. A repeated flag (`--n 1 --n 2`) is gathered by the scanner into a list, and enforced coerces each
  item.
- **Verified on 2026-11-16:**
  - `['1', '2']` -> `list[int]`, `'yes'` -> `True`, `'8080'` -> `Port`;
  - every wrong value is reported at once, with `loc` down to the item (`['n', 1]`).
- **A value error is mapped from `loc` to what the user typed:** `['n', 1]` -> "the second `--n`", a parameter name ->
  its flag or positional.
- **Its wording, by enforced's `type`** (the owner, 2026-11-27; enforced's `got type 'str'` means nothing on a
  command line, where everything is text): `type` -> `--times: "two" is not an int` (the type in the help's
  wording); `invalid` -> enforced's reason as it is (`--port: "99999" is not a valid port: must be between 1 and
  65535`); `missing` for a flag -> `--token is required`; a list item -> `--tags (the second): "x" is not an int`;
  anything else -> enforced's `msg`, so nothing is lost.
- **`Transform` needs a concrete subclass.** `x: Transform[int, Number]` is refused as an annotation. Write
  `class Seconds(Transform[int, Number])` with a `transform` hook. From text it works under `coerce`: `"5"` -> `5` ->
  the hook. **The command gets the instance** (the owner's decision, 2026-11-16): enforced resolves the Transform as
  for any parameter, and the app reads `.value` itself. kremy adds nothing.
- **Open, in enforced:** a Transform's output is checked against `Out` without conversion. A hook that returns `10`
  for `Out = Number` fails with `must return Annotated[float, isfinite], not int`, where a parameter annotated `Number`
  would take `10`. The message also shows the alias's internals rather than `Number`. An enforced question,
  not kremy's: a Transform flag works as enforced makes it work.

## The scanner: our own

The owner's decision, 2026-11-16 (argparse was chosen first, then dropped): argparse accepts what the rules refuse and
can't be told not to (`-vq`, `-n5`, `-verbose` read as `-v erbose`, a flag given twice keeping the last value), so
every word would have to be read before it anyway. The grammar is small enough to read ourselves, and each message
comes from the place that knows what went wrong.

- **A pure function:** `scan(spec, argv)` returns what was typed (`Scanned`: the path, the flags as text, the
  positionals as text) or raises a `UsageProblem`. No printing, no exit, no enforced, no environment. `spec` is what
  `Main` built from the classes: the commands, and for each the flags on its path (name, short, switch / value /
  list) and its positionals. Values stay text: enforced converts them afterwards.
- **It stops at the first usage problem.** After a word it can't place, the rest is guesswork (does the unknown flag
  take the next word?), and a guess is what this library refuses. Value problems, found by enforced afterwards, are
  still reported all at once.
- **The grammar**, a word at a time:
  1. **The path:** words until a command is reached (none for a function app). A word that starts with `-` here is
     `--help` / `-h` (help for the path so far), an app's global flag with its value (only before the first word
     of the path), or a flag too early (refused with the fix). A word that names nothing
     is an unknown command, with the closest names; the path ending early is "needs a command".
  2. **After the command**, each word is one of:
     - `--` : every word after it is a positional;
     - `--help` / `-h` : help, at once; **`--help=x` and `-h=x` are refused: help takes no value** (the owner,
       2026-11-28), unless help typed alone is elsewhere on the line, which wins;
     - `--name` or `--name=value` (a name of two letters or more), `-x` or `-x=value` (one letter);
     - a negative number (`-5`, `-.5`): a value. Never a flag: a name can't start with a digit. **So any word that
       starts with a dash and a digit, or a dash, a dot and a digit, is a value** (the owner, 2026-11-28): `-1_000`,
       `-0x1F`, `-5abc` too, and enforced says whether it is a number. `-inf` and `-nan` stay flags (agreed the same
       day), written `--x=-inf` as a value;
     - anything else: a positional.
- **A flag's value** is what follows `=`, else the next word. The next word may not look like a flag: `--region
  --verbose` is refused (`--region needs a value`), never read as region = "--verbose". A value that starts with a
  dash is written with `=` (`--pattern=-x`). `--name=` is the empty text. A switch takes neither form of value.
- **A `_` in a name is typed `-` or `_`, either one** (the owner, 2026-11-28; it replaces "names are typed with
  dashes: `--dry_run` is refused with the fix, so a flag has one spelling", 2026-11-16): `dry_run` is `--dry-run`
  or `--dry_run`. No ambiguity comes of it: a Python name can't hold a `-`, so the two can only be one flag. The
  reason: whoever reads the code types the name they saw. What follows from it:
  - the scanner reads `_` as `-` before it looks a name up; the spec keeps one form, `--dry-run` (`flag_form`);
  - **both spellings count as one flag:** `--dry-run --dry_run` is given twice (refused, as any flag that isn't a
    list), and the uniqueness check already compares names in flag form ("Every flag unique along its path");
  - **a fix message shows both, with an or:** `write --dry-run or --dry_run`, wherever a message names a flag that
    has a `_` in its name to type (the fixes of "Flags after the command", "Positionals", this section's refusals).
    "Did you mean" compares names after the same reading, so `--dry_rnu` offers `--dry-run or --dry_run`;
  - **the help shows `--dry-run` alone** (the owner, 2026-11-29, M5); **open:** what completion offers, decided with
    completion;
  - names are case-sensitive, as before; a one-letter name has no `_` to spell twice.
- **A name's trailing `_` is dropped** (the owner, 2026-11-28): PEP 8's way around a keyword, `from_` and `type_`,
  is typed `--from` and `--type`, never `--from-`. One `_` is dropped, so `x_` is `-x`. Two names that become the same
  flag (`type` and `type_` in one command) are refused by `Main`, as any clash along a path.
- **A name with `__` in it is refused, loudly** (the owner, 2026-11-28): `dry__run` would be `--dry--run`, and any
  name written like that is a problem. `Main` refuses it with the fix to use one `_`. A private name (a leading `_`,
  a dunder) is never on the command line and keeps its own rule.
- **What it refuses**, each with its own sentence and the fix (the sections above have the wording): a flag before the
  command; an unknown flag (closest name offered, a sibling's flag named as such, never a private name); `--x` /
  `-word`; `-vq`; `-n5`; a switch with a value; a value flag without one; a flag given twice that is no list; a
  private method; a missing command; too few or too many positionals; a positional typed by place only given as a
  flag (2026-11-29: a plain one can be typed by name, "Positionals").
- **A list flag** is repeated (`--tag a --tag b`), and gathers in the order typed. **Which annotations make one**
  (the owner, 2026-11-28): `list[X]` (inside `Annotated` too), and `list[X] | None`, a list flag whose default is
  `None` when it isn't typed. **A bare `list` is a list of text** (the owner, 2026-11-28; it replaces "refused, with
  the fix `list[str]`", decided the same day): no item type is decision 3 one level down, each item the text as
  typed, never converted. So for `typing.List` and `list | None`.
  - **Sets and tuples are repeated flags too** (the owner, 2026-11-28; it replaces "`set[X]` and `tuple[X, ...]`
    wait until an app needs them"): `set[X]`, `frozenset[X]` and `tuple[X, ...]`, their `typing` names, a bare one
    (of text), and any of them `| None`, inside `Annotated` too. Several of one type, like a list: the scanner
    gathers a list of texts and enforced converts it (a set drops repeats and order, as the developer chose).
  - **A fixed-length tuple is refused by `Main`, loudly** (`tuple[int, str]`, `tuple[()]`, as a flag or a
    positional): each word is one value and a repeated flag only gathers in order, so nothing could say "these two
    words". The fix: `tuple[T, ...]`, or one parameter per item.
  - **Needs enforced 0.2.1:** in 0.2.0 a failing item of a list converted to a set or tuple is reported as the
    container's type (`expected type: 'set', got type 'list'`, `loc` `['x']`), not the item (`['x', 1]`, as for a
    list). Fixed in enforced, not worked around here (the owner, 2026-11-28: assumed done in 0.2.1); the prompt for
    it is `enforced_fix_prompt.md`.

### Its tests

The scanner is the part most likely to be subtly wrong, and the messages are the product (the owner, 2026-11-16), so it
gets the most tests of anything:
- **A table per rule**, each in every position it can occur (first, last, between positionals, after `--`, next to
  help), for a class app and a function app.
- **Round trips:** from a random spec, make a valid call, write it as argv with the flags shuffled among the
  positionals and each value in either form (`=` or the next word): the scan gives back the call.
- **Every fix works:** the command line a message tells the user to write is scanned in turn, and must be accepted.
  A message can't promise what the scanner refuses.
- **Random argv** (words made of dashes, letters, digits, `=`, names from the spec): the scan returns or raises a
  `UsageProblem`, never anything else, and never accepts the same words in two ways (scanned twice, the same result).
- **Each message is asserted whole**, as enforced's are, with colours stripped.

## Running a command

- **What a command returns is printed, Fire's way but never formatted** (the owner's decision, 2026-11-16):
  `print(str(result))` when it isn't `None`, nothing when it is. No tables, no JSON, no pretty-printing: an app that
  wants a format returns the text. If `str()` raises, that is the app's bug and crashes as any other
  (`TracebackDisplay`). Exit 0 either way; the value is never an exit code.
- **An `async def` command is run** with `asyncio.run`, a fresh event loop per call. A command called from inside a
  running loop (`cli([...])` in an async test) is the caller's problem: `asyncio.run` refuses it, and so does kremy.
- **The spec is built at every run**, for the whole app (the owner's decision: measure first). If start-up time
  matters later, build only the path that was typed.

## Displays

**Displays are drawn by rich** (the owner's decision, 2026-11-27; it replaces the decision of 2026-11-16, "colours
are clitint's, and nothing more: no Rich"). The reason: no display complexity of kremy's own, so that the work goes
into what the help and the errors *say*. rich's panels, tables, wrapping and widths are used as rich provides them;
kremy chooses what goes in them. Its colour switches are rich's (`NO_COLOR`, `FORCE_COLOR`, `TERM`, a terminal or
not); `CLITINT_COLOURS_OFF` no longer applies to kremy's output. An app that wants more formats its own output with
any library (a command's result is printed as `str()`, see "Running a command"). rich is imported when a display
renders, never before (see "Dependencies").

Every outcome that prints something is a display: a dataclass holding what it shows and its exit code, with a
`render()` method that returns the text to print. Tests assert on a display's fields without rendering. No builder: a display has a few fixed
parts.

| Display | When | Exit |
|---|---|---|
| `HelpDisplay` | `--help` / `-h` anywhere | 0 |
| `ErrorDisplay` | the command line is wrong: a usage problem from the scanner (no command named included), or a value enforced refuses | 2 |
| `TracebackDisplay` | the user's own code raised. Plain Python traceback for now, no formatting | 1 |
| `LibTracebackDisplay` | a crash at the entry points: `Main` putting the app together (a flag clash, a broken plugin, a parent that doesn't fit) | 1 |

- **Why 2 for `ErrorDisplay`** (confirmed by the owner, 2026-11-27): it is the convention for a usage error (argparse,
  click, POSIX tools), and it lets a caller tell "called wrong" (retrying is pointless) from "ran and failed" (1,
  Python's own code for an uncaught exception).
- **Where they write** (the owner, 2026-11-27): a command's result and `HelpDisplay` to stdout; `ErrorDisplay`,
  `TracebackDisplay` and `LibTracebackDisplay` to stderr. So `mycli ... > out.txt` holds only the result, and
  `mycli --help | less` works.
- **Ctrl-C** (the owner, 2026-11-27): no traceback, exit 130 (the shell's convention), a newline on stderr.
- **`ErrorDisplay`'s layout is decided later** (the owner, 2026-11-27): the first slice is for apps that work
  (`PLAN_function_app.md`).
- **The display is chosen by `enforced.dispatch`**, one version per kind of problem (`UsageProblem`,
  `InvalidDataError`, ...), anything unforeseen falling to the base. Not an `if` chain: dispatch picks in registration
  order, and refuses a version that could never be chosen, so a subclass registered after its base is caught.

## The help message

**The part kremy is built for** (the owner, 2026-11-27): Fire's help is where the trouble with Fire is. It is hard and
slow to change, and it prints Python's view of an object (`Type:`, `String form:`, `File:`, a `repr`) where a user
needs to know what to type. kremy's help says what can be typed and nothing about how the app is written.

**What the help of a path shows** (`mycli -h`, `mycli deploy -h`, `mycli deploy run -h`):

- **A usage line** for the path, with its positionals in order, each required flag by name, and `[flags]` for the
  rest (the owner, 2026-11-29: outside brackets is what must be typed). **kremy's own form** (the owner,
  2026-11-29; it replaces `NAME [TIMES] [EXTRA...]`, capitals as argparse writes them): a positional keeps its
  place and shows its name and type, `<x: text> <y: int> [<times: int>] [<extra: text>...]`; a flag is written as
  typed, `--token <text>`, `[--times <int>]`, `[--switch]`. No dash means "a value goes here, in this place"; a dash
  is typed as shown. The types are the table's words, a short form where the table's is long (`port`; the rows
  have `a port (1-65535)`); every flag is listed while the line stays short, else `[flags]` stands for the optional
  ones. rich's colours set the parts typed as shown apart from the values; with colour off, `<...>` does it.
- **The description:** the first paragraph of the class's or method's docstring; the rest of it below the flags, as
  rich renders it.
- **Every flag the path accepts, grouped by owner** (the app's, the subcommand's, the command's own; see "Flags after
  the command"), each with:
  - its name and short name (`--region`, `-r`);
  - **its type as the user meets it**, not as Python writes it: `int`, `text`, `a duration (30s, 5m, 1h30m)`, `a date
    (2026-10-17)`, `a port (1-65535)`, one of `Literal` / `Enum` values listed (`json | toml | yaml`), `repeatable` for
    a list (`--tag a --tag b`). Where enforced knows a check (a TypeModel, an `Annotated` check with a name), the
    help says what it requires;
  - its default as it would be typed (`5m`, not `datetime.timedelta(seconds=300)`), or **required**;
  - its doc: `flag(doc = ...)` for a flag that is an attribute; **the docstring's `Args:` section** for a command's
    own parameters, its positionals and keyword-only flags, which can't be a `flag(...)` (the example: `tag:`,
    `dry_run:`). Google style, the form enforced's own docstrings use; a parameter without an entry has no doc.
- **The commands** of an app or a subcommand, each with the first line of its docstring.
- **Positionals** of a command, by name, with type and doc as for flags, under the heading `Arguments`.

**How it is laid out** (built with M5, 2026-11-29): `usage:` and the line (wrapped under itself); the summary; the
description; `Arguments` (the positionals; the owner, 2026-11-29, it replaces `Positionals`) and `Flags`, each a table of name, type, doc, the doc followed by `(required)` or
`(default: 5m)`; then the docstring's sections under their headings. A flag is coloured as typed, a `<...>` as a value
to put in its place; nothing that reads as one (`(default: 5m)`, `<name: text>`) is split by a wrap, and an example is
never wrapped or cut. In an example, Python's prompts (`>>>`, and `...` right after one) are purple and the code after
them is highlighted as Python (the owner, 2026-11-29; pygments, rich's own dependency, loaded only when colour is
on); only the colour changes, never the text.

**Boxes, on a terminal only** (the owner, 2026-11-29): `Arguments` and `Flags` are each drawn in a rounded box, its
title on the border, when the help goes to a terminal (the same test that turns colour on); anywhere else (a log, a
pipe, a help pasted into an issue) each is a plain heading over its table, since box characters there are noise.
Only those two tables: the usage line, the description and the docstring's sections are never boxed (an example
stays copyable).

**Its width** (the owner, 2026-11-29): the terminal's when stdout is one; otherwise `COLUMNS` if it is set, else 80.
rich alone would take the width of a terminal that stdin or stderr is, so `mycli --help > log.txt` from a 50-column
window would be wrapped at 50: a help captured in a log is now the same whatever window it was started from (as
argparse does).

**What the help never shows:** a Python `repr`, a class path (`enforced.data_types.Port`), a file name, a module, the
type of the object behind a command, a private name (a leading `_`), or the value of a `SecretStr` default (its
mask, or nothing).

**Open, to settle when step 5 is built:**

- ~~The wording of each type~~ **settled** (the owner, 2026-11-29): one table, kremy's (`str` and no annotation ->
  `text`, `int` -> `int`, `float` -> `number`, `bool` -> `True | False | yes | no` (the owner, 2026-11-29; it
  replaces `yes | no`: both ways it is typed; a bool default in a list reads `True`, `False`), `Path` -> `a path`, `Port` -> `a port
  (1-65535)`, `timedelta` -> `a duration (30s, 5m, 1h30m)`, `date` -> `a date (2026-10-17)`, `Literal` / `Enum`
  values listed, a list of `X` -> `repeatable X`), a class it doesn't know by its name, never its module path. A test
  lists it. A `SecretStr` default shows nothing, not its mask. Added when M5 was built (2026-11-29, for the owner
  to confirm): `datetime` -> `a date and time (2026-10-17T09:30)`, `SecretStr` -> `secret text` (its class name
  would be the fallback). The usage line has one word where the table's is long (`port`, `duration`, `secret`).
  **The real type is shown** (the owner, 2026-11-29; it replaces "a check shows as its type alone, a class it
  doesn't know by its name"): a type with a check, by its name and what it is typed as. A named `Annotated`
  (`PositiveInt`, an app's `Count = Annotated[int, Check(...)]` or `type Count = ...`) is `PositiveInt[int]`, its
  name looked up in the command's module, then in `enforced.data_types` (an `Annotated` object holds no name; one
  with none to find is its type, `int`); any `TypeModel`, enforced's or the app's own, is `Email[text]`, by the
  builtin it is made from; a `Transform` is `Seconds[int]`, by what it takes. The table's own entries keep their
  words (`Port`, `SecretStr`).
- **Metadata the help may show beyond the flag itself** (the owner's "the metadata that comes out"): the environment
  variable a flag can be set from, the config file key, a deprecation, an example. Which of these kremy has at all
  is decided first; the help shows what exists, nothing invented.
- ~~Which parts of a docstring are help~~ **settled** (the owner, 2026-11-29; the candidate "nothing after the
  sections" is dropped: Fire loses docs that way): **all of it but `Args:`**. `Args:` (`Arguments:`, `Parameters:`)
  becomes the rows' docs and isn't shown again; every other section (`Example:`, `Examples:`, `Note:`, `Returns:`,
  `Raises:`, ...) is shown under its own heading, in the docstring's order. An example is kept verbatim (no
  rewrapping, its indent kept, so a command line in it stays copyable); the others are wrapped as text. A section
  starts only at a known Google heading at the docstring's own indent: "Run it like this:" stays text. A note for
  developers only goes in a `#` comment (`example.py`'s `run` has one after `Args:`, which this rule shows).
- How much of a TypeModel's rule the help can say without running it (a `Port`'s range is in its docstring today,
  not as data).

## Still open

- **Config files and environment variables under the command line:** argv as a nested dictionary
  (`{"verbose": "1", "deploy": {"region": "eu"}}`) is what cfgcast's `_build` already turns into typed classes, with
  every problem at once. Sharing that core would give layered config cheaply.
  - **Switches under layering.** A switch's default is `False` and typing it sets `True`, so "off" is a name
    (`no_cache: bool = False` gives `--no-cache`; the rule of 2026-11-16). If a config file or an environment
    variable can set a switch, the command line can't set it back for one run: `no_cache = true` in the file wins
    over nothing typed. Decide with the layering: switches not settable from a file, or accepted as it is.

## Later (an afterthought, 2026-11-27)

- **The start-up cost of loading every plugin.** `Main` loads all of them to check that flags are unique, so every
  command imports every plugin package, `mycli --help` included. With a few plugins it doesn't matter; with many it is
  the classic complaint about entry-point CLIs (flake8 and pytest both met it). Not to be solved now. What keeps it
  solvable later: all loading goes through **one function**, so a cache of each plugin's names and flags (keyed by
  the distribution's version) can be put in front of it without changing the contract, and a plugin's module is then
  imported only when one of its commands runs.
- **Shell completion** (the owner, 2026-11-27: after kremy 0.1.0). Typer's headline feature, and cheap here: `Main`
  knows every path, flag and type before anything runs, and the scanner has a spec. Commands, groups and flags
  complete from it, and so do values with a fixed set (`Literal`, `Enum`) and paths. A hidden entry point
  (`mycli --kremy-complete bash`, also zsh, fish, PowerShell) prints the shell's script. To keep it possible:
  nothing in the scanner's spec may need a command to run to be known.
- Start-up time in general: a CLI is started for every command (Typer is criticised for a slow import). Measure the
  import of the library and of a small app from the first version on, next to enforced's (about 30 ms on a native disk).

## Next steps

**First, a function app end to end** (the owner, 2026-11-27; it goes before step 1 below): `Main(greet)` through
the spec, the scanner, enforced, running and the displays, with no path. The work is in `PLAN_function_app.md`. The
steps below then add the classes and the path to what it built: step 3's scanner and steps 4 and 5 are mostly done
for one command by then. **Progress, 2026-11-28:** its M1 (the spec, with `get_method_spec` ahead of the class app)
and M2 (the scanner for a command with no path) are complete; M3 is next.

1. `flag()`, `BaseApp`, `CommandGroup[ParentT]` and `Command[ParentT]` with `dataclass_transform`, and a check that an editor (pyright) reads
   them as intended.
2. `Main`: put an app together, the uniqueness check along each path, names, entry-point plugins and plugin
   factories (in the order above), `LibTracebackDisplay`. Plugin loading in one function (see "Later").
3. The scanner (`scan(spec, argv)`), the spec `Main` builds for it, every `UsageProblem` message, and its tests.
4. Values through enforced, `loc` -> flag, `ErrorDisplay`; running a command (`str` of the result, `async def`).
5. `HelpDisplay` from the classes, `flag(doc = ...)` and the methods' docstrings, as "The help message" describes,
   rendered by rich.
6. The displays chosen by `dispatch`, and a sample plugin in a package of its own.
