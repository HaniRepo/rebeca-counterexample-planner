# Multi-wait Timed Rebeca extension (experimental)

**Status (26 December 2026):** The old single-wait implementation remains frozen.
This extension passes its Python-level tests but **fresh RMC 2.15 results are required**
before presenting it as a formally validated multi-wait implementation. Earlier RMC
results apply to the single-wait implementation only.

## Motivation

The previous code chose a route `π` and one intentional wait before movement 2.
The extension chooses **independent waits before every movement from 2 onward**:

```text
route:  c0 -> c1 -> c2 -> c3 -> c4
waits:       w2    w3    w4
```

A plan now has `waits=(w2, ..., wn)`, each integer in `[0, W]`. The six
nondeterministic delay pairs remain `ds ∈ {0,1,2}` and `da ∈ {0,1}`, applied
only before move 2. The mathematical timing equations are:

```text
T0 = 0
T1 = 1
Tj = j + (w2 + ... + wj) + ds + da, for j >= 2
```

The generated Timed Rebeca model uses `robot.proceed() after(chosenDa+w2)` for
movement 2 and `self.move(j) after(1+wj)` for subsequent moves. The old
arrival and whole-residence collision monitors are retained unchanged.

### Counterexample-guided pruning

For an RMC **arrival** witness at cell `c_j` against window `[L,U]`, under the
witness delay pair with `δ*=ds*+da*`, the learned exclusion is **route-scoped**:

```text
L - j - δ* <= w2 + ... + wj <= U - j - δ*
```

The implementation stores this prefix-sum cut (not a scalar-wait interval).
It checks the underlying certificate against the generated route, both delays,
movement timestamp, and hazard, then refuses malformed counterexamples.
For **residence** collisions it excludes only the exact full wait vector
(conservative, sound fallback). The proof also permits generalized residence
cuts; this initial code deliberately does not implement that optional optimization.

The planner selects candidates in **exact increasing modeled worst-case arrival
cost order**, `n + sum(waits) + 3`, using lazy best-first enumeration. This is
exact for the bounded domain but may become expensive for long routes, because
the domain size is `sum((W+1)^(n(route)-1))`. A candidate limit ends with
`INCONCLUSIVE_CANDIDATE_LIMIT`, never `NO_SAFE_PLAN`.

## Strict-expressiveness example from the theoretical supplement

A route with four moves and timed hazards in `c1:[5,6]` and `c3:[4,6]`
(see `examples/multiwait_strict_gain.json`):

- Old single-wait domain `(w,0,0)`, `w=0..4`: **no safe plan**.
- New multi-wait domain: `(w2,w3,w4)=(0,4,0)` is safe under **all six** delay pairs.
- `T2 = 2+ds+da`, `T3 = 7+ds+da`, `T4 = 8+ds+da`.
- This route's candidate domain grows from **5 to 125** wait assignments.

The analytical results are reproducible without RMC:

```bash
rebeca-multiwait --input examples/multiwait_strict_gain.json \
   --out results/multiwait_oracle --oracle-only
xdg-open results/multiwait_oracle/selected_route.svg
```

**IMPORTANT:** `--oracle-only` uses Python mathematics; it is **not RMC evidence**.
The output includes `selected_multiwait.rebeca`, `candidate_events.csv`,
`trajectory.csv`, `result.json`, a graphic, and a fail-closed `manifest.json`.

Run the complete planner **with real RMC** installed on your ThinkPad:

```bash
RMC=~/Research/Formal_Methods/Rebeca/Tools/RMC/rmc-2.15.jar
rebeca-multiwait --input examples/multiwait_strict_gain.json \
   --out results/multiwait_rmc --rmc "$RMC" --timeout 180
```

First validate fresh RMC model/parse consistency on seven small cases:

```bash
python scripts/validate_multiwait_rmc.py \
  --rmc "$RMC" --out results/multiwait_regression --timeout 180
```

Expect the exact string `RMC_MULTIWAIT_SMOKE_PASSED` only after all seven
real RMC verdicts agree with the analytical oracle. A timeout, mismatch,
missing JAR or parser error fails closed. Inspect `manifest.json` and per-case
`out.xml`, `candidate.rebeca`, `translation.log`, `build.log`.

## What the proof and code still *do not* cover

The correctness proof is conditional on the Timed Rebeca scheduling and checker
correspondence assumptions. The domain remains finite single-point-robot
navigation, with a fixed set of obstacle occupancy windows during one planner
invocation. The code **does not** introduce nondeterministic delays before
all moves, an arbitrary checkpoint/restart state, dynamic sensor observation
actors, ROS control, physical braking, continuous-space collision, or any
safety guarantee after goal arrival. The terminal self-loop remains a safety
checking abstraction, not a liveness or time-divergence proof.

The code-level source generated in this extension is **new** and must receive
its own RMC runs. None of the archived single-wait state/transition numbers
should be attributed to multi-wait experiments.

## Files

- `src/rebeca_planner/multiwait.py`: wait vector, timestamps, collision oracle,
  generated Rebeca code, XML report parser, certified prefix cuts, optimal search.
- `src/rebeca_planner/multiwait_cli.py`: safe CLI and local SVG/CSV evidence.
- `scripts/validate_multiwait_rmc.py`: fresh seven-model RMC regression.
- `tests/test_multiwait.py`: exhaustive small-domain verification of timing,
  safe-pruning and original single-wait compatibility.
- `examples/generated_rebeca/multiwait_*.rebeca`: source snapshots for review.

Proof document: **`NFM2027_MultiWait_Proof(1).pdf`** is an independent theoretical
supplement and should remain separate from this code repository until author
attribution and manuscript decisions are settled.
