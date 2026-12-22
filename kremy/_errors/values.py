"""
A value problem worded, from what enforced refused: the type in the help's words (`--times: "two" is not an int`), a
required value missing, an item by its place, how a word typed by place came to fill its positional, the values of a
long choice closest to what was typed; a positional typed in brackets (`[a,b]`) whose word isn't, or has an empty
item, or too few or too many.
"""
from .displays import ErrorLine, RunContext
from .hidden_secrets import value_typed_shown
from .._values.bind import ValueProblem
from .._values.text_transform import Words
from .._spec import Positional, bracketed, dict_types, listed, without_trailing_underscore
from .._help import CHOICES_SHOWN, bracketed_wording, choice_values, cut_choices, named_aliases, type_wording
from .._scan import closest_values
from dataclasses import replace
from enum import EnumType
from types import UnionType
from typing import Annotated, Any, Final, Literal, TypeAliasType, Union, get_args, get_origin
import re


__all__ = [
    "value_problem_line",
    ]


def value_problem_line(problem: ValueProblem, ctx: RunContext) -> ErrorLine:
    """
    A value problem worded, by enforced's `type`, the type in the help's words: `--times: "two" is not an int`, an
    invalid value with enforced's reason, `--token is required`, an item by its place (`--tag (the second)`), any
    other kind enforced's message; a positional typed in brackets: a word not in them (`"a" is not a list`), an empty
    item, a fixed-length tuple's items too few or too many. A secret's text is never shown. No fix line: the value is
    the user's to choose (a word not in brackets has one, made for every such word at once: `bracketed_fix`).
    """
    spec = ctx.spec
    assert spec is not None, "a value problem comes from a command that was built"
    parameter = next(p for p in (*spec.positionals, *spec.flags) if p.name == problem.name)
    #* A word typed for a secret flag may have filled this positional: hidden, its reason and what is close to it left out.
    hidden = value_typed_shown(ctx, spec, problem.name, problem.item) if isinstance(parameter, Positional) else None
    if hidden is not None:
        problem = replace(problem, kind = "type" if problem.kind == "invalid" else problem.kind, text = None)
    head = problem.typed_as if problem.item is None else f"{problem.typed_as} ({_ordinal(problem.item)})"
    #* A secret's text is never shown (ValueProblem.text is None for one): "the value typed" stands for it.
    typed = "the value typed" if problem.text is None else f'"{problem.text}"'
    if hidden is not None:
        typed = f'"{hidden}"'
    marks: tuple[tuple[int, int, str], ...] = ()
    annotation = parameter.annotation
    if problem.key is not None:
        #* A dict's value problem names its key, and says what the value is: `--limit cpu: "x" is not an int`.
        head = f"{problem.typed_as} {problem.key}"
        annotation = dict_types(annotation)[1]
    if problem.kind == "invalid" and problem.text is None and _reason_quotes_it(problem, ctx):
        problem = replace(problem, kind = "type")       # a check's own reason that repeats the secret
    shape = bracketed(annotation) if isinstance(parameter, Positional) and not parameter.variadic else None
    if shape is not None and problem.item is not None and shape.items:
        #* An item is worded by its own type: a fixed-length tuple's by its place (`[int,text]`'s second is text).
        annotation = shape.items[min(problem.item, len(shape.items) - 1) if shape.fixed else 0]
    aliases = named_aliases(spec)
    expected = _expected(annotation, type_wording(annotation, aliases = aliases))
    match problem.kind:
        case "type":
            sentence = f"{head}: {typed} is not {expected}"
            if (reason := _refusal_of(annotation, problem.text)) is not None:
                sentence = f"{sentence}: {reason}"          # a checked path's own reason (`it is a folder`)
            elif meant := _meant_values(annotation, problem.text):
                sentence = f"{sentence}: did you mean {meant}?"
        case "invalid" if problem.reason.startswith("failed check ") and _has_words(annotation):
            #* A check's own source (`failed check x > 0`) is no reason for a user: the type's wording says it.
            sentence = f"{head}: {typed} is not {expected}"
        case "invalid":
            beginning = f"{head}: {typed} is not {expected}: "
            sentence = f"{beginning}{_reason_after_verdict(problem.reason)}"
            marks = _marks_of(annotation, problem.text, len(beginning))
        case "missing":
            sentence = f"{head} is required"
        case "brackets":
            sentence = f"{head}: {typed} is not a list: write it in brackets, items split by commas"
        case "empty":
            sentence = f"{head} is empty: write a value there, or remove its comma"
        case "count":
            typed_items = problem.typed_items or 0
            wanted = len(shape.items) if shape is not None else 0
            shown = bracketed_wording(annotation, aliases = aliases)
            sentence = (
                f"{head}: {typed} has {_items(typed_items)}, and it takes {_items(wanted)}: write it as {shown}"
                )
        case _:
            #* Any other kind enforced gives: its own words, so that nothing is lost.
            sentence = f"{head}: {problem.reason}"
    hint = _filled_hint(problem, ctx)
    return ErrorLine(f"{sentence} {hint}" if hint else sentence, marks = marks)


