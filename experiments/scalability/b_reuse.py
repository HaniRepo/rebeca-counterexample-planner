#!/usr/bin/env python3
"""B: sound reuse of EXACT prior RMC artefacts and validated collision certificates.

Does not share partially explored RMC states between different models.
Never treats analytical or manually asserted verdicts as RMC evidence.
"""
from __future__ import annotations
import argparse
import csv
import json
from pathlib import Path
import shutil
import time
import platform
import subprocess
from rebeca_planner import multiwait as mw, rmc
from common import load_world, save_json, digest_bytes, digest_file, profile_rmc, world_digest, machine_info

class CacheCorruption(RuntimeError): pass

class EvidenceCache:
    def __init__(self, path:Path, jar:Path, prop:Path, world:str):
        if not jar.is_file():raise FileNotFoundError(f'Missing RMC JAR: {jar}')
        self.path=path; self.path.mkdir(parents=True,exist_ok=True)
        self.jar_sha=digest_file(jar)
        self.property_sha=digest_file(prop)
        self.world=world
        # Guard against silently reusing results across changed code/toolchains.
        try: compiler=subprocess.run(['g++','--version'],capture_output=True,text=True,timeout=10).stdout.splitlines()[0]
        except Exception: compiler='UNIDENTIFIED_COMPILER'
        self.pipeline_sha=digest_bytes(json.dumps({
          'rmc_runner_sha256':digest_file(Path(rmc.__file__)),
          'model_generator_sha256':digest_file(Path(mw.__file__)),
          'platform':platform.platform(), 'compiler':compiler,
        },sort_keys=True).encode())
        self.hits=0;self.misses=0

    def key(self,source:str)->str:
        canonical=json.dumps({'source_sha256':digest_bytes(source.encode()),
                              'property_sha256':self.property_sha,'rmc_jar_sha256':self.jar_sha,
                              'pipeline_sha256':self.pipeline_sha},sort_keys=True)
        return digest_bytes(canonical.encode())

    def _checked_dir(self,source:str):return self.path/self.key(source)

    def retrieve(self,source:str,plan,case):
        dest=self._checked_dir(source)
        if not dest.exists():return None
        meta=dest/'meta.json';src=dest/'candidate.rebeca';rep=dest/'out.xml'
        if not (meta.is_file() and src.is_file() and rep.is_file()):
            raise CacheCorruption('Incomplete RMC cache entry: '+str(dest))
        obj=json.loads(meta.read_text())
        if (obj.get('cache_key')!=self.key(source) or
            obj.get('model_sha256')!=digest_bytes(source.encode()) or
            obj.get('report_sha256')!=digest_file(rep) or
            obj.get('property_sha256')!=self.property_sha or
            obj.get('rmc_jar_sha256')!=self.jar_sha or
            obj.get('pipeline_sha256')!=self.pipeline_sha or
            src.read_text()!=source or
            obj.get('world_digest')!=self.world):
            raise CacheCorruption('Cached RMC evidence mismatches current model/world/tool: '+str(dest))
        if (obj['route']!=plan.route or obj['waits']!=list(plan.waits) or
            obj['path']!=[list(x) for x in plan.path]):
            raise CacheCorruption('Candidate identity mismatch in RMC cache')
        verdict=mw.parse_report(rep,plan,case) # independently revalidate witness.
        verdict.update(seconds=0.0,from_cache=True,original_wall_s=obj['original_wall_s'])
        self.hits+=1
        return verdict

    def record(self,source:str,plan,case,report:Path,original_seconds:float):
        dest=self._checked_dir(source)
        if dest.exists():raise CacheCorruption('Cache destination appeared during new RMC check')
        tmp=self.path/('_staging_'+self.key(source))
        if tmp.exists():raise CacheCorruption('Interrupted cache staging directory must be inspected: '+str(tmp))
        tmp.mkdir(parents=True)
        (tmp/'candidate.rebeca').write_text(source)
        shutil.copy2(report,tmp/'out.xml')
        # Fail closed if new source/report cannot be parsed for the candidate.
        mw.parse_report(tmp/'out.xml',plan,case)
        meta={'cache_key':self.key(source),'model_sha256':digest_bytes(source.encode()),
              'report_sha256':digest_file(tmp/'out.xml'),'property_sha256':self.property_sha,
              'rmc_jar_sha256':self.jar_sha,'pipeline_sha256':self.pipeline_sha,
              'world_digest':self.world,
              'route':plan.route,'waits':list(plan.waits),
              'path':[list(x) for x in plan.path], 'original_wall_s':original_seconds}
        save_json(tmp/'meta.json',meta)
        tmp.rename(dest)
        self.misses+=1

    def validated_seed_cuts(self,case,paths,max_wait):
        cuts=[];seen=set();count=0
        for folder in sorted(self.path.iterdir()):
            if not folder.is_dir() or folder.name.startswith('_staging_'):continue
            meta_path=folder/'meta.json'
            if not meta_path.is_file():raise CacheCorruption('Incomplete cached report directory')
            meta=json.loads(meta_path.read_text())
            if meta.get('world_digest')!=self.world:continue
            idx=0 if meta.get('route')=='direct' else int(meta['route'].split('_')[-1])
            if idx<0 or idx>=len(paths):continue
            path=tuple(paths[idx])
            if [list(v) for v in path]!=meta.get('path'):continue
            try:plan=mw.MultiWaitCandidate(meta['route'],tuple(meta['waits']),path)
            except (ValueError,TypeError) as e:raise CacheCorruption('Invalid cached candidate') from e
            if any(w>max_wait for w in plan.waits):continue
            source=mw.generate_model(plan,case)
            # Exact source and XML are revalidated before extending cut trust.
            result=self.retrieve(source,plan,case)
            if result is None:raise CacheCorruption('Stored certificate could not be loaded')
            if result['rmc_result']=='assertion failed':
                cut=mw.learn_cut(plan,case,result['witness'],max_wait)
                key=(cut.route,cut.kind,cut.step,cut.low,cut.high,cut.waits)
                if key not in seen:
                    cuts.append(cut);seen.add(key)
                    count+=1
        # Loading seeded cuts is not a candidate verification cache hit.
        self.hits=0
        return cuts,count


