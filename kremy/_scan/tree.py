"""
Where a name lives in a class app: every flag the app declares and whose it is, how far a path goes on a line asking
for help, and the plugin a line is about (a disabled one included).
"""
from .problems import UsageProblem
from .words import (
    HELP,
    VERSION,
    FlagTable,
    find_glued_int_flag,
    flag_table,
    is_switch,
    looks_like_flag,
    next_is_value,
    read_flag_word,
    split_flag_word,
    )
from .unknown_flag import closest_name
from .._spec import (
    AppSpec,
    CommandSpec,
    Entry,
    GroupSpec,
    Node,
    command_key,
    displayed_only,
    forms_of,
    is_displayed,
    )
from functools import cached_property


__all__ = [
    "AppEntries",
    "entries_at",
    "find_commands_with_flag",
    "find_glued_int_flag_in_app",
    "path_reached",
    "plugin_on_path",
    "unknown_command_problem",
    ]


def plugin_on_path(app: AppSpec, words: list[str]) -> str:
    """
    The plugin a line is about: the first command or group on its path when it is a plugin, a disabled one included,
    else empty. Words that name nothing are no plugin's (the line is refused when it is scanned).
    """
    if not app.plugins and not app.disabled_plugins:
        return ""
    try:
        path = path_reached(app, words[: words.index("--") if "--" in words else len(words)])
    except UsageProblem as problem:
        return problem.word if problem.kind == "disabled_plugin" else ""
    return path[0] if path and path[0] in app.plugins else ""


def unknown_command_problem(node: AppSpec | GroupSpec, word: str, word_index: int) -> UsageProblem:
    """
    The problem with a word of the path that names no command or group there: `private_command`, `disabled_plugin` (its
    reason the sentence that says why), or `unknown_command` (its fix the closest).
    """
    if word in node.private_methods:
        return UsageProblem("private_command", word, node, word_index = word_index)
    if sentence := _disabled_plugin_sentence(node, word):
        return UsageProblem("disabled_plugin", word, node, word_index = word_index, reason = sentence)
    close = closest_name(command_key(word), displayed_only(node.children))
    return UsageProblem("unknown_command", word, node, fix = (close,) if close else (), word_index = word_index)


def _disabled_plugin_sentence(node: AppSpec | GroupSpec, word: str) -> str:
    """
    The sentence for a word that names a disabled plugin (its label, and why), or empty when it names none: only the
    app has plugins, and a name is matched as a command's is (`my-cache` is `my_cache`): its command word, or its entry
    point's name.
    """
    key = command_key(word)
    plugins = node.disabled_plugins if isinstance(node, AppSpec) else ()
    disabled = next((each for each in plugins if key in (command_key(each.typed), command_key(each.name))), None)
    if disabled is None:
        return ""
    #* The reason's fix is the plugin author's; the user of the app can update or remove the plugin.
    distribution = disabled.distribution
    user = f". If it is not yours, update or uninstall {distribution}" if distribution else ""
    return f"{disabled.label} is disabled: {disabled.reason}" + ("" if "uninstall" in disabled.reason else user)


class AppEntries:
    """
    Everything a class app lets be typed by name anywhere, by form: the app's, every group's and every command's. One form
    may be a switch in one command and take a value in another, so there are two tables, which differ for such a form
    only: what the app reads never depends on the order its commands are declared in. Among several of one form and
    kind, one the app may name (not hidden).

    Made when first asked for: a line that is right seldom needs the whole tree.

    Attributes:
        valued (FlagTable): Each form as the entry that takes a value, where one does.
        switches (FlagTable): Each form as the switch, where one is.
    """
    def __init__(self, app: AppSpec) -> None:
        self._app = app
        return

    @property
    def valued(self) -> FlagTable:
        return self._tables[0]

    @property
    def switches(self) -> FlagTable:
        return self._tables[1]

    @cached_property
    def _tables(self) -> tuple[FlagTable, FlagTable]:
        valued: FlagTable = {}
        switches: FlagTable = {}
        for node in _every_node(self._app):
            for form, entry in flag_table(node).items():
                if (known := valued.get(form)) is None:
                    valued[form] = switches[form] = entry
                elif known is not entry:
                    valued[form] = min(known, entry, key = lambda one: (is_switch(one), not is_displayed(one)))
                    switches[form] = min(
                        switches[form], entry, key = lambda one: (not is_switch(one), not is_displayed(one)),
                        )
        return valued, switches


