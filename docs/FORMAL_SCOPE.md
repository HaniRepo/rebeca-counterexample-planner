# Formally supported domain

- Finite 5–10 square grids, route prefix `(0,2)->(1,2)` and goal `(n-1,2)`.
- Finite, loop-free, cardinal candidate paths, up to 30 enumerated routes; 0–12 wait ticks (configurable).
- One point robot and **one delayed command (second movement)**.
- Sensor delay `ds={0,1,2}` and actuator delay `da={0,1}`; later movement intervals are exactly one tick.
- Discrete integer-time obstacle occupancy, including arrival and in-cell residence before the next movement. Goal arrival is terminal; no post-goal parking guarantee.
- Static *known modeled* hazards, each with a predefined integer time window. Arbitrary lengths of the hazard list supported by the generator; search speed and feasibility are not guaranteed.
- Collision-free verification is RMC `satisfied` on `collisionFree` assertion for each candidate model, not an end-to-end ROS/hardware guarantee.
- `parse_report()` checks arrival or residence counterexamples; `learned_cut()` generates route-scoped interval cuts for certified arrivals and exact-wait exclusions for residence violations.
- `run_strategy()` restricts pruning to identical route IDs and checks proposed cuts against an independent analytical oracle within the enumerated domain.
- Plan cost = number of moves + wait + worst-case delay bound. Optimality is **only within the enumerated candidate domain**, conditional on complete/conclusive verification and sound pruning.

## Explicit non-goals

No claim of arbitrary-state resumptions, multiple repeated asynchronous delays, wall-clock verification latency, correct physical braking, real sensor completeness, continuous-time safety, toolchain verification, or scalability to all paths in an arbitrary environment. The generated model includes instantaneous terminal stutter, suitable for the existing safety check but **not** a liveness proof.

## Extending to new case studies

Add a *separate* adapter that maps observations to `Case` and controller output to `Candidate` paths; independently validate the physical/state correspondence. To model different robots or more general actor scheduling, replace/extend the backend and reprove timing equivalence rather than claiming the original theorem transfers automatically.
