"""Tests for the repository's own conventions, where a checker cannot be the one asking.

These hold toolbox to rules it states about itself, not to rules it enforces
elsewhere. `bin/test-traceability.py` can tell that a requirement has
no test; it cannot tell that a fixture was captured rather than composed.
"""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

import pytest
import yaml
from conftest import ROOT, argv_without_site, envelope, load, script_argv
from petstore import proc

FIXTURES = ROOT / "tests" / "fixtures"

# `# gofmt (go1.26.6 linux/amd64), captured 2026-08-20 from ...`: a tool, a
# version, and an ISO date. Not anchored at the end: several fixtures say what
# was run and on what after the date, which is useful and is not the part being
# held to a shape.
PROVENANCE = re.compile(r"^#\s*\S+.*\d+\.\d+.*captured \d{4}-\d{2}-\d{2}")


# COVERS NFR-4 | property
def test_every_fixture_records_the_tool_version_and_the_date():
    """A fixture composed by hand tests whoever composed it.

    The rule only holds if something asks, because the failure is
    silent: a hand-written fixture passes for as long as nobody compares it with
    what the tool actually prints.
    """
    fixtures = sorted(FIXTURES.rglob("*.txt"))
    assert fixtures, "the fixture set is empty, so this test would pass vacuously"
    for path in fixtures:
        first = path.read_text(encoding="utf-8").splitlines()[0]
        assert PROVENANCE.match(first), f"{path.relative_to(ROOT)} opens with {first!r}, which names no tool version and no capture date"


# COVERS NFR-2 | property
def test_a_spawned_script_is_measured_when_the_parent_is_under_coverage():
    """A test may spawn a script, because the spawned script is still measured.

    Asserted on the command and not on a coverage figure, because a figure
    would need a second coverage run inside this one. What can go wrong here is
    the routing: `script_argv` returning a plain interpreter invocation while the
    parent is measured is exactly the silent 0% this requirement is about.
    """
    argv = script_argv(ROOT / "adapters" / "go" / "gofmt.py", "--flag")

    if "coverage" in sys.modules:
        assert argv[:5] == [sys.executable, "-m", "coverage", "run", "--parallel-mode"], argv
        assert argv[-2:] == [str(ROOT / "adapters" / "go" / "gofmt.py"), "--flag"]
    else:
        assert argv == [sys.executable, str(ROOT / "adapters" / "go" / "gofmt.py"), "--flag"]


# COVERS NFR-2 | edge
def test_the_routing_is_decided_by_the_parent_and_not_by_a_flag():
    """`coverage` in `sys.modules` is the whole condition.

    A bare `pytest` run must spawn the plain interpreter, so the suite needs
    nothing installed to run. That is NFR-1's constraint, and making the
    coverage invocation unconditional would break it.
    """
    argv = script_argv(Path("x.py"))
    assert argv[0] == sys.executable
    assert ("-m" in argv) == ("coverage" in sys.modules)


# ---- the two contracts, held from outside -----------------------------------


CHECKERS = sorted(path for path in (ROOT / "bin").glob("*.py"))
ADAPTERS = sorted(path for path in (ROOT / "adapters").rglob("*.py") if path.name != "__init__.py")

# A clock, a network call, or a source of entropy in an adapter. `subprocess` is
# here too: an adapter that shells out is reading something it was not handed.
IMPURE = ("time", "datetime", "socket", "http", "urllib", "requests", "subprocess", "random", "secrets", "shutil", "tempfile")

# What a test may spawn. Every other tool a jig names has to be absent for the
# suite to run inside the image anvil builds to hold them.
SPAWNABLE = ("sys.executable", "found", "GIT", "claude")


def source(path: Path) -> str:
    """One file's text."""
    return path.read_text(encoding="utf-8")


# COVERS FR-2.1 | property
def test_every_checker_exits_with_its_verdict_and_needs_no_adapter():
    """A checker's exit code is the verdict, which is why no task here names one for a checker."""
    assert CHECKERS, "no checkers found, so the contract is untested"
    for path in CHECKERS:
        text = source(path)
        assert "def main(" in text, f"{path.name} has no main()"
        assert "sys.exit(main(" in text, f"{path.name} does not exit with what main() returns"

    for jig in sorted(one for one in ROOT.glob("bolt.*.yaml") if not one.name.endswith(".definitions.yaml")):
        document = yaml.safe_load(jig.read_text(encoding="utf-8"))
        for task in document.get("tasks") or []:
            runs_checker = any(f"bin/{path.name}" in (task.get("command") or "") for path in CHECKERS)
            assert not (runs_checker and task.get("adapter")), f"{jig.name}:{task['name']} runs a checker and names an adapter"


# COVERS FR-3.8 | property
def test_no_adapter_reads_a_clock_a_network_or_anything_it_was_not_handed():
    """An adapter takes a record or the evidence it is named, and writes its envelope.

    Held by import: a module that cannot reach the network or the clock cannot
    depend on either, which is what makes a fixture enough to test it on a
    machine without the tool installed.
    """
    assert ADAPTERS, "no adapters found, so the contract is untested"
    for path in ADAPTERS:
        for line in source(path).splitlines():
            words = line.split()
            if words[:1] == ["import"] or words[:1] == ["from"]:
                module = words[1].split(".")[0]
                assert module not in IMPURE, f"{path.relative_to(ROOT)} imports {module}"


