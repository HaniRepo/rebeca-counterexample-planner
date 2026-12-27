#!/usr/bin/env python3
"""Add a compact, GitHub-safe demo teaser to README without replacing its content."""
from __future__ import annotations
import argparse
from pathlib import Path
import re

START='<!-- MUJOCO_DEMOS_START -->'
END='<!-- MUJOCO_DEMOS_END -->'
SNIPPET=f'''{START}
## Physics demonstrations — Timed Rebeca in MuJoCo

See our **actual counterexample-guided Timed Rebeca planner** select a route and waypoint waits, check `collisionFree` using **RMC 2.15**, then execute the accepted plan with a simulated car in **MuJoCo** (no MPC, no RL).

[![Watch the real MuJoCo simulation: temporary obstacle and waypoint wait](simulations/mujoco/media/temporary.gif)](simulations/mujoco/media/temporary.mp4)

| Timed obstacle: **wait** | Persistent obstacle: **detour** | Scripted discovery: **recheck** |
| :-- | :-- | :-- |
| [▶ Watch MP4](simulations/mujoco/media/temporary.mp4) | [▶ Watch MP4](simulations/mujoco/media/persistent.mp4) | [▶ Watch MP4](simulations/mujoco/media/discovery.mp4) |

**Run the experiments yourself:** [MuJoCo setup, scenarios, RMC commands and evidence](simulations/mujoco/README.md).

*RMC verifies a bounded discrete model; MuJoCo separately measures movement of a simplified physics proxy. The discovery scenario updates the environment **before departure**, not during robot motion.*
{END}'''


def insert(readme:Path, repo_root:Path)->bool:
    media=repo_root/'simulations'/'mujoco'/'media'
    for name in ('temporary','persistent','discovery'):
        for ext in ('mp4','gif'):
            if not (media/f'{name}.{ext}').is_file():
                raise FileNotFoundError(f'{media}/{name}.{ext} missing; publish checked real videos first')
    original=readme.read_text(encoding='utf-8')
    if START in original or END in original:
        if original.count(START)!=1 or original.count(END)!=1:
            raise ValueError('Bad or duplicate existing MuJoCo section markers')
        updated=original[:original.index(START)]+SNIPPET+original[original.index(END)+len(END):]
    else:
        # Insert before the existing scenarios to keep the reader-friendly flow.
        anchors=['## Three demonstration scenarios','## What the researcher can inspect',
                 '## Repository guide','## Three richer research examples']
        match=next((x for x in anchors if x in original),None)
        if not match:
            raise ValueError('Could not find a safe README insertion point; edit manually')
        idx=original.index(match)
        updated=original[:idx].rstrip()+'\n\n'+SNIPPET+'\n\n'+original[idx:]
    if updated==original:
        print('README already up to date; no changes made')
        return False
    readme.write_text(updated,encoding='utf-8')
    print('Updated:',readme)
    return True


def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--repo-root',default=Path(__file__).resolve().parents[2],type=Path)
    args=ap.parse_args(argv)
    root=args.repo_root.resolve()
    try:insert(root/'README.md',root)
    except (ValueError,FileNotFoundError) as exc:ap.exit(2,f'README NOT CHANGED: {exc}\n')
    return 0
if __name__=='__main__':raise SystemExit(main())
