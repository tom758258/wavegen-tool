"""Require current no-hardware test evidence before formal release packaging."""

import hashlib
from http.client import HTTPException
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


ROOT = Path(__file__).resolve().parents[1]
LOCAL_PROFILE = "windows-no-hardware-v3"
CI_PROFILE = "github-tests-v1"
REQUIRED_JOBS = {
    "Code quality", "Detect affected test areas",
    "Windows PowerShell validation scripts (no hardware)",
    "Windows desktop package and native smoke",
    *(f"Linux Python {v}" for v in ("3.10", "3.11", "3.12", "3.13")),
    *(f"Windows Python {v}" for v in ("3.10", "3.12", "3.13")),
}
FULL_TEST_JOB = "Windows PowerShell validation scripts (no hardware)"
FULL_TEST_STEP = "Full release test evidence"


def evidence(commit, source, profile, **details):
    return dict(commit_sha=commit, source=source, profile=profile, status="passed",
                hardware_touched=False, **details)


class CiFailure(RuntimeError):
    def __init__(self, message, run_id, job=None):
        super().__init__(message)
        self.run_id = run_id
        self.job = job


def positive_integer(value):
    return type(value) is int and value > 0


def github_evidence(repo, commit, get):
    """Only main push Tests runs cover the exact checkout in every required job."""
    base = f"/repos/{repo}/actions"
    query = urlencode(dict(head_sha=commit, branch="main", event="push", per_page=100))
    failure_conclusions = ("failure", "timed_out", "action_required", "startup_failure", "stale")

    # A rerun may start between the run and jobs requests. Retry the pair once,
    # never wait for CI or reuse results attributed to a different attempt.
    minimum_run = (0, 0)
    for _ in range(2):
        response = get(f"{base}/workflows/tests.yml/runs?{query}")
        runs = response["workflow_runs"]
        if not isinstance(runs, list):
            return None
        matching = [r for r in runs if isinstance(r, dict) and r.get("head_sha") == commit
                    and r.get("event") == "push" and r.get("head_branch") == "main"
                    and r.get("path") == ".github/workflows/tests.yml"
                    and isinstance(r.get("repository"), dict)
                    and r["repository"].get("full_name") == repo
                    and isinstance(r.get("head_repository"), dict)
                    and r["head_repository"].get("full_name") == repo]
        if not matching:
            return None
        run = max(matching, key=lambda r: (
            r["run_number"] if positive_integer(r.get("run_number")) else 0,
            r["run_attempt"] if positive_integer(r.get("run_attempt")) else 0,
        ))
        run_id = run.get("id")
        attempt = run.get("run_attempt")
        conclusion = run.get("conclusion")
        if run.get("status") == "completed" and conclusion in failure_conclusions:
            raise CiFailure(f"Tests CI run {run_id} concluded {conclusion}", run_id)
        if not positive_integer(run_id):
            return None
        jobs_response = get(f"{base}/runs/{run_id}/jobs?filter=latest&per_page=100")
        jobs = jobs_response["jobs"]
        if not isinstance(jobs, list):
            return None
        # Missing fields in one record must not hide a known failure in another.
        # A job with unknown SHA is not evidence about this commit.
        for job in jobs:
            if (isinstance(job, dict) and job.get("head_sha") == commit
                    and (not positive_integer(job.get("run_id")) or job["run_id"] == run_id)
                    and job.get("status") == "completed"
                    and job.get("conclusion") in failure_conclusions):
                raise CiFailure(f"Tests CI job {job.get('name', 'unknown')} "
                                f"concluded {job['conclusion']}", run_id, job.get("name"))
        if (not positive_integer(attempt) or not positive_integer(run.get("run_number"))
                or response.get("total_count") != len(runs)
                or any(not positive_integer(r.get("run_number"))
                       or not positive_integer(r.get("run_attempt")) for r in matching)):
            return None
        if (run["run_number"], attempt) < minimum_run:
            return None
        newest_job_attempt = max(
            (j["run_attempt"] for j in jobs
             if isinstance(j, dict) and j.get("head_sha") == commit
             and j.get("run_id") == run_id and positive_integer(j.get("run_attempt"))),
            default=attempt,
        )
        if newest_job_attempt > attempt:
            minimum_run = (run["run_number"], newest_job_attempt)
            continue
        # Keep Wavegen's run refresh check as well as job-attempt provenance.
        latest = get(f"{base}/runs/{run_id}")
        if not isinstance(latest, dict) or latest.get("id") != run_id or latest.get("head_sha") != commit:
            return None
        if latest.get("status") == "completed" and latest.get("conclusion") in failure_conclusions:
            raise CiFailure(f"Tests CI run {run_id} concluded {latest['conclusion']}", run_id)
        if latest.get("run_attempt") != attempt:
            refreshed = latest.get("run_attempt")
            if positive_integer(refreshed) and refreshed > attempt:
                minimum_run = (run["run_number"], refreshed)
                continue
            return None
        if any(latest.get(key) != run.get(key) for key in ("status", "conclusion")):
            return None
        if (run.get("status") != "completed" or conclusion != "success"
                or jobs_response.get("total_count") != len(jobs)):
            return None
        by_name = {}
        for job in jobs:
            if (not isinstance(job, dict) or not isinstance(job.get("name"), str)
                    or job["name"] in by_name or job.get("head_sha") != commit
                    or not positive_integer(job.get("run_id")) or job["run_id"] != run_id
                    or not positive_integer(job.get("run_attempt")) or job["run_attempt"] > attempt
                    or job.get("status") != "completed"):
                return None
            name = job["name"]
            allowed = ("success",) if name in REQUIRED_JOBS else ("success", "skipped", "neutral", "cancelled")
            if job.get("conclusion") not in allowed:
                return None
            by_name[name] = job
        if (not REQUIRED_JOBS <= by_name.keys()
                or not any(j["run_attempt"] == attempt for j in jobs)):
            return None
        # Path-filtered green CI alone is not equivalent to full local tests.
        steps = by_name[FULL_TEST_JOB].get("steps")
        if not isinstance(steps, list):
            return None
        full_steps = [step for step in steps if isinstance(step, dict)
                      and step.get("name") == FULL_TEST_STEP]
        if (len(full_steps) != 1 or full_steps[0].get("status") != "completed"
                or full_steps[0].get("conclusion") != "success"):
            return None
        return evidence(commit, "github", CI_PROFILE, reused=True, repository=repo,
                        run_id=run_id, run_attempt=attempt)
    return None


