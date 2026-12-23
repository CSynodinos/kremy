# Changelog

All notable changes to kremy (`kremy-cli` on PyPI). The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses [semantic versioning](https://semver.org/)
(before 1.0, a minor or patch release may still change the API; such changes are listed under **Changed** and marked
**breaking**).

## [0.8.1] - 2024-06-22

The codebase put in order: names, modules and tests. An app behaves as with 0.8.0, but for these fixes.

### Fixed

- **A secret was shown in part in a `write:` line:** one with a dash first and a space in it, at the end of a bundle
  (`"-lp-my s3cret"`), kept what follows the space.
- A bundle's value with a dash first and a space in it (`-qt-5 degrees`) had no `write:` line.
- The `write:` line for a positional typed by name with a word after `--` (`app --b 2 -- -a`, for `<a> <b>`) put its
  value first, in the place of the other: it is now `app -- -a 2`.
- `app Ana --nope`, with only a `<name>` to give, also said that "Ana" is one too many: `--nope` was taken for `--name`.
- An app that was copied or pickled (for a pool of processes) forgot what is required: a missing argument ended in an
  `IndexError`.
- With `KREMY_DEBUG`, a version that can't be read (`from_distribution`) had no traceback.
- A long choice (more than six values) was shown garbled when a value holds one of the private characters kremy marks
  such a choice with (U+E001 to U+E003).
- A class whose base has an `__init_subclass__` that doesn't call `super()` ended in a traceback, or was told to write
  `@flags` above itself: it is refused with what to fix.
- The `write:` line for a positional typed by name that is typed by place only gave the value to another one when a
  positional before it was left out (`app eu --count 3`, for `<tag> [<region>] [<count>]`, wrote `app eu 3`): there is
  no such line now, nor for `--` as the value.
- **A secret typed in another argument's place was shown** (`--password correct hunter2`, a password with a space and no
  quotes: `<n>: "hunter2" is not an int`). In a command that takes a secret, a value typed by place that is refused is
  no longer quoted (`<n>: the value typed is not an int`), and a `write:` line has `<n>` for it.
  Nor is a word too many (`app hunter2`, its `--password` forgotten).
- **On macOS, `mycli | head` ended in a traceback** (`BrokenPipeError`) when the output wasn't buffered or was long: it
  ends quietly there too, with exit code 141.
- **Completion in bash 3.2, macOS's own:** a value with a `:`, a `=` or an `@` in it was written twice
  (`http:http://...`), and a folder had no `/` after it.

## [0.8.0] - Unreleased

### Added

- **Shell completion** in bash, zsh and fish, with nothing to write in the app. TAB offers the commands and groups of
  the path typed so far, with their summaries; after a `-` the flags valid there (the short ones after a lone `-`),
  `--help` and `--version`; every choice of a `Literal` or an `Enum`; files or folders for the path types. Any other
  value is left to the shell's own files. Each TAB asks the app, so a plugin installed is completed at once.
  - The user adds one line to the shell's start-up file: `eval "$(KREMY_COMPLETE=bash mycli)"` in `~/.bashrc`, the same
    with `zsh` in `~/.zshrc` (after `compinit`), `KREMY_COMPLETE=fish mycli | source` in `config.fish`. kremy never
    writes to those files.
  - Never offered: what is hidden, a private method, a disabled plugin, a flag already typed (unless it repeats). Only
    `--flag value` is completed, not `--flag=value`.
  - An app run as `python3 app.py` or `python3 -m mytool` can't be completed (the shell completes `python3`): asking for
    its script is refused, with the fix, to install it as a command (`[project.scripts]`).
  - The site has a new page, "Shell completion".
- **A list as one argument, in brackets:** a positional annotated as a collection (`list`, `tuple`, `set`, `frozenset`,
  or an abstract one: `Sequence`, `Iterable`, `Collection`, `AbstractSet`...) takes one word, `[a,b,c]`, by place or by
  name. Before, `def show(load: list)` was accepted and could never be given a value.
  - The items are split at the commas and each read by its type; `[]` is empty, the spaces around an item are dropped,
    and an item can't hold a comma. A fixed-length tuple (`tuple[int, str]`), refused before, is typed so too, its items
    counted.
  - The help shows `<sizes: [int,...]>` (`[int,text]` for a fixed-length tuple), and a default as typed
    (`(default: [a,b])`).
  - A word without its brackets (`a,b`) or with an empty item (`[a,,b]`) is refused with the line that writes it right
    (`write: app '[a,b]'`), one line for all of them; an item of the wrong type by its place
    (`<sizes> (the second): "x" is not an int`). A list the shell split at its spaces (`[1, 2]`, not in quotes) is found
    whole: `the shell split "[1, 2]" at its spaces: write it without them, or in quotes`.
  - A flag of a list is unchanged (repeated), and so is `*args`.
- **A flag annotated with an abstract collection** (`Sequence[int]`, `Iterable[str]`...) is repeated, as a `list` is.
- **A type may be named or wrapped as Python allows:** a `type` alias, a generic alias or a `NewType` is read as the
  type behind it, so an alias of a list or a dict is repeated, and `flag(short = ...)` may sit in a signature's alias
  (`type Count = Annotated[int, flag(short = "c")]`).
- **`mycli | head` ends quietly.** When what reads the output closes it, the run ends without a word and with exit code
  141, as a shell reports for `cat`: no traceback, no "Exception ignored while flushing sys.stdout" (exit 120). An exit
  code of the app's own is kept (`sys.exit(3)`), a log says why the run stopped, and `KREMY_DEBUG=1` shows where. A
  broken pipe of the app's own, a socket or a subprocess, keeps its traceback.

### Changed

- **Requires enforced 0.5.3 or later** (was 0.5.2): with an earlier one a `Literal` of numbers (`Literal[1, 2]`)
  refused every value typed.
- **Breaking: refused when `Main` builds, each with its fix,** what no command line could type, or what was dropped in
  silence:
  - an item that is itself a collection (`list[list[int]]`), a union of several collections, a recursive alias, a
    fixed-length tuple or an abstract collection as a dict's value; a `Literal` of `Enum` members or of bytes;
  - a `JsonIn[T]` that JSON can't hold, refused where it is written, at any depth: a tuple or a set, an object whose keys
    aren't text (`JsonIn[dict[int, str]]`), a class JSON doesn't have (a `Path`, a `datetime`, an `Email`, an `Enum`, a
    dataclass: write `str` or a `TypedDict`; for a secret `str | SecretStr`), since nothing is converted;
  - `flag()` in the wrong place: in a class's annotation (`count: Annotated[int, flag(short = "c")] = 1`, whose short
    name didn't exist), deeper inside a signature's type, or as a signature's default (`n = flag(default = 3)`);
  - an `InitVar`, and a public `field(init = False)`;
  - one name that is a flag in a class and a method in its base, or the other way round, or a property that takes a
    flag's place (a flag with a default still stands for its base's property, an abstract one too);
  - a public annotated attribute of a plain mixin (no dataclass), which was never a flag: write `@flags` above it, or
    `name: ClassVar[...]` in the app's class when it is no flag;
  - a method left abstract, and `__slots__` on an app, a group or a plugin command.
