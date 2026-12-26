"""Run the multi-wait planner. --oracle-only is NOT RMC verification."""
from __future__ import annotations

import argparse
import csv
import difflib
import hashlib
import json
from pathlib import Path
import sys
import time

from . import grid, model as old, rmc, multiwait as mw
from .cli import load_configuration


def _save_json(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, indent=2, sort_keys=True)+'\n', encoding='utf-8')


def svg_route(case, path, waits, tick, ds=0, da=0) -> str:
    """One static grid snapshot for GitHub and local examination."""
    cell=68; p=34; n=case.n; width=n*cell+2*p
    route=mw.MultiWaitCandidate('display',tuple(waits),tuple(path))
    position=path[0]
    for i in range(1,len(path)):
        if mw.time_at_step(route,i,ds,da)<=tick:
            position=path[i]
    hazard_cells={(h.x,h.y) for h in case.hazards if h.start<=tick<=h.end}
    s=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{width+38}" viewBox="0 0 {width} {width+38}">',
       '<rect width="100%" height="100%" fill="#f8fafc"/>',
       f'<text x="{p}" y="22" font-family="sans-serif" font-size="14" fill="#334155">tick {tick} · waits {list(waits)} · ds={ds} da={da}</text>']
    def xy(c):
        x,y=c
        return p+x*cell+cell/2, p+y*cell+cell/2
    for y in range(n):
        for x in range(n):
            fill='#fda4af' if (x,y) in hazard_cells else '#ffffff'
            s.append(f'<rect x="{p+x*cell}" y="{p+y*cell}" width="{cell}" height="{cell}" fill="{fill}" stroke="#cbd5e1"/>')
    for a,b in zip(path[:-1],path[1:]):
        ax,ay=xy(a); bx,by=xy(b)
        s.append(f'<path d="M {ax},{ay} L {bx},{by}" stroke="#0284c7" stroke-width="6" fill="none" opacity=".55"/>')
    for c,label,col in ((path[0],'S','#22c55e'),(path[-1],'G','#8b5cf6'),(position,'●','#0369a1')):
        x,y=xy(c)
        s.append(f'<circle cx="{x}" cy="{y}" r="19" fill="{col}"/>')
        s.append(f'<text x="{x}" y="{y+5}" font-size="14" text-anchor="middle" fill="white" font-family="sans-serif" font-weight="bold">{label}</text>')
    s.append('</svg>')
    return '\n'.join(s)+'\n'


