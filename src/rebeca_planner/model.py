"""Bounded Timed Rebeca point-grid planning engine.

The safety-critical model-generation, parsing, and pruning routines below are
extracted without semantic edits from the previously audited Day 10 source.
This core has no named example world or robot/hardware dependency.
"""
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
from typing import Callable
import xml.etree.ElementTree as ET
DS = (0, 1, 2)
DA = (0, 1)
STRATEGIES = ('naive', 'exact', 'guided')
class Day10Error(RuntimeError):
    pass

@dataclass(frozen=True)
class Hazard:
    x: int
    y: int
    start: int
    end: int
    def as_dict(self): return dict(x=self.x,y=self.y,start=self.start,end=self.end)


@dataclass(frozen=True)
class Case:
    name: str
    n: int
    hazards: tuple[Hazard, ...]


@dataclass(frozen=True)
class Candidate:
    route: str
    wait: int
    path: tuple[tuple[int,int], ...]
    @property
    def steps(self): return len(self.path)-1
    @property
    def worst_case_goal_tick(self): return self.steps+max(DS)+max(DA)+self.wait
    @property
    def id(self): return f'{self.route}_wait{self.wait}'
    def label(self): return {'route':self.route,'wait':self.wait,'moves':self.steps,
                             'worst_case_goal_tick':self.worst_case_goal_tick}


def time_at_step(plan:Candidate,step:int,ds:int,da:int) -> int:
    if step==1: return 1
    return step+plan.wait+ds+da


def collision_witnesses(plan:Candidate,case:Case):
    for ds in DS:
        for da in DA:
            for i,(x,y) in enumerate(plan.path[1:],1):
                t=time_at_step(plan,i,ds,da)
                for hz in case.hazards:
                    if (x,y)==(hz.x,hz.y) and hz.start<=t<=hz.end:
                        yield (i,x,y,t,ds,da,hz)


def residence_witnesses(plan:Candidate,case:Case):
    """Feasible collisions while occupying a cell over discrete ticks [arrival, departure).

    Return (departure_step, old_x, old_y, collision_tick, ds, da, hazard).
    The goal state is checked on arrival; the finite-horizon safety property stops
    at the goal-arrival event (it does not assert post-goal parking safety).
    """
    for ds in DS:
        for da in DA:
            for i in range(1,len(plan.path)):
                x,y=plan.path[i-1]
                start=0 if i==1 else time_at_step(plan,i-1,ds,da)
                end=time_at_step(plan,i,ds,da)  # residence is [start,end)
                for hz in case.hazards:
                    tick=max(start,hz.start)
                    if (x,y)==(hz.x,hz.y) and tick<end and tick<=hz.end:
                        yield (i,x,y,tick,ds,da,hz)


def analytical_unsafe(plan:Candidate,case:Case)->bool:
    return (next(collision_witnesses(plan,case),None) is not None or
            next(residence_witnesses(plan,case),None) is not None)


