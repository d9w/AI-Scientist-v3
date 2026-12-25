"""Schema and normalization helpers for ``idea_bundle.json.formal_spec``."""

from __future__ import annotations

import re
from pathlib import PurePosixPath
from typing import Any

ALLOWED_STANDARD_AXIOMS: frozenset[str] = frozenset(
    {
        "propext",
        "Classical.choice",
        "Quot.sound",
    }
)

VALID_QUANTIFIER_REGIMES: tuple[str, ...] = (
    "pathwise",
    "almost_sure",
    "positive_probability",
    "expectation",
    "finite_exact",
    "deterministic",
    "impossibility",
    "separation",
)

_SAFE_LEAN_MODULE_RE = re.compile(r"^[A-Z][A-Za-z0-9_]*(\.[A-Z][A-Za-z0-9_]*)*$")
_SAFE_LEAN_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_']*(\.[A-Za-z_][A-Za-z0-9_']*)*$")
_SAFE_LIBRARY_NAME_RE = re.compile(r"^[A-Z][A-Za-z0-9_]*$")


class FormalSpecValidationError(ValueError):
    """Raised when an idea bundle's ``formal_spec`` is missing or malformed."""


def is_valid_library_name(name: str) -> bool:
    """Return True if ``name`` is a valid top-level Lean library identifier."""
    return isinstance(name, str) and bool(_SAFE_LIBRARY_NAME_RE.fullmatch(name.strip()))


def _normalize_string_list(
    raw: Any,
    *,
    field_name: str,
    allow_empty: bool = False,
) -> list[str]:
    if raw is None and allow_empty:
        return []
    if not isinstance(raw, list):
        raise FormalSpecValidationError(f"formal_spec.{field_name} must be a list of strings")
    items: list[str] = []
    for index, entry in enumerate(raw):
        if not isinstance(entry, str) or not entry.strip():
            raise FormalSpecValidationError(
                f"formal_spec.{field_name}[{index}] must be a non-empty string"
            )
        items.append(entry.strip())
    if not allow_empty and not items:
        raise FormalSpecValidationError(f"formal_spec.{field_name} must not be empty")
    return items


def _normalize_source_file(raw: Any) -> str:
    if not isinstance(raw, str) or not raw.strip():
        raise FormalSpecValidationError("formal_spec.source_file must be a non-empty string")
    value = raw.strip()
    if "\\" in value or value.startswith("/"):
        raise FormalSpecValidationError(
            "formal_spec.source_file must be a relative POSIX path inside the formal directory"
        )
    posix = PurePosixPath(value)
    if posix.is_absolute() or any(part in {"", "..", "."} for part in posix.parts):
        raise FormalSpecValidationError(
            "formal_spec.source_file must not contain empty, '.', or '..' path segments"
        )
    if posix.suffix != ".lean":
        raise FormalSpecValidationError("formal_spec.source_file must end with '.lean'")
    return posix.as_posix()


def normalize_formal_spec(raw: Any) -> dict[str, Any]:
    """Validate and normalize a ``formal_spec`` object from an idea bundle."""
    if not isinstance(raw, dict):
        raise FormalSpecValidationError("formal_spec must be a JSON object")

    module_raw = raw.get("module")
    if not isinstance(module_raw, str) or not module_raw.strip():
        raise FormalSpecValidationError("formal_spec.module must be a non-empty string")
    module = module_raw.strip()
    if not _SAFE_LEAN_MODULE_RE.fullmatch(module):
        raise FormalSpecValidationError(
            f"formal_spec.module {module!r} is not a valid Lean module name"
        )

    source_file = _normalize_source_file(raw.get("source_file"))

    raw_theorems = _normalize_string_list(raw.get("theorems"), field_name="theorems")
    theorems: list[str] = []
    seen_theorems: set[str] = set()
    for theorem in raw_theorems:
        if not _SAFE_LEAN_IDENT_RE.fullmatch(theorem):
            raise FormalSpecValidationError(
                f"formal_spec.theorems entry {theorem!r} is not a valid Lean identifier"
            )
        if theorem not in seen_theorems:
            seen_theorems.add(theorem)
            theorems.append(theorem)

    regime_raw = raw.get("quantifier_regime")
    if not isinstance(regime_raw, str) or not regime_raw.strip():
        raise FormalSpecValidationError(
            "formal_spec.quantifier_regime must be a non-empty string"
        )
    quantifier_regime = regime_raw.strip().lower()
    if quantifier_regime not in VALID_QUANTIFIER_REGIMES:
        allowed = ", ".join(VALID_QUANTIFIER_REGIMES)
        raise FormalSpecValidationError(
            f"formal_spec.quantifier_regime must be one of ({allowed}), "
            f"got {quantifier_regime!r}"
        )

    assumptions = _normalize_string_list(raw.get("assumptions"), field_name="assumptions")
    empirical_predictions = _normalize_string_list(
        raw.get("empirical_predictions"),
        field_name="empirical_predictions",
    )
    controls = _normalize_string_list(
        raw.get("controls"),
        field_name="controls",
        allow_empty=True,
    )

    gap_raw = raw.get("modeling_gap_notes", "")
    if gap_raw is None:
        modeling_gap_notes = ""
    elif isinstance(gap_raw, str):
        modeling_gap_notes = gap_raw.strip()
    else:
        raise FormalSpecValidationError("formal_spec.modeling_gap_notes must be a string")

    return {
        "module": module,
        "source_file": source_file,
        "theorems": theorems,
        "quantifier_regime": quantifier_regime,
        "assumptions": assumptions,
        "empirical_predictions": empirical_predictions,
        "controls": controls,
        "modeling_gap_notes": modeling_gap_notes,
    }


def suggested_cycle_module(library_name: str, cycle_index: int) -> tuple[str, str]:
    """Return the canonical ``(module_name, source_file)`` suggestion for a cycle."""
    clean_lib = library_name.strip() or "FormalTheory"
    module_name = f"{clean_lib}.Cycle{cycle_index:04d}"
    source_file = f"{clean_lib}/Cycle{cycle_index:04d}.lean"
    return module_name, source_file
