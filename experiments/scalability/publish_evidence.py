#!/usr/bin/env python3
"""Validate and export selected RMC/Z3 experiment evidence without personal paths.

Usage (from repository root):
python experiments/scalability/publish_evidence.py --results-root results --out experiments/scalability/evidence

Requires experiment output JSON files; does not execute Z3/RMC or fabricate data.
"""
from __future__ import annotations
import argparse
import csv
import hashlib
import json
from pathlib import Path
import shutil
import statistics
import sys

SCENARIOS=('temporary','persistent','strict')
STRATEGIES=('naive','exact','guided')


def require(condition, message):
    if not condition: raise ValueError(message)


def load_json(path):
    require(path.is_file(),f'Missing required real experiment result: {path}')
    return json.loads(path.read_text(encoding='utf-8'))


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def wall_s(path):
    require(path.is_file(),f'Missing end-to-end timing file: {path}')
    vals=[]
    for line in path.read_text().splitlines():
        parts=line.strip().split()
        if len(parts)==2 and parts[0]=='real': vals.append(float(parts[1]))
    require(len(vals)==1 and vals[0]>0,f'Expected one valid `real` entry in {path}')
    return vals[0]


def a_study(results, export, scenario):
    base=results / f'scaling_a_{scenario}_r3'
    data=load_json(base/'summary.json')
    require(data.get('mode')=='REAL_RMC_2_15',f'{scenario}: A is not a real RMC report')
    require(data.get('repetitions')==3,f'{scenario}: A needs three repetitions')
    runs=data.get('runs') or []
    require(len(runs)==9,f'{scenario}: A needs 3 reps x 3 strategies, got {len(runs)}')
    require({(int(r['rep']),r['strategy']) for r in runs}==
            {(rep,strategy) for rep in (1,2,3) for strategy in STRATEGIES},
            f'{scenario}: A missing/duplicated repetitions')
    summary={}
    for strategy in STRATEGIES:
        v=[r for r in runs if r['strategy']==strategy]
        require(all(r['status']=='SAFE_PLAN_SELECTED' for r in v),
                f'{scenario}: A {strategy} has inconclusive status')
        assert len(v)==3
        reported=data['summary'][strategy]
        for key, raw in (('median_wall_s','wall_s'),('median_checks','checks')):
            require(abs(statistics.median(r[raw] for r in v)-float(reported[key]))<0.005,
                    f'{scenario}: A {key} mismatch in {strategy}')
        summary[strategy]={k:reported[k] for k in ('median_checks','median_wall_s','median_compilation_s','median_exploration_s')}
    out=export/'A'/scenario
    out.mkdir(parents=True,exist_ok=True)
    files={}
    for filename in ('per_run.csv','per_candidate.csv'):
        src=base/filename
        require(src.is_file(),f'Missing A raw CSV: {src}')
        shutil.copyfile(src,out/filename)
        files[filename]=sha256(out/filename)
    return {'experiment':'A_REAL_RMC','scenario':scenario,'repetitions':3,
            'input_sha256':data.get('input_sha256'),
            'rmc_jar_sha256':data.get('rmc_jar_sha256'),
            'candidate_domain_size':data.get('candidate_domain_size'),
            'summary':summary,'selected_cost':runs[0]['selected_cost'],
            'files_sha256':files}


def b_study(results):
    data=load_json(results/'scaling_b_temporary'/'experiment'/'summary.json')
    require(data.get('mode')=='REAL_RMC_REUSE','B is not a real RMC reuse report')
    passes=data.get('passes') or []
    require(len(passes)>=2,'B requires cold and warm pass')
    items=[]
    for p in passes[:2]:
        items.append({key:p.get(key) for key in ('pass_index','status','checks','pruned',
                        'genuine_fresh_rmc_checks','exact_report_cache_hits',
                        'imported_certified_cuts','wall_s','selected')})
    require(items[0]['genuine_fresh_rmc_checks']>0,'B cold pass unexpectedly had zero RMC checks')
    require(items[1]['genuine_fresh_rmc_checks']==0,'B warm pass still required new RMC checks')
    require(all(i['status']=='SAFE_PLAN_SELECTED' for i in items),'B must finish both passes safely')
    return {'experiment':'B_EXACT_EVIDENCE_REUSE','scenario':'temporary','passes':items,
            'input_sha256':data.get('input_sha256'),'rmc_jar_sha256':data.get('rmc_sha256')}


