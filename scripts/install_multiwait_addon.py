#!/usr/bin/env python3
"""Idempotently register the experimental multi-wait command in an existing repo.

Does not overwrite the user's current README or pyproject.toml; only appends a
small README section and inserts one console-script entry if they are missing.
"""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
ENTRY='rebeca-multiwait = "rebeca_planner.multiwait_cli:main"'
MARKER='## Experimental multi-wait extension (per-waypoint waiting)'
TEXT='''\n\n## Experimental multi-wait extension (per-waypoint waiting)

The original, audited single-wait algorithm remains unchanged. The optional
multi-wait planner chooses a nonnegative integer wait before each movement
from the second onward. It implements model generation, cumulative timestamps,
RMC XML witness validation, certified prefix-sum cuts, and exact cost ordering.

See [multi-wait instructions](docs/MULTIWAIT.md) and run:

```bash
rebeca-multiwait --input examples/multiwait_strict_gain.json \\
  --out results/multiwait_oracle --oracle-only
xdg-open results/multiwait_oracle/selected_route.svg
```

This offline result is analytical, **not an RMC certificate**. Run the new
RMC regression script on a machine with RMC 2.15 before presenting new
formal-verification results.

![Multi-wait comparison](docs/assets/multiwait_demo.gif)
'''


def main():
    p=ROOT/'pyproject.toml'
    data=p.read_text(encoding='utf-8')
    if ENTRY not in data:
        if '[project.scripts]' not in data:
            data+='\n[project.scripts]\n'+ENTRY+'\n'
        else:
            i=data.index('[project.scripts]')+len('[project.scripts]')
            data=data[:i]+'\n'+ENTRY+data[i:]
        p.write_text(data,encoding='utf-8')
        print('Registered rebeca-multiwait in pyproject.toml')
    else:
        print('rebeca-multiwait entry already present')
    readme=ROOT/'README.md'
    text=readme.read_text(encoding='utf-8')
    if MARKER not in text:
        readme.write_text(text.rstrip()+TEXT,encoding='utf-8')
        print('Appended a multi-wait section to README.md')
    else:
        print('README.md already documents multi-wait')
    print('Multi-wait add-on installation complete (no core source overwritten)')


if __name__=='__main__':
    main()