def entries_at(app_entries: AppEntries, node: Node, words: list[str], index: int) -> FlagTable:
    """
    What a flag word before the command is read by: when the next word names a command (or a group) where the line
    is, that word is the path, so a form that may be a switch is one; else it is the value of a form that may take one.

    Args:
        app_entries (AppEntries): Every flag of the app.
        node (Node): Where the path had got to.
        words (list[str]): The line.
        index (int): The place after the flag word.
    """
    return app_entries.switches if _names_a_command(node, words, index) else app_entries.valued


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
        if displayed and not is_displayed(node):
            continue
        nodes.append(node)
        if isinstance(node, GroupSpec):
            pending.extend(reversed(node.children.values()))
    return nodes


def find_glued_int_flag_in_app(app: AppSpec, word: str) -> Entry | None:
    """
    What a word glued to its number (`-d5`) names anywhere in the app, or `None`. Every place is asked, never one
    table of the app's names: one letter may be an int flag in one command and a text flag in another.
    """
    for node in _every_node(app):
        if (glued := find_glued_int_flag(word, flag_table(node))) is not None:
            return glued[0]
    return None


def find_commands_with_flag(app: AppSpec, command: CommandSpec, word: str) -> tuple[str, ...]:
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


def _own_entries(node: CommandSpec | GroupSpec) -> list[Entry]:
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
    app_entries: AppEntries,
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
        app_entries (AppEntries): Every flag of the app.
        node (Node): Where the path had got to.
        path (list[str]): The path read so far.
        words (list[str]): The line.
        index (int): The place after the word.
    """
    if VERSION not in app_entries.valued:
        return True
    if path:
        return path[0] in app.plugin_versions
    return bool(app.plugin_versions) and _names_a_command(node, words, index)


def path_reached(app: AppSpec, words: list[str]) -> tuple[str, ...]:
    """
    How far the path goes on a line asking for help: every word that names the next group or command, flags (and
    their values) skipped, until a command is reached (`mycli deploy -h` is deploy's help). A word before the command
    that names nothing is refused as it is without `--help`: the help of something else is never shown for it.

    Args:
        app (AppSpec): The app.
        words (list[str]): The words before `--`.

    Raises:
        UsageProblem: A word that names no command (`unknown_command_problem`).
    """
    app_entries = AppEntries(app)
    node: Node = app
    path: list[str] = []
    index = 0
    while index < len(words) and not isinstance(node, CommandSpec):
        word = words[index]
        index += 1
        if not looks_like_flag(word):
            child = node.children.get(command_key(word))
            if child is None:
                raise unknown_command_problem(node, word, index - 1)
            path.append(command_key(word))
            node = child
            continue
        form, value = split_flag_word(word)
        if form in HELP or (form == VERSION and _asks_kremy(app, app_entries, node, path, words, index)):
            continue                                        # the help or the version asked for: no flag to read past
        table = entries_at(app_entries, node, words, index)
        read = read_flag_word(word, table)
        if read is not None:
            index += read.takes_next_word and next_is_value(words, index)
        elif value is None and next_is_value(words, index) and find_glued_int_flag_in_app(app, word) is None:
            close = closest_name(form, displayed_only(table))
            if not close or is_switch(table[close]):
                #* A flag that is nobody's, or misspelled near a switch, before a word: that word may be its value
                #* or the path; which can't be known, so the help is of as far as the path is known (never a guess).
                break
            index += 1                                      # its value
    return tuple(path)
