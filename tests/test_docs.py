"""Runs the code of the documentation, so that it cannot go stale.

Python blocks run in order and share their variables. A block of type "text" is what
the block before it prints. Code for 1.x is marked "python 1.x" and does not run.
"""

import re
import runpy
from pathlib import Path

import matplotlib
import pytest

matplotlib.use("Agg")

from matplotlib import pyplot

ROOT = Path(__file__).parent.parent
BLOCK = re.compile(r"^( *)```([^\n]*)\n(.*?)^ *```$", re.MULTILINE | re.DOTALL)


@pytest.fixture(autouse=True)
def work_in_a_temporary_folder(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    yield
    pyplot.close("all")


@pytest.mark.parametrize("name", ["README.md", "MIGRATION.md"])
def test_the_code_in_the_documents_runs(name, capsys):
    text = (ROOT / name).read_text(encoding="utf-8")
    variables = {}
    printed = None

    for block in BLOCK.finditer(text):
        indent, kind, code = block.groups()
        code = re.sub(f"^{indent}", "", code, flags=re.MULTILINE)
        line = text.count("\n", 0, block.start()) + 1

        if kind == "python":
            # The empty lines make an error show its real line in the document.
            exec(compile("\n" * line + code, name, "exec"), variables)
            printed = capsys.readouterr().out
        elif kind == "text":
            assert printed == code, f"{name}:{line} is not what the code prints"
        else:
            assert kind in ("python 1.x", "sh"), f"{name}:{line} has no known type"

    assert printed is not None, "no code was found"


def test_the_example_runs(capsys):
    runpy.run_path(str(ROOT / "example.py"), run_name="__main__")

    assert "large" in capsys.readouterr().out
