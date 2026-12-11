"""Focused hardware-free acceptance gate and versioned archive contracts."""

import sys
from pathlib import Path
import zipfile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from packaging_acceptance import verify_node_report, verify_pytest_report, windows_zip  # noqa: E402
from windows_artifact_smoke import fake_idn_resource  # noqa: E402
from wavegen_tool_core.visa import identify_instrument  # noqa: E402


def test_windows_archive_is_versioned(tmp_path):
    folder = tmp_path / "bundle"
    folder.mkdir()
    (folder / "Wavegen Tool.exe").write_bytes(b"fixture")
    (folder / "_internal").mkdir()
    (folder / "_internal" / "data").write_bytes(b"fixture")
    archive = tmp_path / "bundle.zip"
    windows_zip(folder, archive, "0.1.0")
    with zipfile.ZipFile(archive) as packaged:
        assert set(packaged.namelist()) == {
            "wavegen-tool-0.1.0/Wavegen Tool.exe",
            "wavegen-tool-0.1.0/_internal/data",
        }


@pytest.mark.parametrize(("counts", "case", "valid"), [
    ('tests="1" failures="0" errors="0" skipped="0"', "<testcase/>", True),
    ('tests="1" failures="0" errors="0" skipped="1"', "<testcase><skipped/></testcase>", False),
    ('tests="1" failures="1" errors="0" skipped="0"', "<testcase><failure/></testcase>", False),
    ('tests="2" failures="0" errors="0" skipped="0"', "<testcase/>", False),
    ('tests="0" failures="0" errors="0" skipped="0"', "", False),
])
def test_required_pytest_gate(tmp_path, counts, case, valid):
    report = tmp_path / "report.xml"
    report.write_text(f"<testsuites><testsuite {counts}>{case}</testsuite></testsuites>")
    if valid:
        verify_pytest_report(report)
    else:
        with pytest.raises(RuntimeError):
            verify_pytest_report(report)


def test_missing_pytest_report_fails(tmp_path):
    with pytest.raises(FileNotFoundError):
        verify_pytest_report(tmp_path / "missing.xml")


@pytest.mark.parametrize(("passed", "skipped", "valid"), [(2, 0, True), (1, 1, False)])
def test_required_node_gate(passed, skipped, valid):
    report = f"# tests 2\n# pass {passed}\n# fail 0\n# cancelled 0\n# skipped {skipped}\n# todo 0"
    if valid:
        verify_node_report(report)
    else:
        with pytest.raises(RuntimeError):
            verify_node_report(report)


def test_missing_node_report_fails():
    with pytest.raises(RuntimeError):
        verify_node_report("")


def test_loopback_vxi11_identify():
    # Exercise the locked real @py session and fake peer before Windows builds.
    with fake_idn_resource() as resource:
        result = identify_instrument(resource, "@py")
        assert result.backend == "@py"
        assert result.identity.canonical_model_id == "keysight-33521b"
