# Counterexample-guided spatial–temporal planning with Timed Rebeca

**A reproducible, hardware-free research prototype for verified route and waypoint-wait selection.**

Choose a route and a vector of integer waiting times; generate a **Timed Rebeca** model; check the `collisionFree` assertion with **RMC 2.15**; and, when RMC finds a collision, use its counterexample to rule out other provably unsafe candidates. The original single-wait algorithm is retained alongside the experimental **multi-wait** extension.

> **What is verified?** Collision safety through goal arrival in a *bounded, discrete-time, point-robot model* under the documented delay assumptions. This is not a guarantee of physical robot safety. An offline analytical simulation is not an RMC verification result.

## See the planner in action

![Interactive Timed Rebeca dashboard showing generated source and a grid replay](docs/assets/dashboard_readable_code.png)

The **local desktop dashboard** lets you add timed obstacles, edit per-waypoint waits, inspect the **generated `.rebeca` code and changes from the previous model**, replay robot movement, and run RMC on individual candidates. No Yahboom robot, ROS 2, web server, or cloud account is needed.

### Quick start — Ubuntu

```bash
# From the repository directory
sudo apt install python3-tk        # one-time GUI dependency
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
python -m unittest discover -s tests -v

# Explore the dashboard without RMC (analytical predictions only)
rebeca-dashboard
```

To check the generated models with real **RMC 2.15** (requires Java, g++ and your own RMC JAR):

```bash
RMC="$HOME/Research/Formal_Methods/Rebeca/Tools/RMC/rmc-2.15.jar"
rebeca-dashboard --rmc "$RMC"
```

**Inside the dashboard:** select a scenario → click **Next model →** to inspect saved model revisions → click **Guided search (RMC)** to generate and check candidate plans → select a candidate stage → open **Why this step?**, **Changes from previous**, or **Counterexample / learned cut**. **Play** only replays the selected candidate; it does not search for a different path.

[**Full dashboard walkthrough →**](docs/INTERACTIVE_DASHBOARD.md)

### Windows

The planner can also be installed on Windows using two approaches:

- **Native Windows (experimental):** Run the Python planner, graphical simulations, and interactive dashboard. Native Windows compatibility has not yet been fully validated.
- **Windows + WSL2 (recommended):** Use Ubuntu through Windows Subsystem for Linux to run the complete Timed Rebeca / RMC verification workflow.

For installation commands, prerequisites, and troubleshooting, see the **[Windows Installation Guide](docs/INSTALL_WINDOWS.md)**.

<!-- MUJOCO_DEMOS_START -->
## Physics demonstrations — Timed Rebeca in MuJoCo

See our **actual counterexample-guided Timed Rebeca planner** select a route and waypoint waits, check `collisionFree` using **RMC 2.15**, then execute the accepted plan with a simulated car in **MuJoCo**.

[![Watch the real MuJoCo simulation: temporary obstacle and waypoint wait](simulations/mujoco/media/temporary.gif)](simulations/mujoco/media/temporary.mp4)

| Timed obstacle: **wait** | Persistent obstacle: **detour** | Scripted discovery: **recheck** |
| :-- | :-- | :-- |
| [▶ Watch MP4](simulations/mujoco/media/temporary.mp4) | [▶ Watch MP4](simulations/mujoco/media/persistent.mp4) | [▶ Watch MP4](simulations/mujoco/media/discovery.mp4) |

**Run the experiments yourself:** [MuJoCo setup, scenarios, RMC commands and evidence](simulations/mujoco/README.md).

*RMC verifies a bounded discrete model; MuJoCo separately measures movement of a simplified physics proxy. The discovery scenario updates the environment **before departure**, not during robot motion.*
<!-- MUJOCO_DEMOS_END -->

## Three demonstration scenarios

| A · Timed hazards and multiple waits | B · Preknown moving timed hazard | C · Obstacle discovery and repair |
|:---:|:---:|:---:|
| ![Multi-wait scenario](docs/assets/multiwait_demo.png) | ![Moving timed obstacle](docs/assets/showcase_moving.svg) | ![Discovered obstacle](docs/assets/showcase_discovery.svg) |
| Two timed hazards show why waiting at a later waypoint can be essential. | Different cells are occupied at successive known time intervals. | A scripted observation adds a previously unknown hazard; the model is regenerated and candidates are rechecked. |

