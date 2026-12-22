"""
What a spec shows in its help (`get_help_display`): the usage line, a row per positional and per flag (grouped by
the class that owns it), a row per command and per plugin (a disabled one with why).
"""
from .help_display import HelpDisplay, HelpRow
from .type_wording import Aliases, bracketed_default, bracketed_wording, default_wording, named_aliases, type_wording
from .doc import docstring_parts
from .._spec import (
    REQUIRED,
    AppSpec,
    CommandSpec,
    Flag,
    GroupSpec,
    Node,
    Positional,
    bracketed,
    forms_of,
    word_is_displayed,
    without_trailing_underscore,
    )
from typing import Final
from collections.abc import Iterable


__all__ = [
    "get_help_display",
    "usage_line",
    ]


def get_help_display(
    spec: Node,
    *,
    program: str,
    version: bool = False,
    plugin_version: bool = False,
    show_hidden: bool = False,
    ) -> HelpDisplay:
    """
    Word the help of what a line reached: a command, or for a class app the app or a group.

    A command's flags are grouped by owner, its own first (`Flags`), then each class's along its path, the innermost
    first (`deploy flags`, `Global flags`); the app's and a group's help list what can be typed next (`Commands`).

    Args:
        spec (Node): The command, the group or the app.
        program (str): The program's name as the user types it.
        version (bool): The app has a version: `--version` is listed with the flags typed anywhere.
        plugin_version (bool): The path is a plugin's, whose distribution has a version: `--version` is listed among
            its flags, printing the plugin's.
        show_hidden (bool): List what is hidden too, each marked (`--help-all`). The usage lines are unchanged.
    """
    summary, description, sections = docstring_parts(spec.doc)
    aliases = named_aliases(spec)
    own, groups = _flags_by_owner(spec)

    def rows(flags: Iterable[Flag]) -> tuple[HelpRow, ...]:
        return tuple(
            _flag_row(flag, aliases = aliases) for flag in flags if show_hidden or word_is_displayed(flag)
            )

    own_rows = rows(own)
    group_rows = [(heading, rows(flags)) for heading, flags in groups]
    if version:
        if spec.layers or isinstance(spec, AppSpec):
            found = next((index for index, (heading, _) in enumerate(group_rows) if heading == "Global flags"), None)
            if found is None:
                group_rows.append(("Global flags", (_VERSION_ROW,)))
            else:
                group_rows[found] = ("Global flags", (*group_rows[found][1], _VERSION_ROW))
        else:
            own_rows = (*own_rows, _VERSION_ROW)
    if plugin_version:
        own_rows = (*own_rows, _PLUGIN_VERSION_ROW)
    next_rows = _command_rows(spec, show_hidden = show_hidden)
    every_row = (*own_rows, *(row for _, entries in group_rows for row in entries), *next_rows)
    return HelpDisplay(
        usage = usage_line(spec, program, every_flag = True, aliases = aliases),
        usage_short = usage_line(spec, program, every_flag = False, aliases = aliases),
        summary = summary,
        description = description,
        positionals = tuple(_positional_row(positional, aliases = aliases) for positional in spec.positionals),
        flags = own_rows,
        sections = sections,
        commands = tuple(row for row in next_rows if not row.plugin),
        plugins = tuple(row for row in next_rows if row.plugin),
        flag_groups = tuple((heading, entries) for heading, entries in group_rows if entries),
        note = _HIDDEN_NOTE if any(row.hidden for row in every_row) else "",
        )


#* What `--help-all` says under the help when it listed something hidden.
_HIDDEN_NOTE: Final = "(hidden) marks what the help leaves out without --help-all."



#* `--version`, when the app has one: kremy's, typed alone, anywhere.
_VERSION_ROW: Final = HelpRow(name = "--version", wording = "", default = "", required = False, doc = "Print the version.")


#* `--version` on a plugin's path, when its distribution has a version: kremy's, typed alone, anywhere on the path.
_PLUGIN_VERSION_ROW: Final = HelpRow(
    name = "--version",
    wording = "",
    default = "",
    required = False,
    doc = "Print the plugin's version.",
    )


def _flags_by_owner(spec: Node) -> tuple[tuple[Flag, ...], list[tuple[str, tuple[Flag, ...]]]]:
    """
    A path's flags split by owner: the command's own (a group's own for a group), then each class's along the path,
    the innermost first, as (heading, flags): `Global flags` for the app's, `deploy flags` for a group's.
    """
    if isinstance(spec, AppSpec):
        return (), [("Global flags", spec.flags)]
    if not spec.layers:
        return spec.flags, []                           # a function app: every flag is its own
    from .._classes import is_plugin_command

    app_class, inner = spec.layers[0].cls, spec.layers[-1].cls
    #* A method's own flags are its parameters; a plugin command's class is its own too (its inputs are __call__'s).
    own_class = inner if isinstance(spec, GroupSpec) or is_plugin_command(inner) else None
    own = tuple(flag for flag in spec.flags if flag.of_class is None or flag.of_class is own_class)
    groups: list[tuple[str, tuple[Flag, ...]]] = []
    for layer in reversed(spec.layers):
        if layer.cls is own_class:
            continue
        #* By the words the user types to reach it (`ship flags` for name = "ship", `deploy canary flags` for a group in
        #* deploy), never a Python name: the layer at place i is reached by the path's first i words.
        words = " ".join(spec.command_sequence[:spec.layers.index(layer)])
        heading = "Global flags" if layer.cls is app_class else f"{words} flags"
        groups.append((heading, layer.flags))
    return own, groups


