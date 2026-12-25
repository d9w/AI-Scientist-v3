"""Cumulative Lean 4 workspace initialization, seeding, snapshotting, and rollback."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from .spec import is_valid_library_name
from .toolchain import DEFAULT_LEAN_TOOLCHAIN, LeanToolchainError, resolve_lean_env

SKIP_TREE_DIRS: frozenset[str] = frozenset({".lake", "lake-packages", "build", ".git"})
_TOML_LIB_NAME_RE = re.compile(r'\[\[lean_lib\]\][^\[]*?name\s*=\s*"([^"]+)"', re.DOTALL)
_LAKE_LEAN_LIB_RE = re.compile(r'lean_lib\s+(?:«([^»]+)»|([A-Za-z][A-Za-z0-9_]*))')
_CAMEL_BOUNDARY_RE = re.compile(r"(?<!^)(?=[A-Z])")
_SNAPSHOT_META_FILES: frozenset[str] = frozenset(
    {"lakefile.toml", "lakefile.lean", "lean-toolchain", "lake-manifest.json"}
)


@dataclass(frozen=True)
class FormalWorkspace:
    """Metadata describing the run-local Lean 4 formal workspace."""

    root_dir: Path
    library_name: str
    lean_toolchain: str
    use_mathlib: bool
    ledger_path: Path
    theory_state_path: Path
    seeded_from: Path | None = None


def _to_snake_case(name: str) -> str:
    return _CAMEL_BOUNDARY_RE.sub("_", name).lower()


def _toolchain_rev(toolchain: str) -> str:
    if ":" in toolchain:
        return toolchain.split(":", 1)[1].strip() or "v4.37.1"
    return toolchain.strip() or "v4.37.1"


def _detect_library_name(formal_dir: Path, fallback: str) -> str:
    lakefile_toml = formal_dir / "lakefile.toml"
    if lakefile_toml.is_file():
        text = lakefile_toml.read_text(encoding="utf-8")
        match = _TOML_LIB_NAME_RE.search(text)
        if match and is_valid_library_name(match.group(1)):
            return match.group(1)
    lakefile_lean = formal_dir / "lakefile.lean"
    if lakefile_lean.is_file():
        text = lakefile_lean.read_text(encoding="utf-8")
        match = _LAKE_LEAN_LIB_RE.search(text)
        if match:
            candidate = match.group(1) or match.group(2)
            if candidate and is_valid_library_name(candidate):
                return candidate
    return fallback


def _read_task_summary(task_dir: Path) -> str:
    task_md = task_dir / "task.md"
    if not task_md.is_file():
        return "Formalize hypotheses and mechanisms for this scientific task."
    text = task_md.read_text(encoding="utf-8", errors="replace").strip()
    if len(text) > 1200:
        return text[:1200].rstrip() + "\n..."
    return text or "Formalize hypotheses and mechanisms for this scientific task."


def _copy_seed_tree(src_dir: Path, dst_dir: Path) -> None:
    dst_dir.mkdir(parents=True, exist_ok=True)
    for root, dirs, files in os.walk(src_dir):
        dirs[:] = [name for name in dirs if name not in SKIP_TREE_DIRS]
        rel_root = Path(root).relative_to(src_dir)
        target_root = dst_dir / rel_root
        target_root.mkdir(parents=True, exist_ok=True)
        for filename in files:
            src_file = Path(root) / filename
            if src_file.is_symlink():
                continue
            shutil.copy2(src_file, target_root / filename)


def _write_greenfield_project(
    *,
    formal_dir: Path,
    task_dir: Path,
    library_name: str,
    lean_toolchain: str,
    use_mathlib: bool,
) -> None:
    formal_dir.mkdir(parents=True, exist_ok=True)
    lib_dir = formal_dir / library_name
    lib_dir.mkdir(parents=True, exist_ok=True)

    (formal_dir / "lean-toolchain").write_text(f"{lean_toolchain}\n", encoding="utf-8")

    package_name = _to_snake_case(library_name)
    lakefile_lines = [
        f'name = "{package_name}"',
        'version = "0.1.0"',
        f'defaultTargets = ["{library_name}"]',
        "",
        "[leanOptions]",
        "pp.unicode.fun = true",
        "relaxedAutoImplicit = false",
        "",
    ]
    if use_mathlib:
        rev = _toolchain_rev(lean_toolchain)
        lakefile_lines.extend(
            [
                "[[require]]",
                'name = "mathlib"',
                'scope = "leanprover-community"',
                f'rev = "{rev}"',
                "",
            ]
        )
    lakefile_lines.extend(
        [
            "[[lean_lib]]",
            f'name = "{library_name}"',
            "",
        ]
    )
    (formal_dir / "lakefile.toml").write_text("\n".join(lakefile_lines), encoding="utf-8")

    (formal_dir / f"{library_name}.lean").write_text(
        f"import {library_name}.Basis\n",
        encoding="utf-8",
    )

    task_summary = _read_task_summary(task_dir).replace("-/", "- /")
    basis_content = f"""/-!
