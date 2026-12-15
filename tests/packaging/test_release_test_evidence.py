"""Release test evidence decisions with fake API and local commands; no hardware."""

from http.client import IncompleteRead
import io
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[2]
HELPER = runpy.run_path(str(ROOT / "scripts/release_test_evidence.py"))
CI = HELPER["github_evidence"]
LOCAL = HELPER["local_evidence"]
COMMIT = "a" * 40
REPO = "owner/wavegen-tool"


def test_cloud_evidence_uses_exact_successful_push_and_full_step(monkeypatch):
    monkeypatch.setenv("GITHUB_REPOSITORY", REPO)
    run = dict(id=42, run_number=7, run_attempt=2, head_sha=COMMIT, event="push",
               head_branch="main", path=".github/workflows/tests.yml",
               repository={"full_name": REPO}, head_repository={"full_name": REPO},
               status="completed", conclusion="success")
    full = dict(id=10, name=HELPER["FULL_TEST_JOB"], status="completed",
                head_sha=COMMIT, conclusion="success", run_id=42, run_attempt=2,
                steps=[dict(name=HELPER["FULL_TEST_STEP"], status="completed", conclusion="success")])
    unrelated = dict(id=11, name="Optional compatibility job", status="completed",
                     head_sha=COMMIT, conclusion="skipped", run_id=42, run_attempt=2)
    jobs = [full, unrelated]
    requests = []
    refreshed = {}
    runs = [run]

    def get(path):
        requests.append(path)
        if "/workflows/" in path:
            return {"total_count": len(runs), "workflow_runs": runs}
        if "/jobs?" in path:
            return {"total_count": len(jobs), "jobs": jobs}
        return dict(run, **refreshed)

    result = CI(REPO, COMMIT, get)
    assert result["source"] == "github" and result["commit_sha"] == COMMIT
    assert (result["run_id"], result["run_attempt"], result["job_id"]) == (42, 2, 10)
    HELPER["validate_evidence"](result, COMMIT, "Auto")
    assert f"head_sha={COMMIT}" in requests[0] and "event=push" in requests[0]
    assert "filter=latest" in requests[1]

    # A partial rerun may retain successful jobs from an earlier attempt.
    unrelated["run_attempt"] = 1
    assert CI(REPO, COMMIT, get)["run_attempt"] == 2
    full["run_attempt"] = 1
    assert CI(REPO, COMMIT, get) is None
    unrelated["run_attempt"] = 2
    # A successful unrelated rerun cannot lend its attempt to old full evidence.
    assert CI(REPO, COMMIT, get) is None
    full["run_attempt"] = 2
    full["run_id"] = 99
    assert CI(REPO, COMMIT, get) is None
    full["run_id"] = 42
    full["id"] = None
    assert CI(REPO, COMMIT, get) is None
    full["id"] = 10
    refreshed.update(run_attempt=3)
    assert CI(REPO, COMMIT, get) is None
    refreshed.update(status="completed", conclusion="failure")
    with pytest.raises(HELPER["CiFailure"]):
        CI(REPO, COMMIT, get)
    refreshed.clear()
    full["steps"][0]["conclusion"] = "skipped"
    assert CI(REPO, COMMIT, get) is None
    full["steps"][0]["conclusion"] = "success"
    full["conclusion"] = "skipped"
    assert CI(REPO, COMMIT, get) is None
    full["conclusion"] = "success"

    # A known failed job is not hidden by malformed or incomplete results.
    for status, conclusion in (("in_progress", None), ("completed", "cancelled"),
                               ("completed", "skipped"), ("completed", "success")):
        run.update(status=status, conclusion=conclusion)
        if conclusion != "success":
            assert CI(REPO, COMMIT, get) is None
        for failure in ("failure", "timed_out"):
            full["conclusion"] = failure
            jobs.insert(0, {})
            with pytest.raises(HELPER["CiFailure"]):
                CI(REPO, COMMIT, get)
            jobs.pop(0)
        full["conclusion"] = "success"
    run.update(status="completed", conclusion="success")

    old_failure = dict(run, id=41, run_number=6, conclusion="failure")
    runs.append(old_failure)
    # Only a newer complete success may supersede a known failure.
    assert CI(REPO, COMMIT, get)["run_id"] == 42
    for conclusion in ("cancelled", "skipped", None):
        run["conclusion"] = conclusion
        with pytest.raises(HELPER["CiFailure"]):
            CI(REPO, COMMIT, get)
    run["conclusion"] = "success"
    full["steps"][0]["conclusion"] = "skipped"
    with pytest.raises(HELPER["CiFailure"]):
        CI(REPO, COMMIT, get)
    full["steps"][0]["conclusion"] = "success"

    def unavailable(path):
        if "/jobs?" in path:
            raise OSError("fixture")
        return get(path)

    with pytest.raises(HELPER["CiFailure"]):
        CI(REPO, COMMIT, unavailable)
    runs.pop()
    assert CI(REPO, COMMIT, unavailable) is None
    for field, value in (("head_sha", "b" * 40), ("event", "pull_request"),
                         ("head_branch", "other"), ("path", "other.yml"),
                         ("repository", {"full_name": "other/repo"})):
        original = run[field]
        run[field] = value
        assert CI(REPO, COMMIT, get) is None
        run[field] = original