- **Breaking: a flag whose type is an alias or a `NewType` of `bool` is a switch** (`--loud`, not `--loud true`).
- **Breaking: an empty path is refused** by every path type of `kremy.models` and by `--log`
  (`--to: "" is not a folder: it is empty. Write a path (. is this folder)`): it was read as the current folder, so
  `--to "$OUT"` with `OUT` not set wrote there. A plain `pathlib.Path` still takes it.
- **Breaking: public names changed,** with no alias:
  - `Runner.broken_plugs` is `Runner.disabled_plugins`, and `kremy.testing.Broken` is `kremy.testing.DisabledPlugin`;
    the help says `disabled:` where it said `broken:`.
  - `kremy.log.set_level` is `kremy.log.set_file_level` (beside `set_stderr_level`), and `kremy.log.file()` is
    `kremy.log.current_path()`: it gives a path's text, not a file.
  - `kremy.models.Sock` is `kremy.models.Socket`.
- **Breaking for a script that reads the messages: one voice in every message.**
  - `typed`, never `given`; a word typed is quoted (`"x" is one too many`); an argument is written `<name>` and called
    an argument, not a positional argument; a flag is written as it was typed (`-dry_run is a word`).
  - A missing flag is told as a missing argument is, in the same sentence and with the line to type:
    `mycli needs <name> and --token <text>` (was `--token is required`, after the arguments were typed, with no line).
  - The problems of a line are listed in the order typed, a flag typed both before the command and after it among them.
- **Breaking: control characters in an app's message** (`Fail`, `UsageError`), ANSI colours included, are written
  escaped (`\x1b`), never sent to the terminal. Its lines and tabs are kept.
- **`JsonIn` reads a whole number where a `float` is asked for** (`JsonIn[list[float]]` takes `[1, 2.5]`, and gives
  `1.0`): JSON has one kind of number. Nothing else is converted.
- **The help wraps** what a narrow terminal has no room for (defaults, choices, docs), where it cropped them to an
  ellipsis; on a very narrow one a doc goes under its name.
- A class's own `words` name a type made of secret text in the help, in place of "secret text".
- A returned list or tuple is written at once; only an iterator is flushed line by line. A returned `map`, `range`,
  `deque` or other iterable is printed a line each.
- `TableOut` refuses a table in a cell.
- The 3.15 classifier is gone until its job in the CI is required.

### Fixed

- **A secret could be shown:**
  - in errors, `write:` lines and defaults, when its type was named or wrapped: a `SecretStr` behind a `type` alias or a
    `NewType`, made by a `Transform` or a `TextTransform`, inside a `JsonIn`, a union, a collection or a dict; and by a
    reason that quoted what was typed;
  - in an error, when it was a passphrase typed without quotes, started with a dash (`-s3cret` in a secret's place), or
    was glued to its flag (`--token:s3cret`, `--tokens3cret`): it is now `<secret>`;
  - in a `write:` line that read a secret flag misspelled as another flag (`vault run --toen s3cret`, where `run` has
    `--times`): there is none now;
  - in a `TableOut` cell, now masked as when it is printed.
- **`Executable("./ls")` ran the system's `ls`:** pathlib drops the `./`, and a name with no folder is looked for on
  `PATH`. A program of the current folder is now held as its whole path. A folder of a program's name (`git/`) no longer
  hides the program on `PATH`, and the `chmod +x` of the refusal is quoted.
- **`-v` was lost in the threads a command starts:** `echo(..., verbose = 1)` and `verbosity_level()` now read the run's
  level there, as the log does (0 while several runs are in progress).
- **A flag typed before the command that is a switch in one command and takes a value in another** was read by whichever
  command was declared first: it is now read by the word after it (a command's name is the path, anything else the
  value), whatever the order.
- **`mycli --version 1.2 go --help` was refused** in an app with a flag of its own named `--version` ("1.2" is not a
  command); it is the help of `go`, and on a plugin's path the flag is still the app's.
- `--help_all` before the command was refused with a fix line refused again, and `--help_` or `--help=x` between the
  path's words was "not a flag": the first two are the help, the last takes no value.
- **Several keys of a dict flag typed before and after the command** (`-e A=1 -e B=1 go -e A=2 -e B=2`) are reported at
  once; only the first was.
- **`JsonIn`:** a `TypedDict` with a key missing ended in a traceback (now `$: needs the key "cpu"`), and refusals
  contradicted themselves: a checked type is worded as the help words it (`expected a positive int (1 or more), found a
  whole number (-1)`), a choice by its values (`expected one of "a" | "b"`), a number of too many digits without
  Python's advice. `"nan"` gets no fix that would be refused,
  and `1e999`, read as infinity, is refused.
- **Every refusal met while the app's module is imported** (`flag(short = "vv")`, a wrong class keyword, `@hide` above a
  property) is two lines, the message and the app's line; most were a Python traceback. So were an annotation that is no
  type (`"list[str"`) and a flag's `default_factory` that raises.
- A flag named `kremy` with no default was accepted, and every run then failed.
- A method decorated into something else (`functools.cache`, `cached_property`, `partialmethod`) was refused with its
  `repr` and advice for a flag. No message shows an object's `repr` as a default.
- A mixin's member named like a builtin its annotations use is named in the refusal, as the class's own is.
- A private `field(init = False)` set in `__post_init__` was refused for having no default.
- An `Args:` entry whose type has parentheses of its own (`cb (Callable[[int], str], default f()): ...`) lost its doc.
- A plugin that calls `sys.exit` as it is imported or made ended the app; it is disabled, as any that fails.
- **A `write:` line** cut a value that holds ` or `, and didn't quote a program whose path has a space; `--n1_000` for
  the flag `-n` had none (now `-n 1_000`).
- A value that isn't one of a type's choices is told their values alone (`is not one of red | blue`), whatever wraps the
  type, and `a UUID` (was `an UUID`).
- The usage line under an error lists `--verbose` and `--log` whatever the error was.
- The help on a stream that can't write a character of it (cp1252) raised; wide characters broke the box's edge, and the
  usage line didn't count the box before it shortened to `[flags]`.
- `status` and `progress` read a label in brackets (`[1/3]`) as rich markup.
- `echo` in a program with no console (`pythonw`) raised.
- `JsonOut` named the wrong place when a key holds `": "`.
- **`FileOrStdin("-")`** ignored `encoding`, `errors` and `newline`, and `next(stream)` failed on what `open()` gave.
- **A checked path can be copied and pickled:** a `NewFile` written since was refused ("it exists already").
- `Glob.matches` on Python 3.12 gives what `full_match` gives from 3.13 for an absolute path, for `.`, and on Windows
  whatever the case; `DataSize` keeps every digit of a number longer than 28.
- **`kremy.testing`:** a variable that can't be set (`env = {"A=B": "x"}`) left `sys.argv` and the environment changed
  for the tests after it, `sys.exit(True)` made `invoke` raise, and the strict runner now reads a return annotation
  through its aliases.

## [0.7.0] - 2026-12-20

### Added

- **A long `Literal` or `Enum` is cut down** (more than six values): the usage line and the help show as many of the
  first values as the terminal's width leaves, then `...` and the last (`region-00 | region-01 | ... | region-39`),
  never fewer than the first two; an error shows the first five, `...` and the last, and, for a value mistyped, the
  closest ones (`did you mean region-04, region-14 or region-24?`). A union of choices is cut as one list, an `Annotated` one as
  its choice. On a narrow terminal a long choice in the help wraps after a `|` instead of being cropped mid-word.
