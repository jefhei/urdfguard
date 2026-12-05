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

## Status

Early build. The repository currently contains the specification and the build plan; there is no
installable package yet.

- `PRD.md` — the product requirements document (source of truth)
- `BUILD_PLAN.md` — the executable order of work, one task at a time
- `.task-progress.json` — the machine-readable task tracker

The first task is **M1-T1** (package scaffold, Typer CLI, exit-code map).

## Usage (target shape, not yet implemented)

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