def _reason_quotes_it(problem: ValueProblem, ctx: RunContext) -> bool:
    """Whether a refusal's reason repeats what was typed for a secret (`s3cret is too short`, a `transform`'s own)."""
    scanned = ctx.scanned
    if scanned is None:
        return False
    typed = scanned.flags.get(problem.name)
    texts = [
        *([typed] if isinstance(typed, str) else typed.values() if isinstance(typed, dict) else ()),
        *(typed if isinstance(typed, list) else ()),
        *(texts[problem.name] for texts in (scanned.named_positionals, scanned.placed_positionals) if problem.name in texts),
        ]
    #* An item of `*args`, or of a word in brackets, alone too.
    words = [*texts, *(part.strip() for text in texts for part in text.strip("[]").split(",")), *scanned.positionals]
    return any(word and word in problem.reason for word in words)


def _meant_values(annotation: object, text: str | None) -> str:
    """
    The values of a long choice closest to the text typed (`region-05`, `region-04 or region-14`), at most three, for
    a sentence that lists the choice cut: what it left out may be what was meant. Empty for a choice shown whole,
    nothing close, or nothing typed (a secret).
    """
    values = choice_values(annotation)
    if text is None or len(values) <= CHOICES_SHOWN:
        return ""
    meant = closest_values(text, values, most = _MEANT_AT_MOST)
    return f"{', '.join(meant[:-1])} or {meant[-1]}" if len(meant) > 1 else "".join(meant)


#* How many of a long choice's values a sentence offers as meant.
_MEANT_AT_MOST: Final = 3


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


def _marks_of(annotation: object, text: str | None, offset: int) -> tuple[tuple[int, int, str], ...]:
    """
    The parts of a reason a type marks to be drawn in a style (`__kremy_marks__`: the type that words its own reason,
    asked again for the text typed), moved to where the reason starts in the sentence. None unless exactly one type in
    the annotation does, and something was typed.
    """
    if text is None:
        return ()
    found = _refusing_types(annotation, "__kremy_marks__")
    if len(found) != 1:
        return ()
    return tuple((start + offset, end + offset, style) for start, end, style in found[0].__kremy_marks__(text))


def _has_words(annotation: object) -> bool:
    """Whether an annotation is worded by a `Words` in its metadata (`kremy.models.PositiveInt`), through a union."""
    if get_origin(annotation) is Annotated:
        return any(isinstance(item, Words) for item in get_args(annotation)[1:])
    return any(_has_words(member) for member in get_args(annotation))


def _refusing_types(annotation: object, hook: str = "__kremy_refusal__") -> list[Any]:
    """The classes with a hook (`__kremy_refusal__`) in an annotation: through `Annotated`, a union and a collection's items."""
    if isinstance(annotation, type):
        return [annotation] if hasattr(annotation, hook) else []
    if get_origin(annotation) is Annotated:
        return _refusing_types(get_args(annotation)[0], hook)
    return [found for member in get_args(annotation) for found in _refusing_types(member, hook)]


def _reason_after_verdict(reason: str) -> str:
    """
    enforced's reason without a verdict of its own at its start (`not a duration: write it as "30s", ...` is `write it
    as "30s", ...`): kremy's sentence has said it already. A reason that is only a verdict is kept.
    """
    verdict, colon, rest = reason.partition(": ")
    if colon and rest and verdict.startswith(("not a ", "not an ")):
        return rest
    return reason


def _expected(annotation: object, wording: str) -> str:
    """
    What a value should have been, as the end of `... is not ...`: a choice's values alone, whatever name it has
    (`one of red | blue`, `auto` when there is one), a type worded by itself, or any other as `_as_a` says it.
    """
    if _has_words(annotation) or not _is_a_choice(annotation):
        return _as_a(wording)
    values = choice_values(annotation)
    return values[0] if len(values) == 1 else f"one of {cut_choices(values, join = ' | ')}"


def _is_a_choice(annotation: object) -> bool:
    """Whether every value an annotation takes is one of a choice's (`Literal["auto"] | int` isn't)."""
    if isinstance(annotation, TypeAliasType):
        return _is_a_choice(annotation.__value__)
    origin, arguments = get_origin(annotation), get_args(annotation)
    if origin is Annotated or origin in (list, set, frozenset, tuple):
        return _is_a_choice(arguments[0])
    if origin in (Union, UnionType):
        return all(_is_a_choice(member) for member in arguments if member is not type(None))
    return origin is Literal or isinstance(annotation, EnumType)


#* Said "a" though it starts with a vowel: U as "you" (`UUID`, `URL`, `User`), one, eu.
_SAID_WITH_A: Final = re.compile(r"U[A-Z]|[Uu](?:ser|se|uid|rl|ri|ni(?!n)|til)|[Oo]ne|[Ee]u")


def _as_a(wording: str) -> str:
    """
    A type's wording as the end of `... is not ...`: `one of casual | formal` for a choice, as it is where it has its
    article (`a port (1-65535)`), `text` bare, else with `a` or `an` (`an int`, `a PositiveInt[int]`).
    """
    if " | " in wording:
        return f"one of {wording}"
    if wording.startswith(("a ", "an ", "text ", "text,")) or wording in ("text", "secret text"):
        return wording
    an = wording[:1].lower() in "aeiou" and _SAID_WITH_A.match(wording) is None
    return f"{'an' if an else 'a'} {wording}"


def _items(count: int) -> str:
    """A number of items in words: `no item`, `1 item`, `3 items`."""
    if count == 0:
        return "no item"
    return f"{count} item" if count == 1 else f"{count} items"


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