- **Python 3.15** is in the CI (allowed to fail for now) and among the classifiers; the suite and the deep fuzz and
  soak tests pass on 3.15.2, lazy imports (`lazy from`, `__lazy_modules__`) included.
- **`PositiveNumber`, `NegativeNumber` and `NonNegativeNumber`** in `kremy.models`, enforced 0.5.0's new types (a
  finite number above, below, or from 0), worded in the help and the errors as kremy's other numbers are
  (`"inf" is not a number above 0 (not infinite)`).
- **Requires enforced 0.5.2 or later** (was 0.4.0), for the new number types.

### Fixed

- **A command whose annotation names nothing that exists** (`def go(self, *, n: Missing = 1)`) escaped as a bare
  `NameError` on Python 3.14 and later, where `inspect.signature` evaluates annotations. It is now refused as a flag's
  already was: `Broken.go: an annotation can't be resolved: name 'Missing' is not defined. Import it where Broken.go is
  defined`.

### Changed

- **Breaking: a `PluginCommand` with a `__post_init__` is refused** (its own or a mixin's), with the fix: it runs as
  the object is made, before `__call__` is given its inputs, so it could never check them, and set-up had two places
  of which one couldn't see them. What it did goes at the top of `__call__`, the one place that sees the command's
  inputs and `self.kremy` both. A plugin that has one is disabled, as a broken plugin, with that message. The app, a
  group and a `PluginGroup` keep theirs: their flags are attributes, set before it runs.
- **`import kremy` costs almost nothing:** each name is imported when first used, so the import takes about 0.1 ms
  beyond the interpreter's start (was about 35 ms on 3.14, 39 ms on 3.15). A run loads only what it uses: a function
  app never loads the class machinery, kremy never imports a standard library type a flag may be (`Decimal`,
  `UUID`...) to check one, nor `pathlib`, `difflib` or the error displays unless they are needed. What kremy itself adds to a run, after
  enforced: 10.3 to 8.1 ms on 3.14, 14.9 to 9.1 ms on 3.15 (a run is about 56 ms in all on 3.14, most of it the
  interpreter and enforced, which every run needs). A test fails if a plain run imports what it shouldn't (rich, the
  help, the error displays, `importlib.metadata`...), and a start-up time ceiling backs it.

## [0.6.2] - 2026-12-19

### Changed

- **The README is cut down to three examples** (from 1500 lines to about 300): a function, commands in a group, and a
  function with `--version`, `-v` and `--log`, then a link a topic. **The rest moved, as it was, to the site's pages**
  (<https://csynodinos.github.io/kremy/>): a function app, class apps, flags and values, when it goes wrong, version,
  verbose output and logs, plugins, testing. The comparison with Typer, Click and Fire is left out for now. No change
  to kremy itself.
- The examples of every page are run by the tests, as the README's were, and the files a page shows a run writing
  (a `--log` file) are compared with what it wrote.

## [0.6.1] - 2026-12-19

### Fixed

- **A secret was written back in a fix line.** A usage problem's `write:` line rebuilt the line from what was typed,
  so a `SecretStr` value typed with a mistake elsewhere in the line (`--password hunter2 --tims 2`) was printed to
  stderr, into CI logs and captured output. Every secret value is now written as `<secret>`, the help's placeholder:
  typed as the flag's own word, after `=`, glued to a short flag or at a bundle's end (`-qp=…`, `-qp…`), by place or
  after `--`, as a `dict[str, SecretStr]` pair's value (`db=<secret>`), after a misspelled flag the fix names, and for
  a command the fix reaches by correcting a command word (its own secret flags and positionals). A problem's sentence
  hides the secret its own word holds (`-qp<secret>: -p takes a value`), a secret pair it quotes, and a word typed
  right after a secret flag left without a value (`--key -s3cret`: it was meant as the secret). A group's secret flag
  is hidden wherever the line puts it. A secret is found by its place in the line, never by its text, so a command or
  another value that happens to be the same text is written as it is.
- **A fix line could break over lines, or send the terminal a code of its own:** a word typed with a newline or an
  escape in it (`$'a\nb'`) was written as it was, inside quotes. It is now written as bash and zsh write it,
  `$'a\nb'`, each control character and line separator escaped.
- **Ending a `--log` run could remove another library's logging hook.** kremy told its own wrapper of
  `logging.Logger.callHandlers` by an attribute, which a hook made with `functools.wraps` copies; it then took that
  hook for its own and removed it. kremy now compares the wrapper it installed by identity: another's hook stays, and
  is still called.
- **`from_distribution()` could name two distributions for one module** (so `--version` exited 1) when a virtual
  environment sits inside an editable project's folder: a package installed in it was counted as the project's too.
  A distribution that installed the very file now comes first, and a file under `site-packages` is never counted as
  an editable project's.
- **A value in a bundle of short flags was lost from the fix line:** `-qn5` and `-qn=5` were "not a flag", and the
  `write:` line dropped `-n 5`. They are now read as `-qn 5` is: "`-n` takes a value, so it is a word of its own",
  written `-q -n 5`, the value as typed (`-qn5=3` is `-q -n 5=3`), and the words after it read as usual.
- **A misspelled value flag typed without its value** got no fix (`a --tims`), or, with another problem, a fix where
  the next fix's placeholder became its value (`write: app --times <name>`). Its fix now has its value's placeholder:
  `write: app a --times <int>`, `write: app --times <int> <name>`; so has a bundle ending in a value flag with nothing
  after it (`-qn` is `-q -n <int>`).
- **A bundle ending in a value flag, typed before the command, got no fix** (`-qn5 deploy run`, `deploy -qn5 run`),
  or one that lost its value (`-ln5 deploy run` became `--loud deploy run`). It is now "`-qn5` must come after the
  command", written `deploy run -q -n 5`, its value with it (`-qn5`, `-qn=5` or `-qn 5`); one of another group's flags
  is told by its first letter the command doesn't have (`-q is a flag of "app stock", not of "app shelf count"`).
- **`--n5` lost its number:** a one-letter value flag typed with two dashes and its number glued was fixed as
  `-n <int>`. It is now `-n 5`, the number as typed.
- **A secret typed after a misspelled secret flag that nothing reads** (`--help valt ---vault-key hunter2`, the help
  asked for) was written back in the fix line. An unknown long flag closest to a secret flag (`---token`, `--tokn`)
  now hides the word after it, as the flag it means does.
- **A problem's sentence printed a control character the user typed as it was:** a newline broke the sentence over
  lines, an escape sent the terminal a code. It is now shown escaped, as Python writes it (`"a\nb\x1b[0m" is not an
  int`), its marks still on the words they were on.
- **On Windows, a fix line with a line separator in a word (U+2028) broke over lines.** No Windows shell can type
  one in a word: such a word is now shown escaped as a placeholder (`<a\u2028b>`), to be replaced by hand.
- **A typed U+E000 was written as a space,** in a sentence and in a fix line: kremy marks a space it keeps from
  wrapping with that character. One typed is now written escaped (`\ue000`; `$'\ue000'` in a fix line).
- The README's examples are checked against the real path of their temporary folder as well as the one given (on
  macOS `/var` is a link to `/private/var`, and a traceback names the real one).

