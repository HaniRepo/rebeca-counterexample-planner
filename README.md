# Counterexample-guided spatial–temporal planning with Timed Rebeca

**Research software · bounded formal model · self-contained synthetic examples · no robot/hardware code.**

This repository packages the audited algorithmic core of a counterexample-guided planner into importable Python modules. A candidate is a finite grid route plus an integer wait. Python generates a Timed Rebeca safety model, invokes RMC 2.15, validates the XML result, and derives **route-scoped waiting-time exclusions** from collision counterexamples. A conclusive `satisfied` verdict is required before reporting a verified candidate.

## Watch the planner in a browser (no hardware, no RMC)

![Animated demonstration: unsafe straight route vs safe detour](docs/assets/demo_animation.gif)

Run the **offline analytical simulation** using only Python 3.10+ (or run `bash scripts/run_demo.sh` after installation):

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
rebeca-sim --input examples/persistent_hazard.json --out results/demo
xdg-open results/demo/simulation.html
```

In the browser you can **Play / Pause**, scrub through discrete time, and switch between the original straight-line route and the planner-selected safe route. Timed obstacle cells change color as their occupancy windows start/end. The script generates:

- `simulation.html` — offline interactive animated grid, no server or JavaScript libraries needed;
- `simulation.svg` — reproducible static graphic;
- `simulation.json` — complete inputs, traces, learned cuts, candidate choices;
- `trajectory.csv` — tick-by-tick position and collision status;
- `comparison.csv` — naive vs counterexample-guided *analytical* evaluation counts.

Try other environments using `examples/temporary_hazard.json` or `examples/two_hazards.json`. See [the example inputs and expected results](examples/README.md). To change obstacle locations and windows, edit a copy of the JSON; no ROS 2 or physics engine is required. `--ds 1 --da 0` sets the delay realization shown in the replay (the analytical planner still considers **all** modeled delay choices).

**Scientific scope:** This is a deterministic replay of a point-grid, integer-time model with an analytical oracle, **not an RMC run**, a PyBullet physics simulation, or a robot-safety certificate. Obstacles are supplied to this example **before** planning; sensor discovery, physical motion and reactive stop/replan are separate experiments. For actual RMC validation use `rebeca-plan --rmc ...` as explained below. The simulation's `naive` and `guided` figures count analytical oracle evaluations, **not RMC model-checker executions**.

## Three richer research examples — timed, moving, and discovered obstacles

The basic browser demo above uses **Python's analytical collision oracle** and
never calls RMC. The project also includes a three-scenario showcase that can
**optionally perform real RMC model checking**, saving the generated `.rebeca`
models and their `out.xml` verdicts.

```bash
# Hardware-free animations (no RMC, Java, or ROS needed)
python -m rebeca_planner.showcases --out results/showcases
xdg-open results/showcases/index.html

# Same examples with real Timed Rebeca model checking on Ubuntu
RMC="$HOME/Research/Formal_Methods/Rebeca/Tools/RMC/rmc-2.15.jar"
python -m rebeca_planner.showcases --out results/showcases_rmc --rmc "$RMC"
xdg-open results/showcases_rmc/index.html
```

- **Known timed hazard:** fixed cell occupied during ticks 2–4; RMC can check
  the candidate model and report counterexamples.
- **Moving timed hazard:** a synthetic obstruction travels through successive
  *preknown* timed cells; animation shows its changing location.
- **Discovered hazard:** a scripted observation at tick 1 causes hold, model
  regeneration, and replanning. The two candidate models may be individually
  verified with RMC; **the end-to-end reactive protocol is not verified**.

See [full instructions and limitations](examples/SHOWCASES.md). An animated
browser trajectory is never by itself an RMC certificate.

| Timed moving obstruction (tick 3) | Newly discovered obstruction (updated model) |
| --- | --- |
| ![Preknown moving timed hazard](docs/assets/showcase_moving.svg) | ![Updated model after scripted obstacle discovery](docs/assets/showcase_discovery.svg) |

These are actual static snapshots from the Python visualizer, not RMC or robot screenshots.

The repository also includes [an unsafe and a safe generated Timed Rebeca
model](examples/generated_rebeca/) and the RMC safety property so visitors
can inspect the formal actor models directly, even before installing RMC.

## What the repository contains

```text
src/rebeca_planner/
  model.py       # immutable plan/hazard records, timed model generation,
                 # oracle, trace parsing, learned cuts, candidate search
  grid.py        # bounded loop-free A*-ordered route enumeration
  rmc.py         # compile/check RMC models; collisionFree assertion
  cli.py         # JSON-driven model checker interface
  simulation.py  # Hardware-free interactive browser replay and CSV results
  showcases.py   # Three synthetic examples, optionally checked using real RMC
configs/format_example.json
examples/*.json
docs/assets/demo_animation.gif
specs/           # reserved for future non-robot case study extensions
scripts/        # small research audit utilities
tests/          # offline regression tests
docs/FORMAL_SCOPE.md
```

The core is not a generic Timed Rebeca front-end, a ROS node, a simulator, or a code generator for arbitrary autonomous systems. See [formal scope](docs/FORMAL_SCOPE.md) for precise modeling assumptions.

## Installation (Ubuntu, Python 3.10+)

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
python -m unittest discover -s tests -v
```

RMC runs also need **Java**, **g++**, and a local **RMC 2.15** JAR, which is **not redistributed** here.

## Minimal invocation

`configs/format_example.json` is an intentionally empty, non-case-study input schema. Make a separate input JSON that lists all the modeled timed hazards (integers x,y,start,end), then run:

```bash
rebeca-plan --input my_environment.json --out results/verified_run \
   --rmc /absolute/path/to/rmc-2.15.jar --timeout 180
```

For *software-only* smoke testing without RMC:

```bash
rebeca-plan --input configs/format_example.json \
   --out results/oracle_test --oracle-only
```

This prints `ORACLE_ONLY_NOT_RMC`, **not** a verification certificate.

## API

```python
from rebeca_planner import Hazard, Case, Candidate, make_candidates
from rebeca_planner import generate_model, parse_report, learned_cut, run_strategy

case = Case('model_id', 5, (Hazard(2, 2, 2, 4),))
paths, pool = make_candidates(n=5, k_paths=12, max_wait=4)
# Pass the case, a candidate and the generated Timed Rebeca model
# to the RMC backend; see `src/rebeca_planner/cli.py`.
```

The small API example is **not** included as a case-study experiment.

## Verification evidence and theoretical material

The main function bodies in `model.py` are extracted without semantic edits from the validated Day 10 implementation. The RMC command runner and route enumerator likewise derive from the audited Day 7/12 code. Archived RMC experiment outputs and the full theorem proofs are packaged **separately**; this code-only repository is intentionally clean for sharing.

To reproduce a fresh model-checking result, invoke RMC on your own machine. Tests in GitHub CI only check Python-level consistency; they cannot establish Timed Rebeca/ROS correctness.

## Future study adapters

Place case studies in a separate repository initially, or add later as `case_studies/yahboom/`, `case_studies/drone/`, `case_studies/simulation/` after their assumptions and experimental methods are reviewed. Keep their calibration files and measurement logs out of the generic core.

## Publication, attribution, licensing

Before publishing publicly, add author/affiliation information, a citation file and **an explicit license chosen by the authors**. This package deliberately does not choose a license or claim endorsement by other collaborators. Review model-checker distribution terms separately. See `LICENSE_TO_CHOOSE.md`.
