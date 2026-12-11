"""
Putting a class app together: `Main(App, [Deploy, Status, Build])` described and checked before anything runs
(`build_app_spec`, in `build`).

A group's or command class's spec is `nodes`; a class's members and their refusals, `members`; its flags,
`flag_fields`; what holds across the classes (a generic against where its class is placed, a flag unique along a
path), `checks`.
"""
from .build import Plugin, build_app_spec
from .flag_fields import check_flags_class, flag_fields


__all__ = [
    "Plugin",
    "build_app_spec",
    "check_flags_class",
    "flag_fields",
    ]
