---
name: formal-ideation
description: Formulate, formalize, and machine-check hypotheses in Lean 4 before running empirical experiments. Use during formal idea generation runs when `formal_spec` must accompany `idea_bundle.json`.
---

# Formal Ideation in Lean 4

Instead of proposing ideas only in prose, formalize the core model, mechanism,
assumption boundary, or impossibility/separation claim in the run's cumulative
Lean 4 library **before** designing the empirical experiment.

## Workspace

- Formal Lean project: `{{FORMAL_DIR}}`
- Top-level library: `{{FORMAL_LIBRARY_NAME}}`
- Lean toolchain: `{{FORMAL_TOOLCHAIN}}`
- Mathlib enabled: `{{FORMAL_USE_MATHLIB}}`
- Cumulative theory summary: `{{FORMAL_THEORY_STATE_FILE}}`
- Suggested module for this cycle: `{{FORMAL_MODULE_SUGGESTION}}`
- Suggested source file: `{{FORMAL_SOURCE_FILE_SUGGESTION}}`

## Workflow

1. **Read prior verified state.** Inspect `{{FORMAL_THEORY_STATE_FILE}}`,
   `{{FORMAL_DIR}}/{{FORMAL_LIBRARY_NAME}}.lean`, and existing modules under
   `{{FORMAL_DIR}}/{{FORMAL_LIBRARY_NAME}}/` before adding definitions or
   theorems. Build cumulatively instead of duplicating prior definitions.
2. **Design a sharp claim.** Prefer one of:
   - a structural guarantee or monotonicity/stability/bound lemma;
   - an impossibility barrier or negative control showing what fails when a
     hypothesis is removed;
   - a separation witness or minimal counterexample distinguishing two designs;
   - an exact closed-form prediction on a stripped-down model.
3. **Write Lean 4 code with strict discipline.**
   - Create `{{FORMAL_DIR}}/{{FORMAL_SOURCE_FILE_SUGGESTION}}` (importing
     `{{FORMAL_LIBRARY_NAME}}.Basis` and any prior verified modules you reuse).
   - Add `import {{FORMAL_MODULE_SUGGESTION}}` to
     `{{FORMAL_DIR}}/{{FORMAL_LIBRARY_NAME}}.lean` if appropriate.
   - **Zero `sorry`, zero `admit`, zero `sorryAx`.**
   - **Zero custom global `axiom` declarations.** Encode every modeling
     assumption as an explicit theorem hypothesis, `structure` field, or
     typeclass parameter.
   - State the exact **quantifier regime** (`pathwise`, `almost_sure`,
     `positive_probability`, `expectation`, `finite_exact`, `deterministic`,
     `impossibility`, or `separation`).
   - Do not modify previously verified cycle modules unless fixing a genuine
     shared-definition issue cleanly and keeping them compiling.
4. **Verify locally with Lean/Lake.** Inside `{{FORMAL_DIR}}` **only**, run:
   ```bash
   cd "{{FORMAL_DIR}}" && lake build {{FORMAL_MODULE_SUGGESTION}}
   ```
   You may also run `lake env lean` on a scratch check to verify `#print axioms`
   only reports standard axioms (`propext`, `Classical.choice`, `Quot.sound`).
   Do **not** execute Python, `evaluate.py`, task code, or benchmarks.
5. **Link formal proofs to empirical tests in `idea_bundle.json`.**
   Add a `formal_spec` object to `idea_bundle.json`:
   ```json
   {
     "module": "{{FORMAL_MODULE_SUGGESTION}}",
     "source_file": "{{FORMAL_SOURCE_FILE_SUGGESTION}}",
     "theorems": ["{{FORMAL_LIBRARY_NAME}}.your_theorem_name"],
     "quantifier_regime": "deterministic",
     "assumptions": ["Explicit hypothesis 1", "Explicit hypothesis 2"],
     "empirical_predictions": ["Falsifiable prediction tested by the experiment"],
     "controls": ["Optional ablation/negative control isolating a hypothesis"],
     "modeling_gap_notes": "What the formal model abstracts away from the real task"
   }
   ```
6. **Respect the modeling gap.** A Lean proof verifies the theorem inside the
   formal model under its explicit hypotheses. Never claim the formal theorem
   alone guarantees empirical improvement on the benchmark.
