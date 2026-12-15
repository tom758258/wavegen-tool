"""Require current no-hardware test evidence before formal release packaging."""

import hashlib
from http.client import HTTPException
import importlib.metadata
import json
import os
from pathlib import Path
import stat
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
LOCAL_PROFILE = "windows-no-hardware-v4"
CI_PROFILE = "github-tests-v2"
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
    """Use only complete same-commit main push evidence; known failures block fallback."""
    base = f"/repos/{repo}/actions"
    query = urlencode(dict(head_sha=commit, branch="main", event="push", per_page=100))
    failures = {"failure", "timed_out", "action_required", "startup_failure", "stale"}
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

    def order(run):
        return tuple(run[key] if positive_integer(run.get(key)) else 0
                     for key in ("run_number", "run_attempt"))

    def failed(item):
        return item.get("status") == "completed" and item.get("conclusion") in failures

    matching.sort(key=order, reverse=True)
    known = next((r for r in matching if failed(r)), None)

    def unavailable():
        if known is not None:
            raise CiFailure(f"Tests CI run {known.get('id')} concluded {known.get('conclusion')}",
                            known.get("id"))
        return None

    if not matching:
        return None
    # Match Meters: normally only the newest run may provide evidence. A later
    # complete success may supersede an older known failed run.
    newest = matching[0]
    candidate = next((r for r in matching if r.get("status") == "completed"
                      and r.get("conclusion") == "success"
                      and (known is None or order(r) > order(known))), None)
    if known is not None and candidate is None:
        return unavailable()
    reusable = candidate is not None and (candidate is newest or known is not None)
    # Scan once, newest first. Only verified full evidence ends the search
    # for earlier failures; an unqualified green run must not hide them.
    incomplete = False
    for run in matching:
        try:
            run_id, attempt = run.get("id"), run.get("run_attempt")
            if not positive_integer(run_id):
                incomplete = True
                continue
            if failed(run):
                return unavailable()
            jobs_response = get(f"{base}/runs/{run_id}/jobs?filter=latest&per_page=100")
            jobs = jobs_response["jobs"]
            if not isinstance(jobs, list):
                incomplete = True
                continue
            for job in jobs:
                if (isinstance(job, dict) and job.get("head_sha") == commit
                        and (not positive_integer(job.get("run_id")) or job["run_id"] == run_id)
                        and failed(job)):
                    raise CiFailure(f"Tests CI job {job.get('name', 'unknown')} "
                                    f"concluded {job['conclusion']}", run_id, job.get("name"))
            latest = get(f"{base}/runs/{run_id}")
            if (not isinstance(latest, dict) or latest.get("id") != run_id
                    or latest.get("head_sha") != commit):
                incomplete = True
                continue
            if failed(latest):
                raise CiFailure(f"Tests CI run {run_id} concluded {latest['conclusion']}", run_id)
            if (latest.get("run_attempt") != attempt
                    or any(latest.get(key) != run.get(key) for key in ("status", "conclusion"))
                    or jobs_response.get("total_count") != len(jobs)):
                incomplete = True
                continue
            if run.get("status") != "completed" or run.get("conclusion") != "success":
                continue
            if (response.get("total_count") != len(runs)
                    or any(not all(order(r)) for r in matching)
                    or not positive_integer(attempt)):
                continue
            by_name = {}
            for job in jobs:
                if (not isinstance(job, dict) or not isinstance(job.get("name"), str)
                        or job["name"] in by_name or job.get("head_sha") != commit
                        or job.get("run_id") != run_id or not positive_integer(job.get("id"))
                        or not positive_integer(job.get("run_attempt")) or job["run_attempt"] > attempt
                        or job.get("status") != "completed"
                        or job.get("conclusion") not in ("success", "skipped", "neutral")):
                    break
                by_name[job["name"]] = job
            if len(by_name) != len(jobs):
                continue
            full = by_name.get(FULL_TEST_JOB)
            if (not full or full.get("conclusion") != "success"
                    or full["run_attempt"] != attempt):
                continue
            steps = full.get("steps")
            if not isinstance(steps, list):
                continue
            full_steps = [step for step in steps if isinstance(step, dict)
                          and step.get("name") == FULL_TEST_STEP]
            if (len(full_steps) != 1 or full_steps[0].get("status") != "completed"
                    or full_steps[0].get("conclusion") != "success"):
                continue
            # Older qualifying evidence may end the failure search without
            # becoming reusable under the existing latest-run policy.
            if run is not candidate or not reusable or incomplete:
                return unavailable()
            return evidence(commit, "github", CI_PROFILE, reused=True, repository=repo,
                            run_id=run_id, run_attempt=attempt, job_id=full["id"])
        except (OSError, HTTPException, ValueError, KeyError, TypeError, AttributeError):
            incomplete = True
    return unavailable()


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
    env = os.environ.copy()
    env.pop("WAVEGEN_RELEASE_CI_TOKEN", None)
    return subprocess.check_output(args, cwd=ROOT, text=True, env=env).strip()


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
        "lock": hashlib.sha256((ROOT / "uv.lock").read_bytes()).hexdigest(),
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
    for path in (cache, *cache.parents):
        try:
            info = path.lstat()
        except (FileNotFoundError, NotADirectoryError):
            continue
        if (stat.S_ISLNK(info.st_mode)
                or getattr(info, "st_reparse_tag", 0)
                == getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", -1)):
            raise RuntimeError("Test evidence cache must not traverse links")
    return cache


def invalidate_local_evidence(run_dir):
    local_cache(run_dir).unlink(missing_ok=True)


def local_evidence(commit, mode, run_dir, run_tests, *, cache_enabled=True):
    cache = local_cache(run_dir) if cache_enabled else None
    if mode == "Full" and cache is not None:
        invalidate_local_evidence(run_dir)
    clean_source(commit)
    fingerprint = environment()
    expected = evidence(commit, "local", LOCAL_PROFILE, environment=fingerprint)
    if mode == "Auto" and cache is not None:
        try:
            cached = json.loads(cache.read_text(encoding="utf-8"))
            if json.dumps(cached, sort_keys=True) == json.dumps(expected, sort_keys=True):
                return dict(expected, reused=True)
        except (OSError, ValueError):
            pass
    # A failed forced rerun must not leave an older PASS available for reuse.
    if cache is not None:
        cache.unlink(missing_ok=True)
    run_tests(run_dir)
    clean_source(commit)
    if environment() != fingerprint:
        raise RuntimeError("Test environment changed during validation")
    if cache is None:
        return dict(expected, reused=False)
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
                       for key in ("run_id", "run_attempt", "job_id"))):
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
    actions = os.environ.get("GITHUB_ACTIONS") == "true"
    if mode == "Full" and not actions:
        invalidate_local_evidence(run_dir)
    clean_source(commit)
    candidate = None
    cloud = mode == "Auto" and actions
    if cloud:
        attempt.update(source="github", failure_kind="ci_failure")
        try:
            candidate = cloud_evidence(commit, token)
        except CiFailure as error:
            if positive_integer(error.run_id):
                attempt["run_id"] = error.run_id
            if isinstance(error.job, str) and error.job == FULL_TEST_JOB:
                attempt["job"] = error.job
            raise
    if candidate is None:
        attempt.update(source="local", fallback=cloud, failure_kind="environment_failure")

        def execute(directory):
            attempt["failure_kind"] = "test_failure"
            run_tests(directory)
            attempt["failure_kind"] = "environment_failure"

        candidate = local_evidence(commit, mode, run_dir, execute, cache_enabled=not actions)
    attempt["failure_kind"] = "environment_failure"
    clean_source(commit)
    validate_evidence(candidate, commit, mode)
    attempt.update(status="passed", failure_kind=None)
    return candidate