def test_cloud_evidence_does_not_skip_newer_incomplete_runs(monkeypatch, tmp_path):
    def run(number, conclusion, status="completed"):
        return dict(id=number, run_number=number, run_attempt=1, head_sha=COMMIT,
                    event="push", head_branch="main", path=".github/workflows/tests.yml",
                    repository={"full_name": REPO}, head_repository={"full_name": REPO},
                    status=status, conclusion=conclusion)

    def job(number, conclusion="success"):
        return dict(id=number * 10, name=HELPER["FULL_TEST_JOB"], status="completed",
                    head_sha=COMMIT, run_id=number, run_attempt=1, conclusion=conclusion,
                    steps=[dict(name=HELPER["FULL_TEST_STEP"], status="completed",
                                conclusion="success")])

    runs = [run(3, "cancelled"), run(2, "cancelled"), run(1, "success")]
    jobs = {3: [], 2: [], 1: [job(1)]}
    unavailable = set()
    queried = []

    def get(path):
        if "/workflows/" in path:
            return {"total_count": len(runs), "workflow_runs": runs}
        number = int(path.split("/runs/")[1].split("/")[0])
        if "/jobs?" in path:
            queried.append(number)
            if number in unavailable:
                raise OSError("fixture")
            return {"total_count": len(jobs[number]), "jobs": jobs[number]}
        return next(item for item in runs if item["id"] == number)

    # Pending/cancelled/skipped newest evidence requires fresh tests, even
    # when an older successful run exists.
    for status, conclusion in (("completed", "cancelled"), ("in_progress", None),
                               ("completed", "skipped")):
        runs[0].update(status=status, conclusion=conclusion)
        queried.clear()
        assert CI(REPO, COMMIT, get) is None
        assert queried == [3, 2, 1]

    # The known failed job between newest and older success blocks fallback.
    jobs[2] = [job(2, "failure")]
    for missing_newest in (False, True):
        unavailable.clear()
        if missing_newest:
            unavailable.add(3)
        with pytest.raises(HELPER["CiFailure"]) as error:
            CI(REPO, COMMIT, get)
        assert error.value.run_id == 2
    unavailable.clear()

    # A newer complete qualifying run can supersede earlier failures.
    runs[0].update(status="completed", conclusion="success")
    jobs[3] = [job(3)]
    assert CI(REPO, COMMIT, get)["run_id"] == 3

    # An overall green run is not a supersession boundary until the full
    # evidence qualifies. Auto must not run fresh tests over a failed job.
    select = HELPER["select_evidence"]
    run_dir = tmp_path / "run-1"
    run_dir.mkdir()
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setitem(select.__globals__, "clean_source", lambda commit: None)
    monkeypatch.setitem(select.__globals__, "cloud_evidence",
                        lambda commit, token: CI(REPO, commit, get))
    calls = []
    for missing_newest in (False, True):
        jobs[3][0]["steps"][0]["conclusion"] = "success" if missing_newest else "skipped"
        unavailable.clear()
        if missing_newest:
            unavailable.add(3)
        queried.clear()
        attempt = {}
        with pytest.raises(HELPER["CiFailure"]) as error:
            select(COMMIT, "Auto", run_dir, calls.append, attempt)
        assert error.value.run_id == 2
        assert queried == [3, 2]
        assert attempt["failure_kind"] == "ci_failure" and not attempt["fallback"]
        assert not calls and not (tmp_path / "test-evidence.json").exists()
    unavailable.clear()
    jobs[3][0]["steps"][0]["conclusion"] = "skipped"
    jobs[2] = []
    # An older complete success ends the failure search but does not become
    # reusable when a newer run lacks full evidence.
    queried.clear()
    assert CI(REPO, COMMIT, get) is None
    assert queried == [3, 2, 1]
    jobs[3][0]["steps"][0]["conclusion"] = "success"
    jobs[2] = [job(2, "failure")]
    queried.clear()
    assert CI(REPO, COMMIT, get)["run_id"] == 3
    assert queried == [3]

    # Match Meters' exception: a complete success after an older failed run
    # remains usable behind newer incomplete runs, unless those contain a
    # failed job or cannot be checked.
    runs[:] = [run(5, "cancelled"), run(4, "cancelled"), run(3, "success"),
               run(2, "failure")]
    jobs.update({5: [], 4: []})
    assert CI(REPO, COMMIT, get)["run_id"] == 3
    jobs[4] = [job(4, "failure")]
    with pytest.raises(HELPER["CiFailure"]) as error:
        CI(REPO, COMMIT, get)
    assert error.value.run_id == 4
    jobs[4] = []
    unavailable.add(4)
    with pytest.raises(HELPER["CiFailure"]):
        CI(REPO, COMMIT, get)


