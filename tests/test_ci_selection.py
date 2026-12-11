"""Exercise CI selection and the required aggregate check without running audio tests."""

import json
import os
from pathlib import Path
import subprocess

import pytest


ROOT = Path(__file__).parents[1]


def select(*paths: str, full: bool = False, main: bool = False) -> dict[str, object]:
    arguments = ",".join("'" + path.replace("'", "''") + "'" for path in paths)
    command = "& ./scripts/Select-CiTests.ps1"
    if paths:
        command += " -Paths @(" + arguments + ")"
    if full:
        command += " -Full"
    if main:
        command += " -MainPush"
    result = subprocess.run(
        ["pwsh", "-NoProfile", "-Command", command],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(result.stdout)


@pytest.mark.parametrize("path", ["README.md", "AGENTS.md", "docs/example.txt"])
def test_prose_needs_no_program_checks(path: str) -> None:
    assert select(path) == {
        "static": "false",
        "run_tests": "false",
        "formats": "false",
        "tests": [],
    }


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("src/party_player/ui/theme.py", "tests/test_ui_theme.py"),
        ("src/party_player/cue_points.py", "tests/test_cue_points.py"),
        ("src/party_player/database/migrations.py", "tests/test_database.py"),
        (".github/workflows/quality.yml", "tests/test_ci_selection.py"),
        ("tests/test_queue_controller.py", "tests/test_queue_controller.py"),
    ],
)
def test_area_checks_do_not_require_ffmpeg(path: str, expected: str) -> None:
    plan = select(path)
    assert plan["run_tests"] == "true"
    assert plan["formats"] == "false"
    assert expected in plan["tests"]
    assert "tests" not in plan["tests"]


def test_mixed_changes_combine_areas_without_duplicates() -> None:
    plan = select("src/party_player/ui/theme.py", "src/party_player/cue_points.py")
    tests = plan["tests"]
    assert "tests/test_ui_theme.py" in tests
    assert "tests/test_cue_points.py" in tests
    assert len(tests) == len(set(tests))
    assert plan["formats"] == "false"


def test_real_format_only_change_does_not_start_empty_regular_test_run() -> None:
    plan = select("tests/test_ffmpeg_format_integration.py")
    assert plan["formats"] == "true"
    assert plan["run_tests"] == "false"


def test_decoder_change_requires_formats() -> None:
    assert select("src/party_player/analysis/ffmpeg_backend.py")["formats"] == "true"


def test_shared_fixture_change_is_broad_but_needs_no_ffmpeg() -> None:
    plan = select("tests/conftest.py")
    assert plan["tests"] == ["tests"]
    assert plan["formats"] == "false"


def test_release_full_run_includes_formats() -> None:
    plan = select(full=True)
    assert plan["tests"] == ["tests"]
    assert plan["static"] == plan["formats"] == "true"


def test_main_reuses_pr_evidence_without_repeating_tests() -> None:
    assert select(main=True) == {
        "static": "false",
        "run_tests": "false",
        "formats": "false",
        "tests": [],
    }


@pytest.mark.parametrize(
    ("selected", "result", "passes"),
    [
        ("true", "success", True),
        ("false", "skipped", True),
        ("true", "skipped", False),
        ("true", "failure", False),
        ("true", "cancelled", False),
        ("", "skipped", False),
        ("false", "failure", False),
    ],
)
def test_quality_requires_exactly_the_planned_results(
    selected: str, result: str, passes: bool
) -> None:
    workflow = (ROOT / ".github/workflows/quality.yml").read_text(encoding="utf-8")
    quality = workflow.split("  quality:\n", 1)[1]
    body = quality.split("        run: |\n", 1)[1]
    script = "\n".join(line[10:] for line in body.splitlines())
    env = os.environ.copy()
    env.update(
        CHANGES_RESULT="success",
        STATIC_EXPECTED=selected,
        STATIC_RESULT=result,
        TESTS_EXPECTED="false",
        TESTS_RESULT="skipped",
        FORMATS_EXPECTED="false",
        REAL_FORMATS_RESULT="skipped",
    )
    completed = subprocess.run(
        ["pwsh", "-NoProfile", "-Command", "$ErrorActionPreference='Stop';" + script],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert (completed.returncode == 0) is passes


def test_workflow_keeps_all_jobs_and_selection_outputs() -> None:
    workflow = (ROOT / ".github/workflows/quality.yml").read_text(encoding="utf-8")
    jobs = [
        line.strip()
        for line in workflow.split("jobs:\n", 1)[1].splitlines()
        if line.startswith("  ") and not line.startswith("   ") and line.strip()
    ]
    assert jobs == ["changes:", "static:", "tests:", "real-formats:", "quality:"]
    changes = workflow.split("  changes:\n", 1)[1].split("\n  static:\n", 1)[0]
    for key in ("static", "run_tests", "formats", "tests"):
        assert "      " + key + ": ${{ steps.select.outputs." + key + " }}" in changes
    assert "./scripts/Select-CiTests.ps1 @arguments" in changes


@pytest.mark.parametrize("selection", ["broad", "gui", "other", "mixed"])
@pytest.mark.parametrize("pytest_exit", [0, 7])
def test_native_tk_runs_in_a_separate_process_without_losing_tests(
    tmp_path: Path, selection: str, pytest_exit: int
) -> None:
    native_tk = [
        "tests/test_catalog_maintenance_dialog.py",
        "tests/test_catalog_maintenance_filter_analysis_panel.py",
    ]
    other = "tests/test_main_controller.py"
    paths = {
        "broad": ["tests"],
        "gui": native_tk[:1],
        "other": [other],
        "mixed": [native_tk[1], other],
    }[selection]
    workflow = (ROOT / ".github/workflows/quality.yml").read_text(encoding="utf-8")
    step = workflow.split("      - name: Run selected tests without real formats\n", 1)[1]
    body = step.split("        run: |\n", 1)[1].split("\n  real-formats:", 1)[0]
    script = "\n".join(line[10:] for line in body.splitlines())
    stub = (
        "function python { "
        "ConvertTo-Json -InputObject @($args) -Compress; "
        "$global:LASTEXITCODE = [int]$env:FAKE_PYTEST_EXIT }; "
    )
    env = os.environ.copy()
    env.update(
        TEST_PATHS=json.dumps(paths),
        RUNNER_TEMP=str(tmp_path),
        FAKE_PYTEST_EXIT=str(pytest_exit),
    )
    completed = subprocess.run(
        ["pwsh", "-NoProfile", "-Command", "$ErrorActionPreference='Stop';" + stub + script],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    calls = [json.loads(line) for line in completed.stdout.splitlines()]
    assert completed.returncode == pytest_exit, completed.stderr
    expected_gui = native_tk if selection == "broad" else [p for p in paths if p in native_tk]
    expected_other = [p for p in paths if p not in native_tk]
    expected = ([expected_gui] if expected_gui else []) + (
        [expected_other] if expected_other else []
    )
    if pytest_exit:
        expected = expected[:1]
    assert len(calls) == len(expected)
    for call, selected in zip(calls, expected, strict=True):
        assert [p for p in call if p == "tests" or p.startswith("tests/")] == selected
        for flag in ("--tb=short", "-x", "--no-header", "--no-summary"):
            assert flag in call
        assert "not real_formats" in call
    if selection == "broad" and not pytest_exit:
        assert all("--ignore=" + path in calls[1] for path in native_tk)
        assert not any(arg.startswith("--ignore=") for arg in calls[0])
