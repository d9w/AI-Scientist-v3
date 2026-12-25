"""Deterministic Lean 4 verification gate (build, forbidden scan, axiom audit)."""

from __future__ import annotations

import os
import re
import subprocess
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .spec import ALLOWED_STANDARD_AXIOMS, FormalSpecValidationError, normalize_formal_spec
from .toolchain import LeanToolchainError, resolve_lean_env

_SORRY_RE = re.compile(r"\b(sorry|admit|sorryAx)\b")
_AXIOM_DECL_RE = re.compile(r"(?m)^[ \t]*(?:(?:private|protected|noncomputable)[ \t]+)*axiom\b")
_DEPENDS_ON_RE = re.compile(r"'([^']+)'\s+depends on axioms:\s*\[([^\]]*)\]")
_NO_AXIOMS_RE = re.compile(r"'([^']+)'\s+does not depend on any axioms")


@dataclass
class FormalVerificationResult:
    """Outcome of running the deterministic Lean verification gate on one idea."""

    passed: bool
    module: str
    source_file: str
    theorems: list[str]
    axioms_by_theorem: dict[str, list[str]]
    forbidden_hits: dict[str, list[str]]
    errors: list[str]
    compiler_output: str
    audit_output: str
    elapsed_seconds: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "module": self.module,
            "source_file": self.source_file,
            "theorems": list(self.theorems),
            "axioms_by_theorem": {k: list(v) for k, v in self.axioms_by_theorem.items()},
            "forbidden_hits": {k: list(v) for k, v in self.forbidden_hits.items()},
            "errors": list(self.errors),
            "compiler_output": self.compiler_output,
            "audit_output": self.audit_output,
            "elapsed_seconds": round(self.elapsed_seconds, 3),
        }


def strip_lean_comments_and_strings(source: str) -> str:
    """Strip Lean line comments, nested block comments, and string literals."""
    out: list[str] = []
    i = 0
    n = len(source)
    block_depth = 0
    in_string = False

    while i < n:
        ch = source[i]
        nxt = source[i + 1] if i + 1 < n else ""

        if block_depth > 0:
            if ch == "/" and nxt == "-":
                block_depth += 1
                i += 2
                continue
            if ch == "-" and nxt == "/":
                block_depth -= 1
                i += 2
                continue
            if ch == "\n":
                out.append("\n")
            i += 1
            continue

        if in_string:
            if ch == "\\" and i + 1 < n:
                if nxt == "\n":
                    out.append("\n")
                i += 2
                continue
            if ch == '"':
                in_string = False
                out.append('"')
                i += 1
                continue
            if ch == "\n":
                out.append("\n")
            i += 1
            continue

        if ch == "-" and nxt == "-":
            i += 2
            while i < n and source[i] != "\n":
                i += 1
            continue
        if ch == "/" and nxt == "-":
            block_depth = 1
            i += 2
            continue
        if ch == '"':
            in_string = True
            out.append('"')
            i += 1
            continue

        out.append(ch)
        i += 1

    return "".join(out)


def scan_forbidden_lean_constructs(source: str, *, allow_sorry: bool = False) -> list[str]:
    """Scan stripped Lean source for ``sorry``, ``admit``, ``sorryAx``, or custom ``axiom``."""
    stripped = strip_lean_comments_and_strings(source)
    hits: list[str] = []
    if not allow_sorry:
        for match in _SORRY_RE.finditer(stripped):
            line = stripped.count("\n", 0, match.start()) + 1
            hits.append(f"{match.group(1)} at line {line}")
    for match in _AXIOM_DECL_RE.finditer(stripped):
        line = stripped.count("\n", 0, match.start()) + 1
        hits.append(f"custom axiom declaration at line {line}")
    return hits


def _parse_axiom_audit(output: str) -> dict[str, list[str]]:
    parsed: dict[str, list[str]] = {}
    for match in _NO_AXIOMS_RE.finditer(output):
        parsed[match.group(1).strip()] = []
    for match in _DEPENDS_ON_RE.finditer(output):
        name = match.group(1).strip()
        raw_axioms = match.group(2).strip()
        if not raw_axioms:
            parsed[name] = []
        else:
            parsed[name] = [item.strip() for item in raw_axioms.split(",") if item.strip()]
    return parsed


