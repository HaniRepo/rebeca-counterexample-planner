#!/usr/bin/env python3
"""Independent multi-wait regression, optionally invoking real RMC 2.15.

Usage:
  python scripts/validate_multiwait_extended.py --out results/multiwait_extended
  python scripts/validate_multiwait_extended.py --out results/multiwait_extended_rmc \
       --rmc "$HOME/Research/Formal_Methods/Rebeca/Tools/RMC/rmc-2.15.jar"

No ROS, Yahboom or RMC is required for the analytical-only tests.  The offline
mode is NOT a verification certificate. Real RMC failures remain INCONCLUSIVE.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
import time

from rebeca_planner import multiwait as mw, model, rmc


def cases():
    path = tuple((x, 2) for x in range(5))
    def make(name, obstacles, waits):
        c = model.Case(name, 5, tuple(model.Hazard(*h) for h in obstacles))
        return name, c, mw.MultiWaitCandidate('direct', tuple(waits), path)
    return [
        make('clear_zero', [], [0,0,0]),
        make('clear_late_wait', [], [0,0,4]),
        make('unsafe_first_arrival', [(1,2,1,1)], [0,0,0]),
        make('unsafe_initial_residence', [(0,2,0,0)], [0,0,0]),
        make('unsafe_later_arrival', [(3,2,4,6)], [0,0,0]),
        make('safe_later_wait_w3', [(1,2,5,6),(3,2,4,6)], [0,4,0]),
        make('unsafe_scalar_old_domain', [(1,2,5,6),(3,2,4,6)], [1,0,0]),
        make('unsafe_later_residence_w3', [(2,2,5,5)], [0,4,0]),
        make('unsafe_later_residence_w4', [(3,2,5,6)], [0,0,4]),
        make('safe_final_wait_w4', [(4,2,4,6)], [0,0,3]),
        make('unsafe_final_arrival', [(4,2,4,6)], [0,0,0]),
        make('safe_scalar_embedding', [(2,2,2,4)], [3,0,0]),
        make('two_obstacle_windows', [(2,2,2,4),(3,2,7,9)], [0,1,2]),
    ]


def independent_bad(plan, case, ds, da):
    """Tick-by-tick occupancy reference, separate from the interval guards."""
    times = [mw.time_at_step(plan, i, ds, da) for i in range(plan.steps+1)]
    for tick in range(times[-1]+1):
        step = max(i for i, t in enumerate(times) if t <= tick)
        point = plan.path[step]
        if any((h.x,h.y)==point and h.start <= tick <= h.end for h in case.hazards):
            return True
    return False


def analytical_audit():
    comparisons = 0
    for name, case, plan in cases():
        oracle = mw.analytical_unsafe(plan, case)
        manual = False
        for ds in mw.DS:
            for da in mw.DA:
                bad = independent_bad(plan, case, ds, da)
                manual |= bad
                comparisons += 1
        if manual != oracle:
            raise AssertionError(f'Collision-monitor mismatch: {name}')
    domains = [
        [model.Hazard(2,2,2,4)],
        [model.Hazard(1,2,5,6), model.Hazard(3,2,4,6)],
        [model.Hazard(2,2,2,3), model.Hazard(3,2,5,5), model.Hazard(4,2,7,8)],
    ]
    cut_checks = cut_covered = total_plans = 0
    for i, hazards in enumerate(domains):
        case = model.Case(f'exhaustive_{i}',5,tuple(hazards))
        path = tuple((x,2) for x in range(5))
        plans = [p for p in mw.ordered_candidates([path], 3)]
        total_plans += len(plans)
        for p in plans:
            expected = any(independent_bad(p,case,ds,da)
                           for ds in mw.DS for da in mw.DA)
            if expected != mw.analytical_unsafe(p,case):
                raise AssertionError('Analytical predicate diverges from tick-by-tick oracle')
            if not expected:
                continue
            verdict = mw.oracle_verifier(p,case)
            cut = mw.learn_cut(p,case,verdict['witness'],3)
            if not cut.covers(p):
                raise AssertionError('Learned cut does not exclude originating plan')
            cut_checks += 1
            for q in plans:
                if cut.covers(q):
                    cut_covered += 1
                    if not any(independent_bad(q,case,ds,da)
                               for ds in mw.DS for da in mw.DA):
                        raise AssertionError('UNSOUND CUT: safe multi-wait vector excluded')
    # Compare exact minimum-cost guided/naive selection in a manageable domain.
    route = tuple((x,2) for x in range(5))
    strict = model.Case('strict_gain',5,(model.Hazard(1,2,5,6),model.Hazard(3,2,4,6)))
    guided = mw.solve_guided(strict,[route],4,lambda p:mw.oracle_verifier(p,strict),250,'guided')
    naive = mw.solve_guided(strict,[route],4,lambda p:mw.oracle_verifier(p,strict),250,'naive')
    if guided['selected'] is None or guided['selected']['waits'] != [0,4,0] or \
       guided['selected']['worst_case_goal_tick'] != naive['selected']['worst_case_goal_tick']:
        raise AssertionError('Guided and naive do not find the same optimum')
    return {'status':'OFFLINE_MULTIWAIT_AUDIT_PASSED_NOT_RMC',
            'individual_scenario_delay_comparisons': comparisons,
            'exhaustive_vectors': total_plans,
            'certificate_cut_checks': cut_checks,
            'covered_candidate_checks': cut_covered,
            'guided_verifier_calls': guided['checks'],
            'naive_verifier_calls': naive['checks'],
            'minimum_cost': guided['selected']['worst_case_goal_tick']}


def run(jar:Path|None,out:Path,timeout:int)->dict:
    out.mkdir(parents=True,exist_ok=True)
    summary={'status':'IN_PROGRESS', 'analytical': None, 'rmc': [],
             'scope':'bounded point-grid multi-wait model; no physical safety claim'}
    path=out/'validation_summary.json'
    path.write_text(json.dumps(summary,indent=2)+'\n')
    try:
        summary['analytical']=analytical_audit()
        if jar is None:
            summary['status']='OFFLINE_MULTIWAIT_AUDIT_PASSED_NOT_RMC'
            return summary
        if not jar.is_file():
            raise FileNotFoundError(f'RMC JAR not found: {jar}')
        prop=out/'collision.property';prop.write_text(rmc.PROPERTY,encoding='utf-8')
        for name,case,plan in cases():
            model_text=mw.generate_model(plan,case)
            t0=time.perf_counter()
            report=rmc.verify_one(jar,model_text,prop,out/name,timeout)
            parsed=mw.parse_report(report,plan,case)
            expected='assertion failed' if mw.analytical_unsafe(plan,case) else 'satisfied'
            if parsed['rmc_result'] != expected:
                raise AssertionError(f'RMC/oracle mismatch for {name}: {parsed["rmc_result"]} != {expected}')
            if parsed['rmc_result']=='assertion failed':
                mw.learn_cut(plan,case,parsed['witness'],max(plan.waits))
            result={'name':name,'expected':expected,'verdict':parsed['rmc_result'],
                    'states':parsed['states'],'transitions':parsed['transitions'],
                    'seconds':round(time.perf_counter()-t0,3),
                    'witness_kind':parsed.get('witness',{}).get('kind'),
                    'source_sha256':hashlib.sha256(model_text.encode()).hexdigest(),
                    'report':str(report)}
            summary['rmc'].append(result)
            print('RMC PASS',name,expected,parsed['states'],'states',flush=True)
        summary['status']='RMC_MULTIWAIT_EXTENDED_PASSED'
        return summary
    except Exception as exc:
        summary['status']='INCONCLUSIVE_OR_FAILED'
        summary['error']=f'{type(exc).__name__}: {exc}'
        raise
    finally:
        path.write_text(json.dumps(summary,indent=2)+'\n')


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rmc',type=Path,help='Optional local RMC 2.15 JAR')
    parser.add_argument('--out',type=Path,default=Path('results/multiwait_extended'))
    parser.add_argument('--timeout',type=int,default=180)
    opts=parser.parse_args(argv)
    try:
        summary=run(opts.rmc.expanduser().resolve() if opts.rmc else None,
                    opts.out.expanduser().resolve(),opts.timeout)
    except Exception as exc:
        print('MULTIWAIT_EXTENDED_NOT_VALIDATED:',exc,file=sys.stderr)
        return 2
    print(summary['status'])
    return 0


if __name__=='__main__':
    raise SystemExit(main())
