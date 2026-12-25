"""Formal Lean 4 ideation, verification, and empirical reconciliation support."""

from __future__ import annotations

from .reconcile import (
    FormalReconciliationResult,
    reconcile_attempt_with_formal,
    render_theory_state_markdown,
)
from .spec import (
    ALLOWED_STANDARD_AXIOMS,
    VALID_QUANTIFIER_REGIMES,
    FormalSpecValidationError,
    normalize_formal_spec,
    suggested_cycle_module,
)
from .toolchain import (
    LeanToolchainError,
    LeanToolchainInfo,
    probe_lean_toolchain,
    resolve_lean_env,
)
from .verifier import (
    FormalVerificationResult,
    format_verification_feedback,
    scan_forbidden_lean_constructs,
    strip_lean_comments_and_strings,
    verify_formal_idea,
)
from .workspace import (
    FormalWorkspace,
    changed_lean_files,
    initialize_formal_workspace,
    restore_lean_sources,
    snapshot_lean_sources,
)

__all__ = [
    "ALLOWED_STANDARD_AXIOMS",
    "VALID_QUANTIFIER_REGIMES",
    "FormalReconciliationResult",
    "FormalSpecValidationError",
    "FormalVerificationResult",
    "FormalWorkspace",
    "LeanToolchainError",
    "LeanToolchainInfo",
    "changed_lean_files",
    "format_verification_feedback",
    "initialize_formal_workspace",
    "normalize_formal_spec",
    "probe_lean_toolchain",
    "reconcile_attempt_with_formal",
    "render_theory_state_markdown",
    "resolve_lean_env",
    "restore_lean_sources",
    "scan_forbidden_lean_constructs",
    "snapshot_lean_sources",
    "strip_lean_comments_and_strings",
    "suggested_cycle_module",
    "verify_formal_idea",
]
