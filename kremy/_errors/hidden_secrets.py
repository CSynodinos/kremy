"""
A secret's value is never shown: where one was typed in a line, by its place, and that word written with `<secret>`
for it, in a sentence and in a fix line. A line is read here as leniently as it was typed: a value that may be a secret
(the word after a secret flag left empty, `--token:s3cret`, a passphrase not in quotes) is hidden rather than risked. So
is a word typed by place that its positional refuses, in a command that takes a secret.
"""
from .run_context import RunContext
from .._spec import (
    AppSpec,
    CommandSpec,
    Entry,
    Flag,
    GroupSpec,
    Node,
    Positional,
    command_key,
    flag_form,
    is_secret,
    without_trailing_underscore,
    )
from .._scan import UsageProblem, closest_name, flag_table, is_switch, looks_like_flag, split_flag_word
from .._scan.unknown_flag import read_unknown_flag
from .._scan.words import HELP, VERSION, read_flag_word
from .._values.bind import is_value_taken
from collections.abc import Iterable
from typing import NamedTuple
import re


__all__ = [
    "Placeholder",
    "problem_word_with_secret_hidden",
    "SECRET_PLACEHOLDER",
    "takes_a_secret",
    "typed_value_with_secret_hidden",
    "fix_with_secrets_hidden",
    "words_with_secrets_hidden",
    ]


class Placeholder(str):
    """
    A word of a fix line kremy wrote for the user to replace (`<name>`, `<eu|us>`), as the help writes one: never
    quoted for the shell, read as its first choice when the line is read again. Marked by its type, never its shape:
    a value the user typed as `<html>` is theirs, and quoted.
    """
    __slots__ = ()


#* A secret's value is never shown: where it was typed, a fix line has the placeholder the help writes for it.
SECRET_PLACEHOLDER = "<secret>"


def words_with_secrets_hidden(
    context: RunContext,
    node: Node,
    words: list[str],
    read_positionals: bool = True,
    ) -> list[str]:
    """
    The words of a line with each secret value it holds replaced by `<secret>`, found by its place (never by its text,
    which may also be a command's or another value's): a word that is one, or the value after a flag word's `=`, glued
    to its short form, or after a pair's key (`--password=<secret>`, `-p<secret>`, `db=<secret>`).

    Args:
        context (RunContext): The run: what the app takes a secret by, at every layer (`RunContext.secret_flags`).
        node (Node): What the line reaches (`node_reached`).
        words (list[str]): The line's words.
        read_positionals (bool): Whether a secret positional's place is read too: not in the line typed when there is a
            fix line (an unknown flag there may have taken the next word, so a place is a guess).
    """
    shown = list(words)
    for at, value in _secrets_in_line(context, node, words, read_positionals).items():
        shown[at] = _with_placeholder(words[at], value)
    if read_positionals and isinstance(node, CommandSpec) and takes_a_secret(node):
        placed = _read_for_secrets(context, node, words)
        for index, at in enumerate(placed.by_place[len(node.path):]):
            positional = _positional_in_place(node, placed, index)
            if positional is None or isinstance(shown[at], Placeholder):
                continue
            #* A word its positional refuses may be the secret, typed in the wrong place.
            if not is_value_taken(node, positional.name, words[at]):
                shown[at] = Placeholder(f"<{without_trailing_underscore(positional.name)}>")
    return shown


def takes_a_secret(node: Node) -> bool:
    """Whether a secret can be typed to a command, by place or by name, its app's and groups' flags included."""
    return any(is_secret(entry.annotation) for entry in (*node.positionals, *node.flags))


def _positional_in_place(node: Node, line: "_SecretsRead", index: int) -> Positional | None:
    """The positional the word typed by place at `index` fills (`*args` the rest); `None` past the last."""
    left = [positional for positional in node.positionals if positional.name not in line.named]
    if index < len(left):
        return left[index]
    return left[-1] if left and left[-1].variadic else None


def fix_with_secrets_hidden(context: RunContext, typed_node: Node, node: Node, words: list[str]) -> list[str] | None:
    """
    A fix line's words with each secret hidden, or `None` when the fix gives a secret typed to what takes none: a secret
    flag misspelled, read as the closest flag its command has (`--toen s3cret` as `--times s3cret`), would show it.

    Args:
        context (RunContext): The run, its line as typed.
        typed_node (Node): What the line typed reaches.
        node (Node): What the fix line reaches (`node_reached`).
        words (list[str]): The fix line's words.
    """
    shown = words_with_secrets_hidden(context, node, words)
    typed = list(context.argv)
    typed_shown = words_with_secrets_hidden(context, typed_node, typed, read_positionals = False)
    still_secret = list(_secrets_in_line(context, node, words, True).values())
    for secret in _secrets_in_line(context, typed_node, typed, False).values():
        #* The same text may also be a word that is no secret's (`ana --tokn ana`), or a command's the fix corrects.
        if secret not in still_secret and _times_in(secret, shown) > _times_in(secret, typed_shown):
            return None
    return shown


