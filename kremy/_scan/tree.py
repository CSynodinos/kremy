"""
Where a name lives in a class app: every flag the app declares and whose it is, how far a path goes on a line asking
for help, and the plugin a line is about (a disabled one included).
"""
from .problems import UsageProblem
from .words import (
    HELP,
    VERSION,
    find_glued_int_flag,
    flag_table,
    is_switch,
    looks_like_flag,
    split_flag_word,
    switch_bundle,
    )
from .meant import closest_name
from .._spec import (
    AppSpec,
    CommandSpec,
    Flag,
    GroupSpec,
    Node,
    Positional,
    command_key,
    forms_of,
    get_displayed_entries,
    word_is_displayed,
    )


__all__ = [
    "broken_plugin",
    "every_entry",
    "glued_anywhere",
    "help_path",
    "owners_of",
    "plugin_on_path",
    ]


def plugin_on_path(app: AppSpec, words: list[str]) -> str:
    """
    The plugin a line is about: the first command or group on its path when it is a plugin, a disabled one included,
    else empty. Words that name nothing are no plugin's (the line is refused when it is scanned).
    """
    try:
        path = help_path(app, words[: words.index("--") if "--" in words else len(words)])
    except UsageProblem as problem:
        return problem.word if problem.kind == "broken_plugin" else ""
    return path[0] if path and path[0] in app.plugins else ""


def broken_plugin(node: AppSpec | GroupSpec, word: str) -> str | None:
    """
    The sentence for a word that names a disabled plugin (its label, and why), or `None` when it names none: only the
    app has plugins, and a name is matched as a command's is (`my-cache` is `my_cache`).
    """
    if not isinstance(node, AppSpec):
        return None
    key = command_key(word)
    found = next((plugin for plugin in node.broken if command_key(plugin.name) == key), None)
    if found is None:
        return None
    #* The reason's fix is the plugin author's; the user of the app can update or remove the plugin.
    user = f". If it is not yours, update or uninstall {found.distribution}" if found.distribution else ""
    return f"{found.label} is disabled: {found.reason}" + ("" if "uninstall" in found.reason else user)


def every_entry(app: AppSpec) -> dict[str, Flag | Positional]:
    """Everything the app lets be typed by name anywhere, by form: the app's, every group's and every command's."""
    entries: dict[str, Flag | Positional] = {}
    for node in _every_node(app):
        for form, entry in flag_table(node).items():
            entries.setdefault(form, entry)
    return entries


def _every_node(app: AppSpec, *, displayed: bool = False) -> list[Node]:
    """
    The app, then each group and each command, in the order declared, each group's own under it. With `displayed`,
    what kremy may name: a hidden group or command is left out, and so is everything under a hidden group.
    """
    nodes: list[Node] = [app]
    pending: list[CommandSpec | GroupSpec] = list(reversed(app.commands.values()))
    while pending:
        node = pending.pop()
        if displayed and not word_is_displayed(node):
            continue
        nodes.append(node)
        if isinstance(node, GroupSpec):
            pending.extend(reversed(node.commands.values()))
    return nodes


def glued_anywhere(app: AppSpec, word: str) -> Flag | Positional | None:
    """
    What a word glued to its number (`-d5`) names anywhere in the app, or `None`. Every place is asked, never one
    table of the app's names: one letter may be an int flag in one command and a text flag in another.
    """
    for node in _every_node(app):
        if (glued := find_glued_int_flag(word, flag_table(node))) is not None:
            return glued[0]
    return None


def owners_of(app: AppSpec, command: CommandSpec, word: str) -> tuple[str, ...]:
    """
    The groups and commands whose own flag a word names, when the command it was typed after has none of that name:
    `("deploy",)` for a group's flag, `("deploy run",)` for a command's. The app's are every command's, so never
    another's.
    """
    form = split_flag_word(word)[0]
    owners: list[str] = []
    #* Never a hidden group or command: the user typed the flag, not where it lives.
    for node in _every_node(app, displayed = True):
        if node is command or isinstance(node, AppSpec):
            continue
        own = _own_entries(node)
        table = {typed: entry for entry in own for typed in forms_of(entry)}
        if form in table or find_glued_int_flag(word, table) is not None:
            owners.append(" ".join(node.command_sequence))
    return tuple(dict.fromkeys(owners))


def _own_entries(node: CommandSpec | GroupSpec) -> list[Flag | Positional]:
    """
    What a group or a command declares itself, typed by name: a group's attributes; a command's keyword-only
    parameters, its positionals typed by name, and a command class's attributes.
    """
    from .._classes import is_command_class

    if isinstance(node, GroupSpec):
        return [flag for flag in node.flags if flag.of_class is node.target]
    inner = node.layers[-1].cls if node.layers else None
    own_class = inner if inner is not None and is_command_class(inner) else None
    return [
        *(positional for positional in node.positionals if positional.form),
        *(flag for flag in node.flags if flag.of_class is None or flag.of_class is own_class),
        ]


def help_path(app: AppSpec, words: list[str]) -> tuple[str, ...]:
    """
    How far the path goes on a line asking for help: every word that names the next group or command, flags (and
    their values) skipped, until a command is reached (`mycli deploy -h` is deploy's help). A word before the command
    that names nothing is refused as it is without `--help`: the help of something else is never shown for it.

    Args:
        app (AppSpec): The app.
        words (list[str]): The words before `--`.

    Raises:
        UsageProblem: `unknown_command` (its fix the closest) or `private_command`.
    """
    entries = every_entry(app)
    node: Node = app
    path: list[str] = []
    index = 0
    while index < len(words):
        word = words[index]
        index += 1
        if looks_like_flag(word):
            form, value = split_flag_word(word)
            if form in HELP or form == VERSION:
                continue                                    # the help or the version asked for: no flag to read past
            if glued_anywhere(app, word) is not None:
                continue                                    # -d5: a flag and its value in one word
            if value is None and switch_bundle(form, entries) is not None:
                continue                                    # -ql: switches, which take no word
            displayed = get_displayed_entries(entries)
            entry = entries.get(form) or (entries.get(close) if (close := closest_name(form, displayed)) else None)
            follows = value is None and index < len(words) and not looks_like_flag(words[index])
            if follows and (entry is None or (form not in entries and is_switch(entry))):
                #* A flag that is nobody's, or misspelled near a switch, before a word: that word may be its value
                #* or the path; which can't be known, so the help is of as far as the path is known (never a guess).
                break
            if follows and entry is not None and not is_switch(entry):
                index += 1                                  # its value
            continue
        if isinstance(node, CommandSpec):
            break
        found = node.commands.get(command_key(word))
        if found is None:
            if word in node.private:
                raise UsageProblem("private_command", word, node, at = index - 1)
            if (broken := broken_plugin(node, word)) is not None:
                raise UsageProblem("broken_plugin", word, node, fix = broken, at = index - 1)
            raise UsageProblem(
                kind = "unknown_command",
                word = word,
                spec = node,
                fix = closest_name(command_key(word), get_displayed_entries(node.commands)),
                at = index - 1,
                )
        path.append(command_key(word))
        node = found
    return tuple(path)
