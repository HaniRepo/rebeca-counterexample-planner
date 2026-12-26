# Local interactive Timed Rebeca verification dashboard

This **native Ubuntu application** extends the existing bounded multi-wait planner. It lets collaborators create their own timed obstacles, edit the wait before **each waypoint**, inspect every successive **generated `.rebeca` model**, run an individual model through **RMC 2.15**, and compare its reached-state/transition statistics across stages. It runs **locally**, not on a hosted website, and needs no Yahboom/ROS 2 hardware.

![Four generated model revisions in local dashboard](assets/interactive_dashboard_preview.gif)

[Full-size dashboard screenshot](assets/interactive_dashboard_preview.png)

## Install on Ubuntu

```bash
sudo apt install python3-tk
cd ~/Research/Formal_Methods/Rebeca/rebeca-counterexample-planner
source .venv/bin/activate
python -m pip install -e .
python -m unittest discover -s tests -v
```

Launch with real RMC available (RMC and Java/g++ should already be installed on the ThinkPad):

```bash
RMC="$HOME/Research/Formal_Methods/Rebeca/Tools/RMC/rmc-2.15.jar"
python -m rebeca_planner.dashboard --rmc "$RMC"
```

To explore without RMC:

```bash
python -m rebeca_planner.dashboard
```

Or generate all three preconfigured timelines, with **no GUI**, Java or RMC (the output is source code and analytical predictions, not verification):

```bash
python -m rebeca_planner.dashboard --export-only --out results/interactive_dashboard
```

## Quick guided tour (stage by stage)

1. Select **A · Multi-wait**. On the left, click **Next model →**.
2. The initial empty environment has a direct four-move candidate. Step 1 adds a timed obstacle at `(1,2)` active during `[5,6]`. Step 2 adds an obstacle at `(3,2)` during `[4,6]`. The mathematical collision oracle marks the direct zero-wait model unsafe.
3. Step 3 sets `w₂,w₃,w₄ = 0,4,0`. The generated Timed Rebeca source now contains `if (step == 2) { self.move(3) after(5); }`, showing the extra wait before the **third** movement. Click **Changes from previous** to see the source-code diff.
4. Click **Verify THIS stage with RMC** and inspect the new `out.xml`, `collisionFree` verdict, reached states, transitions, and wall time in the statistics table. The GUI remains responsive during checking. The software marks a timeout, invalid XML, bad witness, or error as **INCONCLUSIVE**, not safe.
5. Use the **tick slider** and `ds/da` selectors to replay any one modeled delay realization. **Analytical SAFE/UNSAFE** always examines all six delay pairs, not just the pictured one.
6. Select **B · Moving timed cells** to add time-indexed obstacle locations one by one. This is a scripted, *known occupancy schedule*, **not** a moving-obstacle Rebeca actor.
7. Select **C · Discovery and repair**. The first model has no observed hazard. The next model adds the hazard at `(2,2)` active during `[2,80]`. Its direct candidate becomes unsafe; later stages try waiting and rerouting. The observation is injected externally. The regenerated verification model restarts at the original initial state.

## Create your own scenario

- Enter **Grid** 5..10, **Routes** 1..30 and **Max wait** 0..12, then click **New custom grid**. The current geometric environment assumes start `(0,2)`, fixed first move `(1,2)` and goal `(N-1,2)`.
- To **observe/add** a new obstacle, enter its `x`, `y`, `From`, and `To` (inclusive integer logical ticks), then click **+ Observe/add obstacle**. Add up to 50 records. The generated `ObstacleField` collision guard changes in the new stage.
- To edit waiting, type the comma-separated waits before moves 2..n, e.g. `0, 4, 0` for a 4-movement route, then click **Record waits**. Route changes regenerate the vector with the proper length. Each wait is an integer 0..Max wait.
- Each change creates a **new model snapshot**. Navigate older stages and create a new branch by editing an earlier stage.
- To analyze **one exact candidate**, click **Verify THIS stage with RMC**. The RMC JAR path is shown at the top and can be edited. No actual RMC result is asserted until RMC has completed and the counterexample has been parsed.
- **Guided search (analytical)** walks the planner over candidates, records proposed prefix-sum cuts, and builds new source snapshots. This is labeled **ORACLE ONLY**, not RMC certification.
- **Guided search (RMC)** performs the bounded guided search using your actual RMC executable, showing each **checked** candidate as a new stage. Set the candidate and RMC-call limits first. If the limit or a tool error occurs, the search is **INCONCLUSIVE**, not `NO SAFE PLAN`.
- Click **Save stages / CSV / Rebeca / SVG** to export all models, source diffs, reproducible grid snapshots, counterexamples and the per-stage statistics table.

## Files generated locally

Under `results/interactive_dashboard/<scenario>/`:

```text
statistics.csv
scenario.json
collision.property
stage_000/
  candidate.rebeca
  changes_from_previous.diff
  map.svg
  stage.json
stage_001/
  ...
  fresh_rmc/                 # only after clicking Verify THIS stage
    candidate.rebeca
    collision.property
    out.xml
    translation.log
    build.log
    verification.log
    evidence.json
...
guided_search/                # only after running the guided search
  check_000_.../              # actual RMC models if RMC was selected
  search_summary.json
```

`statistics.csv` records **RMC state and transition counts only from actual RMC runs**. `NOT_CHECKED` means no RMC evidence exists. `ORACLE_ONLY_NOT_RMC` is a Python prediction and has null RMC state counts. The folder `results/` is Git-ignored by default; only the **small static image/GIF preview** belongs in your GitHub README.

## Precision and scope

- Python regenerates a model on each stage: Timed Rebeca **does not modify its own source while running**.
- The current model is a point robot on a bounded grid with time-indexed hazards. Sensor/actuator delays are nondeterministic **only before the second movement**; later movements have deterministic `after(1+w_j)` intervals.
- The single-wait version remains available unchanged. Multi-wait is a separate extension. The formal theorem is conditional on the explicit scheduling semantics; running this dashboard does not itself prove the extension's RMC correspondence.
- The `collisionFree` safety property checks arrival and prior-cell occupancy until **goal arrival**; it does not prove goal parking, continuous-space physics, arbitrarily many actor interleavings, actual obstacle perception, or robot safe stopping.
- Do not interpret one displayed `ds/da` animation as a universal guarantee. A `satisfied` result is restricted to the generated Timed Rebeca model and the checked property.

## Final usability update: explainable verification (December 2026)

The local dashboard now opens the generated `.rebeca` source at a **readable 12-point
monospace font**, with **A− / A+** controls in the right-hand panel (10–20 pt).
The change affects all four source/evidence tabs and is purely presentational.

### Why did a candidate fail and what did the planner learn?

Select any `Guided candidate` stage and open **Why this step?**. The explanation
identifies the exact model change (new hazard, spatial route, or temporal wait),
its candidate cost, the RMC verdict (or explicitly `ANALYTICAL/ORACLE ONLY`),
the checked counterexample cell, delay witness, hazard window, and the certified
prefix-sum cut (or conservative exact-wait fallback). For searches, the view also
reports the number of skipped candidates recorded before that check and the
aggregate check/prune counts. Rejected *models* are not crashed physical robots.

The **Counterexample / learned cut** tab continues to show machine-readable
raw evidence, including source SHA-256. The **Changes from previous** tab shows
the exact generated `.rebeca` source-code difference.

### Why does the path appear to pass through an obstacle?

The map uses **red = obstacle active now**, **dashed pale gray = known obstacle
inactive now**, and **blue = proposed path**. The replay bar now explicitly says
`WAITING at (x,y): w3=2; enter cell (...) at tick 5 (2 tick(s) remaining)`
when a waypoint-dependent wait is scheduled. Below that, the **entry timeline**
shows movement indices and logical ticks (e.g. `c0@0 · c1@1 · c2@2 · c3@5`).

Use the `ds` and `da` selectors to inspect another single delay realization.
These replay messages are **not a formal safety verdict**. Only a conclusive
RMC `satisfied` verdict for the selected generated model establishes its
modeled collision-safety property.

### Extended multi-wait regression

Check the Python installation and the new local explanation tests:

```bash
source .venv/bin/activate
python -m unittest discover -s tests -v
python scripts/validate_multiwait_extended.py --out results/multiwait_extended
```

The analytical audit exhaustively checks small multi-wait candidate domains,
all six modeled delay pairs, interval/tick collision agreement, pruning
soundness, and guided-versus-naive minimum cost. A successful **offline** run
prints `OFFLINE_MULTIWAIT_AUDIT_PASSED_NOT_RMC` and does *not* claim RMC validation.

For **fresh real RMC** validation (13 cases, including late waypoint waits,
residence hazards, initial-cell hazards, and goal arrival), use your local JAR:

```bash
RMC="$HOME/Research/Formal_Methods/Rebeca/Tools/RMC/rmc-2.15.jar"
python scripts/validate_multiwait_extended.py \
  --out results/multiwait_extended_rmc \
  --rmc "$RMC" --timeout 180
```

Only `RMC_MULTIWAIT_EXTENDED_PASSED` demonstrates agreement in those **actual
RMC runs**. The script writes per-model checker outputs and
`validation_summary.json`; if a run times out, fails to compile, lacks an XML
certificate, or contradicts the mathematical oracle, it exits nonzero and keeps
an `INCONCLUSIVE_OR_FAILED` summary. Neither this test matrix nor the GUI claims
physical collision freedom, liveness, arbitrary restart-state correctness, or
full correctness of RMC itself.

![Larger Rebeca code and explicit waiting status in the updated native dashboard](assets/dashboard_readable_code.png)