def cloud_evidence(commit, token):
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    if (os.environ.get("GITHUB_ACTIONS") != "true" or not token
            or os.environ.get("GITHUB_SHA") != commit
            or not re.fullmatch(r"[\w.-]+/[\w.-]+", repo, flags=re.ASCII)):
        return None

    def get(path):
        request = Request("https://api.github.com" + path, headers={
            "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "wavegen-tool-acceptance",
        })
        with urlopen(request, timeout=15) as response:
            return json.load(response)

    try:
        return github_evidence(repo, commit, get)
    except (OSError, URLError, HTTPException, ValueError, KeyError, TypeError, AttributeError):
        print("Tests CI evidence unavailable; running local tests.", file=sys.stderr)
        return None


def verify_node_report(output):
    counts = dict(re.findall(r"^# (tests|pass|fail|cancelled|skipped|todo) (\d+)\s*$", output, re.M))
    if not (set(counts) == {"tests", "pass", "fail", "cancelled", "skipped", "todo"}
            and int(counts["tests"]) > 0 and counts["tests"] == counts["pass"]
            and all(counts[key] == "0" for key in ("fail", "cancelled", "skipped", "todo"))):
        raise RuntimeError("Required Node tests failed, were skipped or were missing")


def checked_output(*args):
    # Source checks must cover the same checkout as the release build.
    return subprocess.check_output(args, cwd=ROOT, text=True).strip()


def clean_source(commit):
    if (checked_output("git", "rev-parse", "HEAD") != commit
            or checked_output("git", "status", "--porcelain", "--untracked-files=all")):
        raise RuntimeError("Test evidence requires the same clean committed HEAD")
    sparse = checked_output("git", "config", "--bool", "--default", "false", "--get",
                            "core.sparseCheckout")
    entries = checked_output("git", "ls-files", "-v", "-z").split("\0")
    # Sparse checkout, skip-worktree and assume-unchanged can hide missing or changed files.
    if sparse != "false" or any(not entry.startswith("H ") for entry in entries if entry):
        raise RuntimeError("Release test evidence requires a complete Git checkout without hidden index flags")


def environment():
    if sys.flags.optimize or os.environ.get("PYTHONOPTIMIZE") not in (None, "", "0"):
        raise RuntimeError("Local release tests require Python optimization to be disabled")
    # External import paths can change code without changing installed package metadata.
    if os.environ.get("PYTHONPATH"):
        raise RuntimeError("Local release tests require PYTHONPATH to be unset or empty")
    details = {
        "python": sys.version, "executable": sys.executable, "platform": platform.platform(),
        "packages": sorted([d.metadata["Name"].lower(), d.version]
                           for d in importlib.metadata.distributions()),
    }
    ps_version = ("-NoProfile", "-Command", "$PSVersionTable.PSVersion.ToString()")
    for tool, args in (("node", ("--version",)), ("powershell.exe", ps_version), ("pwsh", ps_version)):
        path = shutil.which(tool)
        if not path:
            raise RuntimeError(f"Local release tests require {tool}")
        resolved = str(Path(path).resolve())
        details[tool] = [resolved, checked_output(resolved, *args)]
    # Do not put machine-specific paths or package inventories in shared reports.
    return hashlib.sha256(json.dumps(details, sort_keys=True).encode("utf-8")).hexdigest()


def local_cache(run_dir):
    cache = run_dir.parent / "test-evidence.json"
    if cache.is_symlink():
        raise RuntimeError("Test evidence cache must not be a symbolic link")
    return cache