def _times_in(secret: str, words: list[str]) -> int:
    """How many words are a secret's text, or end in it after a flag's form (`--times=s3cret`, `-ns3cret`)."""
    return sum(
        word == secret or (word.startswith("-") and word.endswith(secret))
        for word in words if not isinstance(word, Placeholder)
        )


def problem_word_with_secret_hidden(problem: UsageProblem, context: RunContext, word_index: int) -> str:
    """
    A usage problem's word as its sentence shows it: as typed, or with the secret it holds hidden (`-qp<secret>`,
    `--token:<secret>`), the whole word when it was typed for a secret (`--key -s3cret`).

    Args:
        problem (UsageProblem): The problem.
        context (RunContext): The run.
        word_index (int): Where its word is in argv.
    """
    word = problem.word
    if not 0 <= word_index < len(context.argv) or context.argv[word_index] != word:
        return word                                     # nothing typed, or a flag's letter alone (`-q` of `-qx`)
    if problem.kind == "unknown_command" and problem.fix:
        return word                                     # a letter off a command's name: it was meant as that command
    value = _secrets_in_line(context, problem.node, list(context.argv), True).get(word_index, "")
    if not value or (value == word and looks_like_flag(word) and problem.kind not in _TOLD_BY_PLACE):
        return word                                     # another command's flag is told as itself
    return _with_placeholder(word, value)


#* The problems whose word is no flag of anything, though it may look like one (`-- -s3cret`).
_TOLD_BY_PLACE = ("unknown_flag", "too_many", "unknown_command")


def typed_value_with_secret_hidden(context: RunContext, node: Node, name: str, item: int | None) -> str | None:
    """
    The word typed by place for a positional whose value was refused, with the secret it holds hidden: a word typed
    for a secret flag may have filled it (`--token= s3cret`, `token=s3cret`). `None` when it holds none, or the
    positional was typed by name.

    Args:
        context (RunContext): The run, its scanner's record (`context.scanned`) included.
        node (Node): The command.
        name (str): The positional.
        item (int | None): For `*args`, which of its words.
    """
    scanned = context.scanned
    if scanned is None:
        return None
    slots = list(scanned.positionals_by_place)
    variadic = any(positional.name == name and positional.variadic for positional in node.positionals)
    if name not in slots and not variadic:
        return None
    index = len(slots) + (item or 0) if variadic else slots.index(name)
    line = _read_for_secrets(context, node, list(context.argv))
    placed = line.by_place[len(node.path):]
    if index >= len(placed):
        return None
    at = placed[index]
    value = line.secrets.get(at)
    return _with_placeholder(context.argv[at], value) if value else None


def _with_placeholder(word: str, secret: str) -> Placeholder:
    """A word holding a secret, written with `<secret>` for it: the word itself, or its end (`--password=<secret>`)."""
    return Placeholder(word[:-len(secret)] + SECRET_PLACEHOLDER if word != secret else SECRET_PLACEHOLDER)


class _SecretsRead(NamedTuple):
    """
    A line read for its secrets.

    Args:
        secrets (dict[int, str]): Each secret found by a name, by the place of its word: the word, or its end.
        by_place (list[int]): Where the words typed by place are, the command's own words (its path) first.
        named (set[str]): What was typed by name, with its value.
        after_secret (set[int]): The words a secret's value ends at: the word after one may be the rest of it.
        flag_words (list[tuple[int, int]]): The flag words the command hasn't: where each is, and how many words were
            typed by place before it.
        left_empty (set[int]): Those right after a secret flag left without its value.
    """
    secrets: dict[int, str]
    by_place: list[int]
    named: set[str]
    after_secret: set[int]
    flag_words: list[tuple[int, int]]
    left_empty: set[int]