**Example A:** the single-wait subdomain has no safe schedule on the specified route, but the multi-wait vector **`(0, 4, 0)`** is safe in the analytical model. For the generated Timed Rebeca code, changing `w₃` from 0 to 4 changes `after(1)` to **`after(5)`** before movement 3.


**Example B — Moving obstacle:** A simulated obstacle moves between different grid cells at predefined time intervals. Each occupied cell is represented as a timed hazard in the Rebeca model. The planner checks whether the robot's route could intersect the moving obstacle under the modeled sensor and actuator delays. If RMC finds a collision, the planner rejects the unsafe candidate and searches for a safer route or waiting schedule.

Unlike Example C, the obstacle's movement schedule is **known before planning**; this example demonstrates temporal collision avoidance, not runtime obstacle discovery.


**Example C:** a failed `collisionFree` assertion means **an unsafe candidate was rejected**, not that a physical robot crashed. A later model can be accepted with either a **temporal repair** (extra waiting) or a **spatial repair** (detour).

[**Scenario walkthroughs, example inputs, and expected behavior →**](docs/SCENARIOS_AND_RESULTS.md)

## What the researcher can inspect

![Animation of an unsafe route and a safe detour](docs/assets/demo_animation.gif)

| View or artifact | What it shows |
|---|---|
| **Grid replay** | Active obstacles (red), inactive known obstacles (dashed gray), route, robot position, and explicit **WAITING** status |
| **Model source / diff** | Full generated Timed Rebeca actor model and exact changes after a hazard, route, or wait update |
| **Why this step?** | Candidate cost, counterexample, learned prefix-sum cut, and why another candidate was attempted |
| **RMC statistics** | `satisfied` / `assertion failed` / `NOT CHECKED`, reached states, transitions, and verification time |
| **Local export** | Per-stage `.rebeca`, source diffs, SVG maps, scenario JSON, RMC XML/logs, and statistics CSV |

A verdict of **`satisfied`** means RMC found no violation of the checked property in that generated model. **`assertion failed`** identifies a counterexample and can lead to a learned constraint. Results from the analytical oracle are separately labeled **`ORACLE ONLY`** and never counted as RMC checks.

### Reproduce a graphical simulation without RMC

```bash
rebeca-sim --input examples/persistent_hazard.json --out results/demo
xdg-open results/demo/simulation.html
```

This produces an interactive local browser replay, `simulation.svg`, `simulation.json`, `trajectory.csv`, and `comparison.csv`. The README animation is just a preview; the actual dashboard and model-checking tools run on your computer.

## Repository guide

| Topic | Documentation |
|---|---|
| Desktop controls, custom grids, obstacle updates, exports | [Interactive dashboard](docs/INTERACTIVE_DASHBOARD.md) |
| Scenario A/B/C, temporal vs spatial repair, statistics | [Scenarios and results](docs/SCENARIOS_AND_RESULTS.md) |
| RMC installation, CLI, regression checks, reproducibility | [Verification and command reference](docs/VERIFICATION_GUIDE.md) |
| Multi-wait equations and algorithms | [Multi-wait extension](docs/MULTIWAIT.md) |
| Precise mathematical and modeling limits | [Formal scope](docs/FORMAL_SCOPE.md) |
| Archived model/XML source evidence | [Formal evidence](examples/formal_evidence/README.md) |

**For formal-methods researchers:** examine the [generated unsafe/safe Rebeca examples](examples/generated_rebeca/), the `collisionFree` property, and the [archived RMC evidence](examples/formal_evidence/). Fresh model-checking results require running RMC locally.

## Scope and future applications

The present implementation assumes a bounded family of grid routes, a point robot, integer-time obstacle occupancy, and six combinations of sensor/actuator delay **for the second movement only**. In the multi-wait extension, waits before movements 2 through *n* are independent bounded integers. Moving obstacles use **predefined occupancy schedules**; discovery is currently injected by an external simulator. Model regeneration is performed by Python—**the Rebeca language is not self-modifying**.

Yahboom, ROS 2, physical motion, arbitrary paused-state restoration, and future drone case studies are intentionally **outside this generic core**. The multi-wait proof is conditional on the specified scheduling semantics, and new RMC validation should be reported separately from the audited single-wait baseline.

**Attribution and reuse:** before inviting public reuse, confirm collaborator attribution, add a citation file and choose an explicit software license (see [licensing note](LICENSE_TO_CHOOSE.md)). RMC is an external tool and is not redistributed here.
