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


LOCAL_PROFILE = "windows-no-hardware-v1"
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


def github_evidence(repo, commit, get):
    """Only main push Tests runs cover the exact checkout in every required job."""
    base = f"/repos/{repo}/actions"
    query = urlencode(dict(head_sha=commit, branch="main", event="push", per_page=100))
    response = get(f"{base}/workflows/tests.yml/runs?{query}")
    runs = response["workflow_runs"]
    if response["total_count"] != len(runs):
        return None
    matching = [r for r in runs if r["head_sha"] == commit and r["event"] == "push"
                and r["head_branch"] == "main" and r["path"] == ".github/workflows/tests.yml"
                and r["repository"]["full_name"] == repo
                and r["head_repository"]["full_name"] == repo]
    if not matching:
        return None
    run = max(matching, key=lambda r: (r["run_number"], r["run_attempt"]))
    if (run["status"] == "completed"
            and run["conclusion"] not in ("success", "skipped", "neutral", "cancelled")):
        raise RuntimeError(f"Tests CI run {run['id']} concluded {run['conclusion']}")
    response = get(f"{base}/runs/{run['id']}/jobs?filter=latest&per_page=100")
    jobs = response["jobs"]
    # A completed job can fail before the overall run finishes.
    for job in jobs:
        if (job["head_sha"] == commit and job["status"] == "completed"
                and job["conclusion"] not in ("success", "skipped", "neutral", "cancelled")):
            raise RuntimeError(f"Tests CI job {job['name']} concluded {job['conclusion']}")
    # A rerun can change the latest jobs between API requests. Recheck the run
    # before attributing those jobs to its recorded attempt.
    latest = get(f"{base}/runs/{run['id']}")
    if latest["id"] != run["id"] or latest["head_sha"] != commit:
        return None
    if (latest["status"] == "completed"
            and latest["conclusion"] not in ("success", "skipped", "neutral", "cancelled")):
        raise RuntimeError(f"Tests CI run {latest['id']} concluded {latest['conclusion']}")
    if any(latest[key] != run[key] for key in ("run_attempt", "status", "conclusion")):
        return None
    # Earlier successful jobs may be retained after a partial rerun, but jobs
    # from a newer attempt cannot belong to the run snapshot we just checked.
    if any(type(job.get("run_attempt")) is not int
           or not 1 <= job["run_attempt"] <= run["run_attempt"] for job in jobs):
        return None
    if (run["status"] != "completed" or run["conclusion"] != "success"
            or response["total_count"] != len(jobs)):
        return None
    by_name = {j["name"]: j for j in jobs}
    if len(by_name) != len(jobs) or not REQUIRED_JOBS <= by_name.keys():
        return None
    for name, job in by_name.items():
        if job["status"] != "completed" or job["head_sha"] != commit:
            return None
        if name in REQUIRED_JOBS and job["conclusion"] != "success":
            return None
    # Wavegen's path-filtered jobs alone do not establish full coverage.
    # Only the explicit strict, all-tests Windows step is equivalent to local Full.
    steps = [step for step in by_name[FULL_TEST_JOB]["steps"] if step["name"] == FULL_TEST_STEP]
    if len(steps) != 1 or steps[0]["status"] != "completed" or steps[0]["conclusion"] != "success":
        return None
    return evidence(commit, "github", CI_PROFILE, reused=True, repository=repo,
                    run_id=run["id"], run_attempt=run["run_attempt"])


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
    return subprocess.check_output(args, text=True).strip()


def clean_source(commit):
    if (checked_output("git", "rev-parse", "HEAD") != commit
            or checked_output("git", "status", "--porcelain", "--untracked-files=all")):
        raise RuntimeError("Test evidence requires the same clean committed HEAD")


def environment():
    if sys.flags.optimize or os.environ.get("PYTHONOPTIMIZE") not in (None, "", "0"):
        raise RuntimeError("Local release tests require Python optimization to be disabled")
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


def local_evidence(commit, mode, run_dir, run_tests):
    clean_source(commit)
    cache = run_dir.parent / "test-evidence.json"
    if cache.is_symlink():
        raise RuntimeError("Test evidence cache must not be a symbolic link")
    if mode == "Full":
        cache.unlink(missing_ok=True)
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


def select_evidence(commit, mode, run_dir, run_tests):
    token = os.environ.pop("WAVEGEN_RELEASE_CI_TOKEN", "")
    clean_source(commit)
    candidate = cloud_evidence(commit, token) if mode == "Auto" else None
    if candidate is None:
        candidate = local_evidence(commit, mode, run_dir, run_tests)
    clean_source(commit)
    validate_evidence(candidate, commit, mode)
    return candidate