def _secrets_in_line(context: RunContext, node: Node, words: list[str], read_positionals: bool) -> dict[int, str]:
    """
    The secret values of a line, by the place of the word that holds each (as the word, or at its end): those a name
    says (`_read_for_secrets`), and with `read_positionals`, those in a secret positional's place, a word too many after
    a secret (a passphrase not in quotes), and a flag word no flag has, typed where a secret goes. Never a placeholder:
    that is kremy's own word (`<password>`), where the user is still to type.
    """
    line = _read_for_secrets(context, node, words)
    secrets = dict(line.secrets)
    table = flag_table(node)
    path = len(node.path)
    placed = line.by_place[path:]
    left = [positional for positional in node.positionals if positional.name not in line.named]
    after_secret = set(line.after_secret)
    names = _long_names({**context.secret_flags, **table}, node.positionals)
    if read_positionals:
        for index, at in enumerate(placed):
            positional = _positional_in_place(node, line, index)
            if positional is not None and is_secret(positional.annotation) and words[at]:
                secrets.setdefault(at, words[at])
                after_secret.add(at)
            elif at - 1 in after_secret and not _is_a_command(node, words[at]):
                #* The rest of a passphrase not in quotes: a word that has a place is that place's, one too many is not
                #* shown. `--` between them changes nothing.
                after_secret.add(at)
                if positional is None and words[at]:
                    secrets.setdefault(at, words[at])
            if at + 1 < len(words) and words[at + 1] == "--" and at in after_secret:
                after_secret.add(at + 1)
    for at, before in line.flag_words:
        word = words[at]
        index = before - path
        positional = _positional_in_place(node, line, index) if index >= 0 else None
        named = _NAME.fullmatch(word.partition("=")[0]) is not None
        #* Typed where a secret goes: after a secret flag left empty, in a secret positional's place; and a word that is no
        #* name (`-s3cret`) anywhere before that place, or right after a secret (the rest of it).
        for_a_positional = read_positionals and positional is not None and is_secret(positional.annotation)
        if not named and read_positionals:
            still_to_come = any(is_secret(positional.annotation) for positional in left[max(index, 0):])
            rest_of_one = at - 1 in after_secret and not word.startswith("--")
            for_a_positional = for_a_positional or still_to_come or rest_of_one
        if at not in line.left_empty and not for_a_positional:
            continue
        mistake = read_unknown_flag(node, word, table)
        if mistake.kind == "unknown_flag":
            #* No flag of the app, nor near one: it is what the user typed for the secret. A flag, or a name a letter off
            #* one, is told as itself; so is any name with two dashes before a positional (`--colour red s3cret`).
            two_dashes = word.startswith("--") or len(word) == 2
            if not (named and (mistake.fix or (two_dashes and at not in line.left_empty))):
                #* The whole word, whatever letter of it is a flag's (`-hunter`), but what it names first (`--token:x`).
                if at not in secrets or _find_secret_after_flag_name(word, names) is None:
                    secrets[at] = word
        elif (value := mistake.typed_value) and (at in line.left_empty or index >= len(placed)):
            #* `--key -n5x`, with a flag -n: the secret may start with a flag's letter.
            if not word.endswith(f"={value}"):
                secrets.setdefault(at, value)
    return {at: value for at, value in secrets.items() if not isinstance(words[at], Placeholder)}


#* A flag's name as one is written: letters, with dashes between them. A secret typed for one seldom is.
_NAME = re.compile(r"-{1,2}[^\W\d_]+(?:[-_][^\W\d_]+)*[-_]?")
#* What a value is typed after, besides a space.
_SEPARATORS = ("=", ":")