def test_cloud_api_failure_or_local_environment_falls_back(monkeypatch):
    cloud = HELPER["cloud_evidence"]
    monkeypatch.setenv("GITHUB_REPOSITORY", REPO)
    monkeypatch.setenv("GITHUB_SHA", COMMIT)
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    calls = []

    def unavailable(*args, **kwargs):
        calls.append(args)
        raise OSError("unavailable")

    monkeypatch.setitem(cloud.__globals__, "urlopen", unavailable)
    assert cloud(COMMIT, "token") is None and not calls
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert cloud(COMMIT, "token") is None and len(calls) == 1

    class Truncated(io.BytesIO):
        def read(self, *args):
            raise IncompleteRead(b"partial")

    for response in (Truncated(), io.BytesIO(b"invalid json")):
        monkeypatch.setitem(cloud.__globals__, "urlopen", lambda *a, **kw: response)
        assert cloud(COMMIT, "token") is None


def test_local_evidence_reuse_invalidation_and_failure(monkeypatch, tmp_path):
    run_dir = tmp_path / "run-1"
    run_dir.mkdir()
    cache = tmp_path / "test-evidence.json"
    calls = []
    env = ["a" * 64]
    monkeypatch.setitem(LOCAL.__globals__, "clean_source", lambda commit: None)
    monkeypatch.setitem(LOCAL.__globals__, "environment", lambda: env[0])
    assert LOCAL(COMMIT, "Auto", run_dir, calls.append)["reused"] is False
    assert LOCAL(COMMIT, "Auto", run_dir, calls.append)["reused"] is True
    assert len(calls) == 1
    assert LOCAL(COMMIT, "Full", run_dir, calls.append)["reused"] is False
    assert LOCAL("b" * 40, "Auto", run_dir, calls.append)["reused"] is False
    env[0] = "b" * 64
    assert LOCAL("b" * 40, "Auto", run_dir, calls.append)["reused"] is False
    for profile in ("windows-no-hardware-v1", "windows-no-hardware-v2"):
        old = json.loads(cache.read_text(encoding="utf-8"))
        old["profile"] = profile
        cache.write_text(json.dumps(old), encoding="utf-8")
        assert LOCAL("b" * 40, "Auto", run_dir, calls.append)["reused"] is False
    cache.write_text("invalid", encoding="utf-8")
    assert LOCAL("b" * 40, "Auto", run_dir, calls.append)["reused"] is False
    invalid = json.loads(cache.read_text(encoding="utf-8"))
    invalid["hardware_touched"] = 0
    cache.write_text(json.dumps(invalid), encoding="utf-8")
    assert LOCAL("b" * 40, "Auto", run_dir, calls.append)["reused"] is False
    assert len(calls) == 8

    def fail(_):
        raise subprocess.CalledProcessError(1, "pytest")

    with pytest.raises(subprocess.CalledProcessError):
        LOCAL("b" * 40, "Full", run_dir, fail)
    assert not cache.exists()


