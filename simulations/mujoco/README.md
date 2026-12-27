# Physics experiments — Timed Rebeca → RMC → MuJoCo

This folder runs the **same counterexample-guided multi-wait planner** used in the main repository. The Python planner generates candidate Timed Rebeca models, checks them using **RMC 2.15**, learns from counterexamples, and selects a safe route and waypoint waits. A small waypoint follower then executes the selected plan in MuJoCo, recording a real simulated trajectory.

**No MPC or reinforcement learning.** The physics scene is a stylized **3-DOF planar proxy with decorative wheels**, *not* a calibrated Yahboom digital twin. The RMC result concerns the bounded, point-grid model; continuous-space behavior and the simulated footprint are evaluated separately.

## Watch the published demonstrations

Once the authors have run and published the three experiments, the recorded animations and MP4s appear in [`media/`](media/). The demo thumbnails in the root README link directly to the MP4s. These videos are **generated from MuJoCo simulation states**, not from a prerecorded analytical plan.

| Scenario | What the actual run demonstrates | Video |
| --- | --- | --- |
| Temporary timed obstacle | RMC rejects the unsafe schedule; the simulator executes a route with waypoint waits | [MP4](media/temporary.mp4) · [GIF](media/temporary.gif) |
| Persistent obstacle | RMC rejects the direct path; the simulated car executes the verified detour | [MP4](media/persistent.mp4) · [GIF](media/persistent.gif) |
| Scripted pre-departure discovery | Hazard is inserted at tick zero; Python regenerates the Rebeca model, RMC rechecks, and the car starts on the new plan | [MP4](media/discovery.mp4) · [GIF](media/discovery.gif) |

**Limitation:** The discovery example does **not** prove autonomous, in-motion perception/stop/restart. Obstacle discovery is scripted *before departure*. The continuous physics proxy and physical Yahboom robot are not covered by the discrete-model safety theorem.

## Reproduce the three real RMC + MuJoCo runs (Ubuntu)

From the **repository root** with Python 3.10+ and the project installed:

```bash
source .venv/bin/activate
python -m pip install -e .
python -m pip install mujoco pillow
sudo apt install ffmpeg      # MP4 encoder

RMC="$HOME/Research/Formal_Methods/Rebeca/Tools/RMC/rmc-2.15.jar"
python simulations/mujoco/show_three_scenarios.py \
  --rmc "$RMC" \
  --out results/mujoco_three_scenarios_01

firefox results/mujoco_three_scenarios_01/index.html
```

Each experiment creates its **own new directory**, including checked `.rebeca` models, XML verdicts, a source hash, `physics_trajectory.csv`, `experiment_manifest.json`, GIF, PNG and MP4. Never label an analytical-only run as RMC verified. The command stops on any failed scenario and does not invent a successful video.

To inspect the actual **3D MuJoCo window** for one example (in addition to the 2D recording derived from physics state):

```bash
python simulations/mujoco/run_demo.py \
  --scenario temporary --rmc "$RMC" --viewer \
  --out results/temporary_live_viewer_01
```

The 3D window shows a stylized planar robot. The recorded GIF/MP4 uses a clearer top-down drawing constructed from the *same MuJoCo x/y/yaw trace*.

If you only want a software-level diagnostic without RMC, use `--oracle-only`. Those results are visibly marked **NOT RMC VERIFIED**. They must **not** be published as formal-verification results.

## Publish actual recordings into the Git repository

First, inspect the gallery and the three per-scenario manifests. Then run:

```bash
python simulations/mujoco/publish_media.py \
  --results results/mujoco_three_scenarios_01
python simulations/mujoco/update_main_readme.py
```

The publisher requires **all three scenarios** to have successful real-RMC and MuJoCo records and validates each selected Rebeca source against its recorded SHA-256. It copies their actual GIFs, PNGs, MP4s, accepted model sources, XML reports and compact manifests into `media/`. The README updater runs **only after these files exist**, preventing broken links and unverified example claims.

If the original gallery was run in the prior standalone prototype, point `--results` to that folder instead:

```bash
python simulations/mujoco/publish_media.py \
  --results ../NFM2027_MuJoCo_Local_Prototype/results/three_scenarios_01
```

A quick check and publication:

```bash
python -m unittest discover -s simulations/mujoco/tests -v
git status --short
git diff -- README.md
git add README.md simulations/mujoco
git commit -m "Publish RMC-checked MuJoCo simulation demos"
git push
```

If `media/*.mp4` exceeds GitHub's ordinary file-size limit, publish videos through GitHub Releases instead and link to release assets; do not force oversized binaries into Git history.

## Research interpretation

- **RMC** confirms `collisionFree` within the modeled routes, bounded time and delay assumptions. The result is model-relative.
- **Counterexample-guided planner** learns unsafe constraints and changes waiting time or route; the existing planner is imported unchanged.
- **MuJoCo** integrates the actual motion of the *simplified simulator proxy* and reports waypoint errors, simulated timing and approximate geometric overlaps.
- **Obstacle discovery** occurs via an injected, pre-departure update, not a sensor-validated live reactive protocol.

No Yahboom hardware, ROS 2 node, MPC, or RL is part of this demonstration.
