"""What importing a module of the core loads, as a fresh process would, without starting one.

Reader: whoever tests that a module of the core imports no adapter, renderer or browser
(spec/design_input/quality.md, Testing boundaries: a test runs the code in-process).

``loaded_by`` imports the module in this process with the core and the named top-level packages
absent from ``sys.modules``, names those of them the import loaded, and puts ``sys.modules`` back as
it was, so every other test keeps the modules it imported.
"""
from __future__ import annotations

import importlib
import sys


def loaded_by(module: str, packages: set[str]) -> list[str]:
    """The modules of ``packages`` (top-level names) that a fresh import of ``module`` loads."""
    kept = dict(sys.modules)
    fresh = packages | {module.split(".")[0]}
    for name in [name for name in sys.modules if name.split(".")[0] in fresh]:
        del sys.modules[name]
    try:
        importlib.import_module(module)
        return sorted(name for name in sys.modules if name.split(".")[0] in packages)
    finally:
        sys.modules.clear()
        sys.modules.update(kept)
