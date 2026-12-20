"""
What `Main` knows about a command before anything runs: its positionals, its flags, its docstring.

Built once from the app (`get_function_spec` for a function, `get_method_spec` for a method: `build`), then read by
the scanner, the value step and the help. For a class app, `command_sequence` holds the words before the command,
and the flags come from several owners (the app, the group, the command). What a spec is made of is `layers`; how a
name is typed, `names`; what an annotation is, `kinds`; the rules a parameter passes, `validate`; its doc,
`docstrings`.
"""
from .layers import (
    DEEPEST,
    FLAG_DOC,
    FLAG_SHORT,
    REQUIRED,
    UNANNOTATED,
    AppSpec,
    BrokenPlugin,
    CommandSpec,
    Flag,
    FlagKind,
    GroupSpec,
    KremyDefinitionError,
    LayerSpec,
    Node,
    Positional,
    every_command,
    )
from .names import (
    annotation_name,
    check_typed_once,
    command_key,
    describe_object,
    flag_form,
    forms_of,
    function_label,
    listed,
    without_trailing_underscore,
    )
from .hiding import (
    get_displayed_entries,
    hidden_flag_names,
    hide_and_hide_flags_conflict_check,
    is_hidden,
    mark_hidden,
    mark_hidden_flags,
    with_hidden_flags,
    word_is_displayed,
    )
from .kinds import (
    dict_types,
    flag_kind,
    is_transform,
    is_type_model,
    is_one_of,
    reads_as_int,
    transform_input,
    typemodel_base,
    )
from .validate import check_parameter
from .build import get_function_spec, get_method_spec
from .docstrings import ARG_HEADINGS, arg_docs_from_docstring, indent_of


__all__ = [
    "ARG_HEADINGS",
    "FLAG_DOC",
    "FLAG_SHORT",
    "REQUIRED",
    "UNANNOTATED",
    "AppSpec",
    "BrokenPlugin",
    "CommandSpec",
    "DEEPEST",
    "Flag",
    "FlagKind",
    "GroupSpec",
    "KremyDefinitionError",
    "LayerSpec",
    "Node",
    "Positional",
    "annotation_name",
    "arg_docs_from_docstring",
    "check_parameter",
    "check_typed_once",
    "command_key",
    "describe_object",
    "dict_types",
    "every_command",
    "flag_form",
    "flag_kind",
    "forms_of",
    "function_label",
    "get_displayed_entries",
    "get_function_spec",
    "get_method_spec",
    "hidden_flag_names",
    "hide_and_hide_flags_conflict_check",
    "indent_of",
    "is_hidden",
    "is_transform",
    "is_type_model",
    "listed",
    "is_one_of",
    "mark_hidden",
    "mark_hidden_flags",
    "reads_as_int",
    "transform_input",
    "typemodel_base",
    "with_hidden_flags",
    "without_trailing_underscore",
    "word_is_displayed",
    ]
