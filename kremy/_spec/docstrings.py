"""
A docstring's `Args:` section (Google style), read into each parameter's doc.
"""
from typing import Final
import re


__all__ = [
    "arg_docs_from_docstring",
    "ARG_HEADINGS",
    "indent_of",
    ]


#* An entry of `Args:`: `name: text` or `name (type): text`; `*args` may be written with its stars.
_ARG_ENTRY = re.compile(r"\*{0,2}(\w+)\s*(?:\([^)]*\))?\s*:\s*(.*)")
#* The headings of the section whose entries are the parameters' docs (Google style): the help shows them as rows.
ARG_HEADINGS: Final = ("Args", "Arguments", "Parameters")


def arg_docs_from_docstring(doc: str) -> dict[str, str]:
    """
    The entries of a Google-style `Args:` section (or `Arguments:`, `Parameters:`), by parameter name, each on one line.

    The section is the first such heading at the margin (an indented one is text, in an example). An entry runs to
    the next one, a line indented deeper continuing it; the section ends at the next line at the margin.

    Args:
        doc (str): A cleaned docstring (`inspect.cleandoc`).
    """
    docs: dict[str, str] = {}
    lines = doc.splitlines()
    starts = [index for index, line in enumerate(lines) if line.rstrip() in {f"{heading}:" for heading in ARG_HEADINGS}]
    if not starts:
        return docs
    entry_indent: int | None = None
    current: str | None = None
    for line in lines[starts[0] + 1:]:
        if not line.strip():
            continue
        indent = indent_of(line)
        if indent == 0:
            break                                           # the next section, or the text after the sections
        if entry_indent is None:
            entry_indent = indent
        match = _ARG_ENTRY.fullmatch(line.strip()) if indent == entry_indent else None
        if match:
            name, text = match.groups()                     # both groups always take part in a match
            current = str(name)
            docs[current] = str(text).strip()
        elif current is not None:
            docs[current] = f"{docs[current]} {line.strip()}".strip()
    return docs


def indent_of(line: str) -> int:
    """How many spaces a line starts with."""
    return len(line) - len(line.lstrip(" "))
