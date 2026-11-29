"""
kremy: a class-based command-line framework, validated by enforced.

In development: a function app runs (`run(greet)`, or `cli = Main(greet)` then `cli()`); the help is next.
"""

from ._entrypoint import Main, run
from ._spec import KremyDefinitionError

__version__ = "0.0.1"
__all__: list[str] = ["KremyDefinitionError", "Main", "run"]
