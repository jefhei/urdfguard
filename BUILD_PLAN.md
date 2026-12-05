# Build Plan: urdfguard

An offline CLI gate for robot descriptions. It parses a URDF (or a xacro file expanded in-process), resolves
`package://` references without a ROS install, and reports structural, kinematic, inertial and geometric
defects with a stable rule code, severity, XML path/line, expected-vs-actual value and the physical
consequence. It emits text, JSON, JUnit, SARIF 2.1.0 and GitHub annotations, supports a fingerprint
baseline that fails only on *new* defects, and a conservative `--fix` that writes a new file plus a diff
and refuses anything that is not a pure attribute-value change.

`PRD.md` in this repo is the source of truth. Where this plan and the PRD disagree, the PRD wins — raise it
in the task's report instead of quietly implementing either reading.

- **Stack:** Python 3.12+, Typer, `lxml`, `numpy`, `networkx`, `trimesh`; optional extra `[xacro]`; `pytest`, `ruff`, `mypy` for the gate
- **Runtime:** Python 3.13 on the build host (rogue, Debian 13). No ROS, no GUI, no network inside the gate.
- **Progress tracker:** `.task-progress.json`
- **Commit convention:** `feat: <task-id> — <description>`, then `chore: <task-id> — tracker update`. Never `git add -A`.

## Two Acceptance Regimes

**Machine gate.** Every task carries pytest tests for the behaviour it adds, written in the same task. The
canonical gate runs from the repo root with the project virtualenv active:

```
.venv/bin/ruff check . && .venv/bin/mypy urdfguard && .venv/bin/pytest -q
```

Each milestone appends one extra command to that chain (listed as its machine gate). The gate must pass
offline: fixtures are committed, no fixture task may fetch a file at test time.

**Human review.** Physical plausibility on a real robot description, upstream fixture licensing and the
release presentation are judgement calls. They are listed per milestone, never inside a machine gate.

## Human-Gated Tasks

| ID | Human action | Unblocks |
|---|---|---|
| H1 | Pin upstream public robot descriptions (Franka Panda, UR5/UR10, TurtleBot 3, Husky) with licence attribution and a hash-verified fetch script | M5-T4 (optional corpus expansion, post-MVP; no machine path depends on it) |

## M1 — Parser, model, resolver and CLI foundation (5 d)

| Task | Description | Depends On | Est. |
|---|---|---|---|
| [ ] M1-T1 | Scaffold the package: `pyproject.toml` with the runtime deps and `[xacro]`/`[dev]` extras (dev = pytest, ruff, mypy, build), Typer CLI (`check`, `fix`, `rules`, `compat`), the exit-code map (0 pass / 1 warning / 2 error / 3 input / 4 fix refused) and a smoke test that `--help` exits 0 | - | 0.5 d |
| [ ] M1-T2 | Hardened `lxml` loader: entity/network blocking, `sourceline` plus per-element path index, xacro expansion behind the optional extra with a documented degraded expander that marks expansion-dependent rules `skipped` (never `pass`); also commits the minimal clean fixture `tests/fixtures/clean/minimal.urdf` that every later milestone gate runs against | M1-T1 | 1.5 d |
| [ ] M1-T3 | Typed model (`Robot`, `Link`, `Joint`, `Inertial`, `Geometry`, `Origin`) retaining `Ref`/`Loc` provenance for every attribute, so a finding can point at an attribute rather than a file | M1-T2 | 1 d |
| [ ] M1-T4 | `Issue`/`Report` models with fixed `(severity, file, line, column, rule_code, key)` ordering, severity rollup, and the deterministic text and versioned JSON writers | M1-T3 | 1 d |
| [ ] M1-T5 | `package://` and `$(find)`/`$(arg)`/`$(env)`/`$(optenv)` resolver with repeatable `--package-path`, `--search-root` discovery of `package.xml`, and an unresolved-package error that prints the exact flag to add | M1-T2 | 1 d |

**Machine gate:** `.venv/bin/ruff check . && .venv/bin/mypy urdfguard && .venv/bin/pytest -q && .venv/bin/python -m urdfguard --help`
**Human review:** n/a

## M2 — Structural and kinematic rules (4.5 d)

| Task | Description | Depends On | Est. |
|---|---|---|---|
| [ ] M2-T1 | Structural rules: duplicate link/joint names (case-insensitive), missing or ill-typed attributes, unknown joint types, illegal name characters, non-finite numerics, `parent == child` | M1-T4 | 1 d |
| [ ] M2-T2 | Kinematic tree with `networkx`: single root, cycles, disconnected components, every finding carrying its line and XML path | M2-T1 | 0.75 d |
| [ ] M2-T3 | Joint-type and limit rules for revolute/continuous/prismatic/floating/planar (`lower >= upper`, non-positive `effort`/`velocity`, limits on joints that ignore them) plus axis validation: zero-length, non-unit, normalization diagnosis | M2-T1 | 1 d |
| [ ] M2-T4 | Mimic-joint validity (missing target, cycle, zero multiplier) and fixed-joint lumping analysis flagging each movable subtree behind a fixed joint with `preserveFixedJoint` guidance | M2-T3 | 1 d |
| [ ] M2-T5 | Frame rules (rotation orthonormality, `det = +1`, out-of-scale origins) and the generated `rules list` output | M2-T2 | 0.75 d |

