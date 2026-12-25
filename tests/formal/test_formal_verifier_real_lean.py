"""Real Lean 4 verifier tests (uses ~/.elan/bin when available)."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.formal.reconcile import reconcile_attempt_with_formal, render_theory_state_markdown
from src.formal.toolchain import LeanToolchainError, probe_lean_toolchain
from src.formal.verifier import (
    scan_forbidden_lean_constructs,
    strip_lean_comments_and_strings,
    verify_formal_idea,
)
from src.formal.workspace import (
    changed_lean_files,
    initialize_formal_workspace,
    restore_lean_sources,
    snapshot_lean_sources,
)


def _require_lean() -> None:
    try:
        probe_lean_toolchain()
    except LeanToolchainError as exc:
        pytest.skip(str(exc))


def _make_task_dir(tmp_path: Path) -> Path:
    task_dir = tmp_path / "task"
    task_dir.mkdir(parents=True, exist_ok=True)
    (task_dir / "task.md").write_text("# Goal\nTest formal verification.\n", encoding="utf-8")
    return task_dir


def test_comment_stripping_ignores_sorry_and_axiom_in_comments_and_strings() -> None:
    source = """
    /-!
    Proven with zero sorry and zero admit and no axiom declarations.
    /- nested comment with sorry -/
    -/
    -- sorry should not trigger here
    def msg : String := "axiom fake : Prop; sorry"
    theorem ok_thm : True := trivial
    """
    stripped = strip_lean_comments_and_strings(source)
    assert "sorry" not in stripped
    assert "admit" not in stripped
    assert scan_forbidden_lean_constructs(source) == []


def test_real_lean_verify_pass_and_reject_cases(tmp_path: Path) -> None:
    _require_lean()
    task_dir = _make_task_dir(tmp_path)
    results_dir = tmp_path / "results"
    ws = initialize_formal_workspace(
        results_dir=results_dir,
        task_dir=task_dir,
        library_name="FormalTheory",
        use_mathlib=False,
    )
    assert ws.root_dir.is_dir()
    assert (ws.root_dir / "lakefile.toml").is_file()
    assert ws.theory_state_path.is_file()

    baseline_snap = snapshot_lean_sources(ws.root_dir)

    # 1. Valid theorem with docstring mentioning sorry (must PASS).
    cycle_file = ws.root_dir / "FormalTheory" / "Cycle0001.lean"
    cycle_file.write_text(
        """import FormalTheory.Basis

namespace FormalTheory

/-- Proven with zero sorry, zero admit, zero custom axiom declarations. -/
theorem add_comm_bound (a b : Nat) : a + b = b + a :=
  Nat.add_comm a b

end FormalTheory
""",
        encoding="utf-8",
    )
    spec = {
        "module": "FormalTheory.Cycle0001",
        "source_file": "FormalTheory/Cycle0001.lean",
        "theorems": ["FormalTheory.add_comm_bound"],
        "quantifier_regime": "deterministic",
        "assumptions": ["a, b are natural numbers"],
        "empirical_predictions": ["order invariance holds across permutations"],
        "controls": [],
        "modeling_gap_notes": "exact arithmetic model",
    }
    touched = changed_lean_files(ws.root_dir, baseline_snap)
    assert cycle_file in touched

    ok_res = verify_formal_idea(
        formal_dir=ws.root_dir,
        formal_spec=spec,
        touched_files=touched,
        timeout_seconds=120,
    )
    assert ok_res.passed is True, ok_res.errors
    assert ok_res.axioms_by_theorem["FormalTheory.add_comm_bound"] == []

    # Reconciliation writes JSON, ledger, and THEORY_STATE.md.
    idea_dir = results_dir / "ideas" / "01_comm_bound"
    rec = reconcile_attempt_with_formal(
        formal_dir=ws.root_dir,
        idea_dir=idea_dir,
        cycle_index=1,
        idea_id="idea_0001",
        idea_title="Commutative bound",
        attempt_id="idea_0001_attempt_01",
        formal_spec=spec,
        verification=ok_res,
        attempt_status="pass",
        failure_reason=None,
        combined_score=1.25,
        score_delta=0.25,
        correct=True,
        best_updated=True,
        timestamp="2026-12-25T00:00:00+00:00",
    )
    assert rec.reconciliation_verdict == "supported"
    assert (idea_dir / "formal_reconciliation.json").is_file()
    rendered = render_theory_state_markdown(ws.root_dir)
    assert "FormalTheory.Cycle0001" in rendered
    assert "supported" in rendered

    # 2. Proof using sorry must FAIL.
    snap_after_c1 = snapshot_lean_sources(ws.root_dir)
    sorry_file = ws.root_dir / "FormalTheory" / "Cycle0002.lean"
    sorry_file.write_text(
        """namespace FormalTheory