def solve_reusing(case,paths,max_wait,verifier,seed_cuts,limit:int):
    cuts=list(seed_cuts);selected=None;pruned=checked=examined=0
    rows=[];states_sum=transitions_sum=0
    for p in mw.ordered_candidates(paths,max_wait):
        if examined>=limit:
            status='INCONCLUSIVE_CANDIDATE_LIMIT';break
        examined+=1
        if any(c.covers(p) for c in cuts):
            pruned+=1
            continue
        d=verifier(p);checked+=1
        if d['rmc_result'] not in ('satisfied','assertion failed'):
            raise RuntimeError('Inconclusive RMC result')
        if (d['rmc_result']=='assertion failed')!=mw.analytical_unsafe(p,case):
            raise AssertionError('RMC and mathematical oracle disagree')
        states_sum+=d.get('states',0)
        transitions_sum+=d.get('transitions',0)
        rows.append((p.id,d['rmc_result'],bool(d.get('from_cache')),d.get('seconds',0)))
        if d['rmc_result']=='satisfied':
            selected=p;status='SAFE_PLAN_SELECTED';break
        if 'witness' not in d:raise RuntimeError('Missing validated RMC collision witness')
        cuts.append(mw.learn_cut(p,case,d['witness'],max_wait))
    else:
        status='NO_SAFE_PLAN_IN_DOMAIN'
    return {'status':status,'selected':selected.label() if selected else None,
            'checks':checked,'pruned':pruned,'seed_cuts':len(seed_cuts),
            'states_sum':states_sum,'transitions_sum':transitions_sum,'checked_records':rows}


def run(input_file:Path,out:Path,cache_folder:Path,jar:Path,passes:int,timeout:int,limit:int):
    case,paths,max_wait=load_world(input_file)
    out.mkdir(parents=True,exist_ok=True)
    prop=out/'collision.property';prop.write_text(rmc.PROPERTY,encoding='utf-8')
    cache=EvidenceCache(cache_folder,jar,prop,world_digest(case,paths,max_wait))
    summaries=[]
    for i in range(1,passes+1):
        stage=out/f'pass_{i:02d}';stage.mkdir(parents=True,exist_ok=True)
        cache.hits=cache.misses=0
        cuts,ncut=cache.validated_seed_cuts(case,paths,max_wait)
        start=time.perf_counter()
        def verifier(p):
            src=mw.generate_model(p,case)
            hit=cache.retrieve(src,p,case)
            if hit is not None:return hit
            measured=profile_rmc(p,case,jar,prop,stage/'models'/p.id,timeout)
            cache.record(src,p,case,stage/'models'/p.id/'out.xml',measured['seconds'])
            measured['from_cache']=False
            return measured
        result=solve_reusing(case,paths,max_wait,verifier,cuts,limit)
        result.update(pass_index=i,wall_s=time.perf_counter()-start,
                      genuine_fresh_rmc_checks=cache.misses,
                      exact_report_cache_hits=cache.hits,
                      imported_certified_cuts=ncut,
                      mode='REAL_RMC_WITH_EXACT_ARTIFACT_AND_CERTIFICATE_REUSE')
        save_json(stage/'summary.json',result)
        summaries.append(result)
        print(f"B pass {i}: checked={result['checks']} fresh_RMC={cache.misses} "
              f"report_hits={cache.hits} imported_cuts={ncut} pruned={result['pruned']} ")
    costs={s['selected']['worst_case_goal_tick'] if s['selected'] else None for s in summaries}
    if len(costs)>1:raise AssertionError('Cached and uncached runs selected different costs')
    report={'mode':'REAL_RMC_REUSE','source':'all RMC records revalidated on load',
            'note':'No sharing of reachable states between nonidentical models',
            'machine':machine_info(),'rmc_sha256':cache.jar_sha,'input_sha256':digest_file(input_file),
            'passes':summaries}
    save_json(out/'summary.json',report)
    return report

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--input',required=True,type=Path);p.add_argument('--out',required=True,type=Path)
    p.add_argument('--cache',required=True,type=Path);p.add_argument('--rmc',required=True,type=Path)
    p.add_argument('--passes',type=int,default=2);p.add_argument('--timeout',type=int,default=180)
    p.add_argument('--limit',type=int,default=10000)
    a=p.parse_args()
    if a.passes<1:p.error('passes must be positive')
    run(a.input,a.out,a.cache,a.rmc,a.passes,a.timeout,a.limit)
