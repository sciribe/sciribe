"""Every module of Sciribe imports (a syntax or indentation error in a module no other
test loads, such as the main window's, fails here and not only in the app)."""

import importlib
import pkgutil

import pytest

import sciribe

MODULES = sorted(
    m.name
    for m in pkgutil.walk_packages(sciribe.__path__, "sciribe.")
    if not m.name.startswith("sciribe.ui.components.node_modules")
)


@pytest.mark.parametrize("name", MODULES)
def test_module_imports(name):
    importlib.import_module(name)
