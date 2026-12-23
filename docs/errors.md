# When it goes wrong

What the user sees when the line is wrong, the command fails, or the app is refused.

## A wrong command line

**The user's mistakes** are found before your code runs, every one of them, each said in terms of what was typed:

<!-- render: mistakes -->
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/CSynodinos/kremy/main/assets/readme/mistakes-dark.svg">
  <img alt="backup /data --every soon --port 99999 --level 3 reports four errors at once: backup needs --password &lt;secret&gt;, soon is not a duration, 99999 is not a port, 3 is not one of 1 | 9" src="https://raw.githubusercontent.com/CSynodinos/kremy/main/assets/readme/mistakes-light.svg">
</picture>

<details>
<summary>The same, as text</summary>

```console
$ backup /data --every soon --port 99999 --level 3
error: backup needs --password <secret>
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

## Your app's mistakes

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

## When a command fails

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

## Colours and boxes

They are for a terminal only; a pipe or a log gets plain text. The user's environment has the last word: `NO_COLOR=1`
turns the colours off on a terminal, `FORCE_COLOR=1` keeps them in a pipe, and `COLUMNS` sets the width.