# COVERS NFR-1 | property
def test_the_suite_spawns_only_the_interpreter_and_git():
    """No test runs a tool a jig names, so the suite runs where none of them are installed."""
    calls = 0
    for path in sorted((ROOT / "tests").glob("*.py")):
        for number, line in enumerate(source(path).splitlines(), 1):
            # A fixture writes source for a checker to read, and its escaped
            # newline is what tells such a line from a call this suite makes.
            if "\\n" in line:
                continue
            # `proc.capture` is how a test starts a program through petstore,
            # so a call moved there stays inside this check.
            for hit in re.finditer(r"(?:subprocess\.run|proc\.capture)\(\s*\[?([A-Za-z_.]+)", line):
                calls += 1
                first = hit.group(1)
                assert first in SPAWNABLE or first.startswith(("script_argv", "argv")), f"{path.name}:{number} spawns {first}"
    assert calls, "no spawning test found, so the constraint is untested"


# COVERS FR-3.9 | negative
@pytest.mark.parametrize(
    "document",
    [{"reasons": []}, {"success": False}, {"success": False, "reasons": [{"message": "no kind"}]}, ["not", "a", "mapping"]],
)
def test_an_envelope_bolt_would_refuse_fails_the_test_that_read_it(document):
    """No verdict, a failure with no reasons, a reason with no kind, and a list all fail through the shared helper."""
    with pytest.raises(pytest.fail.Exception, match="an envelope bolt would refuse"):
        envelope(document)


# COVERS FR-3.9 | positive
def test_a_valid_envelope_passes_through_unchanged():
    """A failure carrying a kind and a message, and a bare pass, are returned as read."""
    failing = {"success": False, "reasons": [{"kind": "coverage-below", "message": "a.go at 40%"}]}
    assert envelope(failing) is failing and envelope({"success": True}) == {"success": True}


# COVERS FR-3.11 | negative
@pytest.mark.parametrize("path", ADAPTERS, ids=lambda path: str(path.relative_to(ROOT)))
def test_an_adapter_missing_a_package_names_it_and_the_interpreter(tmp_path, path):
    """Spawned without site-packages, every adapter writes a failing envelope saying what it lacked and where."""
    work = tmp_path / "work"
    work.mkdir()
    flags = "--work-dir" in source(path)
    argv = argv_without_site(path, "--work-dir", str(work)) if flags else argv_without_site(path)

    result = proc.capture(argv, stdin="")

    assert result.returncode == 0, result.stderr
    written = (work / "output.yaml").read_text(encoding="utf-8") if flags else result.stdout
    reason = envelope(yaml.safe_load(written))["reasons"][0]
    assert reason["kind"] == "adapter-dependency-missing"
    assert "needs the Python package" in reason["message"] and sys.executable in reason["message"]


# COVERS FR-3.11 | positive
@pytest.mark.parametrize("path", ADAPTERS, ids=lambda path: str(path.relative_to(ROOT)))
def test_each_adapters_refusal_names_the_package_and_is_an_envelope(path):
    """The refusal itself, called in process, so the reasoning it carries is measured."""
    refused = envelope(load(str(path.relative_to(ROOT))).refusal(ImportError("no module", name="wrench")))
    assert refused["success"] is False
    assert "the Python package wrench" in refused["reasons"][0]["message"]


# Every shipped script, extensionless ones included, by its shebang.
SHIPPED = sorted(
    path
    for folder in ("bin", "adapters")
    for path in (ROOT / folder).rglob("*")
    if path.is_file() and (path.suffix == ".py" or path.read_bytes().startswith(b"#!/usr/bin/env python3"))
)


# COVERS NFR-7 | property
@pytest.mark.parametrize("path", SHIPPED, ids=lambda path: str(path.relative_to(ROOT)))
def test_every_shipped_script_parses_as_python_3_12(path):
    """`except A, B:` parses on 3.14 and not on 3.13, so a newer formatter can break an adopter's older interpreter."""
    ast.parse(source(path), filename=str(path), feature_version=(3, 12))


# COVERS FR-1.10 | property
def test_every_uv_run_in_the_python_jig_is_locked():
    """A plain `uv run` relocks a stale lock and the gate rewrites a tracked file."""
    jig = yaml.safe_load((ROOT / "bolt.python-std-quality.yaml").read_text(encoding="utf-8"))
    runs = [(task["name"], part) for task in jig["tasks"] for part in task["command"].split("&&") if "uv run" in part]
    assert runs, "no uv run found, so the rule is untested"
    for name, part in runs:
        assert "uv run --locked" in part, f"{name} runs uv without --locked: {part.strip()!r}"


# The conftest helpers that validate the envelope they read (FR-3.9).
VALIDATING = re.compile(r"\b(adapter|run_flag_adapter|read_envelope|envelope)\(")


def spellings(path: Path) -> tuple[str, ...]:
    """The two ways a test names an adapter: a slash path, or `ROOT / "adapters" / ...` parts."""
    parts = path.relative_to(ROOT).parts
    return "/".join(parts), " / ".join(f'"{part}"' for part in parts)


# COVERS FR-3.10 | property
def test_every_adapter_is_reached_through_a_validating_helper():
    """An adapter whose tests read its envelope some other way would never have it validated."""
    tests = {path: source(path) for path in sorted((ROOT / "tests").glob("test_*.py"))}
    assert ADAPTERS, "no adapters found, so the rule is untested"
    for adapter in ADAPTERS:
        naming = [text for text in tests.values() if any(spelled in text for spelled in spellings(adapter))]
        assert naming, f"{adapter.relative_to(ROOT)} is named by no test"
        assert any(VALIDATING.search(text) for text in naming), f"{adapter.relative_to(ROOT)} is tested without a validating helper"
