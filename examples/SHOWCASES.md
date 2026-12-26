# Three hardware-free research showcases

The three demos in this directory demonstrate three **different features** of the
bounded planning engine. None requires Yahboom, ROS 2, or PyBullet.

## Run with Python only (analytical occupancy oracle)

From the repository root, with the Python package installed:

```bash
python -m rebeca_planner.showcases --out results/showcases
xdg-open results/showcases/index.html
```

This produces interactive HTML replays, SVG diagrams, CSV trajectories, and
machine-readable JSON results. No RMC command is executed in this mode. The
results state `ANALYTICAL_ONLY_NOT_RMC`.

## Run the very same examples with actual Timed Rebeca / RMC 2.15

```bash
RMC="$HOME/Research/Formal_Methods/Rebeca/Tools/RMC/rmc-2.15.jar"
python -m rebeca_planner.showcases \
  --out results/showcases_rmc --rmc "$RMC" --timeout 180
xdg-open results/showcases_rmc/index.html
```

The `--rmc` branch **generates a Timed Rebeca model for each checked candidate**, invokes RMC 2.15, validates the XML result, and saves the `.rebeca`, `out.xml`, `translation.log`, `build.log`, and `verification.log` files under each example's `rmc_checked/` (or `rmc_before/` and `rmc_after/`) directory. It compares RMC's selected route against the analytical choice and aborts on disagreement. RMC requires Java and g++ and is not included in this repository.

The repository also commits **two actual, generated Timed Rebeca source models**
for the first showcase:

- [`generated_rebeca/unsafe_direct.rebeca`](generated_rebeca/unsafe_direct.rebeca)
  — the straight route, which is unsafe under the timed-hazard model.
- [`generated_rebeca/safe_detour.rebeca`](generated_rebeca/safe_detour.rebeca)
  — the oracle-selected detour (requires RMC for a tool-verified verdict).
- [`generated_rebeca/collision.property`](generated_rebeca/collision.property)
  — the RMC `collisionFree` assertion.

These are example **model sources**, not evidence that RMC was executed in the
offline-only run. The `--rmc` flag is the mechanism for generating fresh,
independently checked XML reports on the user's own machine.

**Important:** HTML replays always display an analytical trajectory for one
selected delay realization, even in `--rmc` mode. The distinct RMC XML results
are the actual model-checking evidence. This avoids depicting graphical frames
as a proof of actor scheduling or real-world robot safety.

## Showcase 1: Known timed obstacle + optional real RMC

Input: `temporary_hazard.json`. Cell `(2,2)` is occupied during integer ticks
`2..4`. RMC checks collision-free arrival and residence for all modeled delay
choices. The planner learns route-scoped waiting exclusions and chooses a
safe replacement candidate.

Replay: `results/showcases/timed/simulation.html`

## Showcase 2: Moving obstacle as a **known timed-cell schedule**

Input: `moving_timed_obstacle.json`. One illustrative obstruction follows a
preconfigured sequence of occupied cells:

| Tick(s) | Occupied cell |
|---|---|
| 1 | (2,0) |
| 2 | (2,1) |
| 3–4 | (2,2) |
| 5–6 | (2,3) |

All locations and occupancy times are known to the planner **before planning**.
The model does **not** include a free-moving adversarial agent, uncertain
trajectory prediction, or online observation of this motion. It checks safety
relative to exactly these discrete windows. The SVG shows the active occupied
cell changing as you advance time.

Replay: `results/showcases/moving/simulation.html`

## Showcase 3: Scripted discovery, hold, regenerate and replan

Input: `newly_discovered_obstacle.json`.

1. Initial model contains **no hazards** and selects the direct route.
2. The simulator reaches `(1,2)` at logical tick 1.
3. An **external scripted observation**, not a Rebeca sensor message, reveals
   that `(2,2)` is occupied at ticks `2..4`.
4. The simulated robot **holds** while time is frozen; the environment model
   is updated, the model is regenerated, and a candidate is checked again.
5. The graphical replay follows the newly selected safe detour.

Replay: `results/showcases/discovery/staged_replay.html`

In `--rmc` mode, the initially empty and subsequently updated models are
separately checked by real RMC. **The complete hold/observe/restart protocol is
NOT itself verified**; the updated checker model restarts at `(0,2)` and is not
initialized with the full paused actor state at `(1,2)`. The simulation clock
freezes during checking; this is not physical wall-clock behavior.

## Output files

- `index.html` — launch page for the three browser demonstrations.
- `showcase_summary.json` — mode/selection and optional real RMC status.
- `timed/` and `moving/`: `simulation.html`, `simulation.svg`, `simulation.json`, `comparison.csv`, `trajectory.csv`, optionally `rmc_checked/`.
- `discovery/`: `staged_replay.html`, `staged_result.json`, `staged_trajectory.csv`, initial and updated model representations, optionally RMC models/reports under `rmc_before/` and `rmc_after/`.

## Scope and reproducibility

This research model is a point robot on a bounded grid, with integer time,
fixed first move `(0,2)→(1,2)`, nondeterminism on the **second** movement only,
and a finite candidate domain. The theoretical proof assumes adequate timed
occupancy knowledge and correct model checking. It does not cover arbitrary
mid-run replanning, moving-obstacle dynamics beyond explicitly enumerated
occupancy windows, braking distances, or continuous collision safety.

## Inspect the Rebeca source and real RMC statistics side by side

The source-level dashboard is in `examples/formal_evidence/`. It compares the initial no-hazard Rebeca model with the regenerated post-observation model and includes the actual RMC 2.15 `out.xml` evidence, a unified code diff, states/transitions, and a route-specific counterexample-derived exclusion.

```bash
python -m rebeca_planner.formal_evidence --out results/formal_evidence
xdg-open results/formal_evidence/index.html
```

This default mode **reads validated archived RMC evidence**, not a fresh checker invocation. Use `--rmc /path/to/rmc-2.15.jar` to run six new checks and `--compare-rmc` for a fresh naive/guided model-checking benchmark. The moving obstacle case remains a known timed occupancy schedule, not an autonomous moving actor.
