"""Lean 4 / Lake / Elan toolchain discovery and probing."""

from __future__ import annotations

import os
import shutil
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

DEFAULT_LEAN_TOOLCHAIN = "leanprover/lean4:v4.37.1"
SYSTEM_ELAN_HOME = Path("/opt/elan")


class LeanToolchainError(RuntimeError):
    """Raised when the Lean 4 toolchain (``lean`` / ``lake``) is unavailable."""


@dataclass(frozen=True)
class LeanToolchainInfo:
    """Resolved paths and version strings for an installed Lean 4 toolchain."""

    lake_path: Path
    lean_path: Path
    lean_version: str
    lake_version: str


def _candidate_bin_dirs(elan_bin: str | None) -> list[Path]:
    candidates: list[Path] = []
    if elan_bin and str(elan_bin).strip():
        candidates.append(Path(str(elan_bin)).expanduser())
    home_elan = Path.home() / ".elan" / "bin"
    candidates.extend(
        [
            home_elan,
            SYSTEM_ELAN_HOME / "bin",
            Path("/home/agent/.elan/bin"),
        ]
    )
    seen: set[Path] = set()
    unique: list[Path] = []
    for candidate in candidates:
        resolved = candidate
        if resolved not in seen:
            seen.add(resolved)
            unique.append(resolved)
    return unique


def resolve_lean_env(
    elan_bin: str | None = None,
    base_env: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """Return an environment dict with ``lean`` and ``lake`` reachable on ``PATH``."""
    env = dict(os.environ if base_env is None else base_env)
    current_path = env.get("PATH", "")

    def _has_both(search_path: str) -> tuple[str | None, str | None]:
        return shutil.which("lake", path=search_path), shutil.which("lean", path=search_path)

    # Check explicit elan_bin first so operators can pin a specific installation.
    if elan_bin and str(elan_bin).strip():
        explicit_dir = Path(str(elan_bin)).expanduser()
        candidate_path = f"{explicit_dir}{os.pathsep}{current_path}" if current_path else str(explicit_dir)
        lake_bin, lean_bin = _has_both(candidate_path)
        if lake_bin and lean_bin:
            env["PATH"] = candidate_path
            if explicit_dir.parent.name == "elan" and "ELAN_HOME" not in env:
                env["ELAN_HOME"] = str(explicit_dir.parent)
            return env
        raise LeanToolchainError(
            f"Lean toolchain (lean/lake) not found in configured formal.elan_bin={explicit_dir}"
        )

    lake_bin, lean_bin = _has_both(current_path)
    if lake_bin and lean_bin:
        return env

    for bin_dir in _candidate_bin_dirs(None):
        if not bin_dir.is_dir():
            continue
        candidate_path = f"{bin_dir}{os.pathsep}{current_path}" if current_path else str(bin_dir)
        lake_bin, lean_bin = _has_both(candidate_path)
        if lake_bin and lean_bin:
            env["PATH"] = candidate_path
            if bin_dir == SYSTEM_ELAN_HOME / "bin" and not env.get("ELAN_HOME"):
                env["ELAN_HOME"] = str(SYSTEM_ELAN_HOME)
            return env

    searched = ", ".join(str(p) for p in _candidate_bin_dirs(None))
    raise LeanToolchainError(
        "Lean 4 toolchain (lean and lake) not found on PATH or standard elan locations "
        f"({searched}). Install elan or set formal.elan_bin."
    )


def _run_version(executable: str, *, env: Mapping[str, str], timeout_seconds: int) -> str:
    try:
        completed = subprocess.run(
            [executable, "--version"],
            capture_output=True,
            text=True,
            check=False,
            env=dict(env),
            timeout=timeout_seconds,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise LeanToolchainError(f"failed to run {executable} --version: {exc}") from exc
    output = (completed.stdout or completed.stderr).strip()
    if completed.returncode != 0 or not output:
        raise LeanToolchainError(
            f"{executable} --version failed (exit={completed.returncode}): {output or 'no output'}"
        )
    return output.splitlines()[0].strip()


def probe_lean_toolchain(
    elan_bin: str | None = None,
    *,
    timeout_seconds: int = 30,
) -> LeanToolchainInfo:
    """Resolve and probe the installed Lean 4 and Lake binaries."""
    env = resolve_lean_env(elan_bin=elan_bin)
    lake_raw = shutil.which("lake", path=env["PATH"])
    lean_raw = shutil.which("lean", path=env["PATH"])
    if not lake_raw or not lean_raw:
        raise LeanToolchainError("Lean 4 toolchain (lean/lake) missing after PATH resolution")
    lake_path = Path(lake_raw)
    lean_path = Path(lean_raw)
    lean_version = _run_version(str(lean_path), env=env, timeout_seconds=timeout_seconds)
    lake_version = _run_version(str(lake_path), env=env, timeout_seconds=timeout_seconds)
    return LeanToolchainInfo(
        lake_path=lake_path,
        lean_path=lean_path,
        lean_version=lean_version,
        lake_version=lake_version,
    )