def generate_model(plan:Candidate,case:Case)->str:
    """Parametric version of Day 7's unified safety model, with the SAME messages.

    One stale observation at first movement; only second command is delayed.
    Discrete scheduled robot moves thereafter occur after(1).
    Safety covers arrival and every occupied integer tick until GOAL arrival,
    including waiting at a previous waypoint (not post-goal parking).
    """
    if plan.path[:2]!=((0,2),(1,2)) or plan.path[-1]!=(case.n-1,2):
        raise Day10Error('Unexpected route endpoints')
    assignments='\n'.join(f'        if (step == {i}) {{ x = {x}; y = {y}; }}'
                          for i,(x,y) in enumerate(plan.path[1:],1))
    conditions=[f'(x == {h.x} && y == {h.y} && actualMoveTime >= {h.start} && actualMoveTime <= {h.end})'
                for h in case.hazards]
    guard=' ||\n            '.join(conditions) if conditions else 'false'
    residence_conditions=[
        f'(prevX == {h.x} && prevY == {h.y} && prevTime <= {h.end} && actualMoveTime > {h.start})'
        for h in case.hazards]
    residence_guard=' ||\n            '.join(residence_conditions) if residence_conditions else 'false'
    moves=plan.steps
    # Keep actor names / state variables identical to Day 7 for auditability.
    return f'''// Day 10 — parametric extension of Day 7's unified nondeterministic model.
// CASE {case.name}, N={case.n}, route={plan.route}, wait={plan.wait}.
// Only SECOND command has varying ds/da; remaining command intervals fixed 1.
// Nondeterminism ?(0,1,2) and ?(0,1) is internal to this ONE model.
// TERMINAL LOOP IS INSTANTANEOUS/ZENO: SAFETY ABSTRACTION ONLY.
// Collision checks cover each half-open residence [previous move, current move).
// Goal is checked at arrival; no post-goal parking guarantee.
reactiveclass ObstacleField(32) {{
    knownrebecs {{ Robot robot; }}
    statevars {{ boolean unsafe; int checkedSteps; int lastCheckedTime; }}
    ObstacleField() {{ unsafe = false; checkedSteps = 0; lastCheckedTime = -1; }}
    // Checks new-cell arrival AND occupancy of previous cell until departure.
    // Integer-time hazard windows are inclusive. Residence is [prevTime,actualMoveTime).
    msgsrv checkPosition(int x, int y, int step, int actualMoveTime,
                          int prevX, int prevY, int prevTime) {{
        checkedSteps = checkedSteps + 1;
        lastCheckedTime = actualMoveTime;
        if (({guard}) || ({residence_guard})) {{ unsafe = true; }}
        robot.checked(step);
    }}
}}
reactiveclass Robot(32) {{
    knownrebecs {{ ObstacleField field; Sensor sensor; }}
    statevars {{ int x; int y; int lastStep; int lastMoveTime;
                int prevX; int prevY; int prevMoveTime;
                int checksAcknowledged; boolean done; }}
    Robot() {{
        x = 0; y = 2; lastStep = 0; lastMoveTime = 0;
        prevX = 0; prevY = 2; prevMoveTime = 0;
        checksAcknowledged = 0; done = false;
        self.move(1) after(1);
    }}
    msgsrv move(int step) {{
        prevX = x; prevY = y; prevMoveTime = lastMoveTime;
{assignments}
        lastStep = step;
        lastMoveTime = now;
        field.checkPosition(x, y, step, now, prevX, prevY, prevMoveTime);
        if (step == 1) {{ sensor.sample(); }}
        if (step > 1 && step < {moves}) {{ self.move(step + 1) after(1); }}
    }}
    msgsrv proceed() {{ self.move(2); }}
    msgsrv checked(int step) {{
        checksAcknowledged = checksAcknowledged + 1;
        if (checksAcknowledged == {moves} && lastStep == {moves}
                && x == {case.n-1} && y == 2) {{
            done = true;
            self.terminalLoop() after(1);
        }}
    }}
    msgsrv terminalLoop() {{
        if (done) {{ self.terminalLoop(); }}
    }}
}}
reactiveclass Controller(16) {{
    knownrebecs {{ Robot robot; }}
    statevars {{ int chosenDa; boolean probeHit; }}
    Controller() {{ chosenDa = -1; probeHit = false; }}
    msgsrv observation(int observedAt, boolean wasFree, int observedDs) {{
        chosenDa = ?(0, 1);
        if (wasFree) {{ robot.proceed() after(chosenDa + {plan.wait}); }}
    }}
}}
reactiveclass Sensor(16) {{
    knownrebecs {{ Controller controller; }}
    statevars {{ int chosenDs; }}
    Sensor() {{ chosenDs = -1; }}
    msgsrv sample() {{
        chosenDs = ?(0, 1, 2);
        controller.observation(now, true, chosenDs) after(1 + chosenDs);
    }}
}}
main {{
    ObstacleField field(robot):();
    Robot robot(field, sensor):();
    Controller controller(robot):();
    Sensor sensor(controller):();
}}
'''


