"""Post-experiment formal-empirical reconciliation and theory state ledger."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .verifier import FormalVerificationResult


@dataclass
class FormalReconciliationResult:
    """Comparison between a formally verified hypothesis and its empirical outcome."""

    cycle_index: int
    idea_id: str
    attempt_id: str
    module: str
    theorems: list[str]
    quantifier_regime: str
    formal_verified: bool
    empirical_status: str
    reconciliation_verdict: str
    combined_score: float | None
    score_delta: float | None
    correct: bool | None
    best_updated: bool
    assumptions: list[str]
    empirical_predictions: list[str]
    controls: list[str]
    modeling_gap_notes: str
    summary: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "cycle_index": self.cycle_index,
            "idea_id": self.idea_id,
            "attempt_id": self.attempt_id,
            "module": self.module,
            "theorems": list(self.theorems),
            "quantifier_regime": self.quantifier_regime,
            "formal_verified": self.formal_verified,
            "empirical_status": self.empirical_status,
            "reconciliation_verdict": self.reconciliation_verdict,
            "combined_score": self.combined_score,
            "score_delta": self.score_delta,
            "correct": self.correct,
            "best_updated": self.best_updated,
            "assumptions": list(self.assumptions),
            "empirical_predictions": list(self.empirical_predictions),
            "controls": list(self.controls),
            "modeling_gap_notes": self.modeling_gap_notes,
            "summary": self.summary,
        }


def _classify_verdict(
    *,
    attempt_status: str,
    failure_reason: str | None,
    correct: bool | None,
) -> str:
    if failure_reason in {"process", "rubric_report"}:
        return "execution_error"
    if attempt_status == "pass" and correct is True:
        return "supported"
    if correct is True:
        return "partially_supported"
    return "modeling_gap_or_refuted"


def _read_ledger_entries(ledger_path: Path) -> list[dict[str, Any]]:
    if not ledger_path.is_file():
        return []
    entries: list[dict[str, Any]] = []
    for line in ledger_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(item, dict):
            entries.append(item)
    return entries


def render_theory_state_markdown(
    formal_dir: Path,
    *,
    library_name: str = "FormalTheory",
    lean_toolchain: str = "leanprover/lean4:v4.37.1",
    use_mathlib: bool = False,
    max_entries: int = 20,
) -> str:
    """Render a compact ``THEORY_STATE.md`` summary from ``formal_ledger.jsonl``."""
    entries = _read_ledger_entries(formal_dir / "formal_ledger.jsonl")
    mathlib_note = "enabled" if use_mathlib else "disabled (Lean 4 core)"
    lines = [
        f"# Formal Theory State (`{library_name}`)",
        "",
        f"- Toolchain: `{lean_toolchain}`",
        f"- Mathlib: {mathlib_note}",
        f"- Verified cycles recorded: {len(entries)}",
        "",
        "## Verified Cycles",
        "",
    ]
    if not entries:
        lines.append("_No formally verified cycles recorded yet._")
        return "\n".join(lines) + "\n"

    for entry in entries[-max_entries:]:
        cycle = entry.get("cycle_index", "?")
        module = entry.get("module", "?")
        verdict = entry.get("reconciliation_verdict", "unknown")
        regime = entry.get("quantifier_regime", "unknown")
        score = entry.get("combined_score")
        score_text = f"{score}" if score is not None else "n/a"
        title = entry.get("idea_title") or entry.get("idea_id") or "untitled"
        theorems = entry.get("theorems") or []
        thm_text = ", ".join(f"`{t}`" for t in theorems[:8])
        if len(theorems) > 8:
            thm_text += f" (+{len(theorems) - 8} more)"
        lines.append(f"### Cycle {cycle} — `{module}` ({title})")
        lines.append(f"- Quantifier regime: `{regime}`")
        lines.append(f"- Verdict: `{verdict}` | combined_score: `{score_text}` | correct: `{entry.get('correct')}`")
        lines.append(f"- Verified theorems: {thm_text or 'none'}")
        assumptions = entry.get("assumptions") or []
        if assumptions:
            lines.append("- Explicit assumptions: " + "; ".join(str(a) for a in assumptions[:4]))
        predictions = entry.get("empirical_predictions") or []
        if predictions:
            lines.append(
                "- Empirical predictions: " + "; ".join(str(p) for p in predictions[:4])
            )
        gap = str(entry.get("modeling_gap_notes") or "").strip()
        if gap:
            lines.append(f"- Modeling gap notes: {gap}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def reconcile_attempt_with_formal(
    *,
    formal_dir: Path,
    idea_dir: Path,
    cycle_index: int,
    idea_id: str,
    idea_title: str | None,
    attempt_id: str,
    formal_spec: Mapping[str, Any],
    verification: FormalVerificationResult,
    attempt_status: str,
    failure_reason: str | None,
    combined_score: float | None,
    score_delta: float | None,
    correct: bool | None,
    best_updated: bool,
    timestamp: str,
    library_name: str = "FormalTheory",
    lean_toolchain: str = "leanprover/lean4:v4.37.1",
    use_mathlib: bool = False,
) -> FormalReconciliationResult:
    """Persist reconciliation between verified Lean theorems and empirical attempt results."""
    verdict = _classify_verdict(
        attempt_status=attempt_status,
        failure_reason=failure_reason,
        correct=correct,
    )
    module = str(formal_spec.get("module", verification.module))
    theorems = list(formal_spec.get("theorems", verification.theorems))
    regime = str(formal_spec.get("quantifier_regime", "unknown"))
    assumptions = [str(item) for item in formal_spec.get("assumptions", [])]
    predictions = [str(item) for item in formal_spec.get("empirical_predictions", [])]
    controls = [str(item) for item in formal_spec.get("controls", [])]
    gap_notes = str(formal_spec.get("modeling_gap_notes", "")).strip()

    score_text = f"{combined_score:g}" if combined_score is not None else "n/a"
    summary = (
        f"module={module} theorems={len(theorems)} regime={regime} "
        f"verdict={verdict} score={score_text} correct={correct}"
    )
    result = FormalReconciliationResult(
        cycle_index=cycle_index,
        idea_id=idea_id,
        attempt_id=attempt_id,
        module=module,
        theorems=theorems,
        quantifier_regime=regime,
        formal_verified=verification.passed,
        empirical_status=attempt_status,
        reconciliation_verdict=verdict,
        combined_score=combined_score,
        score_delta=score_delta,
        correct=correct,
        best_updated=best_updated,
        assumptions=assumptions,
        empirical_predictions=predictions,
        controls=controls,
        modeling_gap_notes=gap_notes,
        summary=summary,
    )

    idea_dir.mkdir(parents=True, exist_ok=True)
    reconciliation_path = idea_dir / "formal_reconciliation.json"
    reconciliation_path.write_text(
        json.dumps(result.to_dict(), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )

    formal_dir.mkdir(parents=True, exist_ok=True)
    ledger_path = formal_dir / "formal_ledger.jsonl"
    ledger_entry: dict[str, Any] = {
        "timestamp": timestamp,
        "idea_title": idea_title,
        "axioms_by_theorem": verification.axioms_by_theorem,
        **result.to_dict(),
    }
    with ledger_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(ledger_entry, sort_keys=True) + "\n")

    theory_state_path = formal_dir / "THEORY_STATE.md"
    theory_state_path.write_text(
        render_theory_state_markdown(
            formal_dir,
            library_name=library_name,
            lean_toolchain=lean_toolchain,
            use_mathlib=use_mathlib,
        ),
        encoding="utf-8",
    )
    return result