def _read_for_secrets(context: RunContext, node: Node, words: list[str]) -> _SecretsRead:
    """
    A line read as the scanner reads it, for what its names say: the value after a secret flag's form (`--password x`,
    `--password=x`, `-p x`, `-px`, a bundle's last letter), the end of a word that starts with one (`--password:x`),
    and the word after a secret's name typed another way (`--password= x`, `password=x`, `password x`).
    """
    #* What the app takes a secret by at every layer, then the node's own: a flag the node hasn't is still a secret's.
    entries: dict[str, Entry] = {**context.secret_flags, **flag_table(node)}
    names = _long_names(entries, node.positionals)
    path = len(node.path)
    line = _SecretsRead(
        secrets = {},
        by_place = [],
        named = set(),
        after_secret = set(),
        flag_words = [],
        left_empty = set(),
        )
    awaited = False                                     # a secret's name was typed, and its value is still to come
    by_bare_name = False                                # ... by its name alone (`token`), which may be any other word
    position, after_dashes = 0, False
    while position < len(words):
        at, word = position, words[position]
        position += 1
        if word == "--" and not after_dashes:
            after_dashes = True                         # what follows is typed by place, a `--` among it too
            if at - 1 in line.after_secret:
                line.after_secret.add(at)
            continue
        if after_dashes or not looks_like_flag(word):
            line.by_place.append(at)
            if len(line.by_place) <= path or _is_a_command(node, word):
                awaited = False
                continue
            if word in _SEPARATORS and (awaited or at - 1 in line.after_secret):
                awaited, by_bare_name = True, False     # `--token = x`: spaces around it
            elif awaited:
                if word:
                    line.secrets[at] = word
                line.after_secret.add(at)
                awaited = False
            elif (value := _find_secret_after_bare_name(word, names)) is not None:
                awaited, by_bare_name = not value, not word.endswith(_SEPARATORS)
                if value:
                    line.secrets[at] = value
                    line.after_secret.add(at)
            continue
        if awaited and not by_bare_name:
            line.left_empty.add(at)                     # `--token= -s3cret`: the value the `=` left to come
        awaited = by_bare_name = False
        read = _flags_named_by_word(word, entries, names)
        if not _is_read_as_a_flag(word, entries):
            line.flag_words.append((at, len(line.by_place)))
        for entry, value, takes_next in read:
            secret = is_secret(entry.annotation)
            value_at = at
            if takes_next:
                #* As the scanner reads it: a word that looks like a flag (`--`, `-x`) is no value, and is read itself.
                if position >= len(words) or looks_like_flag(words[position]):
                    if secret and position < len(words):
                        line.left_empty.add(position)
                        if words[position] == "--":
                            line.after_secret.add(at)
                    continue
                value, value_at = words[position], position
                position += 1
            #* Typed by name only by its own form, with its value: a form misspelled (`--pasword x`) or without one
            #* (`--password` last) leaves a secret positional's word typed by place its secret, hidden rather than risked.
            if not (word.startswith("--") and split_flag_word(word)[0] not in entries):
                line.named.add(entry.name)
            if not secret or value is None:
                continue
            line.after_secret.add(value_at)
            pair = isinstance(entry, Flag) and entry.kind == "dict"
            #* A dict flag's secret is the value after the pair's key (`db=x` is `x`; `db=` holds none), the whole word
            #* when it has no `=` (the user's mistake: it may be the value).
            hidden = value.partition("=")[2] if pair and "=" in value else value
            awaited = hidden in ("", *_SEPARATORS) or (pair and ("=" not in value or isinstance(value, Placeholder)))
            if hidden and hidden not in _SEPARATORS:
                line.secrets[value_at] = hidden
    return line


def _is_read_as_a_flag(word: str, table: dict[str, Entry]) -> bool:
    """Whether a flag word is read as it is typed: a flag's form, the help, a bundle of switches, `-n5`."""
    return split_flag_word(word)[0] in (*HELP, VERSION) or read_flag_word(word, table) is not None


def _is_a_command(node: Node, word: str) -> bool:
    """Whether a word names a command of the app or the group a line stops at."""
    return isinstance(node, (AppSpec, GroupSpec)) and command_key(word) in node.children


def _long_names(
    entries: dict[str, Entry],
    positionals: Iterable[Positional],
    ) -> dict[str, Entry]:
    """What a word may start with the name of, by its form without the dashes (`token-file`), one typed by place too."""
    by_place = {flag_form(positional.name): positional for positional in positionals}
    return {_as_name(form[2:]): entry for form, entry in {**by_place, **entries}.items() if form.startswith("--")}


#* The dashes a text editor makes of two hyphens, and a Windows flag's slash: read as a flag's, `—token x`.
_OTHER_DASHES = "-\u2010\u2011\u2012\u2013\u2014\u2015\u2212/"


def _find_secret_after_bare_name(word: str, names: dict[str, Entry]) -> str | None:
    """
    The secret a word typed by place holds after the name of what takes it (`token=x`, `Token:x`, `—token=x`): empty for
    the name alone (`token`), whose value is the next word's, `None` for any other word.
    """
    bare = word.lstrip(_OTHER_DASHES)
    name = re.split("[=:]", bare, maxsplit = 1)[0]
    entry = names.get(_as_name(name))
    if entry is None or not is_secret(entry.annotation):
        return None
    return bare[len(name) + 1:]


def _as_name(text: str) -> str:
    """A name as a form writes it, whatever its case (`Dry_Run` is `dry-run`)."""
    return text.replace("_", "-").lower()


