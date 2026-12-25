"""Tests for Docker Lean installation and checkpoint exclusions."""

from __future__ import annotations

from pathlib import Path

from src.investigation.constants import TASK_COPY_EXCLUDE_DIRS

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_lake_directories_excluded_from_checkpoints() -> None:
    assert ".lake" in TASK_COPY_EXCLUDE_DIRS
    assert "lake-packages" in TASK_COPY_EXCLUDE_DIRS


def test_dockerfile_installs_lean_under_opt_elan() -> None:
    dockerfile = (REPO_ROOT / "src" / "docker" / "agent-cli" / "Dockerfile").read_text(
        encoding="utf-8"
    )
    assert "ARG LEAN_TOOLCHAIN=leanprover/lean4:v4.37.1" in dockerfile
    assert "ENV ELAN_HOME=/opt/elan" in dockerfile
    assert "/opt/elan/bin" in dockerfile
    assert "elan-init.sh" in dockerfile
    assert "lean --version" in dockerfile
    assert "lake --version" in dockerfile
