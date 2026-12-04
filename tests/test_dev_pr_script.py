from __future__ import annotations

import os
from pathlib import Path
import subprocess
import tempfile

import pytest


SCRIPT_SOURCE = Path(__file__).parents[1] / "scripts" / "Invoke-DevPr.ps1"


def run(
    *args: str, cwd: Path, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    with tempfile.TemporaryDirectory() as capture_directory:
        command = ["pwsh", "-NoLogo", "-NoProfile", "-File", str(SCRIPT_SOURCE), *args]
        stdout_path = Path(capture_directory) / "stdout.txt"
        stderr_path = Path(capture_directory) / "stderr.txt"
        with (
            stdout_path.open("w", encoding="utf-8") as stdout_file,
            stderr_path.open("w", encoding="utf-8") as stderr_file,
        ):
            result = subprocess.run(
                command,
                cwd=cwd,
                env=env,
                stdout=stdout_file,
                stderr=stderr_file,
                text=True,
                encoding="utf-8",
                check=False,
            )
        return subprocess.CompletedProcess(
            result.args,
            result.returncode,
            stdout_path.read_text(encoding="utf-8"),
            stderr_path.read_text(encoding="utf-8"),
        )


def git(cwd: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args], cwd=cwd, text=True, encoding="utf-8", capture_output=True, check=True
    )
    return result.stdout.strip()


@pytest.fixture
def repository(tmp_path: Path) -> Path:
    repo = tmp_path / "repository with spaces"
    repo.mkdir()
    git(repo, "init", "-b", "main")
    git(repo, "config", "user.name", "Test User")
    git(repo, "config", "user.email", "test@example.invalid")
    (repo / "tracked one.txt").write_text("one\n", encoding="utf-8")
    (repo / "tracked two.txt").write_text("two\n", encoding="utf-8")
    (repo / ".gitignore").write_text("logs/\n", encoding="utf-8")
    git(repo, "add", ".gitignore", "tracked one.txt", "tracked two.txt")
    git(repo, "commit", "-m", "initial")
    git(repo, "checkout", "-b", "feature/test")
    return repo


def combined(result: subprocess.CompletedProcess[str]) -> str:
    return result.stdout + result.stderr


def test_validate_accepts_clean_tree_and_repeated_calls(repository: Path) -> None:
    first = run("-Action", "validate", "-RepositoryRoot", str(repository), cwd=repository)
    second = run("-Action", "validate", "-RepositoryRoot", str(repository), cwd=repository)
    assert first.returncode == second.returncode == 0
    assert "STATUS: PASS" in first.stdout


def test_validate_blocks_dirty_tree(repository: Path) -> None:
    (repository / "tracked one.txt").write_text("dirty\n", encoding="utf-8")
    result = run("-Action", "validate", "-RepositoryRoot", str(repository), cwd=repository)
    assert result.returncode != 0
    assert "STATUS: BLOCKED" in combined(result)


def test_commit_stages_only_explicit_files(repository: Path) -> None:
    (repository / "tracked one.txt").write_text("changed one\n", encoding="utf-8")
    (repository / "tracked two.txt").write_text("changed two\n", encoding="utf-8")
    result = run(
        "-Action",
        "commit",
        "-RepositoryRoot",
        str(repository),
        "-Files",
        "tracked one.txt",
        "-Message",
        "explicit file",
        cwd=repository,
    )
    assert result.returncode == 0
    assert git(repository, "show", "--pretty=", "--name-only", "HEAD") == "tracked one.txt"
    assert git(repository, "status", "--short") == 'M "tracked two.txt"'


def test_commit_is_idempotent_when_nothing_changed(repository: Path) -> None:
    result = run(
        "-Action",
        "commit",
        "-RepositoryRoot",
        str(repository),
        "-Files",
        "tracked one.txt",
        "-Message",
        "nothing",
        cwd=repository,
    )
    assert result.returncode == 0
    assert "NOOP" in result.stdout