def run(input_file:Path,out:Path,jar:Path|None,timeout:int,oracle_only:bool,
        candidate_limit:int,strategy:str='guided',compare_scalar:bool=True)->dict:
    case,k,max_wait=load_configuration(input_file)
    paths=grid.k_shortest_prefix_paths(case.n,k)
    out.mkdir(parents=True,exist_ok=True)
    manifest={'status':'HALTED_UNVERIFIED',
              'mode':'ORACLE_ONLY_NOT_RMC' if oracle_only else 'RMC',
              'input_sha256':hashlib.sha256(input_file.read_bytes()).hexdigest(),
              'max_wait_per_step':max_wait,'max_routes':len(paths),
              'candidate_domain_size':sum((max_wait+1)**(len(p)-2) for p in paths),
              'claim':'Bounded point-grid, model-relative safety only; not a robot controller'}
    _save_json(out/'manifest.json',manifest)
    (out/'collision.property').write_text(rmc.PROPERTY,encoding='utf-8')
    if not oracle_only and (jar is None or not jar.is_file()):
        raise FileNotFoundError('Provide an existing RMC 2.15 jar with --rmc')
    checked_models=out/'checked_models';checked_models.mkdir(exist_ok=True)

    def verify(plan:mw.MultiWaitCandidate)->dict:
        source=mw.generate_model(plan,case)
        if oracle_only:
            result=mw.oracle_verifier(plan,case)
            result.update(states=None,transitions=None,seconds=0.0,report=None)
        else:
            start=time.perf_counter()
            report=rmc.verify_one(jar,source,out/'collision.property',checked_models/plan.id,timeout)
            result=mw.parse_report(report,plan,case)
            result['seconds']=round(time.perf_counter()-start,5)
        return result
    try:
        output=mw.solve_guided(case,paths,max_wait,verify,candidate_limit,strategy)
        if not oracle_only and output['status']=='SAFE_PLAN_SELECTED':
            manifest['status']='RMC_VERIFIED_PLAN'
        elif oracle_only:
            manifest['status']='ORACLE_ONLY_NOT_RMC'
        else:
            manifest['status']=output['status']
        selected=output['selected']
        if selected:
            route=selected['route']; waits=tuple(selected['waits'])
            path=next(p for i,p in enumerate(paths) if ('direct' if i==0 else f'auto_{i:02d}')==route)
            candidate=mw.MultiWaitCandidate(route,waits,tuple(path))
            (out/'selected_multiwait.rebeca').write_text(mw.generate_model(candidate,case),encoding='utf-8')
            (out/'selected_route.svg').write_text(svg_route(case,path,waits,tick=min(3,candidate.worst_case_goal_tick)),encoding='utf-8')
            with (out/'trajectory.csv').open('w',newline='',encoding='utf-8') as f:
                writer=csv.writer(f);writer.writerow(('tick','ds','da','step','x','y'))
                for ds in mw.DS:
                    for da in mw.DA:
                        for step,(x,y) in enumerate(path):
                            writer.writerow((mw.time_at_step(candidate,step,ds,da),ds,da,step,x,y))
        if compare_scalar:
            # This baseline uses the SAME route domain but restricts w3..wn=0.
            # It is an analytical comparison, not another RMC run.
            scalar_plans=(old.Candidate('direct' if i==0 else f'auto_{i:02d}',w,tuple(path))
                          for i,path in enumerate(paths) for w in range(max_wait+1))
            scalar_safe=[p for p in scalar_plans if not old.analytical_unsafe(p,case)]
            scalar_best=min(scalar_safe,key=lambda p:(p.worst_case_goal_tick,p.steps,p.route,p.wait)) if scalar_safe else None
            output['scalar_baseline_analytical_only']={
                'status':'SAFE' if scalar_best else 'NO_SAFE_PLAN_IN_SINGLE_WAIT_DOMAIN',
                'selected':scalar_best.label() if scalar_best else None,
                'candidate_domain_size':len(paths)*(max_wait+1)}
            if selected and scalar_best:
                baseline_model=old.generate_model(scalar_best,case)
                (out/'single_wait_reference.rebeca').write_text(baseline_model,encoding='utf-8')
                (out/'multiwait_vs_singlewait.diff').write_text(''.join(difflib.unified_diff(
                    baseline_model.splitlines(keepends=True),
                    (out/'selected_multiwait.rebeca').read_text(encoding='utf-8').splitlines(keepends=True),
                    fromfile='single_wait.rebeca',tofile='multi_wait.rebeca')),encoding='utf-8')
        output.update(name=case.name,hazards=[h.as_dict() for h in case.hazards],mode=manifest['mode'])
        _save_json(out/'result.json',output)
        with (out/'candidate_events.csv').open('w',newline='',encoding='utf-8') as f:
            writer=csv.writer(f);writer.writerow(('candidate','waits','decision','cost','verdict','states','transitions','seconds'))
            for e in output['events']:
                writer.writerow((e['candidate'],','.join(map(str,e['waits'])),e['decision'],
                                 e.get('cost'),e.get('rmc_result'),e.get('states'),e.get('transitions'),e.get('seconds')))
        _save_json(out/'manifest.json',manifest)
        return output
    except Exception as exc:
        manifest['status']='HALTED_ON_ERROR';manifest['error']=str(exc)
        _save_json(out/'manifest.json',manifest)
        raise


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--input',required=True,type=Path)
    p.add_argument('--out',required=True,type=Path)
    p.add_argument('--rmc',type=Path,help='Path to installed RMC 2.15 JAR')
    p.add_argument('--timeout',type=int,default=180)
    p.add_argument('--oracle-only',action='store_true',help='Analytical testing only, NOT formal RMC evidence')
    p.add_argument('--strategy',choices=['guided','exact','naive'],default='guided')
    p.add_argument('--candidate-limit',type=int,default=10000)
    args=p.parse_args(argv)
    if not 10<=args.timeout<=3600:
        p.error('timeout must be 10..3600 seconds')
    try:
        out=run(args.input.expanduser().resolve(),args.out.expanduser().resolve(),
                args.rmc.expanduser().resolve() if args.rmc else None,
                args.timeout,args.oracle_only,args.candidate_limit,args.strategy)
    except Exception as exc:
        print('MULTIWAIT_HALTED_UNVERIFIED:',str(exc),file=sys.stderr)
        return 2
    print(json.dumps({key:out.get(key) for key in ('mode','status','selected','checks','pruned',
                                                'total_domain_size','scalar_baseline_analytical_only')},indent=2))
    return 0 if out['status']=='SAFE_PLAN_SELECTED' else 1

if __name__=='__main__':
    raise SystemExit(main())
