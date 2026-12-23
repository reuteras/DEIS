"""Tests for bin/progress.py's helpers.

Importing the module is itself part of the test: it used to run the endless
progress loop (and shell out to docker) at import time.
"""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

PROGRESS = Path(__file__).resolve().parent.parent / "bin" / "progress.py"


@pytest.fixture(scope="module")
def progress() -> ModuleType:
    spec = importlib.util.spec_from_file_location("progress", PROGRESS)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_finds_keyword_in_command_output(progress):
    command = [sys.executable, "-c", "print('local  deis_elasticsearch')"]
    assert progress.check_output_contains(command, "deis_elasticsearch")
    assert not progress.check_output_contains(command, "deis-downloader")


def test_failing_command_never_matches(progress):
    command = [sys.executable, "-c", "print('deis_elasticsearch'); raise SystemExit(1)"]
    assert not progress.check_output_contains(command, "deis_elasticsearch")
