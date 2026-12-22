"""
The scanner: from the words of a command line to what was typed, as text, before any value is read.

A pure function of the spec and argv: no printing, no exit, no enforced, no environment. It reads on past a usage
problem wherever it knows how many words the problem took, so every problem of a line is reported at once; it stops
where reading on would be guesswork (a flag it can't place, a word that names no command).

`scan_commandspec` reads a function app's line (`command`), `scan_app` a class app's (`app`, a flag before the command
in `early_flags`), each with a `LineReader`; what one word is, `words`; what a word that names no flag meant, `unknown_flag`; where a
name lives in the app, `tree`; what they return, `problems`.
"""
from .problems import FlagText, ProblemKind, ScannedCommand, UsageProblem
from .words import flag_table, is_switch, looks_like_flag, split_flag_word
from .unknown_flag import closest_name, closest_values
from .command import scan_commandspec
from .tree import plugin_on_path
from .app import scan_app


__all__ = [
    "FlagText",
    "ProblemKind",
    "ScannedCommand",
    "UsageProblem",
    "closest_name",
    "closest_values",
    "flag_table",
    "is_switch",
    "looks_like_flag",
    "plugin_on_path",
    "scan_app",
    "scan_commandspec",
    "split_flag_word",
    ]
