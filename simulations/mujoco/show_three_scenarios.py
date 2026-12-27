#!/usr/bin/env python3
"""Run three RMC-checked physics demos locally and create a browser gallery.

This never commits to Git; RMC evidence is required by default. The HTML gallery
embeds GIFs/MP4s rendered from *MuJoCo integrated states*, not a prerecorded path.
"""
from __future__ import annotations

import argparse
import html
import json
from pathlib import Path
import subprocess
import sys

ORDER = ('temporary', 'persistent', 'discovery')
DESCRIPTIONS = {
    'temporary': ('1 / Timed obstacle', 'Rebeca rejects unsafe timing and selects a safe waypoint wait.'),
    'persistent': ('2 / Persistent obstacle', 'Rebeca rejects the direct path and accepts a spatial detour.'),
    'discovery': ('3 / Predeparture discovery', 'A scripted observation updates Rebeca before departure; a newly checked plan is executed.'),
}


def make_gallery(root: Path, records: list[dict]) -> Path:
    parts = []
    for r in records:
        name = r['scenario']
        title, desc = DESCRIPTIONS[name]
        if r.get('error'):
            parts.append('<article class="card failed"><h2>'+html.escape(title)+'</h2><p>'+html.escape(r['error'])+'</p></article>')
            continue
        result = r['result']
        verified = result.get('formal_checker_mode') == 'RMC' and result.get('formal_model_verified') is True
        badge = 'RMC-VERIFIED DISCRETE PLAN' if verified else 'ANALYTICAL ONLY — NOT RMC-VERIFIED'
        physics = result.get('physics', {})
        physical_pass = physics.get('physics_experiment_pass')
        media = ''
        mp4 = root / name / 'physics' / 'mujoco_motion.mp4'
        gif = root / name / 'physics' / 'mujoco_motion.gif'
        if mp4.is_file():
            media = f'<video controls muted loop playsinline preload="metadata" poster="{html.escape(name)}/physics/mujoco_motion.png"><source src="{html.escape(name)}/physics/mujoco_motion.mp4" type="video/mp4"></video>'
        if gif.is_file():
            media += f'<a class="giflink" href="{html.escape(name)}/physics/mujoco_motion.gif">Open animated GIF (works without an MP4 player)</a>'
            if not mp4.is_file():
                media = f'<img src="{html.escape(name)}/physics/mujoco_motion.gif" alt="MuJoCo physics trace for {html.escape(name)}" />' + media
        data = (f"<b>Route:</b> {len(result['selected_path'])-1} moves  &nbsp; "
                f"<b>Waits:</b> {html.escape(str(result['selected_waits']))}<br>"
                f"<b>RMC checks:</b> {html.escape(str(result.get('rmc_checks')))} &nbsp; "
                f"<b>Skipped candidates:</b> {html.escape(str(result.get('certified_pruned_candidates')))}<br>"
                f"<b>MuJoCo physics pass:</b> {html.escape(str(physical_pass))} &nbsp; "
                f"<b>Max waypoint error:</b> {html.escape(str(physics.get('max_waypoint_error_at_nominal_ticks_m')))} m")
        parts.append(f'''<article class="card"><div class="head"><h2>{html.escape(title)}</h2><span class="tag">{badge}</span></div>
          <p>{html.escape(desc)}</p><div class="media">{media}</div><p class="stats">{data}</p>
          <div class="links"><a href="{html.escape(name)}/experiment_manifest.json">Experiment manifest</a>
          <a href="{html.escape(name)}/rebeca_evidence/selected_multiwait.rebeca">Accepted Rebeca model</a>
          <a href="{html.escape(name)}/physics/physics_trajectory.csv">Physics trajectory CSV</a></div></article>''')
    source = f'''<!doctype html><html lang="en"><head><meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>Timed Rebeca / MuJoCo — three local experiments</title><style>
:root{{color-scheme:dark; font-family:system-ui,-apple-system,Segoe UI,sans-serif}}
body{{margin:0;background:#101827;color:#e8eff9}}main{{max-width:1450px;margin:auto;padding:32px}}
h1{{font-size:clamp(28px,4vw,47px);margin:8px 0}}.sub{{color:#a7b9d1;max-width:920px;line-height:1.55}}
.cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,410px),1fr));gap:18px;margin-top:27px}}
.card{{background:#1b273b;border:1px solid #35435b;border-radius:17px;padding:20px;min-width:0}}
.head{{display:flex;flex-direction:column;gap:8px}}h2{{margin:0;font-size:21px}}.tag{{font-size:11px;letter-spacing:.07em;color:#8ce7c7;font-weight:700}}
.card p{{color:#b6c6d9;line-height:1.5}}.media{{background:#08111f;border-radius:10px;overflow:hidden}}
video,img{{display:block;width:100%;height:auto;min-height:180px}}.stats{{font-size:13px;line-height:1.8!important}}
a{{color:#8ed4ff}}.links{{display:flex;flex-wrap:wrap;gap:12px;font-size:13px}}
.giflink{{display:block;padding:8px 10px;background:#172b44;font-size:12px}}.failed{{border-color:#b15b5b}}
.footer{{margin-top:24px;color:#a7b9d1;font-size:13px;line-height:1.6}}
</style></head><body><main><h1>Timed Rebeca → RMC → MuJoCo</h1>
<p class="sub">Three reproducible local experiments, from counterexample-guided model checking to simulated car movement. Click ▶ on each video. Recorded animations use <b>actual MuJoCo state traces</b>; the 3D model is a stylized holonomic proxy, not a Yahboom digital twin.</p>
<section class="cards">{''.join(parts)}</section>
<p class="footer">RMC verifies only the bounded discrete point-robot model. MuJoCo reports separately measured execution, geometric footprint overlap and waypoint error. The discovery example observes its hazard before departure; no in-motion stop-and-resume protocol is formally verified.</p>
</main></body></html>'''
    index = root / 'index.html'
    index.write_text(source, encoding='utf-8')
    return index


