# Bounded symbolic plan synthesis: formal correspondence claim

This research note is limited to the **trajectory abstraction in the existing multi-wait proof**, not full actor semantics.

## Domain

Fix a finite set of loop-free routes \(\Pi\), an integer wait limit \(W\), hazard field \(E\), and delay set \(D=\{0,1,2\}\times\{0,1\}\). For a route \(\pi=(c_0,\ldots,c_n)\), choose \(\boldsymbol w=(w_2,\ldots,w_n)\in\{0,\ldots,W\}^{n-1}\).

Define \(T_0=0\), \(T_1=1\) and for \(j\ge 2\),

\[
T_j(\boldsymbol w,d)=j+\sum_{k=2}^j w_k+d_s+d_a.
\]

For any hazard \(h=(c_h,L_h,U_h)\) with inclusive discrete occupancy and each step \(1\le j\le n\), the SMT formula asserts:

- if \(c_j=c_h\), **no arrival collision**: \(T_j<L_h\lor T_j>U_h\);
- if \(c_{j-1}=c_h\), **no residence collision**: \(T_{j-1}>U_h\lor T_j\le L_h\), because residence occupies integer times in \([T_{j-1},T_j)\).

This is conjoined for all \(d\in D\) and made conditional on the selected route. The solver enforces one selected route and integer wait bounds, minimizing \(n+\sum_{j=2}^{n}w_j+\max D_s+\max D_a\), i.e. \(n+\sum w_j+3\).

## Lemma (abstract exactness)

**Subject to the arrival/residence collision semantics and timestamp equation above**, the generated SMT formula is satisfiable iff there exists a collision-free plan in the finite candidate domain. Every satisfying assignment decodes to an abstract-safe plan, and a globally optimal SMT assignment minimizes the specified worst-case goal tick.

**Argument.** For fixed \((\pi,\boldsymbol w,d)\), the trajectory equation determines each arrival and residence interval. The above two Boolean clauses are exactly the negation of its respective collision conditions; their conjunction is true iff the execution contains no modeled collision through goal arrival. Conjunction over \(d\in D\) gives safety for all admitted delay realizations. Route guards and wait bounds encode precisely the finite candidate domain. SMT integer optimization thus minimizes cost over the abstract-safe set. QED.

## Relationship to RMC

The symbolic formula alone **does not prove** that every generated Timed Rebeca model is semantically equivalent to that abstraction. This requires the documented scheduling correspondence, validated counterexample parsing, and ultimately a formal compiler/model correspondence argument. The `c_symbolic.py` prototype therefore **always generates the chosen Timed Rebeca source and requires a fresh RMC satisfied result** before labeling a selection verified.

Our 625 SMT-versus-Python comparisons are a regression audit for this abstract formula, **not an equivalence proof for asynchronous Rebeca actors**.

## Limitations

- Only one bounded nondeterministic sensor/actuator delay pair before the second movement; later moves deterministic given waits.
- Point robot and integer-time hazard intervals; one fixed environment and a finite fixed set of paths.
- Safety through final goal arrival, not after-goal parking, deadline properties, liveness or arbitrary paused-state resumption.
- Multi-robot protocols, unrestricted delays, continuous collisions, and arbitrary actor programs are outside the encoding.
- This is not a native parameter synthesis extension to RMC and does not share RMC's state space between different models.
