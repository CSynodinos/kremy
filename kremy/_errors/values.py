"""
A value problem worded, from what enforced refused: the type in the help's words (`--times: "two" is not an int`), a
required value missing, an item by its place, how a word typed by place came to fill its positional.
"""
from .displays import ErrorLine, RunContext
from .._values.bind import ValueProblem
from .._values.text_transform import Words
from .._spec import dict_types, listed, without_trailing_underscore
from .._help import named_aliases, type_wording
from typing import Annotated, Any, Final, get_args, get_origin


__all__ = [
    "value_problem_line",
    ]


def value_problem_line(problem: ValueProblem, ctx: RunContext) -> ErrorLine:
    """
    A value problem worded, by enforced's `type`, the type in the help's words: `--times: "two" is not an int`, an
    invalid value with enforced's reason, `--token is required`, an item by its place (`--tag (the second)`), any
    other kind enforced's message. A secret's text is never shown. No fix line: the value is the user's to choose.
    """
    spec = ctx.spec
    assert spec is not None, "a value problem comes from a command that was built"
    parameter = next(p for p in (*spec.positionals, *spec.flags) if p.name == problem.name)
    head = problem.typed_as if problem.item is None else f"{problem.typed_as} ({_ordinal(problem.item)})"
    #* A secret's text is never shown (ValueProblem.text is None for one): "the value typed" stands for it.
    typed = "the value typed" if problem.text is None else f'"{problem.text}"'
    annotation = parameter.annotation
    if problem.key is not None:
        #* A dict's value problem names its key, and says what the value is: `--limit cpu: "x" is not an int`.
        head = f"{problem.typed_as} {problem.key}"
        annotation = dict_types(annotation)[1]
    wording = type_wording(annotation, aliases = named_aliases(spec))
    match problem.kind:
        case "type":
            sentence = f"{head}: {typed} is not {_as_a(wording)}"
            if (reason := _refusal_of(annotation, problem.text)) is not None:
                sentence = f"{sentence}: {reason}"          # a checked path's own reason (`it is a folder`)
        case "invalid" if problem.reason.startswith("failed check ") and _has_words(annotation):
            #* A check's own source (`failed check x > 0`) is no reason for a user: the type's wording says it.
            sentence = f"{head}: {typed} is not {_as_a(wording)}"
        case "invalid":
            sentence = f"{head}: {typed} is not {_as_a(wording)}: {_reason_after_verdict(problem.reason)}"
        case "missing":
            sentence = f"{head} is required"
        case _:
            #* Any other kind enforced gives: its own words, so that nothing is lost.
            sentence = f"{head}: {problem.reason}"
    hint = _filled_hint(problem, ctx)
    return ErrorLine(f"{sentence} {hint}" if hint else sentence)


def _refusal_of(annotation: object, text: str | None) -> str | None:
    """
    The reason a type that checks what it is made of refused the text (`kremy.models`' paths: `it is a folder`), read
    by asking it again: enforced reports only that the text made none. `None` when no such type is in the annotation,
    or more than one is (which refused is unknown), or nothing was typed.
    """
    if text is None:
        return None
    found = _refusing_types(annotation)
    if len(found) != 1:
        return None
    return found[0].__kremy_refusal__(text)


def _has_words(annotation: object) -> bool:
    """Whether an annotation is worded by a `Words` in its metadata (`kremy.models.PositiveInt`), through a union."""
    if get_origin(annotation) is Annotated:
        return any(isinstance(item, Words) for item in get_args(annotation)[1:])
    return any(_has_words(member) for member in get_args(annotation))


def _refusing_types(annotation: object) -> list[Any]:
    """The classes with a `__kremy_refusal__` in an annotation: through `Annotated`, a union and a collection's items."""
    if isinstance(annotation, type):
        return [annotation] if hasattr(annotation, "__kremy_refusal__") else []
    if get_origin(annotation) is Annotated:
        return _refusing_types(get_args(annotation)[0])
    return [found for member in get_args(annotation) for found in _refusing_types(member)]


def _reason_after_verdict(reason: str) -> str:
    """
    enforced's reason without a verdict of its own at its start (`not a duration: write it as "30s", ...` is `write it
    as "30s", ...`): kremy's sentence has said it already. A reason that is only a verdict is kept.
    """
    verdict, colon, rest = reason.partition(": ")
    if colon and rest and verdict.startswith(("not a ", "not an ")):
        return rest
    return reason


def _as_a(wording: str) -> str:
    """
    A type's wording as the end of `... is not ...`: `one of casual | formal` for a choice, as it is where it has its
    article (`a port (1-65535)`), `text` bare, else with `a` or `an` (`an int`, `a PositiveInt[int]`).
    """
    if " | " in wording:
        return f"one of {wording}"
    if wording.startswith(("a ", "an ", "text ", "text,")) or wording in ("text", "secret text"):
        return wording
    return f"{'an' if wording[:1].lower() in 'aeiou' else 'a'} {wording}"


def _ordinal(index: int) -> str:
    """An item's place in words: `the first`, `the second`, ..., `the 21st` past twenty (0 for the first)."""
    if index < len(_ORDINALS):
        return f"the {_ORDINALS[index]}"
    number = index + 1
    suffix = "th" if 10 <= number % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(number % 10, "th")
    return f"the {number}{suffix}"


_ORDINALS: Final = (
    "first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth", "eleventh",
    "twelfth", "thirteenth", "fourteenth", "fifteenth", "sixteenth", "seventeenth", "eighteenth", "nineteenth",
    "twentieth",
    )


def _filled_hint(problem: ValueProblem, context: RunContext) -> str:
    """
    How a word typed by place came to fill a positional, when a positional before it was typed by name: `(Ana was
    typed by place, and filled <times> because --name was given by name)`. Made from the scanner's record alone,
    never worked out again. Empty when no positional before it was named, or it was itself named.
    """
    spec, scanned = context.spec, context.scanned
    if spec is None or scanned is None or problem.name not in scanned.placed_positionals:
        return ""
    order = [p.name for p in spec.positionals]
    before = set(order[:order.index(problem.name)])
    #* The positionals before it typed by name, in the order they were typed: each took a slot the words skip.
    named = [p.form for name in scanned.named_positionals if name in before for p in spec.positionals if p.name == name]
    if not named:
        return ""
    word = scanned.placed_positionals[problem.name]
    typed = "it" if problem.text is None else word
    names = listed(named)
    verb = "was" if len(named) == 1 else "were"
    shown = without_trailing_underscore(problem.name)
    return f"({typed} was typed by place, and filled <{shown}> because {names} {verb} given by name)"
