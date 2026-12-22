"""
A flag of kremy's added to an app: to a function's own flags, or to every layer of a class app as a global flag, so
the help lists it with the global flags and every command's line reads it. Never added to what a command is bound with.
"""
from .._spec import AppSpec, CommandSpec, Flag, GroupSpec, LayerSpec
from collections.abc import Callable
from dataclasses import replace


__all__ = ["with_kremy_flag"]


def with_kremy_flag(spec: CommandSpec | AppSpec, make_flag: Callable[[type | None], Flag]) -> CommandSpec | AppSpec:
    """
    Returns the spec with one of kremy's flags added to it.

    - For a function app (``CommandSpec``): appends ``make_flag(None)`` to its own flags.
    - For a class app (``AppSpec``): appends ``make_flag(app_class)`` to the app, every group, every command, and the
      app's layer (so the help lists it under ``Global flags``).
    """
    if isinstance(spec, CommandSpec):
        return replace(spec, flags = (*spec.flags, make_flag(None)))
    flag = make_flag(spec.target)

    def with_flag(node: CommandSpec | GroupSpec) -> CommandSpec | GroupSpec:
        if isinstance(node, GroupSpec):
            return replace(
                node,
                flags = (*node.flags, flag),
                children = {key: with_flag(found) for key, found in node.children.items()},
                layers = _in_app_layer(node.layers, flag),
                )
        return replace(node, flags = (*node.flags, flag), layers = _in_app_layer(node.layers, flag))

    commands = {name: with_flag(node) for name, node in spec.children.items()}
    return replace(spec, flags = (*spec.flags, flag), children = commands, layers = _in_app_layer(spec.layers, flag))


def _in_app_layer(layers: tuple[LayerSpec, ...], flag: Flag) -> tuple[LayerSpec, ...]:
    """The layers with the app's (the first) holding the flag, for the help's `Global flags`."""
    if not layers:
        return layers
    first = layers[0]
    return (replace(first, flags = (*first.flags, flag)), *layers[1:])