def test_actions_fresh_tests_do_not_read_or_write_local_cache(monkeypatch, tmp_path):
    run_dir = tmp_path / "run-1"
    run_dir.mkdir()
    cache = tmp_path / "test-evidence.json"
    monkeypatch.setitem(LOCAL.__globals__, "clean_source", lambda commit: None)
    monkeypatch.setitem(LOCAL.__globals__, "environment", lambda: "a" * 64)
    calls = []
    LOCAL(COMMIT, "Auto", run_dir, calls.append)
    prior = cache.read_bytes()
    for mode in ("Auto", "Full"):
        assert LOCAL(COMMIT, mode, run_dir, calls.append, cache_enabled=False)["reused"] is False
        assert cache.read_bytes() == prior
    cache.unlink()
    LOCAL(COMMIT, "Auto", run_dir, calls.append, cache_enabled=False)
    assert not cache.exists() and len(calls) == 4


@pytest.mark.parametrize("hidden", ["sparse", "skip-worktree", "assume-unchanged"])
def test_incomplete_checkout_cannot_create_or_reuse_evidence(monkeypatch, tmp_path, hidden):
    repo = tmp_path / "repo"
    repo.mkdir()
    monkeypatch.setitem(LOCAL.__globals__, "ROOT", repo)

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=repo, text=True).strip()

    git("init", "-q")
    scripts = repo / "scripts"
    scripts.mkdir()
    (scripts / "keep.txt").write_text("fixture\n", encoding="utf-8")
    target = repo / "tests/test_fixture.py"
    target.parent.mkdir()
    target.write_text("def test_fixture(): pass\n", encoding="utf-8")
    git("add", ".")
    git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
        "-c", "commit.gpgsign=false", "commit", "-qm", "fixture")
    commit = git("rev-parse", "HEAD")
    run_dir = tmp_path / "run-1"
    run_dir.mkdir()
    cache = tmp_path / "test-evidence.json"
    monkeypatch.setitem(LOCAL.__globals__, "environment", lambda: "a" * 64)
    calls = []

    def hide(_=None):
        if hidden == "sparse":
            git("sparse-checkout", "set", "--no-cone", "/scripts/")
        else:
            git("update-index", "--" + hidden, "tests/test_fixture.py")
            target.unlink()
        assert not target.exists()
        assert not git("status", "--porcelain", "--untracked-files=all")

    def restore():
        if hidden == "sparse":
            git("sparse-checkout", "disable")
        else:
            git("update-index", "--no-" + hidden, "tests/test_fixture.py")
            git("checkout", "--", "tests/test_fixture.py")
        assert target.is_file()

    monkeypatch.chdir(scripts)
    assert LOCAL(commit, "Full", run_dir, calls.append)["reused"] is False
    valid = cache.read_bytes()
    for caller in (repo, scripts, tmp_path):
        monkeypatch.chdir(caller)
        assert LOCAL(commit, "Auto", run_dir, calls.append)["reused"] is True
    hide()
    for caller in (scripts, repo, tmp_path):
        monkeypatch.chdir(caller)
        cache.write_bytes(valid)
        for mode in ("Auto", "Full"):
            with pytest.raises(RuntimeError, match="complete Git checkout"):
                LOCAL(commit, mode, run_dir, calls.append)
        assert calls == [run_dir] and not cache.exists()
    restore()
    monkeypatch.chdir(repo)
    assert LOCAL(commit, "Auto", run_dir, calls.append)["reused"] is False
    monkeypatch.chdir(scripts)
    with pytest.raises(RuntimeError, match="complete Git checkout"):
        LOCAL(commit, "Full", run_dir, hide)
    assert not cache.exists()
    restore()


