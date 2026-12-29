#!/usr/bin/env python3
"""Bounded exhaustive correspondence: SMT safety formula vs Python oracle.

This establishes only agreement of TWO implementations of the DISCRETE
collision formula for enumerated candidates, not actor-level correctness.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import time
from rebeca_planner import multiwait as mw
from common import load_world, save_json
from c_symbolic import render_smt


def run(input_file:Path,out:Path,z3exe:str|None,limit:int,timeout:int):
    case,paths,max_wait=load_world(input_file)
    exe=z3exe or shutil.which('z3')
    if not exe:raise FileNotFoundError('Z3 CLI missing; specify --z3')
    out.mkdir(parents=True,exist_ok=True)
    base=render_smt(case,paths,max_wait).split('(minimize cost)')[0]
    max_steps=max(len(x)-1 for x in paths)
    candidates=[]; script=[base]
    for plan in mw.ordered_candidates(paths,max_wait):
        if len(candidates)>=limit:break
        index=0 if plan.route=='direct' else int(plan.route.split('_')[-1])
        script.append('(push 1)')
        script.append(f'(assert (= route {index}))')
        for j in range(2,max_steps+1):
            value=plan.waits[j-2] if j-2<len(plan.waits) else 0
            script.append(f'(assert (= w_{j} {value}))')
        script.extend(['(check-sat)','(pop 1)'])
        candidates.append(plan)
    script.append('(exit)')
    text='\n'.join(script)+'\n'
    problem=out/'fixed_candidates.smt2';problem.write_text(text)
    start=time.perf_counter()
    proc=subprocess.run([exe,'-smt2',str(problem)],capture_output=True,text=True,timeout=timeout)
    if proc.returncode!=0:raise RuntimeError('Z3 failure: '+proc.stderr[-500:])
    verdicts=[line.strip() for line in proc.stdout.splitlines()
              if line.strip() in ('sat','unsat','unknown')]
    if len(verdicts)!=len(candidates) or any(v=='unknown' for v in verdicts):
        raise RuntimeError(f'Incomplete incremental Z3 outputs: {len(verdicts)}/{len(candidates)}')
    mismatches=[];safe=unsafe=0
    for plan,verdict in zip(candidates,verdicts):
        expected='unsat' if mw.analytical_unsafe(plan,case) else 'sat'
        if expected!=verdict:mismatches.append({'candidate':plan.id,'oracle':expected,'smt':verdict})
        safe+=verdict=='sat';unsafe+=verdict=='unsat'
    checks=len(candidates)
    report={'status':'ANALYTICAL_SMT_CORRESPONDENCE_PASS' if not mismatches else 'SMT_ORACLE_MISMATCH',
            'mode':'SMT_VS_PYTHON_MATHEMATICAL_ABSTRACTION_ONLY',
            'evaluated':checks,'safe_vectors':safe,'unsafe_vectors':unsafe,
            'full_domain':sum((max_wait+1)**(len(p)-2) for p in paths),
            'complete':checks==sum((max_wait+1)**(len(p)-2) for p in paths),
            'seconds':time.perf_counter()-start,'mismatches':mismatches}
    save_json(out/'summary.json',report)
    print(json.dumps(report,indent=2))
    if mismatches:raise AssertionError('SMT encoding disagrees with analytical oracle')
    return report

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--input',required=True,type=Path);p.add_argument('--out',required=True,type=Path)
    p.add_argument('--z3');p.add_argument('--limit',type=int,default=200)
    p.add_argument('--timeout',type=int,default=30)
    a=p.parse_args()
    if a.limit<1:p.error('limit must be >=1')
    run(a.input,a.out,a.z3,a.limit,a.timeout)
