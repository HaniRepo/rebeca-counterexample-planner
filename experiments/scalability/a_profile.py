#!/usr/bin/env python3
"""A: repeat a fair RMC baseline with per-candidate compilation/exploration timings."""
from __future__ import annotations
import argparse
import csv
import json
from pathlib import Path
import statistics
import time
from rebeca_planner import multiwait as mw, rmc
from common import load_world, save_json, digest_file, profile_rmc, machine_info

PHASES=('generation_s','translation_s','compilation_s','exploration_s')

def run(input_file:Path,out:Path,jar:Path|None,reps:int,timeout:int,limit:int,analytical_only:bool):
    case,paths,max_wait=load_world(input_file)
    out.mkdir(parents=True,exist_ok=True)
    prop=out/'collision.property';prop.write_text(rmc.PROPERTY,encoding='utf-8')
    if not analytical_only and (jar is None or not jar.is_file()):
        raise FileNotFoundError('Provide a real --rmc JAR')
    rows=[]; summary=[]
    mode='ANALYTICAL_ONLY_NOT_RMC' if analytical_only else 'REAL_RMC_2_15'
    for rep in range(1,reps+1):
        for strategy in ('naive','exact','guided'):
            folder=out/f'rep_{rep:02d}'/strategy
            folder.mkdir(parents=True,exist_ok=True)
            observed=[]
            def verifier(p):
                if analytical_only:
                    t=time.perf_counter()
                    d=mw.oracle_verifier(p,case)
                    d.update(seconds=time.perf_counter()-t, states=None, transitions=None)
                    ph={k:None for k in PHASES}
                else:
                    d=profile_rmc(p,case,jar,prop,folder/p.id,timeout)
                    ph={k:d[k] for k in PHASES}
                observed.append({'rep':rep,'strategy':strategy,'candidate':p.id,
                                 'rmc_result':d['rmc_result'],
                                 'states':d.get('states'),'transitions':d.get('transitions'),
                                 'total_s':d['seconds'],**ph})
                return d
            t=time.perf_counter()
            result=mw.solve_guided(case,paths,max_wait,verifier,limit,strategy)
            elapsed=time.perf_counter()-t
            result['events']=result['events'][:1000] # Limit persisted size, never actual search.
            save_json(folder/'result.json',result)
            rows.extend(observed)
            summary.append({'rep':rep,'strategy':strategy, 'status':result['status'],
                            'checks':result['checks'],'pruned':result['pruned'],
                            'states_sum':result['states_sum'],
                            'transitions_sum':result['transitions_sum'],
                            'wall_s':elapsed,
                            'selected':result['selected']['id'] if result['selected'] else '',
                            'selected_cost':result['selected']['worst_case_goal_tick'] if result['selected'] else None,
                            **{k:sum(r[k] for r in observed if r[k] is not None) if not analytical_only else None
                               for k in PHASES}})
    # Fairness gate: conclusive methods must find same optimum cost for each replicate.
    for rep in range(1,reps+1):
        items=[x for x in summary if x['rep']==rep]
        if len(set((x['status'],x['selected_cost']) for x in items))>1:
            raise AssertionError('Strategy outcomes differ: inspect data before any claim')
    with (out/'per_candidate.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=['rep','strategy','candidate','rmc_result','states',
                      'transitions','total_s',*PHASES]);writer.writeheader();writer.writerows(rows)
    with (out/'per_run.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(summary[0]));writer.writeheader();writer.writerows(summary)
    grouped={s:{'median_checks':statistics.median(x['checks'] for x in summary if x['strategy']==s),
                'median_wall_s':statistics.median(x['wall_s'] for x in summary if x['strategy']==s),
                'median_compilation_s':statistics.median(x['compilation_s'] for x in summary if x['strategy']==s)
                  if not analytical_only else None,
                'median_exploration_s':statistics.median(x['exploration_s'] for x in summary if x['strategy']==s)
                  if not analytical_only else None}
             for s in ('naive','exact','guided')}
    report={'mode':mode,'input_sha256':digest_file(input_file),
            'rmc_jar_sha256':digest_file(jar) if jar and not analytical_only else None,
            'machine':machine_info(),'repetitions':reps,'number_routes':len(paths),'max_wait':max_wait,
            'candidate_domain_size':sum((max_wait+1)**(len(p)-2) for p in paths),
            'summary':grouped,'runs':summary,
            'claim':'Wall-clock evidence only in REAL_RMC_2_15 mode; no cross-candidate state sharing'}
    save_json(out/'summary.json',report)
    print(json.dumps({'mode':mode,'summary':grouped},indent=2))
    return report

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--input',required=True,type=Path);p.add_argument('--out',required=True,type=Path)
    p.add_argument('--rmc',type=Path);p.add_argument('--reps',type=int,default=3)
    p.add_argument('--timeout',type=int,default=180);p.add_argument('--limit',type=int,default=10000)
    p.add_argument('--analytical-only',action='store_true')
    a=p.parse_args()
    if a.reps<1 or a.limit<1: p.error('reps/limit must be positive')
    run(a.input,a.out,a.rmc,a.reps,a.timeout,a.limit,a.analytical_only)
