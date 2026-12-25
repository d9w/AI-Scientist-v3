"""Configuration tests for opt-in Lean 4 formal verification."""

from __future__ import annotations

import pytest

from src.investigation.config import ConfigValidationError, InvestigationConfig
from src.investigation.config_loader import load_config
from src.pipeline.cli import load_pipeline_config


def test_formal_config_defaults_disabled() -> None:
    cfg = load_config([])
    assert cfg.formal.enabled is False
    assert cfg.formal.lean_toolchain == "leanprover/lean4:v4.37.1"
    assert cfg.formal.use_mathlib is False
    assert cfg.formal.library_name == "FormalTheory"
    assert cfg.formal.elan_bin is None
    assert cfg.formal.seed_dir is None
    assert cfg.formal.mathlib_cache_dir is None
    assert cfg.formal.verify_timeout_seconds == 300
    assert cfg.formal.require_axiom_audit is True
    assert cfg.formal.allow_sorry is False
    assert cfg.formal.reconcile_after_attempt is True


def test_formal_config_accepts_valid_overrides() -> None:
    cfg = load_config(
        [
            "formal.enabled=true",
            "formal.library_name=MyTheory",
            "formal.use_mathlib=true",
            "formal.verify_timeout_seconds=120",
            "formal.require_axiom_audit=true",
        ]
    )
    assert cfg.formal.enabled is True
    assert cfg.formal.library_name == "MyTheory"
    assert cfg.formal.use_mathlib is True
    assert cfg.formal.verify_timeout_seconds == 120


def test_formal_config_rejects_workers_gt_one() -> None:
    with pytest.raises(ConfigValidationError) as exc_info:
        load_config(["formal.enabled=true", "execution.workers=2"])
    assert "workers=1" in exc_info.value.message


@pytest.mark.parametrize(
    "override",
    [
        "formal.library_name=lowercase",
        "formal.library_name=Bad.Module",
        "formal.verify_timeout_seconds=0",
        "formal.lean_toolchain=''",
    ],
)
def test_formal_config_validation_rejects_invalid_values(override: str) -> None:
    with pytest.raises(ConfigValidationError):
        load_config([override])


def test_pipeline_config_forwards_formal_overrides() -> None:
    cfg = load_pipeline_config(["investigation.formal.enabled=true"])
    assert cfg.investigation.get("formal.enabled") is True
    assert cfg.investigation.forwarded["formal.enabled"] is True


def test_investigation_config_dataclass_has_formal_field() -> None:
    cfg = InvestigationConfig()
    assert cfg.formal.enabled is False