def test_tool_paths_and_python_environment_invalidate_local_evidence(monkeypatch, tmp_path):
    run_dir = tmp_path / "run-1"
    run_dir.mkdir()
    tools = {name: str(tmp_path / name) for name in ("node", "pwsh", "powershell.exe")}
    calls = []
    monkeypatch.delenv("PYTHONOPTIMIZE", raising=False)
    monkeypatch.delenv("PYTHONPATH", raising=False)
    monkeypatch.setattr(HELPER["shutil"], "which", tools.get)
    monkeypatch.setitem(LOCAL.__globals__, "checked_output", lambda *args: "1.2.3")
    monkeypatch.setitem(LOCAL.__globals__, "clean_source", lambda commit: None)
    assert LOCAL(COMMIT, "Auto", run_dir, calls.append)["reused"] is False
    assert LOCAL(COMMIT, "Auto", run_dir, calls.append)["reused"] is True
    for name in tools:
        tools[name] = str(tmp_path / "other" / name)
        assert LOCAL(COMMIT, "Auto", run_dir, calls.append)["reused"] is False
    assert len(calls) == 4
    external = tmp_path / "external"
    external.mkdir()
    (external / "wavegen_release_import_fixture.py").write_text("VALUE = 0\n", encoding="utf-8")
    monkeypatch.setenv("PYTHONPATH", str(external))
    output = subprocess.check_output(
        [sys.executable, "-c", "import wavegen_release_import_fixture as m; print(m.VALUE)"],
        text=True,
    )
    assert output.strip() == "0"
    with pytest.raises(RuntimeError, match="PYTHONPATH"):
        LOCAL(COMMIT, "Auto", run_dir, calls.append)
    assert len(calls) == 4
    monkeypatch.setenv("PYTHONPATH", "")
    assert LOCAL(COMMIT, "Auto", run_dir, calls.append)["reused"] is True
    monkeypatch.setenv("PYTHONPATH", str(external))
    with pytest.raises(RuntimeError, match="PYTHONPATH"):
        LOCAL(COMMIT, "Full", run_dir, calls.append)
    assert not (tmp_path / "test-evidence.json").exists()
    monkeypatch.delenv("PYTHONPATH")
    assert LOCAL(COMMIT, "Auto", run_dir, calls.append)["reused"] is False
    monkeypatch.setenv("PYTHONOPTIMIZE", "1")
    with pytest.raises(RuntimeError, match="optimization"):
        LOCAL(COMMIT, "Full", run_dir, calls.append)
    assert not (tmp_path / "test-evidence.json").exists()


def test_changed_source_during_tests_cannot_create_evidence(monkeypatch, tmp_path):
    run_dir = tmp_path / "run-1"
    run_dir.mkdir()
    clean = True

    def check(commit):
        if not clean:
            raise RuntimeError("dirty")

    def run(_):
        nonlocal clean
        clean = False

    monkeypatch.setitem(LOCAL.__globals__, "clean_source", check)
    monkeypatch.setitem(LOCAL.__globals__, "environment", lambda: "a" * 64)
    with pytest.raises(RuntimeError, match="dirty"):
        LOCAL(COMMIT, "Auto", run_dir, run)
    assert not (tmp_path / "test-evidence.json").exists()


