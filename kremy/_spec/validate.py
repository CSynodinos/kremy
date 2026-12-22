"""
The rules a parameter must pass to be typed on a command line (`ParameterValidationPipeline`, run by
`check_parameter`): the first it breaks refuses the app, with the fix.
"""
from .model import KremyDefinitionError
from .names import annotation_name, flag_form
from .annotations import (
    classes_in,
    is_mapping,
    is_type_model,
    literal_values,
    recursive_alias,
    union_members,
    unwrapped,
    )
from .annotation_kinds import (
    bracket_shape,
    dict_types,
    fixed_tuple,
    how_bool_appears,
    is_dict,
    is_plain_switch,
    nested_collection,
    reads_from_text,
    typemodel_base,
    unreadable_type,
    )
from typing import Any, Final, cast, get_args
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
    for cls in classes_in(annotation):
        if issubclass(cls, Enum):
            for member in cls:
                value: object = member.value
                if not reads_from_text(type(value)):
                    return cls.__name__, member.name, member.value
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
                f"{self.label}: **{self.parameter.name} can't be typed on the command line: no "
                f"command line could name what "
                "it takes. Name each flag as a keyword-only parameter instead (after *)"
                )
        if self.parameter.name.startswith("_"):
            self._check_private()
            return
        self._refuse_double_underscore()
        self._refuse_recursive_alias()
        self._refuse_fixed_tuple()
        self._refuse_help_form()
        self._refuse_unreadable_enum()
        if is_mapping(self.annotation):
            self._check_mapping()
        else:
            self._refuse_nested_collection()
            self._refuse_unreadable_literal()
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
                f"typed by name. Move it after the /, or make it keyword-only: *, {name}: bool = False"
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
        plain_switch = is_plain_switch(self.parameter, self.annotation)
        if one_word and not plain_switch and bracket_shape(self.annotation) is not None:
            return
        if fixed_tuple(self.annotation):
            raise KremyDefinitionError(
                f"{self.label}: {self.parameter.name} is a fixed-length tuple, and each word on the "
                f"command line is one value. Write "
                "tuple[T, ...] for several of one type, or one parameter per item"
                )
        return

    def _refuse_recursive_alias(self) -> None:
        """A type that names itself (`type Tree = list[Tree] | str`) nests with no end, and a word is one value."""
        if (alias := recursive_alias(self.annotation)) is not None:
            variadic = self.parameter.kind is self.parameter.VAR_POSITIONAL
            taken = f"list[{alias}]" if variadic else alias
            raise KremyDefinitionError(
                f"{self.label}: {self.parameter.name} is {_article(alias)} {alias}, a type that names itself, and each "
                f"word on the command line is one value. Take it as JSON: {self.parameter.name}: JsonIn[{taken}]"
                )
        return

    def _refuse_nested_collection(self) -> None:
        """A collection where one value is typed (an item of a list, of `*args`): the app would refuse every one."""
        name = self.parameter.name
        variadic = self.parameter.kind is self.parameter.VAR_POSITIONAL
        nested = nested_collection(self.annotation, item = variadic)
        if nested is None:
            return
        shown = annotation_name(nested)
        if union_members(unwrapped(self.annotation)):
            raise KremyDefinitionError(
                f"{self.label}: {name} is one of several collections ({annotation_name(self.annotation)}), and nothing "
                f"typed says which. Write one of them: {name}: {shown}"
                )
        whole = f"list[{_json_type(self.annotation)}]" if variadic else _json_type(self.annotation)
        raise KremyDefinitionError(
            f"{self.label}: each item of {name} is {_article(shown)} {shown}, and an item typed on a command line is one "
            f"value, never a collection. Take it as JSON: {name}: JsonIn[{whole}]"
            )

    def _refuse_unreadable_literal(self) -> None:
        """A `Literal` of an `Enum` member or of bytes: enforced reads no text as one."""
        for value in literal_values(self.annotation):
            if isinstance(value, Enum):
                enum = type(value).__name__
                same: object = cast(object, value.value)
                if isinstance(same, (str, int)) and not isinstance(same, Enum):
                    fix = f"Use the Enum itself, {enum}, or the member's value: Literal[{same!r}]"
                elif reads_from_text(type(cast(object, same))):
                    fix = f"Use the Enum itself: {enum}"
                else:
                    fix = f"Give it a value of text or a number, and use the Enum itself: {enum}"
                raise KremyDefinitionError(
                    f"{self.label}: {self.parameter.name} has {enum}.{value.name} in a Literal, and no text is read as "
                    f"an Enum member there. {fix}"
                    )
            if isinstance(value, bytes):
                text = value.decode("utf-8", errors = "backslashreplace")
                raise KremyDefinitionError(
                    f"{self.label}: {self.parameter.name} has {value!r} in a Literal, and no text is read as bytes "
                    f"there. Write it as text: Literal[{text!r}]"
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
        for cls in classes_in(self.annotation):
            unsupported = getattr(cls, "__kremy_unsupported__", None)
            if unsupported is not None and (reason := unsupported()) is not None:
                raise KremyDefinitionError(
                    f"{self.label}: {self.parameter.name} is {_article(cls.__name__)} {cls.__name__}, and {reason}"
                    )
        return

    def _check_mapping(self) -> None:
        """
        A mapping is read only as a `dict` flag, typed as KEY=VALUE pairs: its keys text, its values one type read from
        text each. Any other mapping (`Mapping`, `defaultdict`), and a `dict` that isn't a flag, are refused.
        """
        name = self.parameter.name
        mapping = unwrapped(self.annotation)
        key, value = dict_types(mapping)
        written = f"dict[str, {annotation_name(_pair_value(value))}]"
        if not is_dict(mapping):
            shown = annotation_name(mapping)
            raise KremyDefinitionError(
                f"{self.label}: {name} is {_article(shown)} {shown}, and only a dict is typed on a "
                f"command line, as KEY=VALUE "
                f"pairs. Write {name}: {written}, after *"
                )
        if self.parameter.kind is not self.parameter.KEYWORD_ONLY:
            stars = "*" if self.parameter.kind is self.parameter.VAR_POSITIONAL else ""
            raise KremyDefinitionError(
                f"{self.label}: {stars}{name} is a dict, and only a flag is typed as KEY=VALUE pairs: "
                f"a positional is one word "
                f"each. Make it a flag: *, {name}: {written}"
                )
        if key is not str:
            raise KremyDefinitionError(
                f"{self.label}: {name}'s keys are text, as typed on a command line. Write {written}"
                )
        if nested_collection(value, item = True) is not None:
            raise KremyDefinitionError(
                f"{self.label}: {name}'s values are {annotation_name(value)}, and KEY=VALUE has one value per key. Use "
                f"{written}"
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


def _pair_value(value: object) -> object:
    """
    The type of a KEY=VALUE pair's value nearest to an annotation, for a message to write: its own when a command line
    can type it, a collection's items', else text.
    """
    if is_mapping(value):
        return str
    if nested_collection(value, item = True) is not None:
        items = [item for item in get_args(unwrapped(value)) if item is not Ellipsis]
        return _pair_value(items[-1]) if items else str
    return value if unreadable_type(value) is None else str


def _json_type(annotation: object) -> str:
    """
    A type as its value is written in JSON, for a `JsonIn[...]`: a collection a list, a mapping an object, what is
    written as text (a path, a date) `str`.
    """
    inner = unwrapped(annotation)
    if members := union_members(inner):
        return " | ".join(dict.fromkeys(_json_type(member) for member in members))
    if is_mapping(inner):
        return f"dict[str, {_json_type(dict_types(inner)[1])}]"
    if nested_collection(inner, item = True) is not None:
        items = [_json_type(item) for item in get_args(inner) if item is not Ellipsis]
        return f"list[{' | '.join(dict.fromkeys(items)) or 'str'}]"
    if inner is Any or inner is object:
        return "object"
    if isinstance(inner, type) and is_type_model(inner):
        inner = typemodel_base(inner)
    return {int: "int", float: "float", bool: "bool"}.get(cast(Any, inner), "str")


def _article(shown: str) -> str:
    """`a` or `an` for a type's name."""
    return "an" if shown[:1].lower() in "aeiou" else "a"