def write_fake_gh(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    executable = tmp_path / "fake-gh.ps1"
    executable.write_text(
        r"""$scenario = $env:FAKE_GH_SCENARIO
$sha = $env:FAKE_HEAD_SHA
$joined = $args -join ' '
if (-not [string]::IsNullOrWhiteSpace($env:FAKE_CALLS_FILE)) {
    [System.IO.File]::AppendAllText($env:FAKE_CALLS_FILE, $joined + [Environment]::NewLine)
}
if ($scenario -eq 'permissions' -and $joined.Contains('repos/acme/project')) { '{"permissions":{"push":false}}'; exit 0 }
if ($scenario -eq 'permissions-unknown' -and $joined.Contains('repos/acme/project')) { '{"permissions":{}}'; exit 0 }
if ($args[0] -eq 'pr' -and $args[1] -eq 'view') {
    if ($scenario -eq 'pr-api-error') { [Console]::Error.WriteLine('unavailable'); exit 1 }
    $mergeable = if ($scenario -eq 'conflict') { 'CONFLICTING' } elseif ($scenario -eq 'mergeable-unknown') { 'UNKNOWN' } else { 'MERGEABLE' }
    $number = if ($scenario -eq 'pr-number-mismatch') { 8 } else { 7 }
    $state = if ($scenario -eq 'pr-closed') { 'CLOSED' } else { 'OPEN' }
    $draft = $scenario -eq 'pr-draft'
    $reviewDecision = if ($scenario -eq 'protected-success') { 'APPROVED' } else { '' }
    $pr = @{number=$number;state=$state;isDraft=$draft;headRefOid=$sha;headRefName='feature/test';baseRefName='main';mergeable=$mergeable;reviewDecision=$reviewDecision}
    ConvertTo-Json -InputObject $pr -Compress -Depth 6
    exit 0
}
if ($args[0] -eq 'pr' -and $args[1] -eq 'checks') {
    if ($scenario -eq 'gates-running') { '[{"name":"quality","state":"IN_PROGRESS","bucket":"pending"}]' }
    elseif ($scenario -eq 'gates-failed') { '[{"name":"quality","state":"FAILURE","bucket":"fail"}]' }
    elseif ($scenario -eq 'gates-area-skipped') { '[{"name":"quality","state":"SUCCESS","bucket":"pass"},{"name":"real-formats","state":"SKIPPED","bucket":"skipping"}]' }
    elseif ($scenario -eq 'gates-quality-skipped') { '[{"name":"quality","state":"SKIPPED","bucket":"skipping"}]' }
    elseif ($scenario -eq 'gates-quality-missing') { '[{"name":"static","state":"SUCCESS","bucket":"pass"}]' }
    elseif ($scenario -eq 'gates-other-skipped') { '[{"name":"quality","state":"SUCCESS","bucket":"pass"},{"name":"security","state":"SKIPPED","bucket":"skipping"}]' }
    else { '[{"name":"quality","state":"SUCCESS","bucket":"pass"}]' }
    exit 0
}
if ($joined.Contains('branches/main/protection')) {
    if ($joined.Contains('--include')) {
        if ($scenario -eq 'protection-403-with-404-text') { 'HTTP/2.0 403 Forbidden'; [Console]::Error.WriteLine('request 404 API_SECRET_PAYLOAD'); exit 1 }
        if ($scenario -eq 'protection-500') { 'HTTP/2.0 500 Internal Server Error'; exit 1 }
        if ($scenario -eq 'protection-network') { [Console]::Error.WriteLine('network API_SECRET_PAYLOAD 404'); exit 1 }
        if ($scenario -eq 'protection' -or $scenario -eq 'protected-success') { 'HTTP/2.0 200 OK'; exit 0 }
        'HTTP/2.0 404 Not Found'; exit 1
    }
    if ($scenario -eq 'protection' -or $scenario -eq 'protected-success') { '{"required_pull_request_reviews":{"required_approving_review_count":1}}'; exit 0 }
    [Console]::Error.WriteLine('unexpected protection body request'); exit 9
}
if ($joined.Contains('rules/branches/main')) {
    if ($scenario -eq 'rules-effective' -or $scenario -eq 'protected-success') { '[{"type":"pull_request","parameters":{"required_approving_review_count":1}}]'; exit 0 }
    if ($scenario -eq 'rules-ambiguous' -or $scenario -eq 'rules-network') { [Console]::Error.WriteLine('effective rules unavailable API_SECRET_PAYLOAD'); exit 1 }
    '[]'
    exit 0
}
if ($joined.Contains('rulesets')) { [Console]::Error.WriteLine('ruleset pattern endpoint must not be used'); exit 99 }
if ($args[0] -eq 'pr' -and $args[1] -eq 'merge') {
    [System.IO.File]::WriteAllText($env:FAKE_MERGE_FILE, $joined)
    'merged'; exit 0
}
'{"permissions":{"push":true},"private_data":"API_SECRET_PAYLOAD"}'
""",
        encoding="utf-8",
    )
    env = os.environ.copy()
    env["FAKE_HEAD_SHA"] = "a" * 40
    env["FAKE_MERGE_FILE"] = str(tmp_path / "merge invocation.txt")
    env["FAKE_CALLS_FILE"] = str(tmp_path / "gh calls.txt")
    return executable, env


def pr_args(repository: Path, gh: Path, action: str) -> tuple[str, ...]:
    return (
        "-Action",
        action,
        "-RepositoryRoot",
        str(repository),
        "-GitHubExecutable",
        str(gh),
        "-Repository",
        "acme/project",
        "-PrNumber",
        "7",
        "-ExpectedHeadSha",
        "a" * 40,
    )


def test_preflight_reports_ready_and_never_mutates(repository: Path, tmp_path: Path) -> None:
    gh, env = write_fake_gh(tmp_path)
    env["FAKE_GH_SCENARIO"] = "protected-success"
    before_head = git(repository, "rev-parse", "HEAD")
    before_status = git(repository, "status", "--porcelain=v1")
    before_worktrees = git(repository, "worktree", "list", "--porcelain")

    result = run(
        *pr_args(repository, gh, "preflight"),
        "-ConfirmMerge",
        cwd=repository,
        env=env,
    )

    assert result.returncode == 0, combined(result)
    assert "PREFLIGHT: READY" in result.stdout
    assert not Path(env["FAKE_MERGE_FILE"]).exists()
    calls = Path(env["FAKE_CALLS_FILE"]).read_text(encoding="utf-8")
    assert "pr merge" not in calls
    assert "workflow run" not in calls
    assert "--method POST" not in calls
    assert git(repository, "rev-parse", "HEAD") == before_head
    assert git(repository, "status", "--porcelain=v1") == before_status
    assert git(repository, "worktree", "list", "--porcelain") == before_worktrees


@pytest.mark.parametrize(
    "scenario",
    [
        "pr-number-mismatch",
        "pr-closed",
        "pr-draft",
        "gates-running",
        "gates-failed",
        "permissions",
        "permissions-unknown",
        "protection",
        "rules-effective",
        "rules-ambiguous",
        "protection-403-with-404-text",
        "protection-500",
        "protection-network",
        "conflict",
        "mergeable-unknown",
        "pr-api-error",
    ],
)
def test_preflight_fails_closed(repository: Path, tmp_path: Path, scenario: str) -> None:
    gh, env = write_fake_gh(tmp_path)
    env["FAKE_GH_SCENARIO"] = scenario
    result = run(*pr_args(repository, gh, "preflight"), cwd=repository, env=env)
    assert result.returncode != 0
    assert "PREFLIGHT: READY" not in combined(result)
    assert not Path(env["FAKE_MERGE_FILE"]).exists()


@pytest.mark.parametrize("scenario", ["gates-running", "conflict"])
def test_preflight_and_merge_share_readiness_failures(
    repository: Path, tmp_path: Path, scenario: str
) -> None:
    results = []
    for action in ("preflight", "merge"):
        gh, env = write_fake_gh(tmp_path)
        env["FAKE_GH_SCENARIO"] = scenario
        extra = ("-ConfirmMerge",) if action == "merge" else ()
        results.append(
            run(
                *pr_args(repository, gh, action),
                *extra,
                cwd=repository,
                env=env,
            )
        )
    assert results[0].returncode == results[1].returncode
    preflight_cause = combined(results[0]).split("CAUSE: ", 1)[1].splitlines()[0]
    merge_cause = combined(results[1]).split("CAUSE: ", 1)[1].splitlines()[0]
    assert preflight_cause == merge_cause


@pytest.mark.parametrize(
    ("scenario", "action", "expected"),
    [
        ("permissions", "publish", "BLOCKED"),
        ("gates-running", "gates", "BLOCKED"),
        ("gates-failed", "gates", "FAIL"),
        ("conflict", "merge", "MergefÃ¤higkeit"),
        ("protection", "merge", "Branch-Protection"),
        ("rules-effective", "merge", "Ruleset"),
        ("rules-ambiguous", "merge", "wirksame GitHub-Regeln"),
        ("protection-403-with-404-text", "merge", "Branch-Protection"),
        ("protection-500", "merge", "Branch-Protection"),
        ("protection-network", "merge", "Branch-Protection"),
    ],
)
def test_github_safety_failures_are_closed(
    repository: Path, tmp_path: Path, scenario: str, action: str, expected: str
) -> None:
    gh, env = write_fake_gh(tmp_path)
    env["FAKE_GH_SCENARIO"] = scenario
    result = run(
        "-Action",
        action,
        "-RepositoryRoot",
        str(repository),
        "-GitHubExecutable",
        str(gh),
        "-Repository",
        "acme/project",
        "-PrNumber",
        "7",
        "-ExpectedHeadSha",
        "a" * 40,
        "-ConfirmMerge",
        cwd=repository,
        env=env,
    )
    assert result.returncode != 0
    assert expected.lower() in combined(result).lower()


def test_merge_rejects_mismatched_head_sha(repository: Path, tmp_path: Path) -> None:
    gh, env = write_fake_gh(tmp_path)
    result = run(
        "-Action",
        "merge",
        "-RepositoryRoot",
        str(repository),
        "-GitHubExecutable",
        str(gh),
        "-Repository",
        "acme/project",
        "-PrNumber",
        "7",
        "-ExpectedHeadSha",
        "b" * 40,
        "-ConfirmMerge",
        cwd=repository,
        env=env,
    )
    assert result.returncode != 0
    assert "Head-SHA" in combined(result)


def test_merge_succeeds_without_attestations_and_binds_expected_sha(
    repository: Path, tmp_path: Path
) -> None:
    gh, env = write_fake_gh(tmp_path)
    result = run(
        "-Action",
        "merge",
        "-RepositoryRoot",
        str(repository),
        "-GitHubExecutable",
        str(gh),
        "-Repository",
        "acme/project",
        "-PrNumber",
        "7",
        "-ExpectedHeadSha",
        "a" * 40,
        "-ConfirmMerge",
        cwd=repository,
        env=env,
    )
    assert result.returncode == 0, combined(result)
    invocation = Path(env["FAKE_MERGE_FILE"]).read_text(encoding="utf-8")
    assert "--match-head-commit " + "a" * 40 in invocation
    calls = Path(env["FAKE_CALLS_FILE"]).read_text(encoding="utf-8")
    assert "comments" not in calls
    assert "events" not in calls
    assert "repo view" not in calls
    assert "--admin" not in invocation


def test_logs_never_persist_api_payloads_or_error_details(repository: Path, tmp_path: Path) -> None:
    gh, env = write_fake_gh(tmp_path)
    env["FAKE_GH_SCENARIO"] = "protection-403-with-404-text"
    result = run(
        "-Action",
        "merge",
        "-RepositoryRoot",
        str(repository),
        "-GitHubExecutable",
        str(gh),
        "-Repository",
        "acme/project",
        "-PrNumber",
        "7",
        "-ExpectedHeadSha",
        "a" * 40,
        "-ConfirmMerge",
        cwd=repository,
        env=env,
    )
    assert result.returncode != 0
    assert "API_SECRET_PAYLOAD" not in combined(result)
    logs = list((repository / "logs" / "dev-pr").glob("*.log"))
    assert len(logs) == 1
    log = logs[0].read_text(encoding="utf-8")
    assert "API_SECRET_PAYLOAD" not in log
    assert "private_data" not in log


def test_cleanup_refuses_main_and_unrelated_branch(repository: Path) -> None:
    for branch in ("main", "other/topic"):
        result = run(
            "-Action",
            "cleanup",
            "-RepositoryRoot",
            str(repository),
            "-Branch",
            branch,
            cwd=repository,
        )
        assert result.returncode != 0
        assert "BLOCKED" in combined(result)


def test_cleanup_deletes_merged_feature_branch(repository: Path) -> None:
    git(repository, "checkout", "main")
    git(repository, "branch", "feature/merged")
    result = run(
        "-Action",
        "cleanup",
        "-RepositoryRoot",
        str(repository),
        "-Branch",
        "feature/merged",
        cwd=repository,
    )
    assert result.returncode == 0
    assert "feature/merged" not in git(repository, "branch", "--list")


def test_merge_requires_confirmation_but_preflight_does_not(
    repository: Path, tmp_path: Path
) -> None:
    gh, env = write_fake_gh(tmp_path)
    preflight = run(*pr_args(repository, gh, "preflight"), cwd=repository, env=env)
    assert preflight.returncode == 0, combined(preflight)
    merge = run(*pr_args(repository, gh, "merge"), cwd=repository, env=env)
    assert merge.returncode == 3
    assert "ConfirmMerge" in combined(merge)
    assert not Path(env["FAKE_MERGE_FILE"]).exists()


@pytest.mark.parametrize(
    ("scenario", "exit_code"),
    [
        ("gates-area-skipped", 0),
        ("gates-quality-skipped", 3),
        ("gates-quality-missing", 3),
        ("gates-other-skipped", 3),
    ],
)
def test_gates_require_quality_success_before_accepting_skipped_areas(
    repository: Path, tmp_path: Path, scenario: str, exit_code: int
) -> None:
    gh, env = write_fake_gh(tmp_path)
    env["FAKE_GH_SCENARIO"] = scenario
    result = run(
        "-Action",
        "gates",
        "-RepositoryRoot",
        str(repository),
        "-GitHubExecutable",
        str(gh),
        "-Repository",
        "acme/project",
        "-PrNumber",
        "7",
        "-ExpectedHeadSha",
        "a" * 40,
        cwd=repository,
        env=env,
    )
    assert result.returncode == exit_code