def parse_report(report:Path,plan:Candidate,case:Case)->dict:
    root=ET.parse(report).getroot()
    if root.tag!='model-checking-report': raise Day10Error('Unexpected XML root')
    verdict=(root.findtext('./checked-property/result') or '').strip().lower()
    msg=(root.findtext('./checked-property/message') or '').strip()
    try:
        states=int(root.findtext('./system-info/reached-states') or '')
        transitions=int(root.findtext('./system-info/reached-transitions') or '')
    except ValueError as exc: raise Day10Error('Missing state counters') from exc
    if states<1 or transitions<1: raise Day10Error('Invalid state counters')
    out={'rmc_result':verdict,'states':states,'transitions':transitions,'report':str(report)}
    if verdict=='satisfied':
        if msg: raise Day10Error('Unexpected satisfied assertion message')
        return out
    if verdict!='assertion failed' or msg!='collisionFree':
        raise Day10Error(f'Unexpected RMC verdict {verdict} {msg}')
    trace=root.find('counter-example-trace')
    if trace is None: raise Day10Error('Missing assertion counterexample')
    failures=[t for t in trace.findall('transition') if t.get('destination')=='assertion failed']
    if len(failures)!=1: raise Day10Error('Expected exactly one assertion-failed transition')
    t=failures[0]; message=t.find('messageserver')
    if message is None or message.get('owner')!='field' or message.get('title','').upper()!='CHECKPOSITION':
        raise Day10Error('Unexpected failure message server')
    src=next((x for x in trace.findall('state') if x.get('id')==t.get('source')),None)
    if src is None: raise Day10Error('Missing predecessor state')
    def v(actor,name):
        node=src.find(f"./rebec[@name='{actor}']/statevariables/variable[@name='{name}']")
        if node is None or node.text is None: raise Day10Error(f'Missing witness {name}')
        try: return int(node.text.strip())
        except ValueError as exc: raise Day10Error(f'Invalid witness {name}') from exc
    x,y=v('robot','Robot.x'),v('robot','Robot.y')
    step=v('robot','Robot.lastStep')
    tm=v('robot','Robot.lastMoveTime')
    raw_ds=v('sensor','Sensor.chosenDs')
    raw_da=v('controller','Controller.chosenDa')
    if not (1<=step<=plan.steps):
        raise Day10Error(f'Out-of-domain movement index in witness: step={step}, steps={plan.steps}')
    if step==1:
        # The first move is scheduled at tick 1 before the controller chooses da.
        # The field actor may check it before the sensor chooses ds, too.
        # -1 is the declared uninitialized sentinel, not an invalid delay.
        # Neither delay influences step-1 time, so use feasible canonical values
        # only when representing this pre-choice collision witness downstream.
        if raw_ds not in (-1,*DS) or raw_da not in (-1,*DA):
            raise Day10Error(f'Invalid pre-choice delays in step-1 witness: ds={raw_ds}, da={raw_da}')
        ds=raw_ds if raw_ds in DS else DS[0]
        da=raw_da if raw_da in DA else DA[0]
    else:
        if raw_ds not in DS or raw_da not in DA:
            raise Day10Error(f'Out-of-domain witness at step={step}: ds={raw_ds}, da={raw_da}')
        ds,da=raw_ds,raw_da
    if plan.path[step]!=(x,y) or time_at_step(plan,step,ds,da)!=tm:
        raise Day10Error(f'Counterexample geometry/time mismatch {(x,y,step,tm,raw_ds,raw_da)}')
    hits=[hz for hz in case.hazards if (hz.x,hz.y)==(x,y) and hz.start<=tm<=hz.end]
    if hits:
        # Arrival witness: generalized timing cuts are allowed with the certificate.
        out['witness']={'kind':'arrival','failure_position':[x,y],
                        'failure_step':step,'failure_move_time':tm,
                        'chosen_ds':ds,'chosen_da':da,'raw_chosen_ds':raw_ds,'raw_chosen_da':raw_da,'hazard':hits[0].as_dict()}
        return out
    # The field actor may instead fail because the previous cell was occupied
    # sometime between arrival there and departure from it.
    px,py=v('robot','Robot.prevX'),v('robot','Robot.prevY')
    pt=v('robot','Robot.prevMoveTime')
    expected_pt=0 if step==1 else time_at_step(plan,step-1,ds,da)
    if (px,py)!=plan.path[step-1] or pt!=expected_pt or pt>=tm:
        raise Day10Error('Invalid residence witness in RMC trace')
    residence_hits=[hz for hz in case.hazards
                    if (hz.x,hz.y)==(px,py) and max(hz.start,pt)<tm
                    and max(hz.start,pt)<=hz.end]
    if not residence_hits:
        raise Day10Error('RMC counterexample matches neither arrival nor residence collision')
    h=residence_hits[0]
    out['witness']={'kind':'residence','failure_position':[px,py],
                    'failure_step':step,'failure_move_time':tm,
                    'residence_start':pt,'collision_tick':max(pt,h.start),
                    'chosen_ds':ds,'chosen_da':da,'raw_chosen_ds':raw_ds,'raw_chosen_da':raw_da,'hazard':h.as_dict()}
    return out


def learned_cut(plan:Candidate,case:Case,witness:dict,max_wait:int)->tuple[int,int]:
    step=witness['failure_step']; h=Hazard(**witness['hazard'])
    x,y=witness['failure_position']; ds=witness['chosen_ds']; da=witness['chosen_da']
    if h not in case.hazards or not 1<=step<=plan.steps:
        raise Day10Error('Cut witness inconsistent with plan/hazards')
    kind=witness.get('kind','arrival')
    if kind=='residence':
        prev=0 if step==1 else time_at_step(plan,step-1,ds,da)
        nxt=time_at_step(plan,step,ds,da)
        if ((x,y)!=plan.path[step-1] or
            witness['failure_move_time']!=nxt or
            witness.get('residence_start')!=prev or
            witness.get('collision_tick')!=max(prev,h.start) or
            max(prev,h.start)>=nxt or max(prev,h.start)>h.end):
            raise Day10Error('Invalid residence-cut certificate')
        # Conservative exact-candidate fallback. Generalized residence cuts
        # require a separate witness-preservation proof.
        return plan.wait,plan.wait
    if kind!='arrival' or (x,y)!=plan.path[step]:
        raise Day10Error('Invalid arrival-cut witness')
    if step==1:
        if witness['failure_move_time']!=1 or not h.start<=1<=h.end:
            raise Day10Error('Bad step1 witness')
        lo,hi=0,max_wait
    else:
        expected=step+plan.wait+ds+da
        if witness['failure_move_time']!=expected or not h.start<=expected<=h.end:
            raise Day10Error('Invalid cut time')
        offset=step+ds+da
        lo=max(0,h.start-offset);hi=min(max_wait,h.end-offset)
    if not lo<=plan.wait<=hi: raise Day10Error('Cut must include observed counterexample')
    return lo,hi


