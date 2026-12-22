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
- 📦 **Two dependencies:** enforced and rich (and `typing_extensions` on Python 3.12), and rich is only imported when
  something is shown.

**Contents:** [Install](#install) · [A function](#a-function) · [Commands in groups](#commands-in-groups) ·
[Version, verbose output and a log](#version-verbose-output-and-a-log) · [What else](#what-else)

## Install

kremy needs Python 3.12 or later. It installs as `kremy-cli` and imports as `kremy`:

```bash
pip install kremy-cli
```

The examples are shown as installed scripts (`greet`); a file run by hand is `python3 greet.py`, and kremy names it
that way in its messages.

## A function

The function's signature is the command line. `run(greet)` reads `sys.argv`, runs the function, prints what it
returns, and exits: 0 when it ran, 2 when the line was wrong (your code never ran), 1 when your code raised.

```console
$ greet Ana --times 2
Hello, Ana! Hello, Ana!
$ greet Ana --loud
HELLO, ANA!
$ greet Ana --times two
error: --times: "two" is not an int
usage: greet <name: text> [<times: int>] [--loud]
see: greet --help
```

A parameter with no default is typed by place (`Ana`) or by name (`--name Ana`); one after `*` is a flag only; a
`bool` is a switch; a `list` is typed once per value. [Every form, what a return value prints, and the exit
codes](https://csynodinos.github.io/kremy/functions/).

## Commands in groups

For more than one command, the app is a class: **`BaseApp`**, its attributes the global flags and its methods
commands. A **`CommandGroup`** holds more commands under one word, with flags of its own. The app lists its
groups, so they are written first.

<!-- file: todo -->
```python
from kremy import BaseApp, CommandGroup, flag, run


class Tasks(CommandGroup):
    """Add and finish tasks."""

    def add(self, title: str, /, *, urgent: bool = False) -> str:
        """
        Add a task.

        Args:
            title: What to do.
            urgent: Put it at the top.
        """
        return f"added {title!r}" + (" at the top" if urgent else "")

    def done(self, number: int, /) -> str:
        """
        Finish a task.

        Args:
            number: The task's number.
        """
        return f"finished task {number}"


class Todo(BaseApp, groups = [Tasks]):
    """Keep a list of things to do."""

    board: str = flag(default = "home", doc = "Which list.")

    def show(self) -> str:
        """Show the open tasks."""
        return f"{self.board}: 2 open"


if __name__ == "__main__":
    run(Todo)
```

```console
$ todo show
home: 2 open
$ todo --board work show
work: 2 open
$ todo tasks add "buy milk" --urgent
added 'buy milk' at the top
$ todo tasks done 2
finished task 2
```

<!-- render: todo -->
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/CSynodinos/kremy/main/assets/readme/todo-dark.svg">
  <img alt="todo tasks --help shows the group's commands add and done, and the global flag --board" src="https://raw.githubusercontent.com/CSynodinos/kremy/main/assets/readme/todo-light.svg">
</picture>

<details>
<summary>The same, as text</summary>

```console
$ todo tasks --help
usage: todo tasks <command> [--board <text>]

Add and finish tasks.

Commands
  add     Add a task.
  done    Finish a task.

Global flags
  --board  text  Which list. (default: home)
```

</details>

A command's flags go after it; the app's global flags (`--board`) before the command or after it. A group reaches the
app's flags as `self.kremy.root`, groups nest inside groups (a command is reached by up to three words, or as many as eight
with `depth`), a larger app keeps each group in a file of its own (typed against a `Protocol` of what it needs from
the app), and any layer can share code by mixins or set up and tear down around its commands: [class apps](https://csynodinos.github.io/kremy/class-apps/).

## Version, verbose output and a log

Three switches of `run` (and `Main`): `version` gives the app `--version`, `verbosity = True` gives it `-v` to
`-vvv`, and `log = True` gives it `--log PATH`. `echo` prints a message always, or only at a verbose level, on stderr,
and every line it prints also goes to the log.

<!-- file: pack -->
```python
import kremy.log
from kremy import echo, run

kremy.log.set_format("%(levelname)s %(message)s")       # no time: this README shows the file


def pack(folder: str, /, *, level: int = 6) -> None:
    """
    Pack a folder into an archive.

    Args:
        folder: What to pack.
        level: How hard to compress, 1 to 9.
    """
    echo(f"reading {folder}", verbose = 1)
    echo("3 files, 12 KB", verbose = 2)
    echo(f"compressing at level {level}", log_only = True)
    echo(f"packed {folder}.tar.gz")


run(pack, version = "1.4.0", verbosity = True, log = True)
```

```console
$ pack --version
pack 1.4.0
$ pack docs
packed docs.tar.gz
$ pack docs -vv
reading docs
3 files, 12 KB
packed docs.tar.gz
$ pack docs -v --log pack.log
reading docs
packed docs.tar.gz
$ pack --help
usage: pack <folder: text> [--level <int>] [--verbose] [--log <file>]

Pack a folder into an archive.

Arguments
  <folder>  text  What to pack. (required)

Flags
  --level        int     How hard to compress, 1 to 9. (default: 6)
  -v, --verbose          Print more: -v, -vv, -vvv or --verbose, each one more.
  --log          a file  Append what echo prints, errors and log records to this
                         file.
  --version              Print the version.
```

`pack.log` then holds what `echo` printed in the run with `--log`, the verbose line it showed, and the message
logged only:

<!-- holds: pack.log -->
```text
INFO reading docs
INFO compressing at level 6
INFO packed docs.tar.gz
```

An installed app reads its version from its own package, `version = from_distribution()`, so it is written once, in
`pyproject.toml`. kremy changes no logger's level and puts no handler on the root: the app's own logging works as
without `--log`, and the records that reach the root go to the file too. [Every option, and progress bars, status and
tables](https://csynodinos.github.io/kremy/output/).

## What else

- [**Values and flags**](https://csynodinos.github.io/kremy/values/): every data type kremy reads (paths, durations, dates, `Enum`, `Literal`,
  secrets, files or stdin), `dict` flags typed `KEY=VALUE`, JSON in with `JsonIn[T]` and out with `JsonOut`, your
  own types, short and counted flags (`-qn 5`, `-vvv`).
- [**When it goes wrong**](https://csynodinos.github.io/kremy/errors/): every mistake reported at once with the line to type, `Fail` and
  `UsageError` for your own, tracebacks that show your code, and the app refused when it is built, with the fix.
- [**Class apps**](https://csynodinos.github.io/kremy/class-apps/): naming the app once, mixins, set-up and tear-down, groups inside groups,
  hidden commands and flags.
- [**Plugins**](https://csynodinos.github.io/kremy/plugins/): commands and groups from other installed packages, through entry points.
- [**Shell completion**](https://csynodinos.github.io/kremy/completion/): TAB completes commands, flags and choices in bash,
  zsh and fish, one line in the shell's start-up file.
- [**Testing**](https://csynodinos.github.io/kremy/testing/): `kremy.testing.Runner` runs an app in the test's process and hands back its exit
  code and output; a plugin is tested the same way.

## More

- [The documentation site](https://csynodinos.github.io/kremy/): this page, each topic in full, and the changelog.
- [CHANGELOG](https://github.com/CSynodinos/kremy/blob/main/CHANGELOG.md): what changed in each release.
- [enforced](https://pypi.org/project/enforced/): the validation underneath, usable on its own.
- MIT license.
