# Formal Ideation and Verification with Lean 4

Agentic Scientist supports an optional, cumulative **Lean 4 formal ideation and
verification loop** (`formal.enabled: false` by default). When disabled, the
investigation loop behaves identically to standard empirical mode.

When enabled, each cycle performs:

1. **Formal workspace basis** — initializes `<results_dir>/formal/` once per run
   (idempotent on resume). If `formal.seed_dir` is set, or if
   `<task_dir>/formal/` contains a `lakefile.toml` / `lakefile.lean` /
   `lean-toolchain`, that Lean project is seeded into `<results_dir>/formal/`
   (skipping `.lake/`, `lake-packages/`, `build/`, and `.git/`). Otherwise a
   minimal greenfield Lean 4 project (`lean-toolchain`, `lakefile.toml`,
   `<Library>.lean`, `<Library>/Basis.lean`) is created.
2. **Formal ideation** — uses `src/prompts/idea_formal.md` and the
   `formal-ideation` skill. The agent may run `lake build` and `lake env lean`
   *only* inside `<results_dir>/formal/` (Python, `evaluate.py`, and task
   execution stay forbidden) and must emit `idea_bundle.json` containing a
   validated `formal_spec`.
3. **Deterministic Lean verification gate** — before any empirical experiment
   runs, the harness snapshots and scans every touched `.lean` file, runs
   `lake build <module>`, and runs a standalone `#print axioms` audit via
   `lake env lean`. Proofs must have zero `sorry`, zero `admit`, zero `sorryAx`,
   zero custom global `axiom` declarations, and depend only on standard Lean
   axioms (`propext`, `Classical.choice`, `Quot.sound`).
   - On failure, the failing source is copied to
     `<idea_workspace>/failed_formal_source.lean`, the formal workspace is
     rolled back to its pre-attempt snapshot, diagnostics are fed back as
     `validation_feedback`, and the cycle retries ideation without launching
     the empirical attempt.
   - On pass, `<idea_dir>/formal_verification.json` is written and passed to
     the empirical attempt prompt via `{{FORMAL_VERIFICATION_SECTION}}`.
4. **Post-experiment formal-empirical reconciliation** — after the empirical
   attempt completes, the harness records
   `<idea_dir>/formal_reconciliation.json`, appends to
   `<results_dir>/formal/formal_ledger.jsonl`, and regenerates
   `<results_dir>/formal/THEORY_STATE.md` classifying each cycle as `supported`,
   `partially_supported`, `modeling_gap_or_refuted`, or `execution_error`.

## Configuration

Enable via `agsci investigate` or `agsci run`:

```bash
# Standalone investigation (native Lean via ~/.elan/bin)
agsci investigate \
  paths.task_dir=examples/circpack \
  formal.enabled=true \
  execution.max_idea_cycles=3

# End-to-end pipeline
agsci run examples/circpack \
  investigation.formal.enabled=true \
  investigation.formal.use_mathlib=false
```

| Key | Default | Description |
| --- | --- | --- |
| `formal.enabled` | `false` | Enable Lean 4 formal ideation, verification gate, and reconciliation |
| `formal.lean_toolchain` | `leanprover/lean4:v4.37.1` | Pinned Lean 4 toolchain identifier |
| `formal.use_mathlib` | `false` | Require Mathlib matching `lean_toolchain` in greenfield workspaces |
| `formal.library_name` | `FormalTheory` | Top-level Lean library name for greenfield workspaces |
| `formal.elan_bin` | `null` | Optional directory containing `elan`/`lake`/`lean` binaries |
| `formal.seed_dir` | `null` | Optional seed Lean project directory (overrides `<task_dir>/formal/`) |
| `formal.mathlib_cache_dir` | `null` | Optional local `.lake` cache directory to reuse when `use_mathlib=true` |
| `formal.verify_timeout_seconds` | `300` | Timeout in seconds for `lake build` and axiom audit commands |
| `formal.require_axiom_audit` | `true` | Verify `#print axioms` reports only standard Lean axioms |
| `formal.allow_sorry` | `false` | Allow `sorry`/`admit`/`sorryAx` (not recommended) |
| `formal.reconcile_after_attempt` | `true` | Record formal-empirical reconciliation and regenerate `THEORY_STATE.md` |

> **Constraint:** `formal.enabled=true` currently requires `execution.workers=1`
> so parallel workers do not contend on a shared `.lake/` build tree.

## Formalization Standards

Following the conventions in `d9w/ooe-theory` and `d9w/ca-theory`:

- Express every modeling assumption as an explicit hypothesis, `structure`
  field, or typeclass parameter — never as a global `axiom`.
- Declare the exact quantifier regime in `formal_spec.quantifier_regime`:
  `pathwise`, `almost_sure`, `positive_probability`, `expectation`,
  `finite_exact`, `deterministic`, `impossibility`, or `separation`.
- Separate kernel-verified claims about the formal model from empirical
  observations on the real task (`modeling_gap_notes`).

## Mathlib `v4.37.1`

Set `formal.use_mathlib=true` (and optionally `formal.mathlib_cache_dir=/path/to/project/.lake`)
to require Mathlib matching the pinned toolchain. If no cache directory is
provided, workspace initialization runs `lake exe cache get` to fetch prebuilt
`.olean` files.

## Docker Image

`src/docker/agent-cli/Dockerfile` installs `elan` and the pinned Lean 4
toolchain (`ARG LEAN_TOOLCHAIN=leanprover/lean4:v4.37.1`) under `/opt/elan`
(`ENV ELAN_HOME=/opt/elan`, `/opt/elan/bin` on `PATH`) so `lean` and `lake`
remain available even when `container_agent.sh` remaps `HOME` to a run-scoped
directory.

`.lake` and `lake-packages` are excluded from task copies and sidecar git
checkpoints.