def run_strategy(strategy:str,pool:list[Candidate],case:Case,
                 verifier:Callable[[Candidate],dict],max_wait:int)->dict:
    if strategy not in STRATEGIES: raise ValueError('Unknown strategy')
    cuts:list[tuple[str,int,int]]=[]
    events=[]
    selected=None
    for p in pool:
        if strategy=='guided' and any(r==p.route and lo<=p.wait<=hi for r,lo,hi in cuts):
            events.append({'candidate':p.id,'decision':'CERTIFIED_PRUNED'})
            continue
        verdict=verifier(p)
        if verdict.get('rmc_result') not in ('satisfied','assertion failed'):
            raise Day10Error('Unknown verification outcome')
        if (verdict['rmc_result']=='assertion failed') != analytical_unsafe(p,case):
            raise Day10Error(f'RMC/theoretical timing-model mismatch for {case.name}/{p.id}')
        event={'candidate':p.id,'decision':'RMC_VERIFIED',
               'rmc_result':verdict['rmc_result'],
               'states':verdict.get('states',0),'transitions':verdict.get('transitions',0),
               'seconds':verdict.get('seconds',0),'report':verdict.get('report')}
        if verdict['rmc_result']=='satisfied':
            selected=p
            events.append(event)
            break
        if strategy=='guided':
            wit=verdict.get('witness')
            if wit is None: raise Day10Error('No witness for certified repair')
            lo,hi=learned_cut(p,case,wit,max_wait)
            # Exhaustive candidate-space sanity check, not a general formal theorem.
            for c in pool:
                if c.route==p.route and lo<=c.wait<=hi and not analytical_unsafe(c,case):
                    raise Day10Error(f'Unsafe learning: would prune safe candidate {c.id}')
            cuts.append((p.route,lo,hi))
            event['certified_cut']={'route':p.route,'min_wait':lo,'max_wait':hi}
        events.append(event)
    verified=[e for e in events if e['decision']=='RMC_VERIFIED']
    return {
        'strategy':strategy,
        'selected':selected.label() if selected else None,
        'rmc_calls':len(verified),
        'failed':sum(e['rmc_result']=='assertion failed' for e in verified),
        'pruned':sum(e['decision']=='CERTIFIED_PRUNED' for e in events),
        'states_sum':sum(e['states'] for e in verified),
        'transitions_sum':sum(e['transitions'] for e in verified),
        'selected_states':verified[-1]['states'] if selected else None,
        'selected_transitions':verified[-1]['transitions'] if selected else None,
        'build_verify_seconds':round(sum(e['seconds'] for e in verified),6),
        'learned_cuts':[dict(route=r,min_wait=lo,max_wait=hi) for r,lo,hi in cuts],
        'events':events,
    }


def oracle_verifier(plan:Candidate,case:Case)->dict:
    """Test-only. Never describe as RMC-based measurements."""
    w=next(collision_witnesses(plan,case),None)
    if w is not None:
        step,x,y,t,ds,da,h=w
        return {'rmc_result':'assertion failed','states':1,'transitions':1,'seconds':0.0,
                'witness':{'kind':'arrival','failure_position':[x,y],
                           'failure_step':step,'failure_move_time':t,
                           'chosen_ds':ds,'chosen_da':da,'hazard':h.as_dict()}}
    w=next(residence_witnesses(plan,case),None)
    if w is not None:
        step,x,y,tick,ds,da,h=w
        departure=time_at_step(plan,step,ds,da)
        arrival=0 if step==1 else time_at_step(plan,step-1,ds,da)
        return {'rmc_result':'assertion failed','states':1,'transitions':1,'seconds':0.0,
                'witness':{'kind':'residence','failure_position':[x,y],
                           'failure_step':step,'failure_move_time':departure,
                           'residence_start':arrival,'collision_tick':tick,
                           'chosen_ds':ds,'chosen_da':da,'hazard':h.as_dict()}}
    return {'rmc_result':'satisfied','states':1,'transitions':1,'seconds':0.0}
