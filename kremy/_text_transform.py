"""
Your own types, read from the one word typed: `TextTransform[T]`, on enforced's `Transform[str, T]`.

A command line types text, so a type of the app's own is made from text only: `parse` takes the word as typed (never
coerced) and returns the value, or raises `ValueError` with the reason, which kremy rewords as it does any value's.
`words` gives the help its wording, short and long, as kremy's own table gives `a duration (30s, 5m, 1h30m)`.
"""
from ._spec import KremyDefinitionError, annotation_name, describe_object
from typing import Any, ClassVar, Final, Self, TypeVar, cast
from enforced import Transform


__all__ = ["TextTransform", "words_of"]


class TextTransform[T](Transform[str, T]):
    """
    A type of the app's own, made from the word typed. The command is given the instance, and reads `.value`.

        >>> class KeyValue(TextTransform[tuple[str, str]]):
        ...     words = ("key=value", "a KEY=VALUE pair")
        ...
        ...     @classmethod
        ...     def parse(cls, text: str) -> tuple[str, str]:
        ...         key, sep, value = text.partition("=")
        ...         if not sep or not key:
        ...             raise ValueError("write it as KEY=VALUE")
        ...         return key, value

    Attributes:
        words (tuple[str, str] | None): The help's wording: the usage line's, then the rows' (`("key=value", "a
            KEY=VALUE pair")`). Left out, the help names the class and what is typed (`KeyValue[text]`).
    """
    __slots__ = ()
    words: ClassVar[tuple[str, str] | None] = None

    def __init_subclass__(cls, **keywords: Any) -> None:
        if "transform" in vars(cls):
            raise KremyDefinitionError(
                f"{cls.__name__} defines transform, and a TextTransform is made by parse: "
                "@classmethod def parse(cls, text: str) -> ..."
                )
        super().__init_subclass__(**keywords)
        words: object = vars(cls).get("words")
        if words is not None and not _two_words(words):
            raise KremyDefinitionError(
                f'{cls.__name__}.words is the help\'s wording, short and long: words = ("key=value", "a KEY=VALUE '
                'pair")'
                )
        if isinstance(cls.__output_type__, TypeVar):
            return                                      # still generic: a base for other types
        if getattr(cls.parse, "__func__", None) is _NO_PARSE:
            raise KremyDefinitionError(
                f"{cls.__name__} has no parse, which makes it from the word typed: @classmethod def parse(cls, text: "
                "str) -> ... (raise ValueError with the reason when the word is wrong)"
                )
        return

    @classmethod
    def transform(cls, raw: str) -> T:
        """enforced's hook: the word typed, through `parse` (already parsed when `__enforced_build__` calls it)."""
        return cast(T, raw.value) if isinstance(raw, _Parsed) else cls.parse(raw)

    @classmethod
    def __enforced_build__(cls, raw: Any) -> Self:
        """
        enforced's hook, which checks what `transform` returns against `T`. `parse` runs first, so a refusal of
        that check is `parse`'s bug, worded for `parse` (enforced's own message names `transform`, never written here).
        """
        parsed = cls.parse(raw)                         # its ValueError: the word refused, as any value's
        try:
            return super().__enforced_build__(_Parsed(parsed))
        except TypeError:
            output = annotation_name(cls.__output_type__)
            refusal = KremyDefinitionError(
                f"{cls.__name__}.parse returned {describe_object(parsed)}, and {cls.__name__} is a "
                f"TextTransform[{output}]: make parse return its {output}, or raise ValueError when the word is wrong"
                )
            refusal.about = cls
            raise refusal from None

    @classmethod
    def parse(cls, text: str) -> T:
        """The value made from the word typed; raise `ValueError` with the reason when it is wrong."""
        raise NotImplementedError


class _Parsed:
    """What `parse` made, through `transform` to enforced's check, with nothing left to raise on the way."""
    __slots__ = ("value",)

    def __init__(self, value: object, /) -> None:
        self.value = value


#* The base's own parse: a subclass that keeps it has none.
_NO_PARSE: Final = getattr(TextTransform.parse, "__func__")


def _two_words(words: object, /) -> bool:
    """Whether `words` is the help's two wordings: a tuple of two texts, neither empty."""
    return isinstance(words, tuple) and len(words) == 2 and all(isinstance(word, str) and word for word in words)  # pyright: ignore[reportUnknownArgumentType, reportUnknownVariableType]


def words_of(cls: type, /) -> tuple[str, str] | None:
    """A `TextTransform`'s help wording (short, long), or `None` for any other class, or one that gives none."""
    return cls.words if issubclass(cls, TextTransform) else None
