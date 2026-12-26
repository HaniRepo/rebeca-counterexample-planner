"""Experimental multi-wait extension of the *unchanged* single-wait planner.

Model-relative integer time, point grid, finite occupancy windows, and one
nondeterministic sensor/actuator delay pair before movement #2. The paper's
multi-wait theorem is conditional on the generated Timed Rebeca semantics.

Unlike the frozen single-wait module, this module has not yet been validated
with new real RMC 2.15 executions. Its pure-Python oracle/tests are NOT proof.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterator
import heapq
import xml.etree.ElementTree as ET

from . import grid, model as old

DS, DA = old.DS, old.DA
Hazard, Case = old.Hazard, old.Case


class MultiWaitError(ValueError):
    """Invalid candidate, certificate, or tool result: fail closed."""


@dataclass(frozen=True)
class MultiWaitCandidate:
    route: str
    waits: tuple[int, ...]       # (w2, w3, ..., wn)
    path: tuple[tuple[int, int], ...]

    def __post_init__(self):
        if not isinstance(self.route, str) or not self.route:
            raise MultiWaitError('Route identifier is required')
        if len(self.path) < 3 or len(self.waits) != len(self.path) - 2:
            raise MultiWaitError('Exactly one wait per movement 2..n required')
        if any(type(w) is not int or w < 0 for w in self.waits):
            raise MultiWaitError('Waits must be nonnegative integers')

    @property
    def steps(self) -> int:
        return len(self.path) - 1

    @property
    def worst_case_goal_tick(self) -> int:
        return self.steps + sum(self.waits) + max(DS) + max(DA)

    @property
    def id(self) -> str:
        return self.route + '_w_' + '-'.join(map(str, self.waits))

    def label(self) -> dict:
        return {'route': self.route, 'waits': list(self.waits),
                'moves': self.steps, 'worst_case_goal_tick': self.worst_case_goal_tick,
                'id': self.id}


def time_at_step(plan: MultiWaitCandidate, step: int, ds: int, da: int) -> int:
    if step < 0 or step > plan.steps or ds not in DS or da not in DA:
        raise MultiWaitError('Out-of-domain movement or delay')
    if step == 0:
        return 0
    if step == 1:
        return 1
    return step + sum(plan.waits[:step-1]) + ds + da


def collision_witnesses(plan: MultiWaitCandidate, case: Case) -> Iterator[tuple]:
    for ds in DS:
        for da in DA:
            for i, (x, y) in enumerate(plan.path[1:], 1):
                t = time_at_step(plan, i, ds, da)
                for hz in case.hazards:
                    if (x, y) == (hz.x, hz.y) and hz.start <= t <= hz.end:
                        yield (i, x, y, t, ds, da, hz)


def residence_witnesses(plan: MultiWaitCandidate, case: Case) -> Iterator[tuple]:
    for ds in DS:
        for da in DA:
            for i in range(1, len(plan.path)):
                x, y = plan.path[i-1]
                start = time_at_step(plan, i-1, ds, da)
                end = time_at_step(plan, i, ds, da)
                for hz in case.hazards:
                    tick = max(start, hz.start)
                    if (x, y) == (hz.x, hz.y) and tick < end and tick <= hz.end:
                        yield (i, x, y, tick, ds, da, hz)


def analytical_unsafe(plan: MultiWaitCandidate, case: Case) -> bool:
    return (next(collision_witnesses(plan, case), None) is not None or
            next(residence_witnesses(plan, case), None) is not None)


def generate_model(plan: MultiWaitCandidate, case: Case) -> str:
    """Generate *real Timed Rebeca source* using audited single-wait structure.

    The single-wait generator supplies all actor declarations, nondeterministic
    delays, collision monitors and final acknowledgments unchanged. Only the
    per-step self-message schedule for j>=3 is specialized to 1+w_j.
    """
    scalar = old.Candidate(plan.route, plan.waits[0], plan.path)
    source = old.generate_model(scalar, case)
    needle = (f'        if (step > 1 && step < {plan.steps}) '
              '{ self.move(step + 1) after(1); }')
    if source.count(needle) != 1:
        raise MultiWaitError('Unexpected base generator; refusing unsafe source rewrite')
    schedule = '\n'.join(
        f'        if (step == {j-1}) {{ self.move({j}) after({1 + plan.waits[j-2]}); }}'
        for j in range(3, plan.steps+1))
    source = source.replace(needle, schedule)
    source = source.replace('// Day 10 — parametric extension of Day 7\'s unified nondeterministic model.',
                            '// Multi-wait extension: w2,...,wn are independent bounded waits.')
    source = source.replace('// Only SECOND command has varying ds/da; remaining command intervals fixed 1.',
                            '// Only SECOND command has varying ds/da; later gaps are 1+w_j.')
    source = source.replace(f'route={plan.route}, wait={plan.waits[0]}.',
                            f'route={plan.route}, wait_vector={list(plan.waits)}.')
    return source


def parse_report(report: Path, plan: MultiWaitCandidate, case: Case) -> dict:
    """Validate RMC 2.15 counterexample against the *cumulative* timing law."""
    root = ET.parse(report).getroot()
    if root.tag != 'model-checking-report':
        raise MultiWaitError('Unexpected XML root')
    verdict = (root.findtext('./checked-property/result') or '').strip().lower()
    msg = (root.findtext('./checked-property/message') or '').strip()
    try:
        states = int(root.findtext('./system-info/reached-states') or '')
        transitions = int(root.findtext('./system-info/reached-transitions') or '')
    except ValueError as exc:
        raise MultiWaitError('Missing state counters') from exc
    if states < 1 or transitions < 1:
        raise MultiWaitError('Invalid state counters')
    out = {'rmc_result': verdict, 'states': states, 'transitions': transitions,
           'report': str(report)}
    if verdict == 'satisfied':
        if msg:
            raise MultiWaitError('Unexpected message on satisfied assertion')
        return out
    if verdict != 'assertion failed' or msg != 'collisionFree':
        raise MultiWaitError(f'Unexpected RMC verdict: {verdict} / {msg}')
    trace = root.find('counter-example-trace')
    if trace is None:
        raise MultiWaitError('Missing assertion counterexample')
    failures = [t for t in trace.findall('transition') if t.get('destination') == 'assertion failed']
    if len(failures) != 1:
        raise MultiWaitError('Expected exactly one assertion-failed transition')
    t = failures[0]
    message = t.find('messageserver')
    if message is None or message.get('owner') != 'field' or message.get('title', '').upper() != 'CHECKPOSITION':
        raise MultiWaitError('Unexpected failing handler')
    src = next((s for s in trace.findall('state') if s.get('id') == t.get('source')), None)
    if src is None:
        raise MultiWaitError('Missing predecessor state')

    def v(actor: str, name: str) -> int:
        node = src.find(f"./rebec[@name='{actor}']/statevariables/variable[@name='{name}']")
        if node is None or node.text is None:
            raise MultiWaitError(f'Missing witness {name}')
        try:
            return int(node.text.strip())
        except ValueError as exc:
            raise MultiWaitError(f'Invalid witness {name}') from exc

    x, y = v('robot', 'Robot.x'), v('robot', 'Robot.y')
    step = v('robot', 'Robot.lastStep')
    tm = v('robot', 'Robot.lastMoveTime')
    raw_ds = v('sensor', 'Sensor.chosenDs')
    raw_da = v('controller', 'Controller.chosenDa')
    if not 1 <= step <= plan.steps:
        raise MultiWaitError('Out-of-domain step')
    if step == 1:
        if raw_ds not in (-1, *DS) or raw_da not in (-1, *DA):
            raise MultiWaitError('Invalid step-1 uninitialized delays')
        ds = raw_ds if raw_ds in DS else DS[0]
        da = raw_da if raw_da in DA else DA[0]
    else:
        if raw_ds not in DS or raw_da not in DA:
            raise MultiWaitError('Out-of-domain witness delays')
        ds, da = raw_ds, raw_da
    if plan.path[step] != (x, y) or time_at_step(plan, step, ds, da) != tm:
        raise MultiWaitError('Counterexample geometry/time mismatch')
    hits = [h for h in case.hazards if (h.x, h.y) == (x, y) and h.start <= tm <= h.end]
    if hits:
        out['witness'] = {'kind': 'arrival', 'failure_position': [x,y],
                          'failure_step': step, 'failure_move_time': tm,
                          'chosen_ds': ds, 'chosen_da': da, 'raw_chosen_ds': raw_ds,
                          'raw_chosen_da': raw_da, 'hazard': hits[0].as_dict()}
        return out
    px, py = v('robot', 'Robot.prevX'), v('robot', 'Robot.prevY')
    pt = v('robot', 'Robot.prevMoveTime')
    expected_pt = time_at_step(plan, step-1, ds, da)
    if (px,py) != plan.path[step-1] or pt != expected_pt or pt >= tm:
        raise MultiWaitError('Invalid residence witness')
    residence_hits = [h for h in case.hazards if (h.x,h.y) == (px,py) and
                      max(h.start,pt) < tm and max(h.start,pt) <= h.end]
    if not residence_hits:
        raise MultiWaitError('Witness matches neither arrival nor residence collision')
    h = residence_hits[0]
    out['witness'] = {'kind': 'residence', 'failure_position': [px,py],
                      'failure_step': step, 'failure_move_time': tm,
                      'residence_start': pt, 'collision_tick': max(pt,h.start),
                      'chosen_ds': ds, 'chosen_da': da,
                      'raw_chosen_ds': raw_ds, 'raw_chosen_da': raw_da,
                      'hazard': h.as_dict()}
    return out


@dataclass(frozen=True)
class CertifiedCut:
    route: str
    kind: str                    # 'arrival_prefix' or 'exact'
    step: int
    low: int = 0
    high: int = 0
    waits: tuple[int, ...] = ()

    def covers(self, p: MultiWaitCandidate) -> bool:
        if p.route != self.route:
            return False
        if self.kind == 'exact':
            return p.waits == self.waits
        if self.kind == 'arrival_prefix':
            return self.low <= sum(p.waits[:self.step-1]) <= self.high
        raise MultiWaitError('Invalid cut kind')

    def as_dict(self) -> dict:
        return dict(route=self.route, kind=self.kind, step=self.step,
                    min_prefix_sum=self.low, max_prefix_sum=self.high,
                    exact_waits=list(self.waits) if self.kind == 'exact' else None)


def learn_cut(plan: MultiWaitCandidate, case: Case, witness: dict,
              max_wait: int) -> CertifiedCut:
    """Lemma 5 prefix-sum arrival cut; Lemma 4 exact residence fallback."""
    try:
        kind = witness['kind']
        step = witness['failure_step']
        h = Hazard(**witness['hazard'])
        ds, da = witness['chosen_ds'], witness['chosen_da']
        pos = tuple(witness['failure_position'])
        tm = witness['failure_move_time']
    except (KeyError, TypeError, ValueError) as exc:
        raise MultiWaitError('Malformed counterexample certificate') from exc
    if (type(step) is not int or not 1 <= step <= plan.steps or
        type(ds) is not int or ds not in DS or type(da) is not int or da not in DA or
        h not in case.hazards or any(w > max_wait for w in plan.waits)):
        raise MultiWaitError('Out-of-domain counterexample certificate')
    if tm != time_at_step(plan, step, ds, da):
        raise MultiWaitError('Certificate timestamp mismatch')
    if kind == 'residence':
        prev = time_at_step(plan, step-1, ds, da)
        tick = max(prev, h.start)
        if (pos != plan.path[step-1] or
            witness.get('residence_start') != prev or
            witness.get('collision_tick') != tick or
            not tick < tm or tick > h.end):
            raise MultiWaitError('Invalid residence certificate')
        return CertifiedCut(plan.route, 'exact', step, waits=plan.waits)
    if kind != 'arrival' or pos != plan.path[step] or not h.start <= tm <= h.end:
        raise MultiWaitError('Invalid arrival certificate')
    if step == 1:
        lo, hi = 0, len(plan.waits) * max_wait
    else:
        lo = max(0, h.start - step - ds - da)
        hi = min((step-1)*max_wait, h.end - step - ds - da)
    cut = CertifiedCut(plan.route, 'arrival_prefix', step, lo, hi)
    if not cut.covers(plan):
        raise MultiWaitError('Cut does not contain its originating candidate')
    return cut


def oracle_verifier(plan: MultiWaitCandidate, case: Case) -> dict:
    """Only for tests and illustrative visualization; never an RMC certificate."""
    hit = next(collision_witnesses(plan,case),None)
    if hit is not None:
        step,x,y,t,ds,da,h = hit
        return {'rmc_result':'assertion failed',
                'witness':{'kind':'arrival','failure_step':step,'failure_position':[x,y],
                           'failure_move_time':t,'chosen_ds':ds,'chosen_da':da,
                           'hazard':h.as_dict()}}
    hit = next(residence_witnesses(plan,case),None)
    if hit is not None:
        step,x,y,tick,ds,da,h = hit
        return {'rmc_result':'assertion failed',
                'witness':{'kind':'residence','failure_step':step,'failure_position':[x,y],
                           'failure_move_time':time_at_step(plan,step,ds,da),
                           'residence_start':time_at_step(plan,step-1,ds,da),
                           'collision_tick':tick,'chosen_ds':ds,'chosen_da':da,
                           'hazard':h.as_dict()}}
    return {'rmc_result':'satisfied'}


def ordered_candidates(paths: list[tuple], max_wait: int) -> Iterator[MultiWaitCandidate]:
    """Lazy, globally cost-ordered search. Exact but potentially exponential.

    The generated domain is P = union over routes of [0..W]^(n-1).
    Pop priority (n + sum(w) + 3, route order, wait tuple) realizes the
    theorem's cost-order premise. No vector is generated more than once.
    """
    if type(max_wait) is not int or max_wait < 0:
        raise MultiWaitError('Invalid max_wait')
    heap = []
    seen: list[set[tuple[int,...]]] = []
    for i, path in enumerate(paths):
        init = (0,) * (len(path)-2)
        seen.append({init})
        heapq.heappush(heap,(len(path)-1+3,i,init))
    while heap:
        cost, i, waits = heapq.heappop(heap)
        for j in range(len(waits)):
            if waits[j] >= max_wait:
                continue
            nxt = waits[:j] + (waits[j]+1,) + waits[j+1:]
            if nxt not in seen[i]:
                seen[i].add(nxt)
                heapq.heappush(heap, (cost+1,i,nxt))
        route = 'direct' if i == 0 else f'auto_{i:02d}'
        yield MultiWaitCandidate(route, waits, tuple(paths[i]))


def solve_guided(case: Case, paths: list[tuple], max_wait: int,
                 verifier: Callable[[MultiWaitCandidate],dict],
                 candidate_limit: int=10000, strategy: str='guided') -> dict:
    """Globally minimum-cost conclusive verifier, using certified exclusions.

    A limit or ambiguous verifier return gives INCONCLUSIVE, never UNSAT.
    """
    if strategy not in ('guided','naive','exact'):
        raise MultiWaitError('Strategy must be guided, naive or exact')
    if type(candidate_limit) is not int or candidate_limit < 1:
        raise MultiWaitError('Candidate limit must be positive')
    if not paths:
        raise MultiWaitError('At least one route required')
    cuts: list[CertifiedCut] = []
    events=[]
    selected=None
    examined=0
    actual_checks=0
    pruned=0
    states_sum=transitions_sum=0
    verification_seconds=0.0
    for p in ordered_candidates(paths,max_wait):
        if examined >= candidate_limit:
            status='INCONCLUSIVE_CANDIDATE_LIMIT'
            break
        examined+=1
        if strategy != 'naive' and any(c.covers(p) for c in cuts):
            pruned+=1
            events.append({'candidate':p.id,'decision':'CERTIFIED_PRUNED',
                           'waits':list(p.waits)})
            continue
        verdict=verifier(p)
        actual_checks+=1
        res=verdict.get('rmc_result')
        if res not in ('satisfied','assertion failed'):
            raise MultiWaitError('Inconclusive verifier result; cannot proceed')
        if (res=='assertion failed') != analytical_unsafe(p,case):
            raise MultiWaitError('RMC/analytical-model mismatch: '+p.id)
        states_sum+=verdict.get('states') or 0
        transitions_sum+=verdict.get('transitions') or 0
        verification_seconds+=verdict.get('seconds',0)
        event={'candidate':p.id,'waits':list(p.waits),'cost':p.worst_case_goal_tick,
               'decision':'CHECKED','rmc_result':res,
               'states':verdict.get('states'),'transitions':verdict.get('transitions'),
               'seconds':verdict.get('seconds'),
               'report':verdict.get('report')}
        if res=='satisfied':
            selected=p
            events.append(event)
            status='SAFE_PLAN_SELECTED'
            break
        if strategy != 'naive':
            wit=verdict.get('witness')
            if wit is None:
                raise MultiWaitError('Missing certified counterexample')
            cut=learn_cut(p,case,wit,max_wait) if strategy=='guided' else CertifiedCut(p.route,'exact',0,waits=p.waits)
            cuts.append(cut)
            event['certified_cut']=cut.as_dict()
        events.append(event)
    else:
        status='NO_SAFE_PLAN_IN_DOMAIN'
    return {'status':status,'strategy':strategy,
            'selected':selected.label() if selected else None,
            'selected_path':[list(x) for x in selected.path] if selected else None,
            'total_domain_size':sum((max_wait+1)**(len(p)-2) for p in paths),
            'examined':examined,'checks':actual_checks,'pruned':pruned,
            'states_sum':states_sum,'transitions_sum':transitions_sum,
            'verification_seconds':round(verification_seconds,4),
            'learned_cuts':[c.as_dict() for c in cuts],
            'events':events}
