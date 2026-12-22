"""
What `Main` knows about a command before anything runs: its positionals, its flags, its docstring.

Built once from the app (`build_function_spec` for a function, `build_method_spec` for a method: `build`), then read by
the scanner, the value step and the help. For a class app, `path` holds the words that reach the command,
and the flags come from several owners (the app, the group, the command). What a spec is made of is `model`; how a
name is typed, `names`; an annotation past its wrappers, `annotations`; what it is to a command line,
`annotation_kinds`; the rules a parameter passes, `validate`; its doc, `docstrings`.

What only the class app's builder and the decorators use isn't here: they import it from its module (`hiding`, `names`,
`build`).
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
    classes_in,
    is_abstract_collection,
    is_mapping,
    is_secret,
    is_transform,
    is_type_model,
    metadata_in,
    union_members,
    unwrapped,
    without_alias,
    )
from .annotation_kinds import (
    bracket_shape,
    bracketed_parts,
    dict_types,
    flag_kind,
    is_one_of,
    readable_annotation,
    reads_as_int,
    reads_from_text,
    transform_input,
    typemodel_base,
    )
from .validate import check_parameter
from .build import build_function_spec, build_method_spec, markers_in, resolved_hints
from .docstrings import (
    ARG_HEADINGS,
    arg_docs_from_docstring,
    docstring_paragraphs,
    docstring_summary,
    indent_of,
    section_heading,
    )


__all__ = [
    "ARG_HEADINGS",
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
    "arg_docs_from_docstring",
    "bracket_shape",
    "bracketed_parts",
    "build_function_spec",
    "build_method_spec",
    "check_parameter",
    "classes_in",
    "command_key",
    "describe_object",
    "dict_types",
    "displayed_only",
    "docstring_paragraphs",
    "docstring_summary",
    "every_command",
    "flag_form",
    "flag_kind",
    "forms_of",
    "function_label",
    "indent_of",
    "is_abstract_collection",
    "is_displayed",
    "is_mapping",
    "is_one_of",
    "is_secret",
    "is_transform",
    "is_type_model",
    "joined_with_and",
    "metadata_in",
    "readable_annotation",
    "reads_as_int",
    "reads_from_text",
    "section_heading",
    "transform_input",
    "typemodel_base",
    "union_members",
    "unwrapped",
    "without_alias",
    "without_trailing_underscore",
    ]
