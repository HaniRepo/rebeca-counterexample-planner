#!/usr/bin/env python3
"""Local-only Timed Rebeca / RMC -> MuJoCo execution experiment.

This never copies code into, commits to, or pushes to the user's GitHub repository.
"""
from __future__ import annotations
import argparse
import difflib
import hashlib
import json
from pathlib import Path
import sys
import traceback

from bridge import AcceptedPlan, export_manifest, plan_and_verify
from timing import discrete_arrival_times

HERE=Path(__file__).resolve().parent
SCENARIOS={
  'temporary': 'temporary_obstacle.json',
  'persistent': 'persistent_obstacle.json',
  'strict_gain': 'multiwait_strict_gain.json',
  'discovery': 'discovery_after_observation.json',
}


def _save(o:Path,v):
    o.write_text(json.dumps(v,indent=2,sort_keys=True)+'\n',encoding='utf-8')


def extract_predeparture_model(scenario:Path,out:Path,jar:Path|None,timeout:int,
                                 oracle_only:bool,max_checks:int) ->None:
    """One observation at time zero *before* departure, not mid-route safety."""
    cfg=json.loads(scenario.read_text(encoding='utf-8'))
    empty=dict(cfg, name=cfg['name'][:24]+'_initial_empty', hazards=[])
    emptyfile=out/'initial_empty_environment.json'
    _save(emptyfile,empty)
    before=plan_and_verify(emptyfile,out/'phase0_before_observation',jar,timeout,oracle_only,max_checks)
    initial_source=before.evidence_dir/'selected_multiwait.rebeca'
    _save(out/'observation_record.json',{
      'kind':'SCRIPTED_PREDEPARTURE_OBSERVATION',
      'observation_tick':0,'physical_execution_started':False,
      'newly_observed_hazards':cfg['hazards'],
      'limits':'Not a proof of in-motion stop-and-replan or LiDAR perception',
      'initial_model_sha256':before.source_sha256,
    })


def write_discovery_diff(out:Path,phase0:Path,phase1:Path)->None:
    old=(phase0/'rebeca_evidence'/'selected_multiwait.rebeca')
    new=(phase1/'rebeca_evidence'/'selected_multiwait.rebeca')
    if not old.is_file() or not new.is_file():
        raise RuntimeError('Missing source model for observation diff')
    (out/'predeparture_observation_model.diff').write_text(''.join(difflib.unified_diff(
        old.read_text().splitlines(True),new.read_text().splitlines(True),
        fromfile='before_observation.rebeca',tofile='after_observation.rebeca')),
        encoding='utf-8')


def storyboard(plan: AcceptedPlan,out:Path,ds:int,da:int):
    """Always mark this explicitly as an analytical, non-physics preview."""
    from visualize import render
    from timing import ExecutionSchedule, hazard_active
    ts=discrete_arrival_times(plan.waits,ds,da)
    sched=ExecutionSchedule(ts)
    cfg=plan.scenario
    trace=[]
    total=ts[-1]+1.2
    for k in range(int(total*15)+1):
        t=k/15
        dest=sched.active_destination(t)
        if dest:
            move_t=ts[dest]*sched.seconds_per_tick
            start_t=move_t-sched.move_duration_sec
            blend=max(0.0,min(1.0,(t-start_t)/sched.move_duration_sec))
            prev=plan.path[dest-1]
            nxt=plan.path[dest]
            pos=((prev[0]+(nxt[0]-prev[0])*blend)*0.45,
                 (prev[1]+(nxt[1]-prev[1])*blend)*0.45)
            yaw=__import__('math').atan2(nxt[1]-prev[1],nxt[0]-prev[0])
        else:
            pos=(plan.path[0][0]*0.45,plan.path[0][1]*0.45);yaw=0.
        trace.append({'seconds':t,'tick':t,'x':pos[0],'y':pos[1],
                      'yaw':yaw,'status':sched.action(t),'target_step':dest,
                      'active_hazards':[i for i,h in enumerate(cfg['hazards'])
                       if hazard_active(h['start'],h['end'],t,1.)],
                      'collision_flag':False})
    return render(trace,plan.path,plan.waits,cfg,plan.mode,out,preview=True)