### Added

- **Fuzz and soak tests** (`tests/test_fuzz_*.py`, `tests/test_soak.py`, built on Hypothesis, a `dev` dependency,
  skipped without it): any command line, near valid or wild (control characters, bytes that are no UTF-8, hundreds of
  words), ends in the app's result or a usage error, never a traceback, the same twice, a secret never written back,
  and every `write:` line reads clean; a valid line one mistake away is fixed to exactly that line; the values typed
  in any spelling and order reach the function exactly; command trees of any shape run every path with each layer's
  values, refuse a depth past their limit, and fix a near path; a class app's lines (its flags at every layer, a
  secret positional among them) round trip and never write a secret back; thousands of runs keep no memory, thread, open file or
  logging hook, another library's hook installed mid-run is kept and called once a record, and runs at the same
  time keep their `--log` files apart. A fix line is read back on Windows too, by Windows' own rules. `pytest` runs them small (the same examples
  every run); `--fuzz deep` and `--soak N` run them hard, as the CI's own job does.

## [0.6.0] - 2024-06-14

### Added

- **`kremy.testing.plugin_runner(App, [Plugin, ...])`**: a `Runner` for an app with those plugins added as their entry
  points would add them, with nothing installed, so a plugin's own tests need no packaging. Each is checked exactly as an
  installed plugin is. A plugin is given as its class, a factory, or `(name, plugin)`; `version`, `verbosity`, `depth`,
  `program` and `strict` are passed on.
- **`Runner.broken_plugs`**: the plugins the app disabled, each a `kremy.testing.Broken` with the word it would be typed as, its
  distribution and its reason, so a test can assert that a plugin loads (`runner.broken_plugs == ()`) or why it doesn't.
- **`Runner(cli, strict = True)`**: what each command returns is checked against its return annotation by enforced,
  after the call (a generator's items as they are printed, an `async` command's result once awaited); a value that
  doesn't fit makes `invoke` raise `InvalidDataError`, so the test fails. Off by default; only a run in the runner is
  checked, never an app run from a terminal.

- **`__post_init__` on the app, a group or a plugin is supported**, with `self.kremy` already given: kremy makes each
  object along a command's path in two steps (created, then `self.kremy` attached, then initialised), so the dataclass
  hook reaches the app and the group above. It runs as soon as the object's flags are set, the app first, before the
  object is entered; a `UsageError` raised in it is a command-line mistake (exit 2), `Fail` the app's (exit 1). An
  object made outside a run is a plain dataclass, as before.

- **`Main(..., log = True)` and `run(..., log = True)`: `--log PATH`**, kremy's, listed with the global flags. A run with it
  appends to the file (made with its folders the first time, never cleared) what `echo` prints (stdout at `INFO`,
  stderr at `ERROR`, a verbose message at `INFO`, colour codes and markup stripped), the command's errors and
  tracebacks, and the log records that reach the root logger. `print` and a command's result are never logged: they are
  its output. kremy changes no logger's level and puts no handler on the root, so the app's own logging (`basicConfig`,
  `dictConfig`, Python's last resort) works as without it. The file is written through a buffer (flushed within a
  second, at once from `ERROR` up, and when the run ends). A folder typed as the log, or a file that can't be made or
  opened, is refused with the line's other value problems, before the command runs; a log that can't be written during
  the run is ignored, never stopping the app. Runs in threads at the same time each write their own log; `async`
  commands and the app's own threads are logged too.
- **`kremy.log`**: `file()` (the run's log path, `""` without one), `set_level` (the least level the file keeps), `set_stderr_level` (`ERROR` unless set), `set_format`,
  and `logger`, whose records go to the log only.
- **`echo(..., markup = True)`**: the message is read as rich markup (`[bold green]done[/]`): coloured on a terminal, plain in a
  pipe or a log (`color` chooses). Off by default, so brackets are printed as they are and `echo` imports no rich.
- **`echo(..., log_only = True)`**: logged and not printed, by its verbosity level as any message. `progress` and
  `status` log a line when they start and when they end, never their redraws.
- **`plugin_runner(..., log = ...)`**, as `Main`'s.
- **`kremy.display`**: tools for the person at the terminal, rich imported only when one is used. `progress(items, label)`
  loops over an iterable with a progress bar, and `status(message)` is a spinner for a block; both draw on the standard
  error, so stdout stays data, and only when that is a terminal (nothing in a pipe or a log; the work goes on).
  `TableOut(rows, columns)` is a table a command returns: drawn on a terminal, a header and tab-separated rows anywhere
  else. Rows are lists, or dicts (the columns then default to every key the rows have). A cell with `[brackets]` is
  shown as written, and a cell that is a list or has no text of its own is refused with the fix.
- **`kremy.models.FileOrStdout`**: the twin of `FileOrStdin`: a file to write, or `-` for the standard output
  (`write_text`, `write_bytes` and `open` write there, and `with path.open("w")` leaves it open; its folder must exist, and `encoding`, `errors` and `newline` are refused for `-`).
- **`JsonIn[T]`**, exported from `kremy` beside `JsonOut`: JSON text typed on a command line, read as a `T` and held in
  `.value` (a `dict[str, str]` with no `T`; `JsonIn[dict[str, int]]`, `JsonIn[list[int]]`, `JsonIn[object]`, any type
  JSON can hold). The pair of `JsonOut`: what one prints, the other reads back. Text that isn't JSON says where it breaks
  (`line 1, column 2`) and how to write it; JSON of another shape than `T` is refused with the place (`$["memory"]`) and
  what was found there, with how to write it when the mistake is only the quotes (`write it in quotes: "7"`), every wrong value
  listed up to five and then `and N more` (on a terminal each place bold, each value found red, the number left out red); a key written twice, `NaN` and `Infinity` are refused. A `TextTransform` underneath: a flag or a
  positional, a default, and `JsonIn[T](text)` from code (a `ValueError` with the reason).
- **`IpAddress` and `HostPort`** in `kremy.models`, enforced 0.4.0's two new data types, worded by kremy: an IPv4 or IPv6
  address held as its canonical text (`::0001` is `::1`, with `version` and `is_private`), and a `host:port` endpoint
  (`db.local:5432`, `[::1]:5432`) with its `host` and `port`; a network, a scope or a missing port is refused with the
  reason. Every data type of enforced is wrapped again.

### Changed

- **Needs `enforced>=0.4.0`** (was 0.3.2), for the two types above. With it, `str()` of a model made from a number
  prints its value (`f"serving on {port}"` is `serving on 8080`, where it printed `Port(8080)`): enforced's change, which
  an app's output follows.

### Fixed

- **An `async` command (or an app with an async context manager) called where an event loop runs already** (an async
  test, a notebook, an async program) failed with `RuntimeError: asyncio.run() cannot be called from a running event
  loop`. It now runs in a thread of its own, with its own loop and a copy of the caller's context (the verbosity level,
  the runner's strict mode), and the caller gets the same output and exit code as with no loop running. The caller's
  loop waits meanwhile, so the command must not await something only that loop runs.
- A plugin whose distribution is unknown is listed under Plugins in the help, not under Commands.

## [0.5.0] - 2026-12-12

### Added

- **Groups nest to any depth.** The app and each group list the groups under them, `groups = [...]` (a class, or a
  function with no arguments that returns one), so groups are written before the class that lists them. Three command
  words are allowed by default; `Main(app, depth = ...)` (1 to 8) sets the limit. Each level's flags are typed after
  the command and listed in its help under the path that owns them.
- `CommandGroup[RootT, ParentT]`: the second type parameter types `self.kremy.parent`; both are optional
  (`CommandGroup[Shop, Any]` leaves the parent to where the class is listed). One that disagrees with where the class
  is placed is refused. `self.kremy.find(Deploy)` reaches the nearest group above of that class, typed.
  `typing_extensions` is a dependency on Python 3.12.
- **Hidden commands, groups and flags:** `@hide` and `@hide_flags("name", ...)`. They are typed and checked as any
  other, and never listed in the help, the usage lines or a "did you mean". `--help-all` lists them, each marked.
- A `staticmethod` of the app or a group is a command, called without the object (the objects along its path are
  still made, their flags checked, their context managers entered). A `classmethod` is refused, with the fix.
- `-d5` is read as `-d 5` for a one-letter `int` flag.
- `from_distribution()` with no argument finds the distribution that holds the app, by its module's file (an editable
  install too, and `python -m`); a script outside any distribution, or one held by several, is refused with the fix.