**Machine gate:** `.venv/bin/ruff check . && .venv/bin/mypy urdfguard && .venv/bin/pytest -q && .venv/bin/python -m urdfguard rules list`
**Human review:** read the findings the M2 tests assert on and confirm each message states the physical consequence in one line, not just the rule code.

## M3 — Inertial and geometric plausibility (5 d)

| Task | Description | Depends On | Est. |
|---|---|---|---|
| [ ] M3-T1 | Inertial validation: mass and inertia presence with per-link aggregation across fixed-joint chains (so a 0 kg parent carrying a moving subtree is reported once), plus eigenvalue-based positive-definiteness and triangle-inequality checks that report the principal moments and the threshold violated, plus the `tests/fixtures/defects/inertia-bad.urdf` fixture the milestone gate runs | M2-T4 | 1.5 d |
| [ ] M3-T2 | Radius-of-gyration and centre-of-mass containment checks against the link's collision extent, with the tolerance stated in the message | M3-T1 | 1 d |
| [ ] M3-T3 | Lazy mesh loader with an on-disk cache keyed by `(abs_path, mtime, size, scale)` and bbox/volume/convexity/watertightness probes | M1-T5 | 1.25 d |
| [ ] M3-T4 | Mesh existence, scale validity, visual/collision size agreement, STL unit-scale inference (implied 0.001/0.01 scale as a `--fix` candidate only) and the `--no-mesh` degradation path | M3-T3 | 1.25 d |

**Machine gate:** `.venv/bin/ruff check . && .venv/bin/mypy urdfguard && .venv/bin/pytest -q && .venv/bin/python -m urdfguard check tests/fixtures/defects/inertia-bad.urdf --format json --fail-on none`
**Human review:** inspect the gyration and COM messages on one real upstream description (H1, when available); confirm the tolerances are stated rather than implied.

## M4 — Reports, baseline, fix and CI contract (4.25 d)

| Task | Description | Depends On | Est. |
|---|---|---|---|
| [ ] M4-T1 | JUnit XML, SARIF 2.1.0 and GitHub-annotation writers from the one `Report` model, plus `--fail-on error\|warning\|none` and `--quiet` severity semantics | M2-T5 | 1.25 d |
| [ ] M4-T2 | Baseline fingerprints `sha256(rule_code + object path + attribute)` (never line numbers) with new/known/fixed accounting and `--write-baseline` | M4-T1 | 1 d |
| [ ] M4-T3 | Conservative `--fix`: an attribute-value edit list, `<name>.fixed.urdf` output, unified-diff print, `--fix-report json`, and refusal (exit 4) when any edit is not a pure value change | M4-T2 | 1 d |
| [ ] M4-T4 | Consumer compatibility matrix for Gazebo Classic/new Gazebo, MuJoCo, Isaac Sim and RViz/KDL as a text table and a structured JSON section that never changes the exit code | M4-T1 | 1 d |

**Machine gate:** `.venv/bin/ruff check . && .venv/bin/mypy urdfguard && .venv/bin/pytest -q && .venv/bin/python -m urdfguard check tests/fixtures/clean/minimal.urdf --format sarif,junit`
**Human review:** read one generated SARIF and one JUnit file as a reviewer would; confirm the baseline summary says new/known/fixed in plain words.

## M5 — Fixtures, golden reports, docs and release (3.75 d)

| Task | Description | Depends On | Est. |
|---|---|---|---|
| [ ] M5-T1 | Synthetic fixture corpus covering every shipped rule with a clean counterpart per defect file, including programmatically generated STLs (no binary blobs fetched at test time) | M3-T4 | 1 d |
| [ ] M5-T2 | Golden expected reports per fixture plus a comparison harness wired into pytest, with a documented `make goldens` regeneration step | M5-T1, M4-T4 | 1 d |
| [ ] M5-T3 | Negative-input suite (truncated XML, non-URDF, XXE probe, 100 MB file), exit-code assertions for every documented path, and the 2,000-joint performance check | M5-T2 | 0.75 d |
| [ ] M5-T4 | Rule reference with the physical consequence per code, heuristic-limitation and baseline/fix docs, wheel build, Dockerfile, README with CI examples, and the `v0.1.0` tag; record the H1 corpus expansion as post-MVP | M5-T3 | 1 d |

**Machine gate:** `.venv/bin/ruff check . && .venv/bin/mypy urdfguard && .venv/bin/pytest -q && .venv/bin/python -m build --wheel`
**Human review:** read the rule reference end to end; confirm the wheel contains the rule packs and the `v0.1.0` tag points at the release commit.
