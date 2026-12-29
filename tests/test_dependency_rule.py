"""Enforces the dependency rule in PLAN.md §11.1: ui -> services -> core -> config.

A layer may import only from layers to its right (and from itself).
"""

import ast
from pathlib import Path

import pytest

PACKAGE = Path(__file__).resolve().parent.parent / "sciribe"

# For each layer, the layers it must never import.
FORBIDDEN = {
    "config": {"core", "services", "ui"},
    "core": {"services", "ui"},
    "services": {"ui"},
}


def _imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.add(node.module)
    return names


@pytest.mark.parametrize("layer", sorted(FORBIDDEN))
def test_layer_does_not_import_higher_layers(layer: str) -> None:
    violations = []
    for path in sorted((PACKAGE / layer).rglob("*.py")):
        for module in _imported_modules(path):
            parts = module.split(".")
            if parts[0] == "sciribe" and len(parts) > 1 and parts[1] in FORBIDDEN[layer]:
                violations.append(f"{path.relative_to(PACKAGE.parent)} imports {module}")
    assert not violations, "Dependency rule broken:\n" + "\n".join(violations)
