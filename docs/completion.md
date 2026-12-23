# Shell completion

TAB completes an app's commands, flags and values in bash, zsh and fish, with nothing to write in the app.

## Turning it on

The app's user adds one line to their shell's start-up file, with the app's command for `mycli`:

```bash
# ~/.bashrc
eval "$(KREMY_COMPLETE=bash mycli)"
```

```bash
# ~/.zshrc, after compinit
eval "$(KREMY_COMPLETE=zsh mycli)"
```

```fish
# ~/.config/fish/config.fish
KREMY_COMPLETE=fish mycli | source
```

Each line prints a short script for that shell and loads it; the next shell started completes `mycli`. kremy has no
install command and never writes to a start-up file: they are the user's own, each shell keeps them somewhere else,
and a system-wide one needs root. `KREMY_COMPLETE` set to anything else is refused, with the shells it knows:

```console
$ KREMY_COMPLETE=tcsh greet
error: KREMY_COMPLETE=tcsh: kremy completes for bash, zsh or fish, not tcsh
write: KREMY_COMPLETE=bash greet
usage: greet <name: text> [<times: int>] [--loud]
see: greet --help
```

## What TAB offers

- **Commands and groups** of the path typed so far, each with its summary as the help shows it (zsh and fish
  show it, bash shows the names alone). Plugins' are offered as the app's own.
- **Flags, after a `-`:** each with its doc, the app's before the path, and at a command every layer's from the app
  down to it (and its positionals typed by name); between a group's words, only `--help` and `--version`. `--help` is
  offered everywhere, `--version` where the app (or the plugin on the path) has one. **Short flags, `-h` among them,
  only after a lone `-`**, so `--⇥` stays a short list.
- **A flag's value**, after the flag: every choice of a `Literal` or an `Enum`, in full, even where the help cuts a long
  list; files for `kremy.models`' file types and a `Path`, folders for `Dir` and `ExistingDir`, listed by the shell
  itself. A positional is completed the same way, by its type; one typed in brackets (`[a,b]`) is offered nothing.
- **The shell's own files** for any other value (`--port`, a name): kremy offers nothing it would have to guess. A union
  of a choice and another type (`Literal["auto"] | int`) offers the choice's words and the shell's files.

Only `--flag value` is completed: `--flag=value` is read when the app runs, but TAB doesn't complete after the `=`.

**Never offered:** a hidden command, group or flag (as if it didn't exist: TAB is where it would be found), a private
method, a disabled plugin (its reason is in the help), and a flag already typed, unless it may repeat (a list, a
`dict`, `-vv`).

## For the app's author

**Completion is dynamic:** each TAB runs the app with `KREMY_COMPLETE` set, and the app answers from what it is now,
without running a command or entering a context manager. A plugin installed is completed at once, and nothing is
cached to go stale. The cost is a start of the app on every TAB, so:

- **An app must print nothing while it is built.** What a module or a plugin writes when it is imported lands in the
  middle of the line being typed, and breaks the answer.
- **A plugin's import is paid on every TAB.** kremy and a few light plugins answer in well under a tenth of a second;
  a plugin that imports a data library at the top of its module adds that library's import to each one. Import it
  inside the command that uses it.
- **An app that kremy refuses** offers nothing: run it once to read why.

**The app must be installed as a command.** A shell completes a command by its first word, so an app run as
`python3 app.py` or `python3 -m mytool` can't be completed (that word is `python3`, whose completion is the shell's).
Asking for its script is refused, with the fix: name the app in `[project.scripts]`, and installing the package makes the
command.

```console
$ KREMY_COMPLETE=bash python3 report.py
error: python3 report.py can't be completed: a shell completes a command by its
first word, here python3. Install the app as a command (pyproject.toml's
[project.scripts]: report = "<module>:cli", where cli = Main(...)), then ask for
its script
write: KREMY_COMPLETE=bash report
usage: python3 report.py --since <date> --until <date>
see: python3 report.py --help
```

```toml
[project.scripts]
mycli = "mycli.app:cli"             # cli = Main(App, ...), called with no arguments
```