def run():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scenario',choices=tuple(SCENARIOS),default='temporary')
    parser.add_argument('--input',type=Path,help='Optional custom planner JSON: overrides --scenario')
    parser.add_argument('--out',required=True,type=Path,help='Unique new output folder (never overwrites evidence)')
    parser.add_argument('--rmc',type=Path,help='Path to your actual RMC 2.15 JAR')
    parser.add_argument('--timeout',type=int,default=180)
    parser.add_argument('--candidate-limit',type=int,default=500)
    parser.add_argument('--oracle-only',action='store_true',help='Explicitly analytical-only experiment; NOT RMC-verified')
    parser.add_argument('--plan-only',action='store_true',help='Generate and verify plans, but do not simulate')
    parser.add_argument('--storyboard',action='store_true',help='Additionally export labeled analytical GIF (never physics)')
    parser.add_argument('--viewer',action='store_true',help='Show live MuJoCo window during the real physics run (requires GUI)')
    parser.add_argument('--ds',type=int,choices=(0,1,2),default=0)
    parser.add_argument('--da',type=int,choices=(0,1),default=0)
    parser.add_argument('--seconds-per-tick',type=float,default=1.)
    args=parser.parse_args()
    if args.input and args.scenario=='discovery':
        parser.error('Custom --input and special discovery workflow cannot be combined')
    if args.oracle_only and args.rmc:
        parser.error('--oracle-only and --rmc are mutually exclusive')
    if args.timeout<10 or args.timeout>3600:
        parser.error('--timeout must be in [10,3600]')
    if not 0.5<=args.seconds_per_tick<=10.0:
        parser.error('--seconds-per-tick must be in [0.5,10]')
    out=args.out.expanduser().resolve()
    if out.exists() and any(out.iterdir()):
        parser.error(f'Output already exists and is not empty: {out}. Choose a new --out')
    out.mkdir(parents=True,exist_ok=True)
    status=out/'run_status.json'
    _save(status,{'status':'STARTED_NO_SIMULATION_CERTIFICATE','formal_mode':
                  'ORACLE_ONLY_NOT_RMC' if args.oracle_only else 'RMC'})
    cfgfile=args.input.expanduser().resolve() if args.input else HERE/'scenarios'/SCENARIOS[args.scenario]
    try:
        if args.scenario=='discovery':
            extract_predeparture_model(cfgfile,out,args.rmc,args.timeout,
                                       args.oracle_only,args.candidate_limit)
        plan=plan_and_verify(cfgfile,out/'phase1_after_observation' if args.scenario=='discovery' else out,
                             args.rmc,args.timeout,args.oracle_only,args.candidate_limit)
        if args.scenario=='discovery':
            write_discovery_diff(out,out/'phase0_before_observation',out/'phase1_after_observation')
        print('FORMAL MODEL MODE:', plan.mode)
        print('SELECTED ROUTE:',plan.path)
        print('SELECTED WAITS:',plan.waits)
        print('CANDIDATES CHECKED:',plan.checks,'PRUNED:',plan.pruned)
        print('SELECTED MODEL SHA256:',plan.source_sha256)
        print('SELECTED ARRIVAL TICKS:',discrete_arrival_times(plan.waits,args.ds,args.da))
        sim={'engine':'NOT_RUN_PLAN_ONLY','not_a_physics_result':True}
        if not args.plan_only:
            from physics import run_mujoco
            sim,trace=run_mujoco(plan.path,plan.waits,plan.scenario,out/'physics',
                      ds=args.ds,da=args.da,seconds_per_tick=args.seconds_per_tick,
                      viewer=args.viewer)
            from visualize import render
            previews=render(trace,plan.path,plan.waits,plan.scenario,plan.mode,out/'physics')
            sim.update(previews)
            print('MUJOCO PHYSICS:',json.dumps({'physics_experiment_pass':sim['physics_experiment_pass'],
                       'any_approximate_footprint_overlap':sim['any_approximate_footprint_overlap'],
                       'max_waypoint_error_m':sim['max_waypoint_error_at_nominal_ticks_m']}))
            print('RECORDED VIDEO:',previews['mp4'] or previews['gif'])
        if args.storyboard:
            storyboard(plan,out/'analytical_preview',args.ds,args.da)
        manifest=export_manifest(out,plan,sim)
        _save(status,{'status':'PLAN_ONLY' if args.plan_only else 'PHYSICS_FINISHED',
            'formal_model_verified':plan.mode=='RMC',
            'physics_experiment_pass':sim.get('physics_experiment_pass'),
            'rmc_mode':plan.mode,'manifest':str(manifest)})
        print('EXPERIMENT MANIFEST:',manifest)
        if sim.get('engine')=='mujoco' and not sim['physics_experiment_pass']:
            print('WARNING: physical proxy experiment did not pass; see physics report',file=sys.stderr)
            return 3
        return 0
    except Exception as exc:
        _save(status,{'status':'HALTED_ON_ERROR','error':str(exc),'formal_model_verified':False,
                      'physics_experiment_pass':False})
        print('LOCAL_MUJOCO_HALTED:',exc,file=sys.stderr)
        return 2


if __name__=='__main__':
    raise SystemExit(run())
