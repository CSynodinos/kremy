"""
Your own types, read from the one word typed: `TextTransform[T]`, on enforced's `Transform[str, T]`.

A command line types text, so a type of the app's own is made from text only: `transform` takes the word as typed
(never coerced) and returns the value, or raises `ValueError` with the reason, which kremy rewords as it does any
value's.
`words` gives the help its wording, short and long, as kremy's own table gives `a duration (30s, 5m, 1h30m)`.
"""
from ._spec import KremyDefinitionError, describe_object
from typing import Any, ClassVar, Final
from enforced import Transform


__all__ = ["TextTransform", "words_of"]


class TextTransform[T](Transform[str, T]):
    """
    A type of the app's own, made from the word typed. The command is given the instance, and reads `.value`.

        >>> class KeyValueFlag(TextTransform[tuple[str, str]]):
        ...     words = ("key=value", "a KEY=VALUE pair")
        ...
        ...     @classmethod
        ...     def transform(cls, raw: str) -> tuple[str, str]:
        ...         key, sep, value = raw.partition("=")
        ...         if not sep or not key:
        ...             raise ValueError("write it as KEY=VALUE")
        ...         return key, value

    Attributes:
        words (tuple[str, str] | None): The help's wording: the usage line's, then the rows' (`("key=value", "a
            KEY=VALUE pair")`). Left out, the help names the class and what is typed (`KeyValueFlag[text]`).
    """
    __slots__ = ()
    words: ClassVar[tuple[str, str] | None] = None

    def __init_subclass__(cls, **keywords: Any) -> None:
        try:
            super().__init_subclass__(**keywords)
        except TypeError:
            if getattr(cls.transform, "__func__", None) is not _NO_TRANSFORM:
                raise
            raise KremyDefinitionError(
                f"{cls.__name__} has no transform, which makes it from the word typed: @classmethod def "
                "transform(cls, raw: str) -> ... (raise ValueError with the reason when the word is wrong)"
                ) from None
        words: object = vars(cls).get("words")
        if words is not None and not _two_words(words):
            raise KremyDefinitionError(
                f'{cls.__name__}.words is the help\'s wording, short and long: words = ("key=value", "a KEY=VALUE '
                'pair")'
                )
        return

    @classmethod
    def wrong_output(cls, raw: str, out: object, expected: str) -> BaseException:
        """enforced's hook for a `transform` that returned no `T`: the app's bug, refused at its class."""
        refusal = KremyDefinitionError(
            f"{cls.__name__}.transform returned {describe_object(out)}, and {cls.__name__} is a "
            f"TextTransform[{expected}]: make transform return its {expected}, or raise ValueError when the word is "
            "wrong"
            )
        refusal.about = cls
        return refusal


#* enforced's own `transform`: a subclass that keeps it has none.
_NO_TRANSFORM: Final[object] = getattr(Transform.__dict__["transform"], "__func__")


def _two_words(words: object) -> bool:
    """Whether `words` is the help's two wordings: a tuple of two texts, neither empty."""
    return isinstance(words, tuple) and len(words) == 2 and all(isinstance(word, str) and word for word in words)  # pyright: ignore[reportUnknownArgumentType, reportUnknownVariableType]


def words_of(cls: type) -> tuple[str, str] | None:
    """A `TextTransform`'s help wording (short, long), or `None` for any other class, or one that gives none."""
    return cls.words if issubclass(cls, TextTransform) else None
