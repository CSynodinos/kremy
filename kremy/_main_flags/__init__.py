"""
The flags kremy adds to every app, each with its option of `Main`, the names it keeps, and what it does when typed:
`--version` (`version`), `-v` to `-vvv` (`verbosity`) and `--log PATH` (`log`); `kept` checks
that the app has none of their names and puts them in its spec.

No façade: each importer names the module, so a run loads only what it uses.
"""
