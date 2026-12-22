"""
The rules a parameter must pass to be typed on a command line (`ParameterValidationPipeline`, run by
`check_parameter`): the first it breaks refuses the app, with the fix.
"""
from .layers import KremyDefinitionError
from .names import annotation_name, flag_form
from .kinds import (
    bracketed,
    dict_types,
    fixed_tuple,
    how_bool_appears,
    is_dict,
    is_mapping,
    is_plain_switch,
    is_repeated,
    reads_from_text,
    the_mapping,
    unreadable_type,
    )
from typing import Annotated, Final, Literal, TypeAliasType, get_args, get_origin
from enum import Enum
from enforced import validate
import inspect
import re


__all__ = [
    "check_parameter",
    "ParameterValidationPipeline",
    ]


def check_parameter(label: str, parameter: inspect.Parameter, annotation: object) -> None:
    """
    Refuse a parameter that the command line couldn't give, or could only give by guessing: each rule in turn.

    Args:
        label (str): How the command is named in the message (`greet`, `Deploy.run`).
        parameter (inspect.Parameter): From the signature (a class's flag as a keyword-only one).
        annotation (object): Its annotation, or `UNANNOTATED`.

    Raises:
        KremyDefinitionError: The first rule it breaks, with the fix.
    """
    ParameterValidationPipeline(label, parameter, annotation).run()
    return


_PRIVATE_NAME_REASON: Final = "and a private name is never read from the command line"


def _unreadable_enum_member(annotation: object) -> tuple[str, str, object] | None:
    """
    The first `Enum` member in an annotation whose value no text can be read as (a tuple, an object, `None`), as
    (the `Enum`'s name, the member's name, its value); `None` when every member can be typed. A member is read from
    the text of its value, whatever its type (`"1"` is `Level.ONE`).
    """
    if isinstance(annotation, TypeAliasType):
        return _unreadable_enum_member(annotation.__value__)
    origin = get_origin(annotation)
    if origin is Annotated:
        return _unreadable_enum_member(get_args(annotation)[0])
    if origin is not None:
        #* A union's members, a collection's items: the first unreadable one found, in the order written.
        return next(
            (found for member in get_args(annotation) if (found := _unreadable_enum_member(member)) is not None),
            None,
            )
    if isinstance(annotation, type) and issubclass(annotation, Enum):
        for member in annotation:
            value: object = member.value
            if not reads_from_text(type(value)):
                return annotation.__name__, member.name, member.value
    return None


