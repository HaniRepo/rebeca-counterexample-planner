# Dashboard readability + explanations + extended regression

This is an incremental **patch**, not a new planner. It retains all previous
standalone source, model generation, and RMC verification routines.

## Installation on Ubuntu

```bash
cd "$HOME/Research/Formal_Methods/Rebeca"
unzip -o "$HOME/Downloads/NFM2027_Dashboard_Final_Usability_and_Validation.zip"
cd rebeca-counterexample-planner
source .venv/bin/activate
python -m unittest discover -s tests -v
```

The dashboard executable remains unchanged:

```bash
RMC="$HOME/Research/Formal_Methods/Rebeca/Tools/RMC/rmc-2.15.jar"
rebeca-dashboard --rmc "$RMC"
```

If `rebeca-dashboard` is not registered, run:
`python -m rebeca_planner.dashboard --rmc "$RMC"`.

## Changes

* Rebeca source font is 12 pt by default, with A− / A+ font controls.
* `Why this step?` panel distinguishes RMC-certified counterexamples/cuts from
  analytical suggestions, and explains route changes, waits and obstacle updates.
* Grid differentiates active/inactive hazards, and the tick label shows
  intentional waiting and exact movement-entry timestamps.
* RMC search time is now displayed in each stage's statistics row.
* Extended offline and fresh-RMC regression script is included.

No new source files are committed by extraction; inspect/test/commit on your
machine when ready. Generated results stay in the Git-ignored `results/` folder.