def _match_audited_theorem(requested: str, parsed: Mapping[str, list[str]]) -> tuple[str, list[str]] | None:
    if requested in parsed:
        return requested, list(parsed[requested])
    suffix = f".{requested}"
    matches = [(name, list(axioms)) for name, axioms in parsed.items() if name.endswith(suffix)]
    if len(matches) == 1:
        return matches[0]
    return None


def _run_bounded(
    cmd: Sequence[str],
    *,
    cwd: Path,
    env: Mapping[str, str],
    timeout_seconds: int,
) -> tuple[int, str]:
    try:
        completed = subprocess.run(
            list(cmd),
            cwd=str(cwd),
            env=dict(env),
            capture_output=True,
            text=True,
            check=False,
            timeout=timeout_seconds,
        )
    except subprocess.TimeoutExpired:
        return 124, f"command timed out after {timeout_seconds}s: {' '.join(cmd)}"
    except (OSError, subprocess.SubprocessError) as exc:
        return 127, f"command execution failed: {exc}"
    combined = (completed.stdout or "") + (
        ("\n" + completed.stderr) if completed.stderr else ""
    )
    if len(combined) > 32768:
        combined = "...[truncated]...\n" + combined[-32768:]
    return completed.returncode, combined.strip()


def verify_formal_idea(
    *,
    formal_dir: Path,
    formal_spec: Mapping[str, Any],
    touched_files: Sequence[Path] | None = None,
    elan_bin: str | None = None,
    timeout_seconds: int = 300,
    require_axiom_audit: bool = True,
    allow_sorry: bool = False,
) -> FormalVerificationResult:
    """Verify a formal idea bundle against Lean 4 compilation and axiom rules."""
    started = time.monotonic()
    errors: list[str] = []
    forbidden_hits: dict[str, list[str]] = {}
    axioms_by_theorem: dict[str, list[str]] = {}
    compiler_output = ""
    audit_output = ""

    try:
        spec = normalize_formal_spec(dict(formal_spec))
    except FormalSpecValidationError as exc:
        return FormalVerificationResult(
            passed=False,
            module=str(formal_spec.get("module", "")),
            source_file=str(formal_spec.get("source_file", "")),
            theorems=[],
            axioms_by_theorem={},
            forbidden_hits={},
            errors=[str(exc)],
            compiler_output="",
            audit_output="",
            elapsed_seconds=time.monotonic() - started,
        )

    module = str(spec["module"])
    source_file = str(spec["source_file"])
    theorems = list(spec["theorems"])

    resolved_formal = formal_dir.resolve()
    candidate_path = formal_dir / source_file
    if candidate_path.is_symlink():
        errors.append(f"formal source file must not be a symlink: {source_file}")
    try:
        source_path = candidate_path.resolve(strict=False)
    except OSError as exc:
        errors.append(f"invalid formal source path {source_file}: {exc}")
        source_path = candidate_path
    if not source_path.is_relative_to(resolved_formal):
        errors.append(f"formal source file escapes formal workspace: {source_file}")
    elif not source_path.is_file():
        errors.append(f"formal source file does not exist: {source_file}")

    if errors:
        return FormalVerificationResult(
            passed=False,
            module=module,
            source_file=source_file,
            theorems=theorems,
            axioms_by_theorem={},
            forbidden_hits={},
            errors=errors,
            compiler_output="",
            audit_output="",
            elapsed_seconds=time.monotonic() - started,
        )

    # Static forbidden-construct scan on target file and all touched Lean files.
    files_to_scan: list[Path] = [source_path]
    seen_paths: set[Path] = {source_path}
    for extra_path in touched_files or ():
        if extra_path.is_symlink() or not extra_path.is_file():
            continue
        resolved_extra = extra_path.resolve()
        if resolved_extra.is_relative_to(resolved_formal) and resolved_extra not in seen_paths:
            seen_paths.add(resolved_extra)
            files_to_scan.append(resolved_extra)

    for scan_path in files_to_scan:
        rel = scan_path.relative_to(resolved_formal).as_posix()
        text = scan_path.read_text(encoding="utf-8", errors="replace")
        hits = scan_forbidden_lean_constructs(text, allow_sorry=allow_sorry)
        if hits:
            forbidden_hits[rel] = hits
            errors.append(f"forbidden Lean constructs in {rel}: {', '.join(hits)}")

    if errors:
        return FormalVerificationResult(
            passed=False,
            module=module,
            source_file=source_file,
            theorems=theorems,
            axioms_by_theorem={},
            forbidden_hits=forbidden_hits,
            errors=errors,
            compiler_output="",
            audit_output="",
            elapsed_seconds=time.monotonic() - started,
        )

    try:
        env = resolve_lean_env(elan_bin=elan_bin)
    except LeanToolchainError as exc:
        return FormalVerificationResult(
            passed=False,
            module=module,
            source_file=source_file,
            theorems=theorems,
            axioms_by_theorem={},
            forbidden_hits={},
            errors=[str(exc)],
            compiler_output="",
            audit_output="",
            elapsed_seconds=time.monotonic() - started,
        )

    build_code, compiler_output = _run_bounded(
        ["lake", "build", module],
        cwd=resolved_formal,
        env=env,
        timeout_seconds=timeout_seconds,
    )
    if build_code != 0:
        errors.append(f"lake build {module} failed with exit code {build_code}")
        return FormalVerificationResult(
            passed=False,
            module=module,
            source_file=source_file,
            theorems=theorems,
            axioms_by_theorem={},
            forbidden_hits={},
            errors=errors,
            compiler_output=compiler_output,
            audit_output="",
            elapsed_seconds=time.monotonic() - started,
        )

    if require_axiom_audit:
        audit_file = resolved_formal / f".agsci_axiom_audit_{os.getpid()}_{time.time_ns()}.lean"
        audit_lines = [f"import {module}", ""]
        for thm in theorems:
            audit_lines.append(f"#check @{thm}")
            audit_lines.append(f"#print axioms {thm}")
        audit_file.write_text("\n".join(audit_lines) + "\n", encoding="utf-8")
        try:
            audit_code, audit_output = _run_bounded(
                ["lake", "env", "lean", audit_file.name],
                cwd=resolved_formal,
                env=env,
                timeout_seconds=timeout_seconds,
            )
        finally:
            audit_file.unlink(missing_ok=True)

        if audit_code != 0:
            errors.append(f"Lean axiom audit failed with exit code {audit_code}")
        else:
            parsed = _parse_axiom_audit(audit_output)
            allowed = (
                ALLOWED_STANDARD_AXIOMS | {"sorryAx"} if allow_sorry else ALLOWED_STANDARD_AXIOMS
            )
            for thm in theorems:
                matched = _match_audited_theorem(thm, parsed)
                if matched is None:
                    errors.append(
                        f"axiom audit did not report declaration {thm!r} in module {module}"
                    )
                    continue
                _resolved_name, used_axioms = matched
                axioms_by_theorem[thm] = used_axioms
                disallowed = [ax for ax in used_axioms if ax not in allowed]
                if disallowed:
                    errors.append(
                        f"theorem {thm!r} uses disallowed axioms: {', '.join(disallowed)}"
                    )

    return FormalVerificationResult(
        passed=not errors,
        module=module,
        source_file=source_file,
        theorems=theorems,
        axioms_by_theorem=axioms_by_theorem,
        forbidden_hits=forbidden_hits,
        errors=errors,
        compiler_output=compiler_output,
        audit_output=audit_output,
        elapsed_seconds=time.monotonic() - started,
    )


def format_verification_feedback(
    result: FormalVerificationResult,
    *,
    max_chars: int = 2400,
) -> str:
    """Format concise Lean verification diagnostics for an ideation retry prompt."""
    lines = [
        f"Formal Lean verification failed for module `{result.module}` (`{result.source_file}`).",
    ]
    if result.errors:
        lines.append("Errors:")
        for err in result.errors[:8]:
            lines.append(f"- {err}")
    if result.compiler_output:
        tail = result.compiler_output[-1000:]
        lines.append("Compiler output:")
        lines.append(tail)
    if result.audit_output:
        tail = result.audit_output[-800:]
        lines.append("Axiom audit output:")
        lines.append(tail)
    text = "\n".join(lines)
    if len(text) > max_chars:
        text = text[: max_chars - 16].rstrip() + "\n...[truncated]"
    return text
