# Verification and command reference

This page collects the longer setup and reproducibility commands intentionally omitted from the main README.

## Installation and prerequisites

Python 3.10+ and `python3-tk` are needed for the local dashboard. Java, `g++`, and a separate **RMC 2.15 JAR** are required for real model-checking. The repository does not redistribute RMC or control a physical robot.

```bash
sudo apt install python3-tk
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip setuptools wheel
python -m pip install -e .
python -m unittest discover -s tests -v
```

If you are already in your virtual environment, you can skip re-creating it.

Set the RMC path using your own installation:

```bash
RMC="$HOME/Research/Formal_Methods/Rebeca/Tools/RMC/rmc-2.15.jar"
test -f "$RMC" && echo "RMC JAR found"
```

## Local GUI, with or without RMC

```bash
rebeca-dashboard
rebeca-dashboard --rmc "$RMC"
```

In the window, **Next model** navigates the recorded model evolution. It does *not* initiate search. Use **Guided search (analytical)** for exploratory mathematical checking, **Guided search (RMC)** for actual candidate model checking, and **Verify THIS stage with RMC** for one selected model. The replay shows one delay realization selected with `ds`, `da` controls; the modeled safety question considers all six delay-pair realizations.

## No-hardware graphical examples

```bash
rebeca-sim --input examples/persistent_hazard.json --out results/demo
xdg-open results/demo/simulation.html

python -m rebeca_planner.showcases --out results/showcases
xdg-open results/showcases/index.html
```

The browser examples use Python's analytical oracle by default. For the three showcases with RMC checks:

```bash
python -m rebeca_planner.showcases --out results/showcases_rmc --rmc "$RMC"
xdg-open results/showcases_rmc/index.html
```

Known timed, scripted moving-timed, and scripted discovered obstacles are all supported as reproducible examples. The moving hazard has a **known schedule**; the discovered obstacle is **revealed externally** to Python. Neither is an autonomous Timed Rebeca obstacle/perception actor.

## Generic command-line planner

`configs/format_example.json` describes the input schema. Create an input with timed hazards as integer `x`, `y`, `start`, `end` records. For an actual checker invocation:

```bash
rebeca-plan --input my_environment.json --out results/verified_run \
  --rmc "$RMC" --timeout 180
```

For testing the logic without RMC:

```bash
rebeca-plan --input configs/format_example.json \
  --out results/oracle_test --oracle-only
```

An oracle-only result is **not** a formal certificate.

## Multi-wait extension

The single-wait planner remains available. The optional multi-wait planner selects bounded integer waits `w2, ..., wn` before individual movements, computes cumulative timestamps, and learns route-scoped prefix-sum constraints from validated counterexamples.

```bash
rebeca-multiwait --input examples/multiwait_strict_gain.json \
  --out results/multiwait_oracle --oracle-only
xdg-open results/multiwait_oracle/selected_route.svg

rebeca-multiwait --input examples/multiwait_strict_gain.json \
  --out results/multiwait_rmc --rmc "$RMC" --timeout 180
```

Additional details: [Multi-wait extension](MULTIWAIT.md).

## Formal source evidence and reports

The repository includes four matching archived `.rebeca` model/XML pairs from a prior **single-wait** RMC 2.15 run. Open the source comparison locally:

```bash
python -m rebeca_planner.formal_evidence --out results/formal_evidence
xdg-open results/formal_evidence/index.html
```

Repeat the formal-evidence benchmark with RMC:

```bash
python -m rebeca_planner.formal_evidence --rmc "$RMC" \
  --out results/formal_evidence_live --timeout 180
```

For the optional measured RMC naive-vs-guided comparison add `--compare-rmc`. **Do not combine analytical-oracle evaluation counts with RMC checker-call counts** in reported speedup claims.

Archived sources and reproducibility notes: [Evidence archive](../examples/formal_evidence/README.md).

## Regression and evidence classification

```bash
python -m unittest discover -s tests -v
python scripts/validate_multiwait_extended.py --out results/multiwait_extended
python scripts/validate_multiwait_extended.py --rmc "$RMC" \
  --out results/multiwait_extended_rmc --timeout 180
```

The analytical check should report `OFFLINE_MULTIWAIT_AUDIT_PASSED_NOT_RMC`; a conclusive fresh 13-model RMC regression should report `RMC_MULTIWAIT_EXTENDED_PASSED`. These are **expected success markers**, not claims about tests that have not yet been run on your machine.

Any missing verdict, XML parse discrepancy, tool error, or timeout must be classified as **INCONCLUSIVE**, not safe or no-solution. A single `assertion failed` is evidence that the checked candidate is unsafe under the model, not that any physical robot hit an obstacle.

## Files and repo organization

- `src/rebeca_planner/model.py`: audited single-wait candidate model and analytical checker.
- `src/rebeca_planner/multiwait.py`: per-waypoint wait-vector extension.
- `src/rebeca_planner/dashboard.py`: local GUI and model-stage viewer.
- `src/rebeca_planner/simulation.py`: standalone HTML grid replay.
- `examples/`: JSON inputs and selected generated model examples.
- `docs/assets/`: small static previews for GitHub.
- `results/`: local generated Rebeca source, diffs, SVG, CSV and actual RMC logs (Git-ignored).

**Mathematical scope:** bounded grid routes, integer-time obstacles and discrete point occupancy through goal arrival. Nondeterministic sensor and actuator delays are applied only before the second movement. The result is not a PyBullet physics simulation, ROS 2 integration, time-divergence proof or physical safety guarantee. Consult [Formal scope](FORMAL_SCOPE.md).