@pytest.mark.parametrize("mode, remote", [("Auto", True), ("Auto", False), ("Full", True)])
def test_select_evidence_source(monkeypatch, tmp_path, mode, remote):
    select = HELPER["select_evidence"]
    run_dir = tmp_path / "run-1"
    run_dir.mkdir()
    monkeypatch.setenv("WAVEGEN_RELEASE_CI_TOKEN", "fixture-token")
    monkeypatch.delenv("GITHUB_REPOSITORY", raising=False)
    calls = []
    monkeypatch.setitem(select.__globals__, "clean_source", lambda commit: None)

    def cloud(commit, token):
        calls.append("cloud")
        assert token == "fixture-token"
        if remote:
            return HELPER["evidence"](commit, "github", HELPER["CI_PROFILE"],
                                      reused=True, repository=REPO, run_id=42, run_attempt=1, job_id=10)
        return None

    def local(commit, requested_mode, directory, run_tests, *, cache_enabled=True):
        assert not cache_enabled
        calls.append("local")
        assert requested_mode == mode and directory == run_dir
        assert "WAVEGEN_RELEASE_CI_TOKEN" not in os.environ
        return HELPER["evidence"](commit, "local", HELPER["LOCAL_PROFILE"],
                                  reused=False, environment="a" * 64)

    monkeypatch.setitem(select.__globals__, "cloud_evidence", cloud)
    monkeypatch.setitem(select.__globals__, "local_evidence", local)
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    attempt = {}
    result = select(COMMIT, mode, run_dir, None, attempt)
    assert attempt == dict(source=result["source"], status="passed",
                           fallback=mode == "Auto" and not remote, failure_kind=None)
    assert calls == (["local"] if mode == "Full" else ["cloud"] if remote else ["cloud", "local"])
    assert result["source"] == ("github" if calls[-1] == "cloud" else "local")


def test_invalid_evidence_is_not_accepted():
    validate = HELPER["validate_evidence"]
    candidate = HELPER["evidence"](COMMIT, "local", HELPER["LOCAL_PROFILE"],
                                   reused=True, environment="a" * 64)
    validate(candidate, COMMIT, "Auto")
    for changes in ({"commit_sha": "b" * 40}, {"hardware_touched": 0},
                    {"status": "failed"}, {"profile": "windows-no-hardware-v1"},
                    {"profile": "windows-no-hardware-v2"}, {"reused": "true"}):
        with pytest.raises(RuntimeError):
            validate(dict(candidate, **changes), COMMIT, "Auto")
    with pytest.raises(RuntimeError):
        validate(candidate, COMMIT, "Full")


@pytest.mark.parametrize("ci_failure", [True, False])
def test_failed_attempt_keeps_safe_source_and_never_builds_evidence(monkeypatch, tmp_path, ci_failure):
    select = HELPER["select_evidence"]
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setitem(select.__globals__, "clean_source", lambda commit: None)
    attempt = {}

    def cloud(*_):
        if ci_failure:
            raise HELPER["CiFailure"]("private diagnostic", 42, "private job")
        return None

    def local(commit, mode, directory, run_tests, *, cache_enabled=True):
        assert not cache_enabled
        run_tests(directory)
        pytest.fail("failed tests must not return evidence")

    def fail(_):
        raise RuntimeError("private diagnostic")

    monkeypatch.setitem(select.__globals__, "cloud_evidence", cloud)
    monkeypatch.setitem(select.__globals__, "local_evidence", local)
    with pytest.raises(RuntimeError, match="private diagnostic"):
        select(COMMIT, "Auto", tmp_path, fail, attempt)
    expected = dict(source="github" if ci_failure else "local", status="failed",
                    fallback=not ci_failure,
                    failure_kind="ci_failure" if ci_failure else "test_failure")
    if ci_failure:
        expected["run_id"] = 42
    assert attempt == expected


def test_successful_attempt_consistency():
    validate = HELPER["validate_attempt"]
    local = HELPER["evidence"](COMMIT, "local", HELPER["LOCAL_PROFILE"],
                               reused=True, environment="a" * 64)
    attempt = dict(source="local", status="passed", fallback=False, failure_kind=None)
    validate(attempt, local, "Auto")
    with pytest.raises(RuntimeError):
        validate(dict(attempt, fallback=True), local, "Auto", fresh_actions=True)
    fresh = dict(local, reused=False)
    validate(dict(attempt, fallback=True), fresh, "Auto", fresh_actions=True)
    validate(attempt, fresh, "Full", fresh_actions=True)
    with pytest.raises(RuntimeError):
        validate(dict(attempt, fallback=True), fresh, "Full")
    with pytest.raises(RuntimeError):
        validate(attempt, fresh, "Auto", fresh_actions=True)
    for change in ({"source": "github"}, {"status": "failed"}, {"failure_kind": "test_failure"},
                   {"fallback": 0}):
        with pytest.raises(RuntimeError):
            validate(dict(attempt, **change), local, "Auto")
    with pytest.raises(RuntimeError):
        validate(None, local, "Auto")