theorem bad_sorry : 1 = 2 := by sorry
end FormalTheory
""",
        encoding="utf-8",
    )
    sorry_res = verify_formal_idea(
        formal_dir=ws.root_dir,
        formal_spec={**spec, "module": "FormalTheory.Cycle0002", "source_file": "FormalTheory/Cycle0002.lean", "theorems": ["FormalTheory.bad_sorry"]},
        touched_files=changed_lean_files(ws.root_dir, snap_after_c1),
        timeout_seconds=120,
    )
    assert sorry_res.passed is False
    assert sorry_res.forbidden_hits

    # 3. Custom global axiom declaration must FAIL.
    sorry_file.write_text(
        """namespace FormalTheory
axiom magic : 1 = 2
theorem bad_ax : 1 = 2 := magic
end FormalTheory
""",
        encoding="utf-8",
    )
    axiom_res = verify_formal_idea(
        formal_dir=ws.root_dir,
        formal_spec={**spec, "module": "FormalTheory.Cycle0002", "source_file": "FormalTheory/Cycle0002.lean", "theorems": ["FormalTheory.bad_ax"]},
        touched_files=changed_lean_files(ws.root_dir, snap_after_c1),
        timeout_seconds=120,
    )
    assert axiom_res.passed is False
    assert any("custom axiom" in err for err in axiom_res.errors)

    # 4. Type error must FAIL with compiler output.
    sorry_file.write_text(
        """namespace FormalTheory
theorem bad_type : 1 = 2 := rfl
end FormalTheory
""",
        encoding="utf-8",
    )
    type_res = verify_formal_idea(
        formal_dir=ws.root_dir,
        formal_spec={**spec, "module": "FormalTheory.Cycle0002", "source_file": "FormalTheory/Cycle0002.lean", "theorems": ["FormalTheory.bad_type"]},
        touched_files=changed_lean_files(ws.root_dir, snap_after_c1),
        timeout_seconds=120,
    )
    assert type_res.passed is False
    assert type_res.compiler_output

    # 5. Missing theorem in axiom audit must FAIL.
    sorry_file.write_text(
        """namespace FormalTheory
theorem actual_name : True := trivial
end FormalTheory
""",
        encoding="utf-8",
    )
    missing_res = verify_formal_idea(
        formal_dir=ws.root_dir,
        formal_spec={**spec, "module": "FormalTheory.Cycle0002", "source_file": "FormalTheory/Cycle0002.lean", "theorems": ["FormalTheory.nonexistent_thm"]},
        touched_files=changed_lean_files(ws.root_dir, snap_after_c1),
        timeout_seconds=120,
    )
    assert missing_res.passed is False
    assert any("did not report" in err or "failed" in err for err in missing_res.errors)

    # 6. Snapshot rollback removes Cycle0002.lean while preserving Cycle0001.lean and ledger.
    restore_lean_sources(ws.root_dir, snap_after_c1)
    assert not sorry_file.exists()
    assert cycle_file.is_file()
    assert ws.ledger_path.is_file()
