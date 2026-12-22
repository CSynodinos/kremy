# A function app

Everything a function app's signature, return value and exit code mean.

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
name is typed `-`. A one-letter flag of an `int` also takes its number glued to it (`-n3` is `-n 3`). `-h` and `--help` show the help, and `--` ends the flags: what follows is a positional, even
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
code raised, or kremy refused the app itself, **130** Ctrl-C, **141** what reads the output closed it (`mycli | head`: the
run ends without a word, as `cat` does; a broken pipe of your own code's, a socket or a subprocess, is an exception as
any). An `int` a command returns is printed, never taken for the code: `sys.exit(code)` sets it, as anywhere in Python.
