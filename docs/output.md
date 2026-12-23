# Version, verbose output and logs

`--version`, `-v` with `echo`, `--log PATH`, and progress, status and tables.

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
  coloured on a terminal and plain elsewhere; brackets that are no tag are written `\\[`. It writes only to stdout and
  stderr; a file of your own is your own `print` or `write`.
- `verbosity_level()` is the level of the run, 0 to 3, for what `echo` doesn't do; a class app's command also reads it
  as `self.kremy.verbose`. Outside a run, and in an app without verbosity, it is 0. The level belongs to the run in
  progress, and the threads its command starts read it too: `echo` in a worker prints as it does in the command. Runs in
  threads at the same time each have their own (a run inside a run gives it back as it found it); a thread started while
  several runs are in progress can't tell which is its own and reads 0, unless it is started with
  `contextvars.copy_context().run`.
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

<!-- holds: logs/deploy.log -->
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
  `kremy.log.current_path()` is the run's log path, `""` when `--log` wasn't typed.
- **Levels are yours:** kremy changes no logger's level. The root lets `WARNING` and above through, as Python does,
  until the app sets a level (`logging.getLogger("deploy").setLevel(logging.INFO)`). `kremy.log.set_file_level("WARNING")`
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
