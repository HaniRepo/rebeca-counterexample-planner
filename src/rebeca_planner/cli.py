"""Command-line interface for bounded model checking from a JSON hazard description.

The --oracle-only option is for SOFTWARE TESTING, not a verification claim.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
import time
from . import model as m, grid, rmc


def load_configuration(path:Path):
    cfg=json.loads(path.read_text(encoding='utf-8'))
    n=cfg['grid_size']; k=cfg.get('max_routes',12); w=cfg.get('max_wait',4)
    if type(n) is not int or not 5<=n<=10: raise ValueError('grid_size must be integer 5..10')
    if type(k) is not int or not 1<=k<=30: raise ValueError('max_routes must be integer 1..30')
    if type(w) is not int or not 0<=w<=12: raise ValueError('max_wait must be integer 0..12')
    name=cfg.get('name','input_world')
    if not isinstance(name,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,40}',name):
        raise ValueError('name must contain 1..40 letters, numbers, - or _')
    raw=cfg['hazards']
    if not isinstance(raw,list) or len(raw)>100:raise ValueError('hazards must be a list of at most 100 records')
    hazards=[]
    for x in raw:
        if not isinstance(x,dict) or not all(type(x.get(key)) is int for key in ('x','y','start','end')):
            raise ValueError('Each hazard needs four integer keys x,y,start,end')
        h=m.Hazard(x['x'],x['y'],x['start'],x['end'])
        if not 0<=h.x<n or not 0<=h.y<n or not 0<=h.start<=h.end:
            raise ValueError('Out-of-grid location or invalid occupancy window')
        hazards.append(h)
    return m.Case(name,n,tuple(hazards)),k,w


def solve(input_file:Path,output_dir:Path,jar:Path|None,timeout:int,oracle_only:bool=False):
    case,k,w=load_configuration(input_file)
    _,candidates=grid.make_candidates(case.n,k,w)
    output_dir.mkdir(parents=True,exist_ok=True)
    manifest={'status':'HALTED_UNVERIFIED',
              'mode':'ORACLE_ONLY_NOT_RMC' if oracle_only else 'RMC',
              'input_sha256':hashlib.sha256(input_file.read_bytes()).hexdigest(),
              'candidate_count':len(candidates),'hazard_count':len(case.hazards)}
    (output_dir/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    if not oracle_only and (jar is None or not jar.is_file()):
        raise FileNotFoundError('Provide an existing RMC 2.15 jar with --rmc')
    prop=output_dir/'collision.property';prop.write_text(rmc.PROPERTY)

    def verifier(candidate):
        if oracle_only: return m.oracle_verifier(candidate,case)
        folder=output_dir/'checked_models'/candidate.id
        start=time.perf_counter()
        report=rmc.verify_one(jar,m.generate_model(candidate,case),prop,folder,timeout)
        verdict=m.parse_report(report,candidate,case)
        verdict['seconds']=round(time.perf_counter()-start,5)
        return verdict
    try:
        result=m.run_strategy('guided',candidates,case,verifier,w)
        selection=result.get('selected')
        chosen=None
        if selection:
            chosen=next(c for c in candidates if c.route==selection['route'] and c.wait==selection['wait'])
            if m.analytical_unsafe(chosen,case):raise AssertionError('Internal oracle mismatch')
        doc={'mode':manifest['mode'],'name':case.name,
             'selected':selection,'selected_path':[list(p) for p in chosen.path] if chosen else None,
             'replanning':result,'claim':'Model-relative safety only; not a physical robot controller'}
        (output_dir/'result.json').write_text(json.dumps(doc,indent=2)+'\n')
        manifest['status']=('ORACLE_ONLY_NOT_RMC' if oracle_only else
                            ('RMC_VERIFIED_PLAN' if chosen else 'HALTED_NO_SAFE_CANDIDATE'))
        (output_dir/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
        return manifest,doc
    except Exception as exc:
        manifest['status']='HALTED_ON_ERROR';manifest['error']=str(exc)
        (output_dir/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
        raise


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--input',required=True,type=Path,help='JSON hazard model')
    p.add_argument('--out',required=True,type=Path,help='New result directory')
    p.add_argument('--rmc',type=Path,help='Local RMC 2.15 jar')
    p.add_argument('--timeout',type=int,default=180)
    p.add_argument('--oracle-only',action='store_true',help='No RMC; analytical software testing only')
    args=p.parse_args(argv)
    if not 10<=args.timeout<=3600:p.error('timeout must be 10..3600 seconds')
    try:
        manifest,doc=solve(args.input.expanduser().resolve(),args.out.expanduser().resolve(),
                           args.rmc.expanduser().resolve() if args.rmc else None,
                           args.timeout,args.oracle_only)
    except Exception as exc:
        print('HALTED_UNVERIFIED:',str(exc),file=sys.stderr)
        return 2
    print(json.dumps({'status':manifest['status'],'selected':doc['selected'],
                      'rmc_calls' if not args.oracle_only else 'oracle_calls':doc['replanning']['rmc_calls']},indent=2))
    return 0

if __name__=='__main__':raise SystemExit(main())