- **`kremy.plugins`**, public: `PluginGroup`, a group added by an entry point, and `PluginCommand`, one command run by
  its `__call__` (its inputs are `__call__`'s parameters, its doc the class's docstring).
- Groups are shown bold blue in the help, commands as before.

### Changed

- **breaking:** `Main(App, [Deploy, Status])` and `run(App, [...])` are gone: `Main` and `run` take the app alone, and
  the app lists its groups, `class App(BaseApp, groups = [Deploy, Status])`. Every option of `Main` and `run` is
  passed by keyword.
- **breaking:** `Command` and a group's `__call__` are removed: every path ends at a method. `__call__` on a
  `BaseApp` or a `CommandGroup` is refused, its fix a method.
- **breaking:** a plugin is a `PluginGroup` or a `PluginCommand`, from `kremy.plugins`. A plain `CommandGroup` from an
  entry point is disabled, with the fix; a plugin class in a `groups = [...]` is refused.

### Fixed

- A bundled switch typed twice (`-q status -lq`) let a `StopIteration` escape; it is the usage error it should be.
- A disabled plugin is found by the command word its class gives it (`name = ...`, else its class name), not only by
  its entry point's name, and is listed by it in the help (by its entry point's name when its word is taken by
  another command); a disabled plugin marked `@hide` is listed only by `--help-all`.

## [0.4.1] - 2026-12-11

### Added

- **Free-threaded Python (3.14t) is supported**, with the GIL off: the suite passes on it, and the CI runs it on Linux
  and Windows. The level of a run (`verbosity_level()`) is now per thread, where it was one number for the process, so apps run
  in threads at the same time no longer see each other's `-v`. It needs `enforced>=0.3.2`, which supports free threading.

### Changed

- Internal: the code is reorganised, with no change in behaviour, messages or public names. The five largest
  modules are packages, one module per job: the scanner (`_scan/`), the error displays (`_errors/`), the spec
  (`_spec/`), putting a class app together (`_app/`, plugin loading included), and the help (`_help/`). The rest are
  grouped by what they do: running a line (`_run/`), the values (`_values/`), the output (`_output/`), and the flags
  kremy adds to every app (`_main_flags/`: `--version`, `-v`). An app that imports only from `kremy`,
  `kremy.models` and `kremy.testing` is unaffected; one that imported kremy's private modules must follow them. `Fail` and `UsageError` now live in the errors package (`_errors/failures.py`), imported from `kremy` as before.
- What kremy reads of `typing` goes through public names (`typing.is_protocol` on 3.13 and later,
  `types.get_original_bases`).

### Fixed

- `CommandGroup[Protocol]` (`typing.Protocol` itself as the parent) is refused as a parent the app isn't, with the
  fix, on every Python: 3.13 and later raised Python's `TypeError`, 3.12 accepted it.

## [0.4.0] - 2026-12-10

### Added

- **`Main(..., verbosity = True)`** (and `run`): the app takes `-v`, `-vv`, `-vvv` and `--verbose` (1), kremy's, anywhere
  on the line, bundled with switches too (`-lvv`), and listed in the help with the global flags. `-v -v`, `-v
  --verbose` and `--verbose --verbose` are refused as the flag typed twice (type `-vv`), `-vvvv` as more than three,
  `--verbose=2` as a switch given a value. The level is set when the line is read and put back when the run ends (an
  error too). A flag or positional that would be typed `--verbose` or `-v`, or is named `v` or `verbose`, and a
  command or group named `verbose`, are refused when the app is built, with the fix. Off by default: nothing is
  reserved. No flag of an app's counts: a level is a `Literal` or an `Enum` value.
- **`echo(message, verbose = 0, *, err, nl, color)`**: level 0 always prints on stdout; a verbose message (1 to 3) prints
  on stderr when the run's verbosity reaches it. `err` picks stderr or stdout, `nl = False` leaves the line open, and
  `color` keeps (`True`) or removes (`False`) terminal escape sequences; by default they stay only on a terminal. It
  writes only to `sys.stdout` or `sys.stderr`, so whatever replaces them (the test runner, later `--log`) sees every
  message; there is no `file`. Independent of any app; outside a run, or without `verbosity`, only level 0 prints. A
  wrong argument (a level that isn't 0 to 3, `True` too) is refused by enforced.
- **`verbosity_level()`**: the level of the run, 0 to 3, for what `echo` doesn't do (writing more to a file of your own at
  `-vv`); a class app's command also reads it as `self.kremy.verbose`.
- **Short switches bundle:** `-lq` is `-l -q`, in any order, before the command or after it, in a function app and a
  class app. A value flag ends a bundle with a refusal that writes it apart (`-qn 3`: `write: app -q -n 3`), and a
  switch typed twice is refused, a letter of a bundle included.

### Changed

- **A broken plugin no longer breaks the app.** Each plugin is checked on its own when the app is built, and one that
  fails anything (it can't be imported, it isn't a `Command` or a group, its name or a flag clashes with the app's,
  kremy's `--version` or `--verbose`, a default that doesn't fit) is **disabled whole**: the app runs without it.
  `--help` lists it under Plugins with `broken:` and why (in red on a terminal), and typing it is refused with the
  reason, the author's fix and what the app's user can do (`plugin "cache" (mycli_cache) is disabled: ... If it is not
  yours, update or uninstall mycli_cache`, exit 2). An app made only of plugins still
  builds when all of them are disabled. (Before, such a plugin refused the whole app.)
- **Names typed the same are reported all at once:** three flags on `-q` give `quiet, queue and quest would all be typed
  -q`, two clashing forms are one refusal, and along a path every owner is named (`-q is declared by App, by Deploy and
  by Deploy.run`).
- **`JsonOut` no longer takes `reveal_secrets`** (**breaking**): a secret is always masked (`"**********"`). To print one,
  call `.get_secret_value()` where you mean to, so the reveal is on that line of your code, never a setting of the
  output.