def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--rmc',type=Path,help='Real RMC 2.15 JAR (required unless --oracle-only)')
    ap.add_argument('--oracle-only',action='store_true',help='Never claim RMC verification')
    ap.add_argument('--out',type=Path,required=True,help='New empty output directory')
    ap.add_argument('--timeout',type=int,default=180)
    ap.add_argument('--only',nargs='+',choices=ORDER,default=list(ORDER))
    args=ap.parse_args(argv)
    if args.oracle_only and args.rmc: ap.error('Use --rmc OR --oracle-only, not both')
    if not args.oracle_only and not args.rmc: ap.error('Supply --rmc for real verification, or explicitly --oracle-only')
    if args.rmc and not args.rmc.is_file(): ap.error('RMC JAR not found')
    out=args.out.expanduser().resolve()
    if out.exists() and any(out.iterdir()): ap.error('Choose an empty/new --out directory; evidence must not be overwritten')
    out.mkdir(parents=True,exist_ok=True)
    records=[]
    for name in args.only:
        cmd=[sys.executable,str(Path(__file__).with_name('run_demo.py')),
            '--scenario',name,'--out',str(out/name),'--timeout',str(args.timeout)]
        cmd+=['--oracle-only'] if args.oracle_only else ['--rmc',str(args.rmc)]
        print(f'\n=== {name.upper()} / RMC → MUJOCO ===',flush=True)
        run=subprocess.run(cmd,check=False)
        if run.returncode != 0:
            records.append({'scenario':name,'error':f'Execution exited with code {run.returncode}; inspect {name}/run_status.json'})
            print('Stopped after failed scenario; no false success claim.',file=sys.stderr)
            break
        manifest=out/name/'experiment_manifest.json'
        if not manifest.is_file():
            records.append({'scenario':name,'error':'Experiment manifest is missing'})
            break
        records.append({'scenario':name,'result':json.loads(manifest.read_text())})
    index=make_gallery(out,records)
    print('\nVISUAL GALLERY:',index,flush=True)
    print('OPEN WITH: firefox '+str(index),flush=True)
    return 0 if len(records)==len(args.only) and all('error' not in x for x in records) else 2


if __name__=='__main__': raise SystemExit(main())
