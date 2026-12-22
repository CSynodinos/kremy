"""
A docstring's parts every display reads: its `Args:` section (Google style), read into each parameter's doc, and its
summary, as the help and the shell's completion show it.
"""
from collections.abc import Iterable
from typing import Final
import re


__all__ = [
    "arg_docs_from_docstring",
    "ARG_HEADINGS",
    "docstring_paragraphs",
    "docstring_summary",
    "indent_of",
    "section_heading",
    "SECTION_HEADINGS",
    ]


#* An entry of `Args:`: `name: text` or `name (type): text`, the type up to the first `)` a `:` follows, so that its own
#* parentheses are read (`cb (Callable[[], None], default f()): text`); `*args` may be written with its stars.
_ARG_ENTRY = re.compile(r"\*{0,2}(\w+)\s*(?:\(.*?\))?\s*:\s*(.*)")
#* The headings of the section whose entries are the parameters' docs (Google style): the help shows them as rows.
ARG_HEADINGS: Final = ("Args", "Arguments", "Parameters")
#* Google style's section headings (a line at the margin ending in `:`); any other such line is text.
SECTION_HEADINGS: Final = frozenset({
    *ARG_HEADINGS, "Attributes", "Example", "Examples", "Keyword Args", "Keyword Arguments", "Methods", "Note",
    "Notes", "Other Parameters", "Raises", "References", "Return", "Returns", "See Also", "Todo", "Warning",
    "Warnings", "Warns", "Yield", "Yields",
    })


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
    heading_index = next((index for index, line in enumerate(lines) if section_heading(line) in ARG_HEADINGS), None)
    if heading_index is None:
        return docs
    entry_indent: int | None = None
    current: str | None = None
    for line in lines[heading_index + 1:]:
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


def section_heading(line: str) -> str:
    """
    The Google heading a docstring's line is (`Returns` for `Returns:` at the margin), or empty: an indented one, or
    any other line ending in `:` ("Run it like this:"), is text.
    """
    heading = line.rstrip()[:-1] if line.rstrip().endswith(":") and indent_of(line) == 0 else ""
    return heading if heading in SECTION_HEADINGS else ""


def docstring_paragraphs(lines: Iterable[str]) -> list[str]:
    """
    Lines split at blank ones into paragraphs: one whose lines are all at the margin joined into one line (rich
    wraps it), one with an indented line kept as written (a list, a code block).
    """
    paragraphs: list[list[str]] = [[]]
    for line in lines:
        if line.strip():
            paragraphs[-1].append(line.rstrip())
        elif paragraphs[-1]:
            paragraphs.append([])
    return [
        " ".join(part.strip() for part in paragraph) if all(indent_of(part) == 0 for part in paragraph)
        else "\n".join(paragraph)
        for paragraph in paragraphs if paragraph
        ]


def docstring_summary(doc: str) -> str:
    """
    A cleaned docstring's summary: its first paragraph before any section, as the help shows it (empty if none).

    Args:
        doc (str): A cleaned docstring (`inspect.cleandoc`).
    """
    head: list[str] = []
    for line in doc.splitlines():
        if section_heading(line):
            break
        head.append(line)
    paragraphs = docstring_paragraphs(head)
    return paragraphs[0] if paragraphs else ""