- `-vq` (two switches bundled) is no longer refused.
- **`--version` on a plugin:** `app plugin --version` (or `app plugin command --version`) prints the plugin's own
  distribution and version (`mycli-cache 0.4.1`), when its metadata has a version; `app --version` stays the app's.
  The plugin's help lists it, and a flag or positional of a plugin typed `--version` is refused, whatever its metadata
  says.
- **Plugins are loaded sorted by name** (then by distribution), not in the order `importlib.metadata` happens to give
  them, so when two plugins clash, which one is disabled doesn't depend on how the environment was built.
- A flag typed three times or more is one refusal (`-v -v -v` was two of `given twice`), and a one-letter name given its
  own letter as its short name (`n` with `short = "n"`) is typed one way, not refused as clashing with itself.

## [0.3.2] - 2026-12-09

### Changed

- **Python 3.12 is supported** (was 3.13 and later), with `enforced>=0.3.1`, which supports it. The 3.13-only calls have
  a fallback: a `Protocol`'s members (a parent checked against the app) and `Glob.matches`, which matches a path a part
  at a time, as `PurePath.full_match` does. The CI runs 3.12 too.

## [0.3.1] - 2026-12-09

### Added

- **`kremy.models`, types for what a command line types,** each worded by the help and refused with its reason (`--out:
  "d" is not a file: it is a folder`). Imported only by an app that uses it (`import kremy` doesn't load it).
  - **Paths**, checked when the word is read and held as a `pathlib.Path` (what is made from one, `path.parent`, is a
    plain `Path`): `File` (a folder there is refused), `ExistingFile`, `NewFile` (must not exist, its folder must),
    `FileOrStdin` (`-` is the standard input: `read_text`, `read_bytes`, `open`), `Executable` (a path, or a name
    found on `PATH`), `ExistingDir`, `Pipe` (a named pipe), `Sock` (a socket).
  - **`Dir`, a folder existing or not** (a file there is refused): nothing is made when the word is read, so a typo
    makes no folder. The command makes it with pathlib (`to.mkdir(parents = True, exist_ok = True)`, `to.chmod(...)`).
  - **`Pipe` and `Sock` are not on Windows:** an app taking one is refused when it is built there (`listen: fifo is a
    Pipe, and Windows has no named pipes in its file system. Take a File, ...`). On Windows, `Executable` takes a file
    whose extension `PATHEXT` lists (`.exe`, `.bat`), as Windows runs it.
  - **Values:** `DataSize` (`10MB`, `2GiB`, `1.5KiB`, held as bytes in `.value`), `Regex` (held compiled in `.value`;
    one that doesn't compile is refused with where), `Glob` (text kept as typed, with `matches`).
  - **enforced's data types, worded by kremy:** `Email`, `Port`, `Url`, `Slug`, `PhoneNumber`, `SecretStr` (subclasses
    of enforced's), and `Number`, `PositiveInt`, `NegativeInt`, `NonNegativeInt`, `PositiveFloat`, `NegativeFloat`,
    `NonNegativeFloat`, `Probability`, `Percentage`, `NumericalStr`, `AlphanumericStr`, `AlphabeticStr`,
    `NonEmptyStr`, `AwareDatetime` (enforced's, with kremy's wording): `-n: "0" is not a positive int (1 or more)`.
- **Any class words itself for the help** with `words = ("short", "long")` (the `Worded` protocol), as a
  `TextTransform` already could; an `Annotated` type with `Words("short", "long")` in its metadata.

### Changed

- **On a terminal, what a `write:` line corrected is bold:** `write: app report --help` for `app reprt --help` draws
  `report` bold, the rest as before (a flag in its colour). Found by comparing the line with the words typed; in a pipe
  or a log the line is plain text, as ever.

## [0.3.0] - 2026-12-09

### Added

- **A test runner, `kremy.testing`.** `Runner(Main(app)).invoke(["deploy", "run", "v1.4"])` runs a command line in
  the test's process and returns a `Result`: `exit_code`, `stdout`, `stderr`, and `output` (both, in the order
  written). For the run, the streams, `stdin` (`stdin = "..."`), the environment (`env = {...}`, `None` removes a
  variable) and the program's name (`program = "app"`, what messages call it) are its own, and are put back after,
  whatever happened. A run is a pipe, plain text, unless `terminal = True` (`width = 80`): boxed and coloured, the
  colours taken out by `kremy.testing.plain_text(t)`. `sys.exit(n)` in the app is the code `n`. No test framework
  needed; not thread-safe. Its arguments are checked by enforced (`InvalidDataError`). `import kremy` doesn't load it.
  The README's "Testing an app" shows it, and its example is run by the README's tests.

- **A `dict` flag, typed as `KEY=VALUE` pairs.** `def deploy(*, env: dict[str, str] = {}, limit: dict[str, int] = {})`
  is typed `--env REGION=eu --env DEBUG= --limit cpu=2`: repeated, one pair a word, split at the first `=` (a value may
  hold `=`, or be empty), the dict in the order typed. Keys are text (`dict[int, str]` is refused when the app is
  built); the value is read through enforced as any value is (`dict[str, int]`, `dict[str, timedelta]`), text for a
  bare `dict`; a value that is a collection, a type no text makes, `Mapping`, `defaultdict` and a `dict` that is not a
  flag (a positional, `*args`) are refused with their fix. New usage problems, each with its fix line: `--env needs
  KEY=VALUE: "REGION" has no =`, `--env needs a key before the =: "=eu"`, `--env gives A twice: type it once`. A
  value problem names its key, in the form typed (`--limit cpu: "x" is not an int`). The help: `[--env <KEY=VALUE>]...`
  and `repeatable KEY=VALUE` (`KEY=int` for a typed value), a default shown as typed (`A=1, B=2`). Works on an
  app's and a group's flags too, with `short`. Before this, a `dict` flag was refused as a type no text makes.

- **`JsonOut[T]`, a result printed as one line of JSON.** `return JsonOut({"open": 3})` prints `{"open": 3}`: written
  by `enforced.to_json` (a dict, a list, a dataclass, an `Enum`'s value, dates in ISO 8601, paths, a `TypeModel` as its
  value), one line, the same on a terminal and in a pipe; a list or a generator of them is JSON Lines. Secrets are
  masked unless `JsonOut(value, reveal_secrets = True)`. The text is made when the `JsonOut` is: a value JSON can't hold
  (`bytes`, a `timedelta`, NaN, a key that isn't text, a value inside itself) is refused there, as the app's bug, exit 1, at the app's line
  (`JsonOut can't write orders[2].total: a timedelta has no JSON form. Convert it first: ...`). A `dict` returned
  as it is stays refused; its fix, and a nested collection's, now name `JsonOut`. Two `JsonOut`s are equal when
  they write the same text.

- **`@flags`, a class of flags to mix into the app or a group.** `@flags` above `class Retries` makes it a keyword-only
  dataclass checked by enforced (a value given in code, or assigned, items included: `Retries(retries = "x")` is an
  `InvalidDataError`; `flag()` gives a flag its doc and short name), and checks it where it is written, so the wrong line is the
  one reported: a flag kremy refuses (a key type, an annotation no text makes, a default that doesn't fit), a public
  method (`Retries has a method, retry(): a @flags class holds flags only. Put the method in a plain class and mix
  both in`), a base that is already a `@flags` class (mix both into the group instead), a `BaseApp`, `CommandGroup` or
  `Command`. pyright reads its fields as a dataclass's. A plain `@dataclass(kw_only = True)` mixin still works, and a
  plain class holding `flag()`s now says `Write @flags above class Retries`. `@flag` above a class is caught:
  `flag declares one flag; a class of flags is written @flags`.
- **A class's flags are documented by their class's `Args:` too**, when `flag(doc = ...)` says nothing: the app's, a
  group's and a mixin's, as a function's parameters are.

### Changed

- **The entry points code calls are checked by enforced.** A wrong argument is now an `InvalidDataError` at the call
  (naming the parameter and what was expected), where it was accepted silently or crashed deep inside with a Python
  error: `cli("Ana")` (a text was split into letters) and `cli(["Ana", 3])` (`'int' object has no attribute
  'startswith'`); `Main(App, Deploy)` (`'type' object is not iterable`); `from_distribution(3)` (a `TypeError` when
  `--version` was typed); `raise Fail(3)` (a `TypeError` while the error was drawn); `flag(short = 5)` (`object of type
  'int' has no len()`) and `flag(default_factory = 3)` (when the first object was made). What changes for working
  code: `Main`'s list is a list (a tuple is refused: it was accepted); a `Fail` or `UsageError` message, and a
  distribution's name, are non-empty text (`Fail("")` printed a bare `error:`); `flag(short = None)` is refused, and
  `flag(default_factory = None)` means no factory. What describes the app, and so what a terminal shows, is still
  kremy's own `KremyDefinitionError`, with its fix: the app, the version, the items of `Main`'s list, the class keywords.
- **A class's `name = ...` that isn't text is refused with `KremyDefinitionError`,** as `plugins = ...` is
  (`G: name = an object of type int must be the command as typed, in text: name = "make"`); it was a `TypeError`
  from a regular expression.
- **Requires enforced 0.3.0** (was 0.2.3). A `TextTransform`'s `transform` that returns a number of another kind is
  converted as a return value is: `10` for a `TextTransform[float]` is held as `10.0`, where it was refused as the
  app's bug. Text is still never parsed: `"10"` for a `TextTransform[int]` is refused. A `transform` that returns the
  wrong type is refused through enforced's documented hook (`Transform.wrong_output`), whether the value is made
  directly, by a command or as an item of a list.
- **Breaking: a `TextTransform` is written with enforced's own hook, `transform`, as `Transform` is; `parse` is gone.**
  Rename `def parse(cls, text)` to `def transform(cls, raw)`. The refusals name it: `Workers.transform returned an
  object of type str, and Workers is a TextTransform[int]: make transform return its int, ...`, and `Workers has no
  transform, which makes it from the word typed: ...`. (`parse` only stood in front of an internal hook enforced now
  has a documented one for.)

- **Internal: the `/` that did nothing is gone from every function of the library and its tools** (209 of them, most
  of one parameter). A `/` is kept only where it means something: an app's own command signature, where it is a
  positional typed by place only. No behaviour changes; a parameter that could only be given by place (`Main(app,
  commands)`, `run(...)`, `from_distribution(name)`, `Fail(message)`, `UsageError(message)`) may now also be given by
  name. A test fails on a new one in `kremy/` or `tools/`.

## [0.2.1] - 2026-12-08

### Fixed

- **A value problem names the flag as it was typed:** `-t 0` gives `-t: "0" is not ...`, no longer `--times`. A
  list's item is named by its own word's form (`-s x --sizes y`), the app's flags typed before the command too; a
  flag that wasn't typed (`--token is required`) is named by its long form, as before.
- **A return annotation is refused only when nothing it allows can be printed.** `-> str | dict[str, int]` builds,
  and a `dict` it returns is refused when it comes (exit 1, with the same fix); `-> dict[str, int] | None` is still
  refused when the app is built.
- **A member named like a builtin that its class's annotations use is refused, with the fix.** `def list(self) ->
  list[str]` made `list[str]` mean the method, and failed with Python's `TypeError: 'function' object is not
  subscriptable`, from deep in kremy. Now: `Shelf.list is named like Python's list, ... Name it list_: it is still
  typed list`. On Python 3.13 the class statement itself fails, before kremy sees it; the README's naming rule says
  to write such a command with a trailing `_`.

### Added

- **The README shows how to name the app once** for several groups and commands (`StoreGroup = CommandGroup[Store]`),
  and when to make that a base class of its own.
- **The README shows `import kremy as km`** for those who keep kremy's names under one: the module then never reads
  like `self.kremy`.
- **The README's naming rule covers a command named like a builtin** (`def list_(self)` is `list`).

## [0.2.0] - 2026-12-08

Three breaking changes, shipped together so that an app migrates once:

- `self.kremy.parent` → `self.kremy.root`.
- A `Command`'s attribute flags → parameters of its `__call__` (after `*`); `__call__`'s docstring → the class's.
- A result printed by `str()` → by kremy's rule; return a `str` where the old text was wanted.

### Changed

- **Breaking: `self.kremy.parent` is now `self.kremy.root`, and the app has one too: itself.** A mixin shared by the
  app and its groups reads `self.kremy.root.verbose` wherever it is mixed in. To migrate, replace
  `self.kremy.parent` with `self.kremy.root`. Reading `self.kremy` on an app made by hand, outside a run, now raises
  the same `AttributeError` as for a group.
- **Breaking: a `Command` takes its inputs in `__call__`, as a function does.** Its parameters are its arguments and
  flags (`def __call__(self, target: str, /, *, fast: bool = False)`), and its doc is its class's docstring, whose
  `Args:` describe them. A `Command` has no flags as attributes: a public attribute is refused, and so is a mixin of
  flags (it belongs on the app or a group), so an inherited field can never change what a word on the command line
  means. Its private attributes and methods stay its own, for the steps of a longer job. Also refused: a docstring on
  `__call__`, and an `Args:` entry that names no parameter of it. To migrate, move each attribute into `__call__`'s
  signature after `*` (`fast: bool = flag(default = False, doc = ...)` becomes `*, fast: bool = False`, its doc an
  `Args:` entry), and `__call__`'s docstring into the class's.
- **Breaking: what a command returns is printed by one rule.** A list, tuple, set or generator prints one item per
  line (a generator's as it yields them), each worded as the help words a value: `5m` for a duration, an `Enum` by
  its value. A `dict`, or any object whose text would be its repr, is refused with the fix, when the app is built if
  the return annotation says so (`-> dict[str, int]`), else when it is returned (exit 1). Before, `str()` of
  anything was printed: `['a', 'b']`, `0:05:00`, `Colour.RED`. To migrate, return a `str` where the old text was
  wanted.
- **A docstring section's title in the help is bold** (`Returns`, `Examples`), no longer the boxes' magenta.
- **kremy's onion, 🧅, before `usage:` and `see:`** on a terminal, in the help and under every error. A log, a pipe or
  a pasted help stays plain text, as before. The README's images draw it as a picture, since an image has no emoji
  font to show the character with.
- **The README shows the latest version on PyPI** (a badge).

### Added

- **`Fail` and `UsageError`, for a command to end on purpose.** `raise Fail("release v9 not found")` prints `error:
  release v9 not found`, exit 1, no traceback (with `KREMY_DEBUG`, the traceback too). `raise UsageError("--since is
  after --until: swap them")` is a command-line mistake only the app can see, worded as kremy's own: `error:`, the
  usage line and `see:`, exit 2. There is no `Exit`: `sys.exit(code)` works, as anywhere.
- **Setting up and tearing down: `__enter__`/`__exit__` on any layer**, and the async pair. kremy enters each object
  of a class app as it makes it, the app first, and leaves them in reverse once the command's output is printed (a
  generator's lines included), whatever happened; an `__exit__` that returns `True` swallows the exception, as in
  Python. `--help`, `--version` and a wrong command line enter nothing. Half a pair is refused when the app is built.
- **Short flags.** `flag(short = "v")` on the app's or a group's attribute, and `Annotated[bool, flag(short = "l")]`
  in a signature (the parameter keeps its own default and doc), make `-v` a second way to type `--verbose`. The help
  shows `-v, --verbose`, and a mistake's fix keeps the form typed. Refused when the app is built: a short name that
  isn't one letter, `h`, one already taken along the path (a one-letter name included), and one on a positional
  typed by place only.
- **`TextTransform[T]`, for your own types.** A value typed as one word, read as something of the app's own
  (`--env KEY=VALUE`): `parse` makes it from the word, or raises `ValueError` with the reason, which kremy rewords as
  any value's (`--env: "oops" is not a KEY=VALUE pair: write it as KEY=VALUE`); `words` names it in the help. The
  command reads `.value`. A `parse` that returns what isn't its type is the app's bug, refused at its class (exit 1):
  `Workers.parse returned an object of type str, and Workers is a TextTransform[int]: make parse return its int, ...`.
- **A group's or command's parent can be any `Protocol`.** `@runtime_checkable` is no longer needed: kremy reads the
  protocol's members and checks the app has them, and never calls `isinstance` with it.

### Fixed

- **A `write:` line too wide for the error's box is printed under it, whole,** on a terminal: inside, it was wrapped,
  and a copy of it was two lines.

## [0.1.3] - 2026-12-07

### Changed

- **Internal names, types and docstrings tidied; no change in behaviour.** Functions are named for what they do,
  helpers shared between modules are named as such, duplicated helpers are one, long functions are split into their
  steps, and docstrings are shorter. Every message, exit code and help text is what it was.
- **kremy is checked by pyright's strict mode** (`[tool.pyright]` in `pyproject.toml`), with no `type: ignore` left
  in it; the tests and tools stay in the standard mode.

### Fixed

- **pyright no longer fails on `kremy/_spec.py`** (a type check of enforced's `TypeModel`).
- **`Main(..., version = int)` names the class:** `got the class int`, as every other refusal does, not `got an
  object of type type`.

## [0.1.2] - 2026-12-07

### Changed

- **A plugin's commands are listed in a `Plugins` box of their own** in the help, after `Commands`, in place of
  their package's name in brackets after each one (`(shop-cache)`, underlined). The box appears only for an app with
  plugins.

- **The README no longer claims a fast start-up.** kremy takes about 33 ms to import, most of it enforced's, more
  than Click; it says what is true instead: rich is only imported when something is shown.

### Fixed

- **Every usage problem of a command line is reported at once, with one fix line that works.** kremy stopped at the
  first problem, so `app a --tims 2 --mdoe x` named `--tims` only, and its `write:` line still held `--mdoe`. Now
  every problem is said, in the order typed, and one `write:` line under the last makes every fix: `write: app a
  --times 2 --mode x`. The line is read again before it is shown, and left out when it would still fail (two fixes
  that give one flag twice, a fix that still needs a value). A misspelled command with a close one is read on as
  that one, so what follows it is checked too. Reading stops where going on would be guessing: after a flag that is
  no flag anywhere, or a misspelled switch followed by a word that may be the value meant, since neither can be told.
- **An unknown command before `--help` is refused.** `mycli zzz --help` showed the app's help and exited 0: the word
  typed was silently dropped. Now it is `"zzz" is not a command of mycli`, exit 2, as without `--help`, and the fix
  keeps `--help` (`write: mycli config --help` for `confg --help`). Words after the command (`mycli deploy run v1
  --help`) still don't change which help is shown.
- **The closest match ignores case.** `mycli CONFIG show` was refused with no fix. Names stay case-sensitive, but
  the fix is found: `write: mycli config show`; `--VERBOSE` gives `--verbose`.
- **A mutable default is no longer shared between runs.** `def f(*, tags: list[str] = [])` that appended to
  `tags` printed `['x']`, then `['x', 'x']` when one `Main` was called twice (as tests do): a flag left out was left
  to Python, which hands every call the same default object. Now each run gets its own copy of a default that is a
  `list`, `dict`, `set` or `bytearray`, for the parameters typed on the command line; a private parameter's default
  (a sentinel, a cache) stays the app's own, shared as Python shares it.
- **A class app's traceback starts at the app's own line.** When a method of an app, a group or a command raised,
  its traceback started in enforced's wrapper (`<enforced wrapper>`, `bootstrap`, `fallback`), above the app's code.
  Now it starts at the method that raised, an `async def` too, and an error assigning a wrong value
  (`self.verbose = "yes"`) at that line. `KREMY_DEBUG=1` still shows every frame.
- **A type no text can make is refused when the app is built.** `def f(p: Pos, /)` for a plain class, or `env:
  dict[str, str]`, built fine, then refused every value typed (`"hi" is not a Pos`). Now `Main` refuses it at once,
  naming the parameter, with the fix: a `Transform[str, Pos]` that builds one from the text, or a type read from text.
  Through `Annotated`, a union (refused when no member can be read) and a list's items; the app's private attributes
  are its own state, and never checked.
- **A wrong duration's message no longer says "not a duration" twice.** `--every: "soon" is not a duration (30s,
  5m, 1h30m): not a duration: write it as ...` is now `... (30s, 5m, 1h30m): write it as "30s", "1h30m", "PT30S" or
  "0:00:30"`: a reason that starts with its own verdict has it left out, kremy's sentence having said it.
- **`--no-verbose` for a switch no longer suggests the opposite.** It was fixed to `--verbose`, which turns on what
  was meant off. Now: `--verbose is a switch, off unless typed: leave it out`, and the fix line drops the word.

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

[0.3.2]: https://github.com/CSynodinos/kremy/releases/tag/v0.3.2
[0.3.1]: https://github.com/CSynodinos/kremy/releases/tag/v0.3.1
[0.3.0]: https://github.com/CSynodinos/kremy/releases/tag/v0.3.0
[0.2.1]: https://github.com/CSynodinos/kremy/releases/tag/v0.2.1
[0.2.0]: https://github.com/CSynodinos/kremy/releases/tag/v0.2.0
[0.1.3]: https://github.com/CSynodinos/kremy/releases/tag/v0.1.3
[0.1.2]: https://github.com/CSynodinos/kremy/releases/tag/v0.1.2
[0.1.1]: https://github.com/CSynodinos/kremy/releases/tag/v0.1.1
[0.1.0]: https://github.com/CSynodinos/kremy/releases/tag/v0.1.0
[0.0.1]: https://github.com/CSynodinos/kremy/releases/tag/v0.0.1
