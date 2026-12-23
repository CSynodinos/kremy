"""
Names as they are typed and as messages say them: a flag's form (`--dry-run`, `-n`), a command's key, every form of
a flag (no two typed alike), an annotation, a function or an object as a refusal names it, a list of names.
"""
from .annotations import is_secret
from .model import Entry, KremyDefinitionError
from typing import cast, get_origin
from collections.abc import Callable, Iterable


__all__ = [
    "annotation_name",
    "check_typed_once",
    "clash_wording",
    "command_key",
    "describe_object",
    "flag_form",
    "forms_of",
    "function_label",
    "joined_with_and",
    "value_as_code",
    "without_trailing_underscore",
    ]


def without_trailing_underscore(name: str) -> str:
    """
    A name as it is typed and shown: one trailing `_` dropped (`from_` is `from`), PEP 8's way around a keyword that
    nobody types.
    """
    return name[:-1] if name.endswith("_") and len(name) > 1 else name


def forms_of(entry: Entry) -> tuple[str, ...]:
    """Every way a flag, or a positional typed by name, is typed: its form, then its short one (`--verbose`, `-v`)."""
    if not entry.form:
        return ()
    #* A one-letter name given its own letter as its short name (`n` with short "n") is typed one way, not two.
    return (entry.form, f"-{entry.short}") if entry.short and f"-{entry.short}" != entry.form else (entry.form,)


def joined_with_and(names: list[str]) -> str:
    """Names read as a list: `a and b`, `a, b and c`."""
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def clash_wording(forms: Iterable[tuple[str, str]], wording: Callable[[str, list[str]], str]) -> str:
    """
    What is wrong with forms typed for more than one thing, all of them at once, and the fix; empty when none is.

    Args:
        forms (Iterable[tuple[str, str]]): Each form (`--type`, `-n`) with what it is typed for.
        wording (Callable[[str, list[str]], str]): Says one clash, from the form and all it is typed for.
    """
    typed_for: dict[str, list[str]] = {}
    for form, name in forms:
        typed_for.setdefault(form, []).append(name)
    clashes = [(form, names) for form, names in typed_for.items() if len(names) > 1]
    if not clashes:
        return ""
    pair = len(clashes) == 1 and len(clashes[0][1]) == 2
    fix = "Rename one of them" if pair else "Rename them, so each form is typed once"
    return f"{'; '.join(wording(form, names) for form, names in clashes)}. {fix}"


def check_typed_once(label: str, entries: Iterable[Entry]) -> None:
    """
    Refuse names that would be typed the same: every form (`--type`, `-n`) shared by two or more, all of them at once.

    Args:
        label (str): What the message starts with (a function's or a class's name).
        entries (Iterable[Entry]): What is typed by name.

    Raises:
        KremyDefinitionError: Every clash, each with all the names that share its form, and the fix.
    """
    clash = clash_wording(
        ((form, entry.name) for entry in entries for form in forms_of(entry)),
        lambda form, names: f"{joined_with_and(names)} would {'both' if len(names) == 2 else 'all'} be typed {form}",
        )
    if clash:
        raise KremyDefinitionError(f"{label}: {clash}")
    return


def flag_form(name: str) -> str:
    """
    How a flag's name is typed: one dash for one letter, two for a word, `_` as `-`, one trailing `_` dropped.

    Args:
        name (str): The Python name (`dry_run`, `n`, `from_`).

    Returns:
        str: `--dry-run`, `-n`, `--from`.
    """
    name = without_trailing_underscore(name)
    formatted_name = name.replace("_", "-")
    return f"-{formatted_name}" if len(name) == 1 else f"--{formatted_name}"


def command_key(name: str) -> str:
    """
    A command's name as the scanner looks it up, by the flags' rules: one trailing `_` dropped, `_` read as `-`
    (`deploy_all` and `deploy-all` are one command).
    """
    return without_trailing_underscore(name).replace("_", "-")


def annotation_name(annotation: object) -> str:
    """An annotation as a refusal names it, as it is written: `Pos`, `dict[str, str]`, never with `typing.`."""
    if isinstance(annotation, type) and get_origin(annotation) is None:
        return annotation.__name__
    return str(annotation).replace("typing.", "")


def value_as_code(value: object, annotation: object = None) -> str:
    """
    A value as a line of code writes it (`3`, `'eu'`, `[1, 2]`), or `...` when only its `repr` could say it (an object's
    holds an address, so a message could not be asserted whole), or when its annotation makes it a secret.
    """
    if is_secret(annotation):
        return "..."
    if value is None or type(value) in (str, bytes, int, float, bool):
        return repr(value)
    if isinstance(value, (list, tuple, dict)) and type(cast(object, value)) in (list, tuple, dict):
        whole = cast("list[object] | tuple[object, ...] | dict[object, object]", value)
        items = [*whole.keys(), *whole.values()] if isinstance(whole, dict) else whole
        return "..." if any(value_as_code(item) == "..." for item in items) else repr(whole)
    return "..."


def function_label(fn: Callable[..., object]) -> str:
    """How a command is named in a message: `greet`, `Deploy.run`; never the `<locals>` of where it was defined."""
    qualname: str = getattr(fn, "__qualname__", getattr(fn, "__name__", "?"))
    return qualname.rsplit("<locals>.", 1)[-1]


def describe_object(obj: object) -> str:
    """
    An object as a message names it, never by its `repr` (which holds an address, so a message could not be asserted
    whole): `the class Deploy`, `an object of type int`.
    """
    if isinstance(obj, type):
        return f"the class {obj.__name__}"
    return f"an object of type {type(obj).__name__}"
