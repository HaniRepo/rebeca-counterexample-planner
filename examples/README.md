**Want actual Timed Rebeca / RMC checks or staged discovery?** Run the three new
[research showcases](SHOWCASES.md), which can optionally invoke RMC and save
actual generated `.rebeca` models and `out.xml` reports.

# Synthetic planning examples (offline)

These are discrete-grid **analytical simulation** inputs, not ROS sensor captures, PyBullet experiments or RMC model-checking evidence. Use them to reproduce a browser animation on any machine with Python 3.10+ and the local package installed.

| File | Grid | Modeled hazards | Expected selected plan | Naive oracle calls | Guided oracle calls |
| --- | --- | --- | --- | ---: | ---: |
| `temporary_hazard.json` | 5×5 | `(2,2)` active ticks `2..4` | `auto_02_wait0` | 5 | 3 |
| `persistent_hazard.json` | 5×5 | `(2,2)` active ticks `2..80` | `auto_02_wait0` | 5 | 3 |
| `two_hazards.json` | 5×5 | `(2,2)` active ticks `2..4`; `(3,1)` active ticks `5..7` | `auto_05_wait0` | 8 | 6 |

Reproduce one example:

```bash
rebeca-sim --input examples/persistent_hazard.json --out results/demo_persistent
xdg-open results/demo_persistent/simulation.html
```

The `--ds` and `--da` flags choose which allowed delay realization is shown in the animation. The planning oracle still checks the full bounded set of allowed delay choices. The direct baseline is plotted for comparison, **not asserted safe**.

To define a new example, copy a JSON file and change `name`, `grid_size`, and the `hazards` records (each has `x`, `y`, `start`, `end`). The current route generator restricts the source to `(0,2)` and goal to `(n-1,2)` and the first move to `(1,2)`; these are intentional restrictions of the audited model. The number of generated candidate routes and waits is bounded by `max_routes` and `max_wait`. See `docs/FORMAL_SCOPE.md` for limits.

**Important:** The obstacles are available to the planner from the beginning of each example. This is a hardware-free synthetic test of spatial–temporal planning, not the staged unknown-obstacle observation/update experiment. When reporting experimental RMC evidence, run `rebeca-plan --rmc ...` separately.