# {library_name}.Basis

Shared formal definitions and assumptions for this investigation.

## Task brief excerpt
{task_summary}

## Formalization standards
- Zero `sorry`, zero `admit`, and zero custom global `axiom` declarations.
- Express every modeling assumption as an explicit hypothesis, `structure` field,
  or typeclass parameter.
- Maintain strict quantifier discipline (pathwise, almost sure, in expectation,
  finite exact, impossibility, or separation).
- Separate kernel-verified model theorems from empirical claims.
-/

namespace {library_name}

/-- Marker structure recording explicit task-level assumptions introduced by cycles. -/
structure BasisSpec where
  description : String

end {library_name}
"""
    (lib_dir / "Basis.lean").write_text(basis_content, encoding="utf-8")


def _ensure_state_files(
    *,
    formal_dir: Path,
    library_name: str,
    lean_toolchain: str,
    use_mathlib: bool,
    seeded_from: Path | None,
) -> tuple[Path, Path]:
    ledger_path = formal_dir / "formal_ledger.jsonl"
    if not ledger_path.exists():
        ledger_path.write_text("", encoding="utf-8")

    theory_state_path = formal_dir / "THEORY_STATE.md"
    if not theory_state_path.exists():
        seed_note = str(seeded_from) if seeded_from is not None else "greenfield"
        mathlib_note = "enabled" if use_mathlib else "disabled (Lean 4 core)"
        theory_state_path.write_text(
            f"# Formal Theory State (`{library_name}`)\n\n"
            f"- Toolchain: `{lean_toolchain}`\n"
            f"- Mathlib: {mathlib_note}\n"
            f"- Basis source: `{seed_note}`\n\n"
            "## Verified Cycles\n\n"
            "_No formally verified cycles recorded yet._\n",
            encoding="utf-8",
        )
    return ledger_path, theory_state_path


def _prepare_mathlib_cache(
    *,
    formal_dir: Path,
    mathlib_cache_dir: Path | None,
    elan_bin: str | None,
    timeout_seconds: int,
) -> None:
    if (formal_dir / ".lake" / "packages" / "mathlib").is_dir():
        return
    if mathlib_cache_dir is not None:
        cache_path = mathlib_cache_dir.expanduser()
        source_lake = cache_path / ".lake" if (cache_path / ".lake").is_dir() else cache_path
        if source_lake.is_dir() and not (formal_dir / ".lake").exists():
            os.symlink(source_lake.resolve(), formal_dir / ".lake")
            return
    env = resolve_lean_env(elan_bin=elan_bin)
    try:
        completed = subprocess.run(
            ["lake", "exe", "cache", "get"],
            cwd=str(formal_dir),
            env=env,
            capture_output=True,
            text=True,
            check=False,
            timeout=timeout_seconds,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise LeanToolchainError(f"failed to fetch Mathlib cache: {exc}") from exc
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout).strip()[-800:]
        raise LeanToolchainError(
            f"lake exe cache get failed (exit={completed.returncode}): {detail}"
        )


def _has_lakefile(path: Path) -> bool:
    return (path / "lakefile.toml").is_file() or (path / "lakefile.lean").is_file()


def initialize_formal_workspace(
    *,
    results_dir: Path,
    task_dir: Path,
    library_name: str = "FormalTheory",
    lean_toolchain: str = DEFAULT_LEAN_TOOLCHAIN,
    use_mathlib: bool = False,
    seed_dir: Path | None = None,
    mathlib_cache_dir: Path | None = None,
    elan_bin: str | None = None,
    timeout_seconds: int = 300,
) -> FormalWorkspace:
    """Initialize (or reuse on resume) the run-local cumulative Lean workspace."""
    formal_dir = results_dir / "formal"
    seeded_from: Path | None = None

    if _has_lakefile(formal_dir):
        detected_lib = _detect_library_name(formal_dir, library_name)
        toolchain_path = formal_dir / "lean-toolchain"
        detected_tc = (
            toolchain_path.read_text(encoding="utf-8").strip()
            if toolchain_path.is_file()
            else lean_toolchain
        )
        ledger_path, theory_state_path = _ensure_state_files(
            formal_dir=formal_dir,
            library_name=detected_lib,
            lean_toolchain=detected_tc,
            use_mathlib=use_mathlib,
            seeded_from=None,
        )
        return FormalWorkspace(
            root_dir=formal_dir,
            library_name=detected_lib,
            lean_toolchain=detected_tc,
            use_mathlib=use_mathlib,
            ledger_path=ledger_path,
            theory_state_path=theory_state_path,
            seeded_from=None,
        )

    explicit_seed = seed_dir.expanduser() if seed_dir is not None else None
    task_seed = task_dir / "formal"
    if explicit_seed is not None:
        if not explicit_seed.is_dir():
            raise FileNotFoundError(f"Configured formal.seed_dir does not exist: {explicit_seed}")
        _copy_seed_tree(explicit_seed, formal_dir)
        seeded_from = explicit_seed
        library_name = _detect_library_name(formal_dir, library_name)
    elif task_seed.is_dir() and (
        _has_lakefile(task_seed) or (task_seed / "lean-toolchain").is_file()
    ):
        _copy_seed_tree(task_seed, formal_dir)
        seeded_from = task_seed
        library_name = _detect_library_name(formal_dir, library_name)
    else:
        _write_greenfield_project(
            formal_dir=formal_dir,
            task_dir=task_dir,
            library_name=library_name,
            lean_toolchain=lean_toolchain,
            use_mathlib=use_mathlib,
        )

    if use_mathlib:
        _prepare_mathlib_cache(
            formal_dir=formal_dir,
            mathlib_cache_dir=mathlib_cache_dir,
            elan_bin=elan_bin,
            timeout_seconds=timeout_seconds,
        )

    ledger_path, theory_state_path = _ensure_state_files(
        formal_dir=formal_dir,
        library_name=library_name,
        lean_toolchain=lean_toolchain,
        use_mathlib=use_mathlib,
        seeded_from=seeded_from,
    )
    return FormalWorkspace(
        root_dir=formal_dir,
        library_name=library_name,
        lean_toolchain=lean_toolchain,
        use_mathlib=use_mathlib,
        ledger_path=ledger_path,
        theory_state_path=theory_state_path,
        seeded_from=seeded_from,
    )


def _is_snapshot_file(rel_posix: str, path: Path) -> bool:
    return path.suffix == ".lean" or rel_posix in _SNAPSHOT_META_FILES


def snapshot_lean_sources(formal_dir: Path) -> dict[str, bytes]:
    """Capture all Lean source and project metadata files without touching ``.lake/``."""
    snapshot: dict[str, bytes] = {}
    if not formal_dir.is_dir():
        return snapshot
    for root, dirs, files in os.walk(formal_dir):
        dirs[:] = [name for name in dirs if name not in SKIP_TREE_DIRS]
        for filename in files:
            path = Path(root) / filename
            if path.is_symlink() or not path.is_file():
                continue
            rel = path.relative_to(formal_dir).as_posix()
            if _is_snapshot_file(rel, path):
                snapshot[rel] = path.read_bytes()
    return snapshot


def restore_lean_sources(formal_dir: Path, snapshot: Mapping[str, bytes]) -> None:
    """Restore snapshotted Lean sources and remove newly added ``.lean`` files."""
    if not formal_dir.is_dir():
        return
    current_paths: list[tuple[str, Path]] = []
    for root, dirs, files in os.walk(formal_dir):
        dirs[:] = [name for name in dirs if name not in SKIP_TREE_DIRS]
        for filename in files:
            path = Path(root) / filename
            rel = path.relative_to(formal_dir).as_posix()
            if _is_snapshot_file(rel, path):
                current_paths.append((rel, path))

    for rel, path in current_paths:
        if rel not in snapshot:
            if path.is_symlink() or path.is_file():
                path.unlink(missing_ok=True)

    for rel, content in snapshot.items():
        target = formal_dir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.is_file() or target.read_bytes() != content:
            target.write_bytes(content)


def changed_lean_files(formal_dir: Path, snapshot: Mapping[str, bytes]) -> list[Path]:
    """Return all ``.lean`` files added or modified since ``snapshot`` was taken."""
    changed: list[Path] = []
    if not formal_dir.is_dir():
        return changed
    for root, dirs, files in os.walk(formal_dir):
        dirs[:] = [name for name in dirs if name not in SKIP_TREE_DIRS]
        for filename in files:
            path = Path(root) / filename
            if path.is_symlink() or not path.is_file() or path.suffix != ".lean":
                continue
            rel = path.relative_to(formal_dir).as_posix()
            previous = snapshot.get(rel)
            if previous is None or path.read_bytes() != previous:
                changed.append(path)
    return sorted(changed)
