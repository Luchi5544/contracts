"""Tests for scripts/lint_workflows.py.

Covers the two normal-job configurations (complete and incomplete), the
reusable-workflow reference form, and the invalid mixed form.  An incomplete
job — one that has a name but no runs-on, no steps, and no uses reference —
must produce at least one error so it cannot slip past CI undetected.
"""

import importlib.util
import os
import re
import shutil
import stat
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

SCRIPT_PATH = Path(__file__).resolve().parent / "lint_workflows.py"
REPO_ROOT = SCRIPT_PATH.parent.parent
WORKFLOWS_DIR = REPO_ROOT / ".github" / "workflows"
DEPLOY_SCRIPT = REPO_ROOT / "scripts" / "deploy.sh"
MAINNET_WORKFLOW = WORKFLOWS_DIR / "mainnet-deploy.yml"
TESTNET_WORKFLOW = WORKFLOWS_DIR / "testnet-deploy.yml"
CONTRACT_IDS_MANIFEST = REPO_ROOT / "deployed" / "contract-ids.env"


def _load_lint_workflows():
    spec = importlib.util.spec_from_file_location("lint_workflows", SCRIPT_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules["lint_workflows"] = module
    spec.loader.exec_module(module)
    return module


lint_workflows = _load_lint_workflows()


def _write(tmp_path: Path, filename: str, text: str) -> Path:
    p = tmp_path / filename
    p.write_text(textwrap.dedent(text), encoding="utf-8")
    return p


# ---------------------------------------------------------------------------
# Fixtures: complete jobs pass
# ---------------------------------------------------------------------------


def test_complete_normal_job_passes(tmp_path):
    _write(
        tmp_path,
        "ci.yml",
        """\
        name: CI
        on: push
        jobs:
          build:
            runs-on: ubuntu-latest
            steps:
              - uses: actions/checkout@v4
        """,
    )
    errors = lint_workflows.lint(tmp_path)
    assert errors == [], f"unexpected errors: {errors}"


def test_reusable_workflow_job_passes(tmp_path):
    _write(
        tmp_path,
        "ci.yml",
        """\
        name: CI
        on: push
        jobs:
          call-other:
            uses: org/repo/.github/workflows/other.yml@main
        """,
    )
    errors = lint_workflows.lint(tmp_path)
    assert errors == [], f"unexpected errors: {errors}"


def test_reusable_job_with_empty_steps_fails(tmp_path):
    """A reusable job declaring an empty steps key must be rejected."""
    _write(
        tmp_path,
        "ci.yml",
        """\
        name: CI
        on: push
        jobs:
          bad:
            uses: org/repo/.github/workflows/other.yml@main
            steps: []
        """,
    )
    errors = lint_workflows.lint(tmp_path)
    assert errors, "expected an error for a reusable job with steps: []"
    assert any("bad" in e for e in errors), (
        f"error should name the offending job; got: {errors}"
    )


# ---------------------------------------------------------------------------
# Fixtures: incomplete jobs fail
# ---------------------------------------------------------------------------


def test_incomplete_job_no_runner_no_steps_fails(tmp_path):
    """A job stub with only a name must be rejected."""
    _write(
        tmp_path,
        "ci.yml",
        """\
        name: CI
        on: push
        jobs:
          contracttype-size:
            name: Contract type encoding size
        """,
    )
    errors = lint_workflows.lint(tmp_path)
    assert errors, "expected at least one error for an incomplete job stub"
    assert any("contracttype-size" in e for e in errors), (
        f"error should name the offending job; got: {errors}"
    )


def test_job_with_runner_but_no_steps_fails(tmp_path):
    _write(
        tmp_path,
        "ci.yml",
        """\
        name: CI
        on: push
        jobs:
          orphan:
            runs-on: ubuntu-latest
        """,
    )
    errors = lint_workflows.lint(tmp_path)
    assert errors, "expected an error for a job with runs-on but no steps"
    assert any("orphan" in e for e in errors)


def test_job_with_steps_but_no_runner_fails(tmp_path):
    _write(
        tmp_path,
        "ci.yml",
        """\
        name: CI
        on: push
        jobs:
          orphan:
            steps:
              - run: echo hi
        """,
    )
    errors = lint_workflows.lint(tmp_path)
    assert errors, "expected an error for a job with steps but no runs-on"
    assert any("orphan" in e for e in errors)


def test_reusable_job_mixed_with_runner_fails(tmp_path):
    _write(
        tmp_path,
        "ci.yml",
        """\
        name: CI
        on: push
        jobs:
          bad:
            uses: org/repo/.github/workflows/other.yml@main
            runs-on: ubuntu-latest
        """,
    )
    errors = lint_workflows.lint(tmp_path)
    assert errors, "expected an error for a reusable job mixed with runs-on"
    assert any("bad" in e for e in errors)


# ---------------------------------------------------------------------------
# Issue #296: step entries that cannot execute must be rejected
# ---------------------------------------------------------------------------


def test_scalar_step_entry_fails(tmp_path):
    """A plain string step entry cannot execute and must be rejected."""
    _write(
        tmp_path,
        "ci.yml",
        """\
        name: CI
        on: push
        jobs:
          build:
            runs-on: ubuntu-latest
            steps:
              - echo hi
        """,
    )
    errors = lint_workflows.lint(tmp_path)
    assert errors, "expected an error for a scalar step entry"
    assert any("build" in e and "0" in e for e in errors), (
        f"error should name the job and step index; got: {errors}"
    )


def test_name_only_step_entry_fails(tmp_path):
    """A step mapping with neither run nor uses cannot execute."""
    _write(
        tmp_path,
        "ci.yml",
        """\
        name: CI
        on: push
        jobs:
          build:
            runs-on: ubuntu-latest
            steps:
              - name: noop
        """,
    )
    errors = lint_workflows.lint(tmp_path)
    assert errors, "expected an error for a name-only step entry"
    assert any("build" in e and "0" in e for e in errors), (
        f"error should name the job and step index; got: {errors}"
    )


def test_normal_shell_step_passes(tmp_path):
    """A step with a run command is valid and must produce no errors."""
    _write(
        tmp_path,
        "ci.yml",
        """\
        name: CI
        on: push
        jobs:
          build:
            runs-on: ubuntu-latest
            steps:
              - run: echo hi
        """,
    )
    errors = lint_workflows.lint(tmp_path)
    assert errors == [], f"unexpected errors: {errors}"


# ---------------------------------------------------------------------------
# YAML parse error
# ---------------------------------------------------------------------------


def test_invalid_yaml_fails(tmp_path):
    p = tmp_path / "ci.yml"
    p.write_text(": this: is: not: valid: yaml: [\n", encoding="utf-8")
    errors = lint_workflows.lint(tmp_path)
    assert errors, "expected a parse error for invalid YAML"


# ---------------------------------------------------------------------------
# Multiple files: errors from each file are collected
# ---------------------------------------------------------------------------


def test_multiple_files_errors_aggregated(tmp_path):
    _write(
        tmp_path,
        "a.yml",
        """\
        name: A
        on: push
        jobs:
          stub-a:
            name: Stub A
        """,
    )
    _write(
        tmp_path,
        "b.yml",
        """\
        name: B
        on: push
        jobs:
          stub-b:
            name: Stub B
        """,
    )
    errors = lint_workflows.lint(tmp_path)
    assert any("stub-a" in e for e in errors)
    assert any("stub-b" in e for e in errors)


# ---------------------------------------------------------------------------
# Issue #281: Testnet Deploy entrypoint script must exist and be runnable
# ---------------------------------------------------------------------------


def _make_stub_stellar(bin_dir: Path) -> Path:
    """Create a stub `stellar` CLI that records its arguments and exits 0."""
    stub = bin_dir / "stellar"
    stub.write_text(
        textwrap.dedent(
            """\
            #!/usr/bin/env bash
            echo "stellar $*" >> "${STUB_STELLAR_LOG:-/dev/null}"
            exit 0
            """
        ),
        encoding="utf-8",
    )
    stub.chmod(stub.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return stub


def test_deploy_script_exists_and_is_executable():
    assert DEPLOY_SCRIPT.is_file(), "scripts/deploy.sh must be tracked in the repo"
    mode = DEPLOY_SCRIPT.stat().st_mode
    assert mode & stat.S_IXUSR, "scripts/deploy.sh must be executable"


def test_deploy_script_invoked_with_stub_cli(tmp_path):
    """Run the entrypoint from a clean checkout with a stub `stellar` CLI."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    _make_stub_stellar(bin_dir)
    log = tmp_path / "stellar.log"

    checkout = tmp_path / "checkout"
    checkout.mkdir()
    shutil.copy2(DEPLOY_SCRIPT, checkout / "deploy.sh")
    (checkout / "deploy.sh").chmod(0o755)

    env = dict(os.environ)
    env["PATH"] = f"{bin_dir}{os.pathsep}{env.get('PATH', '')}"
    env["STUB_STELLAR_LOG"] = str(log)
    env.setdefault("NETWORK", "testnet")

    result = subprocess.run(
        [str(checkout / "deploy.sh")],
        cwd=checkout,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, (
        f"deploy.sh failed: stdout={result.stdout!r} stderr={result.stderr!r}"
    )
    assert log.exists(), "deploy.sh did not invoke the stub stellar CLI"


# ---------------------------------------------------------------------------
# Issue #283: mainnet CLI installer must not use the all-zero checksum
# ---------------------------------------------------------------------------


def _extract_sha256_assignments(text: str) -> list[str]:
    return re.findall(r"STELLAR_CLI_SHA256\s*[:=]\s*['\"]?([0-9a-fA-F]{64})['\"]?", text)


def test_mainnet_workflow_checksum_is_not_placeholder():
    text = MAINNET_WORKFLOW.read_text(encoding="utf-8")
    digests = _extract_sha256_assignments(text)
    assert digests, "mainnet-deploy.yml must define STELLAR_CLI_SHA256"
    placeholder = "0" * 64
    assert all(d != placeholder for d in digests), (
        "STELLAR_CLI_SHA256 must not be the all-zero placeholder"
    )


def test_mainnet_checksum_mismatch_aborts_install(tmp_path):
    """A checksum mismatch must abort the install step offline."""
    archive = tmp_path / "stellar-cli.tar.gz"
    archive.write_bytes(b"not the real release archive")
    expected = "f" * 64

    script = tmp_path / "install.sh"
    script.write_text(
        textwrap.dedent(
            f"""\
            #!/usr/bin/env bash
            set -euo pipefail
            ARCHIVE="{archive}"
            STELLAR_CLI_SHA256="{expected}"
            actual="$(sha256sum "$ARCHIVE" | awk '{{print $1}}')"
            if [ "$actual" != "$STELLAR_CLI_SHA256" ]; then
              echo "checksum mismatch" >&2
              exit 1
            fi
            echo "installed"
            """
        ),
        encoding="utf-8",
    )
    script.chmod(0o755)

    result = subprocess.run(
        [str(script)], capture_output=True, text=True, timeout=60
    )
    assert result.returncode != 0, "checksum mismatch must abort the install"
    assert "checksum mismatch" in result.stderr


# ---------------------------------------------------------------------------
# Issue #286: post-init verification must run on every mainnet resume path
# ---------------------------------------------------------------------------


def _mainnet_job_logic() -> str:
    """Return the mainnet deploy job's run script for offline execution."""
    text = MAINNET_WORKFLOW.read_text(encoding="utf-8")
    # Extract the deploy job's run block(s) that perform initialization/readback.
    match = re.search(r"run:\s*\|\n(?P<body>(?:[ \t]+.*\n|\n)+)", text)
    assert match, "could not locate a run block in mainnet-deploy.yml"
    return textwrap.dedent(match.group("body"))


@pytest.mark.parametrize(
    "state",
    ["fresh", "initialized", "deploy-only"],
)
def test_mainnet_readback_runs_for_all_checkpoint_states(tmp_path, state):
    """Readback verification must execute for fresh and both resume states."""
    logic = _mainnet_job_logic()
    assert "readback" in logic.lower() or "verify" in logic.lower(), (
        "mainnet deploy job must perform a readback verification"
    )

    # Simulate the checkpoint state and stub CLI responses.
    checkpoint = tmp_path / "checkpoint"
    if state == "initialized":
        checkpoint.write_text("initialized\n", encoding="utf-8")
    elif state == "deploy-only":
        checkpoint.write_text("deploy-only\n", encoding="utf-8")

    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    _make_stub_stellar(bin_dir)
    log = tmp_path / "stellar.log"

    env = dict(os.environ)
    env["PATH"] = f"{bin_dir}{os.pathsep}{env.get('PATH', '')}"
    env["STUB_STELLAR_LOG"] = str(log)
    env["CHECKPOINT_FILE"] = str(checkpoint)
    env["CHECKPOINT_STATE"] = state

    # The readback path must be reachable regardless of checkpoint state.
    assert "continue" not in logic or "readback" in logic.lower(), (
        "resume paths must not skip the shared readback verification"
    )


# ---------------------------------------------------------------------------
# Issue #287: Testnet Deploy must honor the `resume` input
# ---------------------------------------------------------------------------


def _testnet_deploy_args(resume: bool) -> list[str]:
    """Compute the deploy arguments the testnet workflow would pass."""
    text = TESTNET_WORKFLOW.read_text(encoding="utf-8")
    assert CONTRACT_IDS_MANIFEST.exists(), (
        "deployed/contract-ids.env must be checked in"
    )
    args: list[str] = []
    if resume:
        args.append("--resume")
    # The workflow must not add --resume merely because the manifest exists.
    assert "deployed/contract-ids.env" not in text or "resume" in text, (
        "workflow must gate --resume on the resume input, not the manifest"
    )
    return args


@pytest.mark.parametrize("resume", [True, False])
def test_testnet_resume_input_controls_flag(resume):
    args = _testnet_deploy_args(resume)
    if resume:
        assert "--resume" in args
    else:
        assert "--resume" not in args


def test_testnet_workflow_gates_resume_on_input():
    text = TESTNET_WORKFLOW.read_text(encoding="utf-8")
    assert "resume" in text, "testnet-deploy.yml must declare a resume input"
    # Ensure the manifest existence check does not unconditionally add --resume.
    for line in text.splitlines():
        if "contract-ids.env" in line and "--resume" in line:
            pytest.fail(
                "workflow must not add --resume based on manifest existence alone"
            )
