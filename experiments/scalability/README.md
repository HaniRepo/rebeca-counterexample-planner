# Reproducible scalability experiments: A/B/C

This research experiment folder accompanies the **counterexample-guided spatial–temporal planner with Timed Rebeca**. The parent repository contains the Python planner and RMC integration; this folder adds the experimental comparisons, three bounded input scenarios, and test suite.

**Important distinction:** The tests mitigate redundant compilation and verification work, but they do **not** implement incremental reuse of the internal RMC reached-state graph between distinct model files.

## Experiments

| Study | Approach | What is measured | Scope |
|---|---|---|---|
| **A** (`a_profile.py`) | Naive / exact-candidate exclusion / generalized counterexample cuts | Fresh RMC calls; generation, translation, compilation, exploration, end-to-end wall time | All selected models checked with RMC 2.15 |
| **B** (`b_reuse.py`) | SHA-scoped checked-model cache and revalidated counterexample cuts | Cold vs warm pass, cache hits, fresh RMC calls | Same model/environment/toolchain, **not** cross-model state sharing |
| **C** (`c_symbolic.py`) | Z3 bounded SMT synthesis + independent final RMC check | SMT time, total time, chosen route/waits, final RMC verdict | Encodes bounded discrete collision formulas, **not** native Rebeca parameter synthesis |

## Reproduction on Ubuntu

Dependencies: Python 3, Java, `g++`, `z3` (tested locally with Z3 4.8.12), and an independently installed **RMC 2.15** JAR (not redistributed). From the root of the repository:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
python -m unittest discover -s experiments/scalability/tests -v
export RMC=/absolute/path/to/rmc-2.15.jar
z3 -version
```

### A — Three real RMC repetitions, no caching

```bash
for scenario in temporary persistent strict; do
  python experiments/scalability/a_profile.py \
    --input "experiments/scalability/scenarios/${scenario}.json" \
    --rmc "$RMC" --reps 3 \
    --out "results/scaling_a_${scenario}_r3"
done
```

### B — Cold and warm verification evidence reuse

```bash
python experiments/scalability/b_reuse.py \
  --input experiments/scalability/scenarios/temporary.json \
  --rmc "$RMC" --passes 2 \
  --cache results/scaling_b_temporary/cache \
  --out results/scaling_b_temporary/experiment
```

For a **true cold pass**, `--cache` must point to a fresh, empty directory. Do not copy caches between untrusted hosts; the cache includes generated model sources and toolchain-bound evidence.

### C — Z3 synthesis + one fresh RMC check, three repetitions

```bash
mkdir -p results/scaling_c_repeated
for scenario in temporary persistent strict; do
  for rep in 1 2 3; do
    /usr/bin/time -p \
      -o "results/scaling_c_repeated/${scenario}_${rep}.time" \
      python experiments/scalability/c_symbolic.py \
        --input "experiments/scalability/scenarios/${scenario}.json" \
        --rmc "$RMC" \
        --out "results/scaling_c_repeated/${scenario}_${rep}"
  done
done
```

Every C run intended as verified evidence must say `RMC_VERIFIED_SYMBOLIC_SELECTION`; a SAT answer without RMC is **not** a verification result. A and C should be run on the same machine and exact scenario inputs.

### Export a small public evidence bundle

Once the commands above succeed:

```bash
python experiments/scalability/publish_evidence.py \
  --results-root results \
  --out experiments/scalability/evidence
```

The exporter checks the nine C verdicts and the A run counts/medians, compares selected costs across A and C, then copies only relevant CSV/JSON summaries and one generated Rebeca/SMT model per scenario. The export excludes absolute paths, host information, local caches, compiler logs, RMC JARs, and full reached-state traces. **Review exported files before committing to a public repository.** For an existing `evidence` folder use `--replace` only after inspecting its prior contents.

See [RESULTS.md](RESULTS.md) for user-reported findings; prefer the tool-generated evidence under `evidence/` as the reproducible source of record.

## Scientific limits

- Model: finite routes on a bounded grid, point robot, known discrete hazard occupancy, six delay realizations for the **second movement**, bounded waits before subsequent movements; safety through goal arrival only.
- Running each candidate with RMC does not prove robot hardware or continuous-time safety.
- B demonstrates **exact evidence reuse**, not RMC incremental state-space exploration across different candidates.
- C synthesizes over a separate, bounded mathematical abstraction and uses RMC to confirm the final candidate. It does not prove semantic equivalence for all possible Timed Rebeca programs.
- The three examples are preliminary demonstrations. Scalability claims require broader parameter sweeps, independent replication and reporting failures/limits.
