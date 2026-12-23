"""
What `Main` knows about a command before anything runs: its positionals, its flags, its docstring.

Built once from the app (`build_function_spec` for a function, `build_method_spec` for a method: `build`), then read by
the scanner, the value step and the help. For a class app, `path` holds the words that reach the command, and the flags
come from several layers (the app, the group) and the command itself. What a spec is made of is `model`; how a
name is typed, `names`; an annotation past its wrappers, `annotations`; what it is to a command line,
`annotation_kinds`; the rules a parameter passes, `validate`; its doc, `docstrings`.

Here is what a spec is, and what several packages ask of one; what only one package uses, it imports from its module.
"""
from .model import (
    DEEPEST,
    REQUIRED,
    UNANNOTATED,
    AppSpec,
    CommandSpec,
    DisabledPlugin,
    Entry,
    Flag,
    GroupSpec,
    KremyDefinitionError,
    LayerSpec,
    Node,
    Positional,
    every_command,
    )
from .names import (
    annotation_name,
    command_key,
    describe_object,
    flag_form,
    forms_of,
    function_label,
    joined_with_and,
    without_trailing_underscore,
    )
from .hiding import (
    displayed_only,
    is_displayed,
    )
from .annotations import (
    COLLECTIONS,
    is_abstract_collection,
    is_mapping,
    is_secret,
    is_transform,
    is_type_model,
    union_members,
    unwrapped,
    without_alias,
    )
from .annotation_kinds import (
    bracket_shape,
    bracketed_parts,
    dict_types,
    is_one_of,
    transform_input,
    typemodel_base,
    )
from .build import build_function_spec, build_method_spec
from .docstrings import (
    docstring_summary,
    )


__all__ = [
    "COLLECTIONS",
    "DEEPEST",
    "REQUIRED",
    "UNANNOTATED",
    "AppSpec",
    "CommandSpec",
    "DisabledPlugin",
    "Entry",
    "Flag",
    "GroupSpec",
    "KremyDefinitionError",
    "LayerSpec",
    "Node",
    "Positional",
    "annotation_name",
    "bracket_shape",
    "bracketed_parts",
    "build_function_spec",
    "build_method_spec",
    "command_key",
    "describe_object",
    "dict_types",
    "displayed_only",
    "docstring_summary",
    "every_command",
    "flag_form",
    "forms_of",
    "function_label",
    "is_abstract_collection",
    "is_displayed",
    "is_mapping",
    "is_one_of",
    "is_secret",
    "is_transform",
    "is_type_model",
    "joined_with_and",
    "transform_input",
    "typemodel_base",
    "union_members",
    "unwrapped",
    "without_alias",
    "without_trailing_underscore",
    ]
