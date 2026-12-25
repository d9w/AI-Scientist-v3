"""Schema normalization tests for ``formal_spec`` and idea bundle compatibility."""

from __future__ import annotations

import pytest

from src.formal.spec import (
    FormalSpecValidationError,
    normalize_formal_spec,
    suggested_cycle_module,
)
from src.orchestrator.idea_bundle import (
    IdeaBundleValidationError,
    normalize_idea_bundle,
)


def _valid_formal_spec(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "module": "FormalTheory.Cycle0001",
        "source_file": "FormalTheory/Cycle0001.lean",
        "theorems": ["FormalTheory.bound_holds", "FormalTheory.bound_holds"],
        "quantifier_regime": "DETERMINISTIC",
        "assumptions": ["n > 0"],
        "empirical_predictions": ["score increases with tighter bound"],
        "controls": ["drop hypothesis n > 0"],
        "modeling_gap_notes": "discrete proxy ignores floating point",
    }
    payload.update(overrides)
    return payload


def _base_idea_bundle(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "idea_id": "idea_0001",
        "title": "Formal bound test",
        "hypothesis": "Tighter packing bound guides better initialization",
        "implementation_plan": ["implement bound-guided init"],
        "target_rubrics": [
            {"id": "score_up", "description": "combined_score > 0.5", "type": "metric"},
            {"id": "uses_init", "description": "uses bound init", "type": "implementation"},
        ],
        "notes_for_agent": "check boundary cases",
    }
    payload.update(overrides)
    return payload


def test_normalize_formal_spec_deduplicates_and_lowercases() -> None:
    spec = normalize_formal_spec(_valid_formal_spec())
    assert spec["module"] == "FormalTheory.Cycle0001"
    assert spec["source_file"] == "FormalTheory/Cycle0001.lean"
    assert spec["theorems"] == ["FormalTheory.bound_holds"]
    assert spec["quantifier_regime"] == "deterministic"
    assert spec["controls"] == ["drop hypothesis n > 0"]


@pytest.mark.parametrize(
    "overrides",
    [
        {"module": "bad_module"},
        {"source_file": "../escape.lean"},
        {"source_file": "/abs/path.lean"},
        {"source_file": "FormalTheory/Cycle0001.py"},
        {"theorems": []},
        {"theorems": ["invalid name!"]},
        {"quantifier_regime": "handwavy"},
        {"assumptions": []},
        {"empirical_predictions": []},
    ],
)
def test_normalize_formal_spec_rejects_invalid_fields(overrides: dict[str, object]) -> None:
    with pytest.raises(FormalSpecValidationError):
        normalize_formal_spec(_valid_formal_spec(**overrides))


def test_idea_bundle_omits_formal_spec_when_not_required_and_absent() -> None:
    bundle = normalize_idea_bundle(_base_idea_bundle(), 1)
    assert "formal_spec" not in bundle


def test_idea_bundle_requires_formal_spec_when_enabled() -> None:
    with pytest.raises(IdeaBundleValidationError):
        normalize_idea_bundle(_base_idea_bundle(), 1, require_formal_spec=True)

    bundle = normalize_idea_bundle(
        _base_idea_bundle(formal_spec=_valid_formal_spec()),
        1,
        require_formal_spec=True,
    )
    assert bundle["formal_spec"]["module"] == "FormalTheory.Cycle0001"


def test_suggested_cycle_module() -> None:
    module, path = suggested_cycle_module("CaTheory", 3)
    assert module == "CaTheory.Cycle0003"
    assert path == "CaTheory/Cycle0003.lean"
