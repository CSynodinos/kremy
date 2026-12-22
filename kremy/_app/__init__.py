"""
Putting a class app together: `Main(App)` described and checked before anything runs
(`build_app_spec`, in `app_spec`).

A group's spec is `nodes`; a class's members and their refusals, `members`; its flags,
`flag_fields`; what holds across the classes (a generic against where its class is placed, a flag unique along a
path), `checks`.
"""
from .app_spec import Plugin, build_app_spec
from .flag_fields import check_flags_class, read_flag_fields


__all__ = [
    "Plugin",
    "build_app_spec",
    "check_flags_class",
    "read_flag_fields",
    ]
