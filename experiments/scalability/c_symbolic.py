#!/usr/bin/env python3
"""C: bounded SMT optimization of route/waits, with an independent FINAL RMC check.

This encodes the *discrete trajectory/collision abstraction*, NOT actor semantics
or incremental RMC state-space reuse. A SAT model is only an abstract candidate
until a fresh Timed Rebeca model is checked by RMC.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import time
from rebeca_planner import multiwait as mw, rmc
from common import load_world, save_json, digest_bytes, digest_file, profile_rmc, machine_info


def smt_add(*x):
    if len(x)==0: return '0'
    if len(x)==1: return str(x[0])
    return '(+ ' + ' '.join(map(str,x)) + ')'


def texpr(step:int,delta:int) -> str:
    if step==0:return '0'
    if step==1:return '1'
    return smt_add(step,*(f'w_{j}' for j in range(2,step+1)),delta)


def render_smt(case,paths,max_wait):
    """Equivalent exact bounded arrival/residence constraints for all delay pairs."""
    max_steps=max(len(path)-1 for path in paths)
    terms=['(set-logic QF_LIA)','(set-option :produce-models true)',
           '(set-option :opt.priority lex)', '(declare-fun route () Int)',
           f'(assert (and (>= route 0) (< route {len(paths)})))']
    for j in range(2,max_steps+1):
        terms.extend((f'(declare-fun w_{j} () Int)',
                      f'(assert (and (>= w_{j} 0) (<= w_{j} {max_wait})))'))
    for idx,path in enumerate(paths):
        n=len(path)-1;clauses=[]
        for j in range(n+1,max_steps+1):
            clauses.append(f'(= w_{j} 0)')
        for ds in mw.DS:
            for da in mw.DA:
                delta=ds+da
                for step in range(1,n+1):
                    # No collisions at goal AFTER arrival: only arrival is checked.
                    now=texpr(step,delta);prev=texpr(step-1,delta)
                    x,y=path[step];px,py=path[step-1]
                    for h in case.hazards:
                        if (h.x,h.y)==(x,y):
                            # Not(L <= now <= U)
                            clauses.append(f'(or (< {now} {h.start}) (> {now} {h.end}))')
                        if (h.x,h.y)==(px,py):
                            # Not([prev, now) intersects [L,U]); safe at every integer tick.
                            clauses.append(f'(or (> {prev} {h.end}) (<= {now} {h.start}))')
        terms.append(f'(assert (=> (= route {idx}) (and {" ".join(clauses) if clauses else "true"})))')
    cost_terms=[]
    for path in paths:
        n=len(path)-1
        cost_terms.append(smt_add(n+3,*(f'w_{j}' for j in range(2,n+1))))
    cost=cost_terms[-1]
    for idx in reversed(range(len(paths)-1)):
        cost=f'(ite (= route {idx}) {cost_terms[idx]} {cost})'
    terms.append(f'(define-fun cost () Int {cost})')
    terms.append('(minimize cost)')
    terms.append('(minimize route)')
    for j in range(2,max_steps+1):terms.append(f'(minimize w_{j})')
    terms.append('(check-sat)')
    terms.append('(get-value (route cost '+ ' '.join(f'w_{j}' for j in range(2,max_steps+1))+'))')
    terms.append('(exit)')
    return '\n'.join(terms)+'\n'


def parse_z3(stdout:str,max_steps:int):
    # z3 prints sat followed by the parenthesized variable-value pairs.
    lines=stdout.strip().splitlines()
    if not lines or lines[0].strip() not in ('sat','unsat','unknown'):
        raise ValueError(f'Cannot parse SMT result: {stdout[:400]!r}')
    if lines[0].strip()!='sat':return lines[0].strip(),None
    pairs={name:int(val) for name,val in re.findall(r'\((route|cost|w_\d+)\s+(\d+)\)',stdout)}
    expected={'route','cost',*(f'w_{j}' for j in range(2,max_steps+1))}
    if set(pairs)!=expected:raise ValueError(f'Incomplete model values: {pairs}')
    return 'sat',pairs


def run(input_file:Path,out:Path,z3exe:str|None,jar:Path|None,timeout:int,
        no_rmc:bool=False,emit_only:bool=False):
    case,paths,max_wait=load_world(input_file)
    out.mkdir(parents=True,exist_ok=True)
    source=render_smt(case,paths,max_wait)
    smt=out/'bounded_planning.smt2';smt.write_text(source,encoding='utf-8')
    manifest={'mode':'SMT_ABSTRACTION_ONLY_PENDING_RMC','status':'NOT_RUN',
              'machine':machine_info(),'input_sha256':digest_file(input_file),'smt_sha256':digest_bytes(source.encode()),
              'max_wait':max_wait,'routes':len(paths),'domain_size':sum((max_wait+1)**(len(p)-2) for p in paths),
              'scope':'Exact discrete arrival+residence semantics, fixed routes, six ds/da combinations; not a Rebeca state-space proof'}
    save_json(out/'result.json',manifest)
    if emit_only:
        manifest['status']='SMT_EMITTED_NOT_SOLVED';save_json(out/'result.json',manifest)
        print(json.dumps(manifest,indent=2));return manifest
    executable=z3exe or shutil.which('z3')
    if not executable:raise FileNotFoundError('Z3 executable missing; install Z3 or give --z3 /path/to/z3')
    start=time.perf_counter()
    proc=subprocess.run([str(executable),'-smt2',str(smt)],capture_output=True,text=True,timeout=timeout)
    elapsed=time.perf_counter()-start
    (out/'z3.stdout.txt').write_text(proc.stdout)
    (out/'z3.stderr.txt').write_text(proc.stderr)
    if proc.returncode!=0:raise RuntimeError('Z3 failed: '+proc.stderr[-1000:])
    status,pairs=parse_z3(proc.stdout,max(len(x)-1 for x in paths))
    manifest.update(smt_status=status,smt_seconds=elapsed)
    if status!='sat':
        manifest['status']='ABSTRACT_DOMAIN_'+status.upper();save_json(out/'result.json',manifest)
        print(json.dumps(manifest,indent=2));return manifest
    idx=pairs['route'];path=paths[idx]
    waits=tuple(pairs[f'w_{j}'] for j in range(2,len(path)))
    plan=mw.MultiWaitCandidate('direct' if idx==0 else f'auto_{idx:02d}',waits,tuple(path))
    if plan.worst_case_goal_tick!=pairs['cost']:
        raise AssertionError('Z3 optimization cost disagrees with Python')
    if mw.analytical_unsafe(plan,case):
        raise AssertionError('SMT output violates independent Python collision oracle')
    source=mw.generate_model(plan,case)
    (out/'symbolic_selected.rebeca').write_text(source,encoding='utf-8')
    manifest.update(selected=plan.label(), selected_path=[list(v) for v in plan.path],
                    selected_model_sha256=digest_bytes(source.encode()),
                    status='SYMBOLIC_CANDIDATE_ONLY_PENDING_RMC')
    if no_rmc:
        manifest['mode']='Z3_SYMBOLIC_ONLY_NOT_RMC'
    else:
        if jar is None or not jar.is_file():
            raise FileNotFoundError('Final RMC verification requires --rmc; use --no-rmc only for abstract experiments')
        prop=out/'collision.property';prop.write_text(rmc.PROPERTY,encoding='utf-8')
        result=profile_rmc(plan,case,jar,prop,out/'final_rmc',timeout)
        manifest['final_rmc']={k:v for k,v in result.items() if k!='witness'}
        if result['rmc_result']!='satisfied':
            manifest['status']='ABSTRACTION_RMC_DISAGREEMENT_UNVERIFIED'
            save_json(out/'result.json',manifest)
            raise AssertionError('RMC did not satisfy collisionFree; do not claim verified synthesis')
        manifest.update(status='RMC_VERIFIED_SYMBOLIC_SELECTION',mode='Z3_PLUS_FRESH_RMC',
                        actual_rmc_calls=1)
    save_json(out/'result.json',manifest)
    print(json.dumps({k:manifest.get(k) for k in ('mode','status','smt_seconds','selected','actual_rmc_calls')},indent=2))
    return manifest

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--input',required=True,type=Path);p.add_argument('--out',required=True,type=Path)
    p.add_argument('--z3');p.add_argument('--rmc',type=Path);p.add_argument('--timeout',type=int,default=180)
    p.add_argument('--no-rmc',action='store_true');p.add_argument('--emit-only',action='store_true')
    a=p.parse_args()
    run(a.input,a.out,a.z3,a.rmc,a.timeout,a.no_rmc,a.emit_only)
