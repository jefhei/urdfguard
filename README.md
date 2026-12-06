# urdfguard

An offline CI gate for robot descriptions. Feed it a URDF (or a `.xacro`) and it tells you whether the
description is physically and structurally believable — before it reaches a simulator, a vendor
controller, or hardware.

`check_urdf` (urdfdom) verifies that the XML parses and that the kinematic tree is a tree. Nothing more.
The defects that actually cost days are silent: a non-positive-definite inertia tensor, a zero mass on a
link carrying a moving subtree, a joint axis of length 2.0, an STL exported in millimetres and imported at
scale 1.0, a mimic joint with an inverted multiplier, a movable joint hidden behind a fixed joint that
Gazebo will lump away.

urdfguard reports each of these with a stable rule code, a severity, the XML path and line, the
expected-versus-actual value, and a one-line statement of the physical consequence. It ships:

- text, JSON, JUnit XML, SARIF 2.1.0 and GitHub-annotation output
- a fingerprint **baseline** so CI fails only on *new* defects
- a conservative **`--fix`** (axes, stray limits, and — opt-in — mesh unit scale) that writes a new file and
  prints a unified diff, and refuses anything that is not a pure attribute-value change
- a **compatibility matrix** for Gazebo, MuJoCo, Isaac Sim and RViz/KDL, so you know what each consumer
  will drop or reinterpret before the conversion does it silently

No ROS installation, no GUI, no network. Python 3.12+.

### Xacro loading

Install the optional `xacro` extra for full in-process xacro expansion. Without it,
`urdfguard` uses a deliberately limited built-in expander for literal `xacro:property`
and `xacro:arg` declarations and simple substitutions; unsupported constructs remain
unexpanded. Such input is marked **degraded**, and every expansion-dependent rule must
report `skipped` rather than `pass`. XML loading disables external entity resolution,
DTD loading, and network access, and rejects documents containing a DOCTYPE.

## Status

Early build. The installable package and CLI scaffold are in place; validation commands remain under
construction. The repository includes:

- `PRD.md` — the product requirements document (source of truth)
- `BUILD_PLAN.md` — the executable order of work, one task at a time
- `.task-progress.json` — the machine-readable task tracker

Build progress is tracked in `.task-progress.json` and ordered by `BUILD_PLAN.md`.

## Usage (target CLI surface; validation features are under construction)

```bash
urdfguard check robot.urdf.xacro --package-path my_robot=~/ws/src/my_robot
urdfguard check robot.urdf --format json,junit,sarif --fail-on error
urdfguard check robot.urdf --baseline .urdfguard-baseline.json
urdfguard fix robot.urdf --fix-report json
urdfguard compat robot.urdf
urdfguard rules list
```

Exit codes: `0` clean, `1` warnings only, `2` at least one error, `3` invocation/input failure, `4` fix
refused.

## License

Not yet chosen — decided at release (M5-T4).
