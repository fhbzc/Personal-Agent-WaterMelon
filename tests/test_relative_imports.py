"""Every relative import in the package resolves, the ones inside functions too (2026-11-24: "Open the work's
logs" failed with "No module named 'personalized_agent.agent.platform_layer'" - a function moved into agent/work/
kept its old `from ..platform_layer`, which only fails when it is called)."""

from __future__ import annotations

import ast
import importlib.util
import unittest
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1] / "personalized_agent"


def unresolved() -> list:
    bad = []
    top = PACKAGE.parent
    for path in PACKAGE.rglob("*.py"):
        parts = list(path.relative_to(top).with_suffix("").parts)
        package = parts[:-1]
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):
            continue
        for node in ast.walk(tree):
            if not (isinstance(node, ast.ImportFrom) and node.level):
                continue
            if node.level - 1 > len(package):
                bad.append(f"{path.relative_to(top)}:{node.lineno} goes above the package")
                continue
            base = package[:len(package) - (node.level - 1)]
            name = ".".join(base + ([node.module] if node.module else []))
            try:
                found = importlib.util.find_spec(name)
            except (ImportError, ValueError):
                found = None
            if found is None:
                bad.append(f"{path.relative_to(top)}:{node.lineno} {name}")
    return bad


class RelativeImportsTest(unittest.TestCase):
    def test_every_relative_import_resolves(self) -> None:
        self.assertEqual(unresolved(), [])


if __name__ == "__main__":
    unittest.main()
