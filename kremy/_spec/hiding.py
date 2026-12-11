"""
What is hidden: kept out of everything kremy shows or offers (the help, the usage lines, a "did you mean"), and still
typed. `hide` marks a group or a command, `hide_flags` the flags of what it decorates; the marks are read here when the
app is built, and `is_offered` is the one predicate every display and suggestion asks.
"""
from .layers import REQUIRED, CommandSpec, Flag, GroupSpec, KremyDefinitionError, Positional
from collections.abc import Mapping
from dataclasses import replace
from typing import Final, TypeVar


__all__ = [
    "hide_and_hide_flags_conflict_check",
    "HIDE_FLAGS_MARK",
    "HIDE_MARK",
    "hidden_flag_names",
    "is_hidden",
    "word_is_displayed",
    "mark_hidden",
    "mark_hidden_flags",
    "get_displayed_entries",
    "with_hidden_flags",
    ]


#* Where the decorators leave their marks, on the class or function itself (never inherited: a subclass of a hidden
#* group is its own group).
HIDE_MARK: Final = "__kremy_hide__"
HIDE_FLAGS_MARK: Final = "__kremy_hide_flags__"

T = TypeVar("T")


def word_is_displayed(entry: Flag | Positional | CommandSpec | GroupSpec) -> bool:
    """
    Whether kremy shows or suggests an entry: every flag, positional, command and group but a hidden one. Anything
    kremy lists, words or suggests asks this, never `hidden` itself.
    """
    return not isinstance(entry, Positional) and not entry.hidden


def get_displayed_entries(entries: Mapping[str, T]) -> dict[str, T]:
    """The entries of a flag table or a node's commands that `word_is_displayed`, in their order."""
    return {
        name: entry for name, entry in entries.items()
        if not isinstance(entry, Flag | CommandSpec | GroupSpec) or word_is_displayed(entry)
        }


def is_hidden(target: object) -> bool:
    """Whether a class or function was marked by `hide`: on itself, not on a base."""
    return bool(vars(target).get(HIDE_MARK, False))


def mark_hidden(target: T) -> T:
    """Mark a class or function as hidden."""
    setattr(target, HIDE_MARK, True)
    return target


def mark_hidden_flags(target: T, names: tuple[str, ...]) -> T:
    """Add names to the flags a class or function hides, each once, in the order given."""
    given = tuple(vars(target).get(HIDE_FLAGS_MARK, ()))
    setattr(target, HIDE_FLAGS_MARK, (*given, *(name for name in names if name not in given)))
    return target


def hidden_flag_names(target: object) -> tuple[str, ...]:
    """The names of the flags a class (its bases' too: a mixin hides its own) or a function hides, each once."""
    classes = reversed(target.__mro__) if isinstance(target, type) else (target,)
    found: dict[str, None] = {}
    for holder in classes:
        found.update(dict.fromkeys(vars(holder).get(HIDE_FLAGS_MARK, ())))
    return tuple(found)


def hide_and_hide_flags_conflict_check(target: object, label: str) -> None:
    """
    Refuse a class or function marked hidden that also hides flags: a hidden group or command is never listed, so
    neither are its flags.

    Raises:
        KremyDefinitionError: Both marks on the target.
    """
    if is_hidden(target) and hidden_flag_names(target):
        raise KremyDefinitionError(
            f"{label} is hidden, so its flags are never listed: remove @hide_flags, or remove @hide to keep it "
            "visible and hide only some flags"
            )
    return


def with_hidden_flags(
    flags: tuple[Flag, ...],
    positionals: tuple[Positional, ...],
    names: tuple[str, ...],
    *,
    label: str,
    ) -> tuple[Flag, ...]:
    """
    The flags with the named ones hidden.

    Args:
        flags (tuple[Flag, ...]): What the decorated class or function declares.
        positionals (tuple[Positional, ...]): Its positionals, which can't be hidden.
        names (tuple[str, ...]): What `hide_flags` named, as the Python names.
        label (str): What a message calls the decorated thing (`Deploy`, `Deploy.run`).

    Raises:
        KremyDefinitionError: A name that is no flag of it, a positional's, or a flag with no default.
    """
    by_name = {flag.name: flag for flag in flags}
    for name in names:
        if name in by_name:
            if by_name[name].default is REQUIRED:
                raise KremyDefinitionError(
                    f"{label}: hide_flags names {name}, which has no default. A hidden flag is never listed, so no "
                    "usage line would say it is required: give it a default, or remove it from hide_flags"
                    )
            continue
        if any(positional.name == name for positional in positionals):
            raise KremyDefinitionError(
                f"{label}: hide_flags names {name}, which is a positional argument, and only flags can be hidden. "
                f"Make it keyword-only (after *), or remove it from hide_flags"
                )
        known = ", ".join(by_name) if by_name else "none"
        raise KremyDefinitionError(
            f"{label}: hide_flags names {name}, which is no flag of {label} (its flags: {known}). Fix the name, or "
            "remove it"
            )
    return tuple(replace(flag, hidden = True) if flag.name in names else flag for flag in flags)