class ParameterValidationPipeline:
    """
    The rules a parameter must pass to be typed on a command line, run in order by `run`: the first it breaks raises
    its `KremyDefinitionError`, with the fix.

    Args:
        label (str): How the command is named in a message (`greet`, `Deploy.run`).
        parameter (inspect.Parameter): From the signature (a class's flag as a keyword-only one).
        annotation (object): Its annotation, or `UNANNOTATED`.
    """

    @validate
    def __init__(self, label: str, parameter: inspect.Parameter, annotation: object) -> None:
        self.label = label
        self.parameter = parameter
        self.annotation = annotation
        return

    def run(self) -> None:
        """Each rule in turn; the first one the parameter breaks raises."""
        if self.parameter.kind is self.parameter.VAR_KEYWORD:
            raise KremyDefinitionError(
                f"{self.label}: **{self.parameter.name} can't be given on the command line: no "
                f"command line could name what "
                "it takes. Name each flag as a keyword-only parameter instead (after *)"
                )
        if self.parameter.name.startswith("_"):
            self._check_private()
            return
        self._refuse_double_underscore()
        self._refuse_fixed_tuple()
        self._refuse_help_form()
        self._refuse_unreadable_enum()
        if is_mapping(self.annotation):
            self._check_mapping()
        else:
            self._refuse_unreadable_type()
        self._refuse_unsupported_type()
        as_switch = is_plain_switch(self.parameter, self.annotation)
        if self.parameter.kind is not self.parameter.KEYWORD_ONLY and not as_switch:
            self._check_bool_positional()
        else:
            self._check_switch()
        return

    def _check_bool_positional(self) -> None:
        """
        `bool` in a positional: read from text where no switch could say it (an item of `*args`, a required one); never
        in a union, and never with a default before `/`, where it could only be a switch, which is given by name.
        """
        name = self.parameter.name
        variadic = self.parameter.kind is self.parameter.VAR_POSITIONAL
        shown = f"*{name}" if variadic else name
        appears = how_bool_appears(self.annotation)
        if appears == "union":
            raise KremyDefinitionError(
                f"{self.label}: {shown} mixes bool with other types, and each word is read as one "
                f"type. Write {shown}: bool"
                )
        if appears is not None and not variadic and self.parameter.default is not self.parameter.empty:
            raise KremyDefinitionError(
                f"{self.label}: {name} is a bool with a default before /, which can only be a switch, and a switch is "
                f"given by name. Move it after the /, or make it keyword-only: *, {name}: bool = False"
                )
        return

    def _check_switch(self) -> None:
        """A switch is exactly `bool`, defaults to `False`: typing it always sets True."""
        name = self.parameter.name
        match how_bool_appears(self.annotation):
            case "union":
                raise KremyDefinitionError(
                    f"{self.label}: {name} mixes bool with other types, and a switch has two states: typed or not. "
                    f"Write {name}: bool = False"
                    )
            case "annotated":
                raise KremyDefinitionError(
                    f"{self.label}: {name} wraps bool in Annotated, and only exactly bool makes a "
                    f"switch. Write {name}: bool = False"
                    )
            case "bool":
                if self.parameter.default is self.parameter.empty:
                    raise KremyDefinitionError(
                        f"{self.label}: {name} is a switch and has no default. Write {name}: bool = False"
                        )
                if self.parameter.default is not False:
                    must = (
                        f"{self.label}: {name} is a switch, and a switch's default must be False (typing it always "
                        "sets True)"
                        )
                    if self.parameter.default is True:
                        #* Changing a default would reverse every script that types the flag: the name says it.
                        opposite = name[3:] if name.startswith("no_") and len(name) > 3 else f"no_{name}"
                        raise KremyDefinitionError(f"{must}: {opposite}: bool = False")
                    raise KremyDefinitionError(f"{must}. Write {name}: bool = False")
            case None:
                pass                                            # no bool in it: a value flag
        return

    def _check_private(self) -> None:
        """A private parameter is never typed: keyword-only, with a default."""
        name = self.parameter.name
        if self.parameter.kind is self.parameter.KEYWORD_ONLY:
            if self.parameter.default is self.parameter.empty:
                raise KremyDefinitionError(
                    f"{self.label}: {name} has no default, {_PRIVATE_NAME_REASON}. Give it one: {name} = ..."
                    )
            return
        if self.parameter.kind is self.parameter.VAR_POSITIONAL:
            raise KremyDefinitionError(
                f"{self.label}: *{name} is private, {_PRIVATE_NAME_REASON}. Remove it, or name it "
                f"{name.lstrip('_') or 'args'}"
                )
        raise KremyDefinitionError(
            f"{self.label}: {name} is positional, {_PRIVATE_NAME_REASON}. Make it keyword-only (after "
            f"*): *, {name} = ..."
            )

    def _refuse_double_underscore(self) -> None:
        """`dry__run` would be typed `--dry--run`."""
        if "__" in self.parameter.name:
            single = re.sub(r"_{2,}", "_", self.parameter.name)
            raise KremyDefinitionError(
                f"{self.label}: {self.parameter.name} has a double underscore. Use one: {single}"
                )
        return

    def _refuse_fixed_tuple(self) -> None:
        """
        Each word is one value, and a repeated flag only gathers in order: nothing can say "these two words". A
        positional typed by place or by name takes it as one word in brackets (`[1,2]`), so it is no flag's problem.
        """
        kind = self.parameter.kind
        one_word = kind in (self.parameter.POSITIONAL_ONLY, self.parameter.POSITIONAL_OR_KEYWORD)
        if one_word and not is_plain_switch(self.parameter, self.annotation) and bracketed(self.annotation) is not None:
            return
        if fixed_tuple(self.annotation):
            raise KremyDefinitionError(
                f"{self.label}: {self.parameter.name} is a fixed-length tuple, and each word on the "
                f"command line is one value. Write "
                "tuple[T, ...] for several of one type, or one parameter per item"
                )
        return

    def _refuse_help_form(self) -> None:
        """Nothing typed by name may be `--help` or `-h`; before `/` or `*args`, `h` and `help` are typed by place."""
        kind = self.parameter.kind
        by_name = (self.parameter.KEYWORD_ONLY, self.parameter.POSITIONAL_OR_KEYWORD)
        if kind in by_name and (form := flag_form(self.parameter.name)) in ("--help", "-h", "--help-all"):
            #* A switch can't go before / (it is given by name): only a positional has the second way out.
            as_flag = kind is self.parameter.KEYWORD_ONLY or is_plain_switch(self.parameter, self.annotation)
            fix = "Rename it" if as_flag else "Rename it, or put it before / to type it by place only"
            raise KremyDefinitionError(
                f"{self.label}: {self.parameter.name} would be typed {form}, which kremy keeps for the help. {fix}"
                )
        return

    def _refuse_unreadable_enum(self) -> None:
        """An `Enum` member no command line can type: only its default could ever reach it."""
        if (unreadable := _unreadable_enum_member(self.annotation)) is not None:
            enum_name, member, value = unreadable
            raise KremyDefinitionError(
                f"{self.label}: {self.parameter.name} is a {enum_name}, whose member {member} has the "
                f"value {value!r}, which no "
                "command line can type. Give it a value of text or a number"
                )
        return

    def _refuse_unreadable_type(self) -> None:
        """A type no text makes: the app would build, then refuse every value typed."""
        if (unreadable := unreadable_type(self.annotation)) is not None:
            shown_type = annotation_name(unreadable)
            whole = "" if unreadable is self.annotation else f" (in {annotation_name(self.annotation)})"
            article = "an" if shown_type[:1].lower() in "aeiou" else "a"
            raise KremyDefinitionError(
                f"{self.label}: {self.parameter.name} is {article} {shown_type}{whole}, which no "
                f"command line can type: no text is "
                f"read as one. Make it a Transform[str, {shown_type}] that builds one from the text, or give it a type "
                "read from text (text, a number, a path, a date, a duration, an Enum, a Literal)"
                )
        return

    def _refuse_unsupported_type(self) -> None:
        """A type that can't work where the app runs (`kremy.models.Pipe` on Windows): refused with its own reason."""
        for cls in _classes_in(self.annotation):
            unsupported = getattr(cls, "__kremy_unsupported__", None)
            if unsupported is not None and (reason := unsupported()) is not None:
                raise KremyDefinitionError(
                    f"{self.label}: {self.parameter.name} is {_article(cls.__name__)} {cls.__name__}, {reason}"
                    )
        return

    def _check_mapping(self) -> None:
        """
        A mapping is read only as a `dict` flag, typed as KEY=VALUE pairs: its keys text, its values one type read from
        text each. Any other mapping (`Mapping`, `defaultdict`), and a `dict` that isn't a flag, are refused.
        """
        name = self.parameter.name
        mapping = the_mapping(self.annotation)
        if not is_dict(mapping):
            shown = annotation_name(mapping)
            raise KremyDefinitionError(
                f"{self.label}: {name} is {_article(shown)} {shown}, and only a dict is typed on a "
                f"command line, as KEY=VALUE "
                f"pairs. Write {name}: dict[str, str], after *"
                )
        if self.parameter.kind is not self.parameter.KEYWORD_ONLY:
            stars = "*" if self.parameter.kind is self.parameter.VAR_POSITIONAL else ""
            raise KremyDefinitionError(
                f"{self.label}: {stars}{name} is a dict, and only a flag is typed as KEY=VALUE pairs: "
                f"a positional is one word "
                f"each. Make it a flag: *, {name}: dict[str, str]"
                )
        key, value = dict_types(mapping)
        if key is not str:
            raise KremyDefinitionError(
                f"{self.label}: {name}'s keys are text, as typed on a command line. Write dict[str, "
                f"{annotation_name(value)}]"
                )
        if is_repeated(value) or is_mapping(value):
            items = [item for item in get_args(value) if item is not Ellipsis]
            suggested = annotation_name(items[-1]) if items and not is_mapping(value) else "str"
            raise KremyDefinitionError(
                f"{self.label}: {name}'s values are {annotation_name(value)}, and KEY=VALUE has one value per key. Use "
                f"dict[str, {suggested}]"
                )
        if (unreadable := unreadable_type(value)) is not None:
            shown = annotation_name(unreadable)
            raise KremyDefinitionError(
                f"{self.label}: {name}'s values are {_article(shown)} {shown}, which no command line "
                f"can type: no text is read "
                f"as one. Make it a Transform[str, {shown}] that builds one from the text, or give it a type read from "
                "text (text, a number, a path, a date, a duration, an Enum, a Literal)"
                )
        return


def _classes_in(annotation: object) -> list[type]:
    """Every class an annotation names: through `Annotated`, a type alias, a union and a generic's arguments."""
    if isinstance(annotation, TypeAliasType):
        return _classes_in(annotation.__value__)
    if isinstance(annotation, type) and get_origin(annotation) is None:
        return [annotation]
    origin = get_origin(annotation)
    if origin is Literal:
        return []
    arguments = get_args(annotation)[:1] if origin is Annotated else get_args(annotation)
    found = [origin] if isinstance(origin, type) else []
    return found + [cls for argument in arguments for cls in _classes_in(argument)]


def _article(shown: str) -> str:
    """`a` or `an` for a type's name."""
    return "an" if shown[:1].lower() in "aeiou" else "a"
