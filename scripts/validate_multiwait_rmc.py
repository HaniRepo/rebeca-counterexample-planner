#!/usr/bin/env python3
"""Fresh real RMC 2.15 regression; no use of historical single-wait verdicts.

Run from the root of the installed Git repository. This script performs six
separately generated/model-checked cases and fails on any oracle mismatch.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path
import sys
import time
from rebeca_planner import multiwait as mw, rmc


def cases():
    p=tuple((x,2) for x in range(5))
    def c(name,hazards,waits,expected):
        return name,mw.Case(name,5,tuple(hazards)),mw.MultiWaitCandidate('direct',waits,p),expected
    return [
        c('clear',(),(0,0,0),'satisfied'),
        c('arrival_step3',[mw.Hazard(3,2,4,6)],(0,0,0),'assertion failed'),
        c('long_wait_step3_safe',[mw.Hazard(1,2,5,6),mw.Hazard(3,2,4,6)],(0,4,0),'satisfied'),
        c('scalar_wait_is_unsafe',[mw.Hazard(1,2,5,6),mw.Hazard(3,2,4,6)],(1,0,0),'assertion failed'),
        c('intermediate_residence',[mw.Hazard(2,2,5,5)],(0,4,0),'assertion failed'),
        c('old_embedding_safe',[mw.Hazard(2,2,2,4)],(3,0,0),'satisfied'),
        c('initial_residence',[mw.Hazard(0,2,0,0)],(0,0,0),'assertion failed'),
    ]


def run(jar:Path,out:Path,timeout:int=180) ->dict:
    out.mkdir(parents=True,exist_ok=True)
    prop=out/'collision.property'; prop.write_text(rmc.PROPERTY,encoding='utf-8')
    summary={'status':'HALTED_UNVERIFIED','results':[],
             'scope':'Fresh multi-wait RMC evidence, bounded model; no hardware claim'}
    (out/'manifest.json').write_text(json.dumps(summary,indent=2)+'\n')
    try:
        if not jar.is_file():
            raise FileNotFoundError(f'No RMC JAR: {jar}')
        for name,case,p,expected in cases():
            source=mw.generate_model(p,case)
            start=time.perf_counter()
            report=rmc.verify_one(jar,source,prop,out/name,timeout)
            result=mw.parse_report(report,p,case)
            if result['rmc_result']!=expected:
                raise RuntimeError(f'{name}: expected {expected}, got {result["rmc_result"]}')
            if (result['rmc_result']=='assertion failed') != mw.analytical_unsafe(p,case):
                raise RuntimeError(f'{name}: RMC contradicts multi-wait oracle')
            item={'name':name,'waits':list(p.waits),
                  'rmc_verdict':result['rmc_result'],'oracle_verdict':expected,
                  'witness_kind':result.get('witness',{}).get('kind'),
                  'states':result['states'],'transitions':result['transitions'],
                  'seconds':round(time.perf_counter()-start,4),
                  'model_sha256':hashlib.sha256(source.encode()).hexdigest(),
                  'report':str(report)}
            summary['results'].append(item)
            print('RMC MULTIWAIT PASS:',name,expected,'states',item['states'])
        summary['status']='RMC_MULTIWAIT_SMOKE_PASSED'
        (out/'statistics.csv').write_text('name,waits,verdict,states,transitions,seconds,witness_kind\n'+
            ''.join(f'{i["name"]},{"-".join(map(str,i["waits"]))},{i["rmc_verdict"]},{i["states"]},{i["transitions"]},{i["seconds"]},{i["witness_kind"] or ""}\n'
                    for i in summary['results']),encoding='utf-8')
    except Exception as exc:
        summary['status']='HALTED_ON_ERROR'; summary['error']=str(exc)
        raise
    finally:
        (out/'manifest.json').write_text(json.dumps(summary,indent=2)+'\n')
    return summary


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rmc',required=True,type=Path)
    parser.add_argument('--out',required=True,type=Path)
    parser.add_argument('--timeout',type=int,default=180)
    a=parser.parse_args(argv)
    try:
        result=run(a.rmc.expanduser().resolve(),a.out.expanduser().resolve(),a.timeout)
    except Exception as exc:
        print('RMC_MULTIWAIT_HALTED_UNVERIFIED:',str(exc),file=sys.stderr)
        return 2
    print(result['status'])
    return 0

if __name__=='__main__':
    raise SystemExit(main())
