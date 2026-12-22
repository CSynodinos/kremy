# Plugins

Commands and groups from other installed packages, through entry points.

An app that names its plugins, `class Shop(BaseApp, plugins = "shop")`, takes commands from other installed
packages: every entry point of the group `shop.plugins`. A plugin is a class from **`kremy.plugins`**: a
**`PluginGroup`**, a group of commands as any other, or a **`PluginCommand`**, one command run by its `__call__` (its
inputs `__call__`'s parameters, its doc the class's docstring, whose `Args:` describe them). An entry point names the
class, or a function with no arguments that returns one. A plugin is never listed in a `groups = [...]`, and it
doesn't need to import the app: its root can be a `Protocol` of what it uses.

<!-- file: shop_cache.py -->
```python
from typing import Protocol

from kremy import flag
from kremy.plugins import PluginGroup


class AppInterface(Protocol):
    """What the cache uses of the app it plugs into: kremy checks the app has it."""

    verbose: bool

    def status(self) -> str: ...


class Cache(PluginGroup[AppInterface]):
    """Manage the shop's cache."""

    size: int = flag(default = 64, doc = "Its size, in MB.")

    def clear(self) -> str:
        """Empty it."""
        loud = " (verbose)" if self.kremy.root.verbose else ""
        return f"cache cleared{loud} | status: {self.kremy.root.status()}"     # the app's method, typed

    def stats(self) -> str:
        """Show how full it is."""
        return f"12 of {self.size} MB used"
```

The plugin package declares it in its `pyproject.toml`:

<!-- install -->
```toml
[project]
name = "shop-cache"
version = "0.3.1"

[project.entry-points."shop.plugins"]
cache = "shop_cache:Cache"
```

Once it is installed, the app has a `cache` group, listed in the help under **Plugins**, apart from the app's own commands:

<!-- render: plugins -->
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/CSynodinos/kremy/main/assets/readme/plugins-dark.svg">
  <img alt="shop --help lists the commands status, build and deploy, and under Plugins the cache group" src="https://raw.githubusercontent.com/CSynodinos/kremy/main/assets/readme/plugins-light.svg">
</picture>

<details>
<summary>The same, as text</summary>

```console
$ shop --help
usage: shop <command> [--verbose]

Run the shop's services.

Commands
  status    Show what is running.
  build     Build the site.
  deploy    Put a release on the servers.

Plugins
  cache    Manage the shop's cache.

Global flags
  --verbose    Print every step.
  --version    Print the version.
$ shop cache stats --size 128
12 of 128 MB used
$ shop --verbose cache clear
cache cleared (verbose) | status: web: up, api: up
```

</details>

A single job done in steps is a `PluginCommand`: `class Warm(PluginCommand[AppInterface])` with
`def __call__(self, *, size: int = 64) -> str` and its steps as private methods is `shop warm --size 128`. Its
inputs are `__call__`'s, so whatever checks them, or sets the command up, goes at the top of `__call__`: a
`__post_init__`, which runs before `__call__` is given them, is refused.

A plugin is checked as your own commands are, each on its own, and added to the app's top level only, never into one
of the app's groups. **A broken plugin never breaks the app:** one that can't be imported, or breaks any rule (a name
or a flag that clashes with the app's, a default that doesn't fit), is disabled whole. The help lists it under
Plugins with `disabled:` and why (in red on a terminal), and typing its name is refused with the reason, the plugin
author's fix, and what the app's user can do:

```text
error: plugin "cache" (shop-cache 0.3.1) is disabled: --verbose is declared by
Shop and by plugin "cache" (shop-cache 0.3.1). Rename one of them. If it is not
yours, update or uninstall shop-cache
```

`app cache --version` prints the plugin's own version (`shop-cache 0.3.1`, its package's) when the package has one, and
`app --version` the app's. Plugins are found in the order of their names, so when two clash the same one wins in every
environment. A plugin is
Python code that runs when the app starts: any installed package that declares one in the app's group is loaded, so
install only what you trust. (Choosing which plugins may load is planned for after 1.0.)

A plugin's own tests run it under an app with nothing installed: [Testing a plugin](testing.md#testing-a-plugin).
