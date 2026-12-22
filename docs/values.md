# Flags and values

How flags are typed, how each value is read, and every data type kremy knows.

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
| `Port`, `SecretStr` ... ([data types](#data-types)) | `8080`, `s3cret` | `a port (1-65535)`, `secret text` |

A choice of more than six values (a long `Literal` or `Enum`) is cut where it is shown: the usage line and the help
show as many of the first values as the terminal's width leaves, then `...` and the last
(`region-00 | region-01 | region-02 | ... | region-39`); an error, which also goes to logs, the first five, `...` and
the last, with the closest values when one was mistyped (`did you mean region-04, region-14 or region-24?`).

<!-- file: backup -->
```python
from datetime import date, timedelta
from enum import IntEnum
from pathlib import Path

from kremy import run
from kremy.models import Port, SecretStr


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

A secret's value is never shown, not even its default. In a command that takes a secret, a value typed by place that
is refused isn't shown either, as it may be the secret in the wrong place: `<n>: the value typed is not an int`; nor is a word too many. One
limit: a secret typed where any text is accepted (`<name>`) is a valid value, and a `write:` line may repeat it. A default of a refined type is written as that type,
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
error: "A" is typed twice for --env: type it once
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

### A list as one argument: `[a,b,c]`

A positional annotated as a collection (`list`, `tuple`, `set`, `frozenset`, or an abstract one such as `Sequence` or
`Iterable`) takes one word in brackets, its items split at the commas, each read as the annotation says; `[]` is
empty, and the spaces around an item are dropped. Quote the word: a shell reads brackets as a pattern, and splits at
spaces. A fixed-length tuple (`tuple[int, str]`) takes exactly as many items. There is no escape: an item can't hold
a comma. A word typed without its brackets, or with an empty item, gets a fix line that writes them, or leaves it out,
when the items it writes are then read without a problem; a word without brackets is read as if it had them, so its
items' own problems are said with it.

<!-- file: sizes -->
```python
from kremy import run


def total(sizes: list[int], unit: str = "MB") -> str:
    """
    Add sizes up.

    Args:
        sizes: The sizes, in brackets.
    """
    return f"{sum(sizes)} {unit}"


run(total)
```

```console
$ sizes '[1,2,3]' GB
6 GB
$ sizes --help
usage: sizes <sizes: [int,...]> [<unit: text>]

Add sizes up.

Arguments
  <sizes>, --sizes  [int,...]  The sizes, in brackets. (required)
  <unit>, --unit    text       (default: MB)
$ sizes 1,2
error: <sizes>: "1,2" is not a list: write it in brackets, items split by commas
write: sizes '[1,2]'
usage: sizes <sizes: [int,...]> [<unit: text>]
see: sizes --help
$ sizes '[1,x]'
error: <sizes> (the second): "x" is not an int
usage: sizes <sizes: [int,...]> [<unit: text>]
see: sizes --help
$ sizes '[1,,2]'
error: <sizes> (the second) is empty: write a value there, or remove its comma
write: sizes '[1,2]'
usage: sizes <sizes: [int,...]> [<unit: text>]
see: sizes --help
$ sizes [1, 2]
error: the shell split "[1, 2]" at its spaces: write it without them, or in
quotes
write: sizes '[1,2]'
usage: sizes <sizes: [int,...]> [<unit: text>]
see: sizes --help
```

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
`and N more`; on a terminal each place is bold, each value found red, and so is the number left out. A whole
number is a `float` too (JSON has one kind of number: `JsonIn[list[float]]` reads `[1, 2.5]`). Nothing else is
converted: a `7` where text is expected is an error, since `7` and `"7"` are different JSON (write
`JsonIn[dict[str, str | int]]` to take both). A key written twice is refused (JSON allows it
and Python keeps the last, silently), and so are `NaN` and `Infinity`, which JSON doesn't have. `JsonIn[T]` can be any
type JSON can hold: `list[int]`, `dict[str, list[str]]`, a `TypedDict`, `object` for anything. What JSON never gives is refused
as the app is written, with what to write instead: a tuple, a set, an object whose keys aren't text, and a class made
from text or numbers (a `Path`, a `datetime`, an `Email`, an `Enum`, a dataclass), since nothing is converted: write
`str` and make it in the command. For a secret write `str | SecretStr`: it is read as text and never shown. Outside a command line, `JsonIn[T](text)`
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

**A type that exists already** is worded where it is annotated, with `Words` from `kremy.models`: how the usage line
names it, then how the help and a refusal do. A class of your own may carry the same pair as `words`, as
`KeyValueFlag` does (`Worded` is the `Protocol` of such a class).

<!-- file: pair -->
```python
from typing import Annotated

from enforced import Check

from kremy import run
from kremy.models import Words


Seats = Annotated[int, Check(lambda n: n >= 2), Words("seats", "a number of seats (2 or more)")]


def pair(seats: Seats) -> str:
    """Book a table."""
    return f"a table for {seats}"


run(pair)
```

```console
$ pair 1
error: <seats>: "1" is not a number of seats (2 or more)
usage: pair <seats: seats>
see: pair --help
```

## Data types

`kremy.models` has the types a command line needs. Each one is worded in the help and refused with its reason,
and is imported only by an app that uses it.

- **Paths**, checked when the word is read: `File` (a file, existing or not), `ExistingFile`, `NewFile` (must not
  exist, its folder must), `FileOrStdin` (`-` is the standard input), `FileOrStdout` (a file to write, its folder must
  exist, or `-` for the standard output), `Executable` (a path, or a name on `PATH`),
  `Dir` (a folder, existing or not, made by the command), `ExistingDir`, `Pipe` and `Socket`. Each is a `Path`. An empty
  word is refused (`--to "$OUT"` with `OUT` not set), never read as the current folder: that is `.`.
- **Values**: `DataSize` (`10MB`, `2GiB`, held as bytes), `Regex` (held compiled), `Glob` (kept as typed, with
  `matches`), `Port`, `Email`, `Url`, `Slug`, `PhoneNumber`, `SecretStr`, `IpAddress`, `HostPort`, and `AwareDatetime` (a
  date and time with its offset), as enforced has them, worded by kremy.
- **Checked numbers and text**, as enforced has them, worded by kremy:

| Type | What it takes |
|---|---|
| `PositiveInt`, `NonNegativeInt`, `NegativeInt` | an `int` above 0, from 0, below 0 |
| `PositiveFloat`, `NonNegativeFloat`, `NegativeFloat` | the same, for a number |
| `Number`, `PositiveNumber`, `NonNegativeNumber`, `NegativeNumber` | a finite number: any, above 0, from 0, below 0 |
| `Probability`, `Percentage` | a number from 0 to 1, from 0 to 100 |
| `NonEmptyStr`, `AlphabeticStr`, `AlphanumericStr`, `NumericalStr` | text that isn't empty, of letters, of letters and digits, of digits |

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
