"""Campaign loop tests for formal verification gating, retry feedback, and reconciliation."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from src.formal.verifier import FormalVerificationResult
from src.formal.workspace import initialize_formal_workspace
from src.investigation import campaign_loop
from src.investigation.config import ExecutionConfig, FormalConfig, InvestigationConfig
from src.investigation.models import IdeaGenerationResult, PaperGenerationResult, RunAttemptResult


def _write_idea_workspace(workspace: Path, *, title: str, module: str, source_file: str, theorem: str) -> None:
    workspace.mkdir(parents=True, exist_ok=True)
    rubrics = [
        {"id": "score_up", "description": "combined_score > 1.0", "type": "metric"},
        {"id": "impl_change", "description": "apply change", "type": "implementation"},
    ]
    bundle = {
        "idea_id": "idea_0001",
        "title": title,
        "hypothesis": "Formal bound implies higher score",
        "implementation_plan": ["apply bound"],
        "target_rubrics": rubrics,
        "notes_for_agent": "verify carefully",
        "formal_spec": {
            "module": module,
            "source_file": source_file,
            "theorems": [theorem],
            "quantifier_regime": "deterministic",
            "assumptions": ["finite n"],
            "empirical_predictions": ["score > 1.0"],
            "controls": [],
            "modeling_gap_notes": "proxy model",
        },
    }
    (workspace / "idea_bundle.json").write_text(json.dumps(bundle), encoding="utf-8")
    (workspace / "target_rubrics.json").write_text(json.dumps(rubrics), encoding="utf-8")


def _common_loop_kwargs(tmp_path: Path, cfg: InvestigationConfig, events: list[tuple[str, dict[str, Any]]]) -> dict[str, Any]:
    task_dir = tmp_path / "task"
    results_dir = tmp_path / "results"
    seed_dir = results_dir / "program_0"
    task_dir.mkdir(parents=True, exist_ok=True)
    seed_dir.mkdir(parents=True, exist_ok=True)
    (task_dir / "task.md").write_text("# Goal\nTest.\n", encoding="utf-8")
    return {
        "cfg": cfg,
        "task_dir": task_dir,
        "results_dir": results_dir,
        "global_memory_dir": results_dir,
        "instruct_path": tmp_path / "general.md",
        "idea_instruct_path": tmp_path / "idea.md",
        "paper_instruct_path": tmp_path / "paper.md",
        "paper_contributions_path": None,
        "containerize": False,
        "container_image": "img",
        "container_network": "bridge",
        "container_auth_root": tmp_path,
        "container_env_file": None,
        "container_session_name": None,
        "container_mount_root": None,
        "outer_state": {"current_cycle": 0, "failure_streak": 0},
        "best_manifest": {"program_dir": str(seed_dir), "entrypoint_path": "src/program.py"},
        "best_program_dir": seed_dir,
        "start_cycle": 1,
        "max_program_evals_per_attempt": 1,
        "main_started_at": 0.0,
        "log_event_fn": lambda event, **fields: events.append((event, fields)),
        "log_step_start_fn": lambda *_a, **_k: 0.0,
        "log_step_end_fn": lambda *_a, **_k: None,
        "format_elapsed_fn": lambda s: f"{s:.1f}s",
        "run_paper_generation_fn": lambda **_k: PaperGenerationResult(output="", exit_code=0, paper_dir=None),
        "reconcile_legacy_idea_local_memory_fn": lambda **_k: None,
        "find_best_program_in_experiment_fn": lambda _exp: None,
        "read_json_fn": lambda p: json.loads(p.read_text(encoding="utf-8")) if p.is_file() else None,
        "utc_now_fn": lambda: "2026-12-25T00:00:00+00:00",
    }


def test_formal_gate_failure_rolls_back_retries_then_reconciles(tmp_path: Path) -> None:
    cfg = InvestigationConfig(
        execution=ExecutionConfig(max_idea_cycles=1, max_idea_generation_attempts=2),
        formal=FormalConfig(enabled=True),
    )
    events: list[tuple[str, dict[str, Any]]] = []
    kwargs = _common_loop_kwargs(tmp_path, cfg, events)
    ws = initialize_formal_workspace(results_dir=kwargs["results_dir"], task_dir=kwargs["task_dir"])

    seen_feedback: list[str] = []
    attempt_calls = 0

    def fake_idea(**ik: Any) -> IdeaGenerationResult:
        seen_feedback.append(str(ik.get("validation_feedback", "")))
        out_dir: Path = ik["output_dir"]
        cycle_file = ws.root_dir / "FormalTheory" / "Cycle0001.lean"
        cycle_file.write_text("bad lean\n" if len(seen_feedback) == 1 else "theorem ok : True := trivial\n", encoding="utf-8")
        _write_idea_workspace(
            out_dir,
            title="Bound Idea",
            module="FormalTheory.Cycle0001",
            source_file="FormalTheory/Cycle0001.lean",
            theorem="FormalTheory.ok",
        )
        return IdeaGenerationResult(output="ok", exit_code=0, idea_dir=out_dir)

    verify_calls = 0

    def fake_verify(**vk: Any) -> FormalVerificationResult:
        nonlocal verify_calls
        verify_calls += 1
        if verify_calls == 1:
            return FormalVerificationResult(
                passed=False,
                module="FormalTheory.Cycle0001",
                source_file="FormalTheory/Cycle0001.lean",
                theorems=["FormalTheory.ok"],
                axioms_by_theorem={},
                forbidden_hits={},
                errors=["type mismatch"],
                compiler_output="expected Nat got Bool",
                audit_output="",
                elapsed_seconds=0.2,
            )
        return FormalVerificationResult(
            passed=True,
            module="FormalTheory.Cycle0001",
            source_file="FormalTheory/Cycle0001.lean",
            theorems=["FormalTheory.ok"],
            axioms_by_theorem={"FormalTheory.ok": []},
            forbidden_hits={},
            errors=[],
            compiler_output="",
            audit_output="",
            elapsed_seconds=0.3,
        )

    def fake_attempt(**ak: Any) -> RunAttemptResult:
        nonlocal attempt_calls
        attempt_calls += 1
        exp_dir = kwargs["results_dir"] / "ideas" / ak["idea_dir_name"] / "attempt_01"
        exp_dir.mkdir(parents=True, exist_ok=True)
        status = {
            "attempt_id": ak["attempt_id"],
            "idea_id": "idea_0001",
            "overall_pass": True,
            "rubrics": [
                {"id": "score_up", "pass": True, "evidence": "ok"},
                {"id": "impl_change", "pass": True, "evidence": "ok"},
            ],
            "metrics": {"combined_score": 1.5, "correct": True},
        }
        (exp_dir / "rubric_status.json").write_text(json.dumps(status), encoding="utf-8")
        return RunAttemptResult(output="done", exit_code=0, experiment_dir=exp_dir)

    exit_code = campaign_loop.run_cycles_and_finalize(
        **kwargs,
        run_idea_generation_fn=fake_idea,
        run_single_attempt_fn=fake_attempt,
        verify_formal_idea_fn=fake_verify,
    )
    assert exit_code == 0
    assert verify_calls == 2
    assert attempt_calls == 1
    assert seen_feedback[0] == ""
    assert "type mismatch" in seen_feedback[1]

    idea_dir = kwargs["results_dir"] / "ideas" / "01_bound_idea"
    assert (idea_dir / "formal_verification.json").is_file()
    assert (idea_dir / "formal_reconciliation.json").is_file()
    assert (ws.root_dir / "formal_ledger.jsonl").read_text(encoding="utf-8").strip()
    assert "supported" in (ws.root_dir / "THEORY_STATE.md").read_text(encoding="utf-8")
    event_names = [name for name, _ in events]
    assert "formal_verification_failed" in event_names
    assert "formal_verification_passed" in event_names
    assert "formal_reconciliation" in event_names


def test_formal_gate_exhausted_blocks_empirical_attempt(tmp_path: Path) -> None:
    cfg = InvestigationConfig(
        execution=ExecutionConfig(max_idea_cycles=1, max_idea_generation_attempts=1),
        formal=FormalConfig(enabled=True),
    )
    events: list[tuple[str, dict[str, Any]]] = []
    kwargs = _common_loop_kwargs(tmp_path, cfg, events)
    ws = initialize_formal_workspace(results_dir=kwargs["results_dir"], task_dir=kwargs["task_dir"])
    attempt_calls = 0

    def fake_idea(**ik: Any) -> IdeaGenerationResult:
        out_dir: Path = ik["output_dir"]
        (ws.root_dir / "FormalTheory" / "Cycle0001.lean").write_text("bad\n", encoding="utf-8")
        _write_idea_workspace(
            out_dir,
            title="Broken Proof",
            module="FormalTheory.Cycle0001",
            source_file="FormalTheory/Cycle0001.lean",
            theorem="FormalTheory.bad",
        )
        return IdeaGenerationResult(output="ok", exit_code=0, idea_dir=out_dir)

    def fake_verify(**_vk: Any) -> FormalVerificationResult:
        return FormalVerificationResult(
            passed=False,
            module="FormalTheory.Cycle0001",
            source_file="FormalTheory/Cycle0001.lean",
            theorems=["FormalTheory.bad"],
            axioms_by_theorem={},
            forbidden_hits={"FormalTheory/Cycle0001.lean": ["sorry at line 1"]},
            errors=["forbidden sorry"],
            compiler_output="",
            audit_output="",
            elapsed_seconds=0.1,
        )

    def fake_attempt(**_ak: Any) -> RunAttemptResult:
        nonlocal attempt_calls
        attempt_calls += 1
        return RunAttemptResult(output="should not run", exit_code=0, experiment_dir=None)

    exit_code = campaign_loop.run_cycles_and_finalize(
        **kwargs,
        run_idea_generation_fn=fake_idea,
        run_single_attempt_fn=fake_attempt,
        verify_formal_idea_fn=fake_verify,
    )
    assert exit_code == 2
    assert attempt_calls == 0
    # Failed Cycle0001.lean must be rolled back.
    assert not (ws.root_dir / "FormalTheory" / "Cycle0001.lean").exists()