def _command_rows(spec: Node, *, show_hidden: bool) -> tuple[HelpRow, ...]:
    """What can be typed after the app or a group: each command and group, with its summary. None for a command."""
    if isinstance(spec, CommandSpec):
        return ()
    plugins = spec.plugins if isinstance(spec, AppSpec) else {}
    found: list[HelpRow] = []
    for name, entry in spec.commands.items():
        if not show_hidden and not word_is_displayed(entry):
            continue
        found.append(HelpRow(
            name = name,
            wording = "",
            default = "",
            required = False,
            doc = docstring_parts(entry.doc)[0],
            plugin = plugins.get(name, ""),
            hidden = not word_is_displayed(entry),
            group = isinstance(entry, GroupSpec),
            ))
    if isinstance(spec, AppSpec):
        #* A disabled plugin is listed too, with why: the user installed it and expects to see it.
        found.extend(
            HelpRow(
                #* With its package, which is what the user acts on (update, uninstall), and what tells it from a command of
                #* the same name.
                name = f"{plugin.typed} ({plugin.distribution})" if plugin.distribution else plugin.typed,
                wording = "",
                default = "",
                required = False,
                doc = "",
                plugin = plugin.distribution or plugin.typed,    # any non-empty text: the row is in Plugins
                broken = plugin.reason,
                hidden = plugin.hidden,
                )
            for plugin in spec.broken
            if show_hidden or not plugin.hidden
            )
    return tuple(found)


def usage_line(spec: Node, program: str, *, every_flag: bool, aliases: Aliases = ()) -> str:
    """
    The usage line after `usage: `: no dash means a value goes there, a dash is typed as shown, brackets are what can
    be left out (`mycli deploy run <tag: text> --token <text> [--loud] [--tag <text>]...`). The app or a group is
    followed by `<command>`. A long choice is marked, to be cut to the width when the line is drawn (`fitted_usage`).

    Args:
        spec (Node): The command, the group or the app.
        program (str): The program's name.
        every_flag (bool): List every flag, or the required ones and `[flags]`.
        aliases (Aliases): The names its `Annotated` types go by (`named_aliases`).
    """
    words = [program, *spec.command_sequence]
    if not isinstance(spec, CommandSpec):
        words.append("<command>")
    for positional in spec.positionals:
        wording = _positional_wording(positional, short = True, aliases = aliases)
        token = f"<{without_trailing_underscore(positional.name)}: {wording}>"
        if positional.variadic:
            words.append(f"[{token}...]")
        elif positional.default is REQUIRED:
            words.append(token)
        else:
            words.append(f"[{token}]")
    left_out = False
    for flag in spec.flags:
        if not word_is_displayed(flag):
            continue
        if flag.default is not REQUIRED and not every_flag:
            left_out = True
            continue
        words.append(_flag_usage(flag, aliases = aliases))
    if left_out:
        words.append("[flags]")
    return " ".join(words)


def _flag_usage(flag: Flag, *, aliases: Aliases = ()) -> str:
    """A flag in the usage line: `[--loud]`, `--token <text>`, `[--times <int>]`, `[--tag <text>]...` for a list."""
    if flag.kind in ("switch", "count"):
        return f"[{flag.form}]"
    wording = type_wording(flag.annotation, short = True, aliases = aliases, fitted = True)
    typed = f"{flag.form} <{wording}>"
    repeated = "..." if flag.kind in ("list", "dict") else ""
    return f"{typed}{repeated}" if flag.default is REQUIRED else f"[{typed}]{repeated}"


def _positional_row(positional: Positional, *, aliases: Aliases = ()) -> HelpRow:
    """A positional's row: `<name>, --name` (`<name>` by place only, `<extra>...` for `*args`)."""
    shown = f"<{without_trailing_underscore(positional.name)}>" + ("..." if positional.variadic else "")
    return HelpRow(
        name = ", ".join((shown, *reversed(forms_of(positional)))) if positional.form else shown,
        wording = _positional_wording(positional, short = False, aliases = aliases),
        default = (
            bracketed_default(positional.annotation, positional.default) if _in_brackets(positional)
            else default_wording(positional.annotation, positional.default)
            ),
        required = positional.default is REQUIRED and not positional.variadic,
        doc = positional.doc,
        )


def _in_brackets(positional: Positional) -> bool:
    """Whether a positional is typed as one word in brackets (`[a,b]`): a collection, never `*args`."""
    return not positional.variadic and bracketed(positional.annotation) is not None


def _positional_wording(positional: Positional, *, short: bool, aliases: Aliases) -> str:
    """A positional's type as the help words it: in brackets for a collection (`[int,...]`), else `type_wording`'s."""
    if _in_brackets(positional):
        return bracketed_wording(positional.annotation, aliases = aliases, fitted = True)
    return type_wording(positional.annotation, short = short, aliases = aliases, fitted = True)


def _flag_row(flag: Flag, *, aliases: Aliases = ()) -> HelpRow:
    """A flag's row: its form (`--dry-run`), its wording (none for a switch, `repeatable ...` for a list)."""
    switch = flag.kind in ("switch", "count")
    wording = "" if switch else type_wording(flag.annotation, aliases = aliases, fitted = True)
    return HelpRow(
        name = ", ".join(reversed(forms_of(flag))),
        wording = f"repeatable {wording}" if flag.kind in ("list", "dict") else wording,
        #* A switch is off until typed: its False says nothing. Any other False is a value (an unannotated one's).
        default = "" if switch else default_wording(flag.annotation, flag.default),
        required = flag.default is REQUIRED,
        doc = flag.doc,
        hidden = not word_is_displayed(flag),
        )