def c_study(results, export, scenario, expected_cost):
    runs=[]; copies={}
    for rep in (1,2,3):
        base=results/'scaling_c_repeated'/f'{scenario}_{rep}'
        data=load_json(base/'result.json')
        require(data.get('mode')=='Z3_PLUS_FRESH_RMC' and
                data.get('status')=='RMC_VERIFIED_SYMBOLIC_SELECTION' and
                data.get('actual_rmc_calls')==1,
                f'{scenario} repetition {rep}: C is not independently RMC verified')
        require(data.get('selected',{}).get('worst_case_goal_tick')==expected_cost,
                f'{scenario} repetition {rep}: A/C optimal costs differ')
        final=data.get('final_rmc') or {}
        require(final.get('rmc_result')=='satisfied',
                f'{scenario} repetition {rep}: missing affirmative final RMC verdict')
        real=wall_s(results/'scaling_c_repeated'/f'{scenario}_{rep}.time')
        runs.append({'rep':rep,'real_s':real,'smt_seconds':data['smt_seconds'],
                     'actual_rmc_calls':1,'status':data['status'],
                     'selected':data['selected'],
                     'final_rmc_result':'satisfied',
                     'input_sha256':data.get('input_sha256'),
                     'selected_model_sha256':data.get('selected_model_sha256')})
        if rep==1:
            out=export/'C'/scenario
            out.mkdir(parents=True,exist_ok=True)
            for filename in ('bounded_planning.smt2','symbolic_selected.rebeca','collision.property'):
                src=base/filename
                require(src.is_file(),f'Missing selected model evidence: {src}')
                shutil.copyfile(src,out/filename)
                copies[filename]=sha256(out/filename)
            require(copies['symbolic_selected.rebeca']==data['selected_model_sha256'],
                    f'{scenario}: exported generated Rebeca model does not match RMC check')
    require(len({json.dumps(x['selected'],sort_keys=True) for x in runs})==1,
            f'{scenario}: plan selection differed between C repetitions')
    require(len({x['input_sha256'] for x in runs})==1,
            f'{scenario}: C input changed between repetitions')
    return {'experiment':'C_Z3_PLUS_FRESH_RMC','scenario':scenario,
            'repetitions':3,'median_real_s':statistics.median(x['real_s'] for x in runs),
            'median_smt_seconds':statistics.median(x['smt_seconds'] for x in runs),
            'selected':runs[0]['selected'],'runs':runs,'selected_files_sha256':copies}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--results-root',type=Path,default=Path('results'))
    p.add_argument('--out',type=Path,default=Path('experiments/scalability/evidence'))
    p.add_argument('--replace',action='store_true',help='Replace an existing export folder')
    args=p.parse_args()
    root=args.results_root
    out=args.out
    require(root.is_dir(),f'Missing experiment results root: {root}')
    if out.exists():
        require(args.replace,'Export folder already exists; inspect it first, then use --replace')
        shutil.rmtree(out)
    try:
        out.mkdir(parents=True)
        a={s:a_study(root,out,s) for s in SCENARIOS}
        b=b_study(root)
        c={s:c_study(root,out,s,a[s]['selected_cost']) for s in SCENARIOS}
        for s in SCENARIOS:
            require(a[s]['input_sha256']==c[s]['runs'][0]['input_sha256'],
                    f'{s}: A/C input file hashes disagree')
        report={
            'methodology':'Real RMC 2.15: A medians of 3; B cold/warm; C 3 fresh Z3+RMC runs',
            'scope':'Bounded discrete point robot, fixed known hazards, six delay cases on movement 2',
            'note':'B is exact artifact/certificate reuse; C is abstract SMT selection plus final RMC; no cross-model RMC state-space reuse',
            'A':a,'B':b,'C':c}
        (out/'verified_summary.json').write_text(json.dumps(report,indent=2,sort_keys=True)+'\n')
        print('Validated evidence exported to:',out)
        for s in SCENARIOS:
            print(f'{s:12} A naive={a[s]["summary"]["naive"]["median_wall_s"]:.2f}s '
                  f'guided={a[s]["summary"]["guided"]["median_wall_s"]:.2f}s '
                  f'C={c[s]["median_real_s"]:.2f}s, C fresh_RMC=1')
    except Exception:
        print('Evidence export incomplete; remove destination after inspecting the error.',file=sys.stderr)
        raise

if __name__=='__main__':main()