def invalidate_local_evidence(run_dir):
    local_cache(run_dir).unlink(missing_ok=True)


def local_evidence(commit, mode, run_dir, run_tests):
    cache = local_cache(run_dir)
    if mode == "Full":
        invalidate_local_evidence(run_dir)
    clean_source(commit)
    fingerprint = environment()
    expected = evidence(commit, "local", LOCAL_PROFILE, environment=fingerprint)
    if mode == "Auto":
        try:
            cached = json.loads(cache.read_text(encoding="utf-8"))
            if json.dumps(cached, sort_keys=True) == json.dumps(expected, sort_keys=True):
                return dict(expected, reused=True)
        except (OSError, ValueError):
            pass
    # A failed forced rerun must not leave an older PASS available for reuse.
    cache.unlink(missing_ok=True)
    run_tests(run_dir)
    clean_source(commit)
    if environment() != fingerprint:
        raise RuntimeError("Test environment changed during validation")
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=cache.parent,
                                     delete=False) as stream:
        temporary = Path(stream.name)
        json.dump(expected, stream, ensure_ascii=True, indent=2)
        stream.write("\n")
    try:
        temporary.replace(cache)
    finally:
        temporary.unlink(missing_ok=True)
    return dict(expected, reused=False)


def validate_evidence(candidate, commit, mode):
    if (not isinstance(candidate, dict) or candidate.get("commit_sha") != commit
            or candidate.get("status") != "passed" or candidate.get("hardware_touched") is not False
            or type(candidate.get("reused")) is not bool or mode not in ("Auto", "Full")):
        raise RuntimeError("Acceptance lacks matching no-hardware test evidence")
    source, profile = candidate.get("source"), candidate.get("profile")
    if source == "local" and profile == LOCAL_PROFILE:
        fingerprint = candidate.get("environment")
        if not isinstance(fingerprint, str) or not re.fullmatch(r"[0-9a-f]{64}", fingerprint):
            raise RuntimeError("Invalid local test environment fingerprint")
        if mode == "Full" and candidate["reused"]:
            raise RuntimeError("Full acceptance must execute local tests")
    elif source == "github" and profile == CI_PROFILE and mode == "Auto":
        if (candidate["reused"] is not True
                or not isinstance(candidate.get("repository"), str)
                or not re.fullmatch(r"[\w.-]+/[\w.-]+", candidate["repository"], flags=re.ASCII)
                or (os.environ.get("GITHUB_REPOSITORY") and
                    candidate["repository"] != os.environ["GITHUB_REPOSITORY"])
                or any(type(candidate.get(key)) is not int or candidate[key] < 1
                       for key in ("run_id", "run_attempt"))):
            raise RuntimeError("Invalid GitHub test evidence")
    else:
        raise RuntimeError("Unrecognized release test evidence profile")


def validate_attempt(attempt, candidate, mode, *, fresh_actions=False):
    if (not isinstance(attempt, dict) or attempt.get("status") != "passed"
            or attempt.get("source") != candidate["source"]
            or "failure_kind" not in attempt or attempt["failure_kind"] is not None
            or type(attempt.get("fallback")) is not bool
            or ((candidate["source"] == "github" or mode == "Full") and attempt["fallback"])):
        raise RuntimeError("Missing or inconsistent successful test attempt")
    if fresh_actions and (attempt["fallback"] != (mode == "Auto" and candidate["source"] == "local")
                          or (candidate["source"] == "local" and candidate["reused"])):
        raise RuntimeError("Fresh Actions acceptance cannot reuse local test evidence")


def select_evidence(commit, mode, run_dir, run_tests, attempt=None):
    attempt = {} if attempt is None else attempt
    attempt.update(source="unknown", status="failed", fallback=False,
                   failure_kind="environment_failure")
    token = os.environ.pop("WAVEGEN_RELEASE_CI_TOKEN", "")
    if mode == "Full":
        invalidate_local_evidence(run_dir)
    clean_source(commit)
    candidate = None
    cloud = mode == "Auto" and os.environ.get("GITHUB_ACTIONS") == "true"
    if mode == "Auto":
        attempt.update(source="github", failure_kind="ci_failure")
        try:
            candidate = cloud_evidence(commit, token)
        except CiFailure as error:
            if positive_integer(error.run_id):
                attempt["run_id"] = error.run_id
            if isinstance(error.job, str) and error.job in REQUIRED_JOBS:
                attempt["job"] = error.job
            raise
    if candidate is None:
        attempt.update(source="local", fallback=cloud, failure_kind="environment_failure")

        def execute(directory):
            attempt["failure_kind"] = "test_failure"
            run_tests(directory)
            attempt["failure_kind"] = "environment_failure"

        candidate = local_evidence(commit, mode, run_dir, execute)
    attempt["failure_kind"] = "environment_failure"
    clean_source(commit)
    validate_evidence(candidate, commit, mode)
    attempt.update(status="passed", failure_kind=None)
    return candidate