def _find_secret_after_flag_name(
    word: str,
    names: dict[str, Entry],
    ) -> tuple[Entry, str] | None:
    """
    The secret at the end of a flag word that names no flag, and what takes it: after a separator (`--token:x`, the name
    a letter off or not), or glued to the name (`--tokenx`). `None` when the word is another flag's name, or may be
    one: the name a letter longer (`--tokens`), or with a word after it (`--token-file`).
    """
    bare = word.lstrip("-")
    name = re.split(r"[^\w-]", bare, maxsplit = 1)[0]
    if len(name) < len(bare):
        named = _as_name(name)
        entry = names.get(named) or names.get(closest_name(named, list(names)))
        if entry is not None:
            return (entry, bare[len(name) + 1:]) if is_secret(entry.annotation) and len(name) + 1 < len(bare) else None
    starts = [known for known in names if len(known) > 1 and _as_name(bare[:len(known)]) == known]
    if not starts:
        return None
    if re.fullmatch(r"[^\W\d_]{0,2}([-_][^\W\d_]+)+", bare[len(max(starts, key = len)):]):
        #* `--tokens-fil`, for --tokens-file: a name a letter off another flag's is that flag's.
        closest = closest_name(_as_name(name), list(names))
        if closest and not is_secret(names[closest].annotation):
            return None
    longest = max(starts, key = len)
    entry, rest = names[longest], bare[len(longest):]
    if not is_secret(entry.annotation) or len(rest) < 2 or re.fullmatch(r"([-_][^\W\d_]+)+", rest):
        return None
    return entry, rest


def _flags_named_by_word(
    word: str,
    table: dict[str, Entry],
    names: dict[str, Entry],
    ) -> list[tuple[Entry, str | None, bool]]:
    """
    What a flag word names, each with its value: typed after `=` or glued to a short form (`-px`), or `None` and
    `True` when it is the next word's. A bundle of short forms (`-qp`) names each letter, past one it doesn't know (so a
    secret glued after it is still found: a value is hidden rather than risked); a long form it doesn't know: none.
    """
    form, value = split_flag_word(word)
    #* As the scanner reads it: a word with one dash too few for a long name is that flag (`-key` is `--key`).
    entry = table.get(form) or (table.get(f"-{form}") if not form.startswith("--") and len(form) > 2 else None)
    if entry is not None:
        return [(entry, value, value is None and not is_switch(entry))]
    if (ended := _find_secret_after_flag_name(word, names)) is not None:
        return [(*ended, False)]
    if word.startswith("--"):
        #* A long form it doesn't know (`--tokn`, `---token`): the flag the scanner would offer for it, if a secret's.
        near = _find_secret_flag_meant(form, table)
        if near is not None:
            return [(near, value, value is None)]
        #* `--p1234`, for the short -p: two dashes, and what follows the letter is no name.
        short = table.get(f"-{word[2:3]}")
        is_a_name = _NAME.fullmatch(word) is not None or closest_name(form, [*table]) != ""
        if short is not None and is_secret(short.annotation) and not is_a_name:
            return [(short, word[3:].removeprefix("="), False)]
        return []
    flags_named: list[tuple[Entry, str | None, bool]] = []
    unknown_letter = False
    for index, letter in enumerate(word[1:], start = 1):
        entry = table.get(f"-{letter}")
        if entry is None:
            unknown_letter = True                       # -xpVALUE: what follows may still hold a value
            continue
        if not is_switch(entry):
            #* Its value follows its letter, after `=` or glued (`-qp=x`, `-qpx`), as the scanner reads it; the next
            #* word only in a word the scanner reads as a bundle (past an unknown letter, `-quick` is no bundle).
            rest = word[index + 1:]
            glued = rest[1:] if rest.startswith("=") else rest
            if glued or not unknown_letter:
                flags_named.append((entry, glued or None, not rest))
            return flags_named
        flags_named.append((entry, None, False))
    return flags_named


def _find_secret_flag_meant(form: str, table: dict[str, Entry]) -> Entry | None:
    """
    The flag a long form no flag has is closest to, its dashes made two (`---token` is `--token`), when it is a secret
    flag: what the user meant to type a secret after. `None` when it is another flag, or none.
    """
    bare = "--" + form.lstrip("-")
    offered = bare if bare in table else closest_name(bare, [typed for typed in table if typed.startswith("--")])
    entry = table.get(offered) if offered else None
    return entry if entry is not None and is_secret(entry.annotation) else None
