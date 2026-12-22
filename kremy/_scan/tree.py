"""
Where a name lives in a class app: every flag the app declares and whose it is, how far a path goes on a line asking
for help, and the plugin a line is about (a disabled one included).
"""
from .problems import UsageProblem
from .words import (
    AppEntries,
    HELP,
    VERSION,
    find_glued_int_flag,
    flag_table,
    is_switch,
    looks_like_flag,
    split_flag_word,
    switch_bundle,
    )
from .unknown_flag import closest_name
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
    "entries_at",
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
    app has plugins, and a name is matched as a command's is (`my-cache` is `my_cache`): its command word, or its entry
    point's name.
    """
    if not isinstance(node, AppSpec):
        return None
    key = command_key(word)
    found = next(
        (
            plugin for plugin in node.disabled_plugins
            if key in (command_key(plugin.typed), command_key(plugin.name))
            ),
        None,
        )
    if found is None:
        return None
    #* The reason's fix is the plugin author's; the user of the app can update or remove the plugin.
    user = f". If it is not yours, update or uninstall {found.distribution}" if found.distribution else ""
    return f"{found.label} is disabled: {found.reason}" + ("" if "uninstall" in found.reason else user)


def every_entry(app: AppSpec) -> AppEntries:
    """
    Everything the app lets be typed by name anywhere: the app's, every group's and every command's. Among several
    of one form and kind, one the app may name (not hidden).
    """
    valued: dict[str, Flag | Positional] = {}
    switches: dict[str, Flag | Positional] = {}
    for node in _every_node(app):
        for form, entry in flag_table(node).items():
            if (known := valued.get(form)) is None:
                valued[form] = switches[form] = entry
            elif known is not entry:
                valued[form] = min(known, entry, key = lambda one: (is_switch(one), not word_is_displayed(one)))
                switches[form] = min(
                    switches[form], entry, key = lambda one: (not is_switch(one), not word_is_displayed(one)),
                    )
    return AppEntries(valued, switches)


def entries_at(entries: AppEntries, node: Node, words: list[str], index: int) -> dict[str, Flag | Positional]:
    """
    What a flag word before the command is read by: when the next word names a command (or a group) where the line
    is, that word is the path, so a form that may be a switch is one; else it is the value of a form that may take one.

    Args:
        entries (AppEntries): Every flag of the app (`every_entry`).
        node (Node): Where the path had got to.
        words (list[str]): The line.
        index (int): The place after the flag word.
    """
    return entries.switches if _names_a_command(node, words, index) else entries.valued


def _names_a_command(node: Node, words: list[str], index: int) -> bool:
    """Whether the word at `index` names a command or a group of the node."""
    return not isinstance(node, CommandSpec) and index < len(words) and command_key(words[index]) in node.children


def _every_node(app: AppSpec, *, displayed: bool = False) -> list[Node]:
    """
    The app, then each group and each command, in the order declared, each group's own under it. With `displayed`,
    what kremy may name: a hidden group or command is left out, and so is everything under a hidden group.
    """
    nodes: list[Node] = [app]
    pending: list[CommandSpec | GroupSpec] = list(reversed(app.children.values()))
    while pending:
        node = pending.pop()
        if displayed and not word_is_displayed(node):
            continue
        nodes.append(node)
        if isinstance(node, GroupSpec):
            pending.extend(reversed(node.children.values()))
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
            owners.append(" ".join(node.path))
    return tuple(dict.fromkeys(owners))


def _own_entries(node: CommandSpec | GroupSpec) -> list[Flag | Positional]:
    """
    What a group or a command declares itself, typed by name: a group's attributes; a command's keyword-only
    parameters and its positionals typed by name.
    """
    if isinstance(node, GroupSpec):
        return [flag for flag in node.flags if flag.layer_class is node.target]
    return [
        *(positional for positional in node.positionals if positional.form),
        *(flag for flag in node.flags if flag.layer_class is None),
        ]


def _asks_kremy(
    app: AppSpec,
    entries: AppEntries,
    node: Node,
    path: list[str],
    words: list[str],
    index: int,
    ) -> bool:
    """
    Whether a `--version` is kremy's own (the app's, or a plugin's), not a flag the app has of that name. With both (a
    command's flag, and a plugin with a version): a plugin's on the plugin's path, and before a command's name.

    Args:
        app (AppSpec): The app.
        entries (AppEntries): Every flag of the app (`every_entry`).
        node (Node): Where the path had got to.
        path (list[str]): The path read so far.
        words (list[str]): The line.
        index (int): The place after the word.
    """
    if VERSION not in entries.valued:
        return True
    if path:
        return path[0] in app.plugin_versions
    return bool(app.plugin_versions) and _names_a_command(node, words, index)


def help_path(app: AppSpec, words: list[str]) -> tuple[str, ...]:
    """
    How far the path goes on a line asking for help: every word that names the next group or command, flags (and
    their values) skipped, until a command is reached (`mycli deploy -h` is deploy's help). A word before the command
    that names nothing is refused as it is without `--help`: the help of something else is never shown for it.

    Args:
        app (AppSpec): The app.
        words (list[str]): The words before `--`.

    Raises:
        UsageProblem: `unknown_command` (its fix the closest), `private_command`, or `broken_plugin` (its fix the
            sentence that says why it is disabled).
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
            if form in HELP or (form == VERSION and _asks_kremy(app, entries, node, path, words, index)):
                continue                                    # the help or the version asked for: no flag to read past
            table = entries_at(entries, node, words, index)
            if glued_anywhere(app, word) is not None:
                continue                                    # -d5: a flag and its value in one word
            if value is None and switch_bundle(form, table) is not None:
                continue                                    # -ql: switches, which take no word
            displayed = get_displayed_entries(table)
            entry = table.get(form) or (table.get(close) if (close := closest_name(form, displayed)) else None)
            follows = value is None and index < len(words) and not looks_like_flag(words[index])
            if follows and (entry is None or (form not in table and is_switch(entry))):
                #* A flag that is nobody's, or misspelled near a switch, before a word: that word may be its value
                #* or the path; which can't be known, so the help is of as far as the path is known (never a guess).
                break
            if follows and entry is not None and not is_switch(entry):
                index += 1                                  # its value
            continue
        if isinstance(node, CommandSpec):
            break
        found = node.children.get(command_key(word))
        if found is None:
            if word in node.private_methods:
                raise UsageProblem("private_command", word, node, at = index - 1)
            if (broken := broken_plugin(node, word)) is not None:
                raise UsageProblem("broken_plugin", word, node, fix = broken, at = index - 1)
            raise UsageProblem(
                kind = "unknown_command",
                word = word,
                spec = node,
                fix = closest_name(command_key(word), get_displayed_entries(node.children)),
                at = index - 1,
                )
        path.append(command_key(word))
        node = found
    return tuple(path)
