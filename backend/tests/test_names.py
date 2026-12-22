"""Windows code does not run on Linux and the other way round, so a missing import would only show there."""

import ast
from pathlib import Path

import pytest
from pyflakes import checker, messages

ROOT = Path(__file__).parents[2]
FILES = [f for folder in ("backend/panechorus", "backend/tests", "demo") for f in sorted((ROOT / folder).rglob("*.py"))]


@pytest.mark.parametrize("path", FILES, ids=lambda f: f.relative_to(ROOT).as_posix())
def test_every_name_exists(path):
    found = checker.Checker(ast.parse(path.read_text(encoding="utf-8")), str(path)).messages
    assert not [str(m) for m in found if isinstance(m, (messages.UndefinedName, messages.UndefinedLocal, messages.UndefinedExport))]
