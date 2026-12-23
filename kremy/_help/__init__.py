"""
The help of a command: what can be typed, and nothing about how the app is written.

`build_help_display` (`spec_to_rows`) reads a spec into a `HelpDisplay` (`help_display`), every part already worded as
the user meets it (the usage line, the description, a row per positional and per flag, the docstring's sections: `doc`;
a type and a default: `type_wording`). The display holds text, not the spec: tests assert on its fields without
rendering it, and `render()` only lays it out (`_drawing`). rich is imported in `render()`, never before,
so a command that runs never loads it.
"""
from .help_display import HelpDisplay, HelpRow, HelpSection
from .spec_to_rows import build_help_display, usage_line
from .type_wording import (
    bracketed_wording,
    choice_values,
    default_wording,
    named_aliases,
    type_wording,
    )


__all__ = [
    "HelpDisplay",
    "HelpRow",
    "HelpSection",
    "bracketed_wording",
    "build_help_display",
    "choice_values",
    "default_wording",
    "named_aliases",
    "type_wording",
    "usage_line",
    ]
