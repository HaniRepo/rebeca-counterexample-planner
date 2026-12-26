"""Pure-Python, hardware-free staged Timed Rebeca dashboard state.

Every revision creates a new *generated model*. Rebeca does not mutate itself;
Python regenerates a distinct Timed Rebeca source from known hazards and a
route-dependent wait vector. The oracle predicts safety but cannot certify it.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import csv
import difflib
import hashlib
import json
from pathlib import Path
from typing import Optional

from . import grid, multiwait as mw, model, rmc


MAX_HAZARDS = 50


@dataclass
class Revision:
    index: int
    label: str
    route: str
    path: tuple[tuple[int, int], ...]
    waits: tuple[int, ...]
    hazards: tuple[model.Hazard, ...]
    grid_size: int
    source: str
    source_sha256: str
    diff: str
    analytical: str
    rmc_result: Optional[str] = None
    rmc_states: Optional[int] = None
    rmc_transitions: Optional[int] = None
    rmc_seconds: Optional[float] = None
    rmc_error: Optional[str] = None
    rmc_witness: Optional[dict] = None
    learned_cut: Optional[dict] = None
    rmc_report: Optional[str] = None
    evidence_kind: str = 'NOT_CHECKED'
    oracle_witness: Optional[dict] = None
    suggested_cut: Optional[dict] = None
    search_context: dict = field(default_factory=dict)

    def candidate(self) -> mw.MultiWaitCandidate:
        return mw.MultiWaitCandidate(self.route, self.waits, self.path)

    def case(self) -> model.Case:
        return model.Case('interactive', self.grid_size, self.hazards)

    def summary(self) -> dict:
        return {
            'stage': self.index, 'change': self.label, 'route': self.route,
            'path': [list(x) for x in self.path], 'waits': list(self.waits),
            'hazards': [h.as_dict() for h in self.hazards],
            'model_sha256': self.source_sha256,
            'analytical_prediction_NOT_RMC': self.analytical,
            'evidence_kind': self.evidence_kind,
            'rmc_verdict': self.rmc_result, 'states': self.rmc_states,
            'transitions': self.rmc_transitions, 'seconds': self.rmc_seconds,
            'witness': self.rmc_witness, 'cut': self.learned_cut,
            'analytical_witness_NOT_RMC': self.oracle_witness,
            'analytical_suggested_cut_NOT_RMC': self.suggested_cut,
            'error': self.rmc_error, 'report': self.rmc_report,
            'search_context': self.search_context,
        }


class ModelHistory:
    def __init__(self, grid_size: int = 5, max_routes: int = 12,
                 max_wait: int = 4, title: str = 'Custom scenario'):
        if not (5 <= grid_size <= 10 and 1 <= max_routes <= 30 and 0 <= max_wait <= 12):
            raise ValueError('Grid 5..10, routes 1..30, max_wait 0..12')
        self.grid_size = grid_size
        self.max_routes = max_routes
        self.max_wait = max_wait
        self.title = title
        self.paths = grid.k_shortest_prefix_paths(grid_size, max_routes)
        self.revisions: list[Revision] = []
        self.current_index = 0
        self.append('Initial empty model', route='direct', waits=(0,) * (len(self.paths[0]) - 2), hazards=())

    def _index_for_route(self, route: str) -> int:
        if route == 'direct':
            return 0
        if not route.startswith('auto_') or not route[5:].isdigit():
            raise ValueError('Invalid route ID')
        index = int(route[5:])
        if index <= 0 or index >= len(self.paths):
            raise ValueError('Route not in configured path domain')
        return index

    @property
    def active(self) -> Revision:
        return self.revisions[self.current_index]

    def append(self, label: str, *, route: str | None = None,
               waits: tuple[int, ...] | None = None,
               hazards: tuple[model.Hazard, ...] | None = None) -> Revision:
        if self.revisions:
            base = self.active
            route = base.route if route is None else route
            hazards = base.hazards if hazards is None else hazards
        else:
            route = 'direct' if route is None else route
            hazards = () if hazards is None else hazards
        idx = self._index_for_route(route)
        path = self.paths[idx]
        if waits is None:
            waits = (0,) * (len(path) - 2) if not self.revisions else self.active.waits
            if len(waits) != len(path) - 2:
                waits = (0,) * (len(path) - 2)
        waits = tuple(waits)
        if len(waits) != len(path) - 2 or any(type(w) is not int or not 0 <= w <= self.max_wait for w in waits):
            raise ValueError(f'Provide {len(path)-2} integer waits, each 0..{self.max_wait}')
        if len(hazards) > MAX_HAZARDS:
            raise ValueError(f'Maximum {MAX_HAZARDS} timed obstacle records')
        for h in hazards:
            if not (0 <= h.x < self.grid_size and 0 <= h.y < self.grid_size and
                    0 <= h.start <= h.end <= 10_000):
                raise ValueError('Obstacle cell/time outside valid bounds')
        candidate = mw.MultiWaitCandidate(route, waits, path)
        case = model.Case('interactive', self.grid_size, hazards)
        source = mw.generate_model(candidate, case)
        previous = self.active.source if self.revisions else ''
        changes = ''.join(difflib.unified_diff(
            previous.splitlines(keepends=True), source.splitlines(keepends=True),
            fromfile='previous_model.rebeca', tofile='updated_model.rebeca', n=3,
        )) if self.revisions else '// First generated model\n'
        self.revisions = self.revisions[:self.current_index+1] if self.revisions else []
        revision = Revision(
            index=len(self.revisions), label=label, route=route, path=path,
            waits=waits, hazards=hazards, grid_size=self.grid_size,
            source=source, source_sha256=hashlib.sha256(source.encode()).hexdigest(),
            diff=changes, analytical=('UNSAFE' if mw.analytical_unsafe(candidate, case) else 'SAFE'),
        )
        self.revisions.append(revision)
        self.current_index = revision.index
        return revision

    def select(self, index: int) -> Revision:
        if not 0 <= index < len(self.revisions):
            raise IndexError(index)
        self.current_index = index
        return self.active

    def add_hazard(self, x: int, y: int, start: int, end: int) -> Revision:
        h = model.Hazard(x, y, start, end)
        return self.append(f'Observed/added hazard ({x},{y}) at ticks [{start},{end}]',
                           hazards=self.active.hazards + (h,))

    def delete_hazard(self, index: int) -> Revision:
        hazards = list(self.active.hazards)
        if not 0 <= index < len(hazards):
            raise IndexError(index)
        h = hazards.pop(index)
        return self.append(f'Removed modeled hazard ({h.x},{h.y}) [{h.start},{h.end}]',
                           hazards=tuple(hazards))

    def update_waits(self, waits: tuple[int, ...]) -> Revision:
        return self.append('Changed waypoint waits to ' + repr(list(waits)), waits=waits)

    def update_route(self, route: str) -> Revision:
        return self.append(f'Selected route {route}', route=route,
                           waits=(0,) * (len(self.paths[self._index_for_route(route)]) - 2))

    def append_candidate(self, plan: mw.MultiWaitCandidate, label: str,
                         result: dict | None = None, kind: str = 'ORACLE_ONLY_NOT_RMC') -> Revision:
        rev = self.append(label, route=plan.route, waits=plan.waits)
        if result is not None:
            set_verification(rev, result, kind, self.max_wait)
        return rev


def set_verification(rev: Revision, result: dict, evidence_kind: str,
                     max_wait: int, seconds: float | None = None) -> None:
    """Store checked evidence only if it is valid for this exact source/plan.

    The caller of this function must have invoked RMC on rev.source when
    evidence_kind='FRESH_RMC'. No oracle verdict becomes RMC evidence.
    """
    if evidence_kind not in ('FRESH_RMC', 'ORACLE_ONLY_NOT_RMC'):
        raise ValueError('Invalid evidence kind')
    value = result.get('rmc_result')
    if value not in ('satisfied', 'assertion failed'):
        raise ValueError('Inconclusive verifier result')
    predicted = 'assertion failed' if rev.analytical == 'UNSAFE' else 'satisfied'
    if value != predicted:
        raise ValueError('Verifier and analytical predicate disagree')
    cut = None
    if value == 'assertion failed':
        if 'witness' not in result:
            raise ValueError('Missing checked collision certificate')
        cut = mw.learn_cut(rev.candidate(), rev.case(), result['witness'], max_wait).as_dict()
    real = evidence_kind == 'FRESH_RMC'
    rev.evidence_kind = evidence_kind
    rev.rmc_result = value if real else None
    rev.rmc_states = result.get('states') if evidence_kind == 'FRESH_RMC' else None
    rev.rmc_transitions = result.get('transitions') if evidence_kind == 'FRESH_RMC' else None
    # Guided-search runs carry their elapsed time in the checked result.
    if real and seconds is None:
        seconds = result.get('seconds')
    if real and seconds is not None and (not isinstance(seconds, (int, float)) or seconds < 0):
        raise ValueError('Invalid RMC duration')
    rev.rmc_seconds = seconds if real else None
    rev.rmc_report = result.get('report') if evidence_kind == 'FRESH_RMC' else None
    rev.rmc_witness = result.get('witness') if real else None
    rev.learned_cut = cut if real else None
    rev.oracle_witness = result.get('witness') if not real else None
    rev.suggested_cut = cut if not real else None
    rev.rmc_error = None


def run_rmc(rev: Revision, jar: Path, folder: Path, timeout: int,
            max_wait: int) -> dict:
    """Real RMC 2.15 invocation; safe failure is INCONCLUSIVE not SAFE."""
    import time
    if not jar.is_file():
        raise FileNotFoundError(f'RMC jar not found: {jar}')
    if not 10 <= timeout <= 3600:
        raise ValueError('RMC timeout must be 10..3600 seconds')
    folder.mkdir(parents=True, exist_ok=True)
    prop = folder / 'collision.property'
    prop.write_text(rmc.PROPERTY, encoding='utf-8')
    t0 = time.perf_counter()
    report = rmc.verify_one(jar, rev.source, prop, folder, timeout)
    seconds = round(time.perf_counter() - t0, 3)
    parsed = mw.parse_report(report, rev.candidate(), rev.case())
    parsed['seconds'] = seconds
    parsed['report'] = str(report)
    # Avoid assuming 'satisfied' means safe if source/parser/oracle disagree.
    set_verification(rev, parsed, 'FRESH_RMC', max_wait, seconds)
    (folder / 'evidence.json').write_text(json.dumps(rev.summary(), indent=2) + '\n')
    return parsed


def export_history(history: ModelHistory, folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / 'statistics.csv').open('w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(['stage', 'change', 'route', 'wait_vector', 'obstacles',
                         'analytical_NOT_RMC', 'evidence_type', 'rmc_verdict',
                         'rmc_states', 'rmc_transitions', 'rmc_seconds', 'source_sha256'])
        for stage in history.revisions:
            writer.writerow([stage.index, stage.label, stage.route, ';'.join(map(str, stage.waits)),
                             len(stage.hazards), stage.analytical, stage.evidence_kind,
                             stage.rmc_result or '', stage.rmc_states if stage.rmc_states is not None else '',
                             stage.rmc_transitions if stage.rmc_transitions is not None else '',
                             stage.rmc_seconds if stage.rmc_seconds is not None else '', stage.source_sha256])
    for stage in history.revisions:
        base = folder / f'stage_{stage.index:03d}'
        base.mkdir(exist_ok=True)
        (base / 'candidate.rebeca').write_text(stage.source, encoding='utf-8')
        (base / 'changes_from_previous.diff').write_text(stage.diff, encoding='utf-8')
        (base / 'stage.json').write_text(json.dumps(stage.summary(), indent=2) + '\n', encoding='utf-8')
    (folder / 'collision.property').write_text(rmc.PROPERTY, encoding='utf-8')
    (folder / 'scenario.json').write_text(json.dumps({
        'title': history.title, 'grid_size': history.grid_size, 'max_routes': history.max_routes,
        'max_wait': history.max_wait, 'stages': [s.summary() for s in history.revisions],
    }, indent=2) + '\n', encoding='utf-8')
    return folder



def movement_timeline(rev: Revision, ds: int = 0, da: int = 0) -> list[int]:
    """Integer entry times from the exact multi-wait model; time 0 is start."""
    return [mw.time_at_step(rev.candidate(), j, ds, da)
            for j in range(len(rev.path))]


def replay_explanation(rev: Revision, tick: int, ds: int = 0, da: int = 0) -> dict:
    """Explain a single *illustrative* delay realization, never universal safety."""
    times = movement_timeline(rev, ds, da)
    if not 0 <= tick <= times[-1]:
        raise ValueError('Tick outside the selected delay execution')
    entered = max(i for i, t in enumerate(times) if t <= tick)
    position, collision = position_and_collision(rev, tick, ds, da)
    active = [h.as_dict() for h in rev.hazards
              if (h.x, h.y) == position and h.start <= tick <= h.end]
    upcoming = None
    remaining = 0
    wait = 0
    if entered < len(times) - 1:
        upcoming = entered + 1
        remaining = times[upcoming] - tick
        if upcoming >= 2:
            wait = rev.waits[upcoming-2]
    if collision:
        explanation = f'COLLISION at {position}: timed obstacle active at tick {tick}.'
    elif entered == len(times) - 1:
        explanation = f'GOAL reached at {position} on tick {times[-1]} for this delay choice.'
    elif wait > 0:
        explanation = (f'WAITING at {position}: intentional w{upcoming}={wait}; '
                       f'enter cell {rev.path[upcoming]} at tick {times[upcoming]} '
                       f'({remaining} tick(s) remaining).')
    elif upcoming == 2 and (ds + da) > 0:
        explanation = (f'SENSOR/ACTUATOR DELAY at {position}: ds={ds}, da={da}; '
                       f'next entry at tick {times[upcoming]}.')
    else:
        explanation = (f'At {position}; enter {rev.path[upcoming]} at tick '
                       f'{times[upcoming]} ({remaining} tick(s) remaining).')
    return {'tick': tick, 'position': list(position), 'collision': collision,
            'active_hazards_at_position': active, 'movement_entry_ticks': times,
            'entered_step': entered, 'next_step': upcoming, 'remaining_ticks': remaining,
            'intentional_wait_before_next_move': wait,
            'explanation': explanation,
            'trace_scope': 'ONE_DELAY_REALIZATION_NOT_UNIVERSAL_RMC'}


def revision_explanation(rev: Revision, previous: Revision | None = None) -> str:
    """Grounded readable explanation with strict RMC-vs-oracle separation."""
    lines = [f'STAGE {rev.index} — {rev.label}']
    if previous is None:
        lines.append('Initial generated Rebeca model; the environment has no observed hazards.')
    else:
        old = set(previous.hazards)
        new = set(rev.hazards)
        added = sorted(new-old, key=lambda h:(h.x,h.y,h.start,h.end))
        removed = sorted(old-new, key=lambda h:(h.x,h.y,h.start,h.end))
        if added:
            lines.append('MODEL UPDATE: added ' + '; '.join(
                f'cell ({h.x},{h.y}) at ticks [{h.start},{h.end}]' for h in added) +
                '. The generated ObstacleField checks these timed positions.')
        if removed:
            lines.append('MODEL UPDATE: removed ' + '; '.join(
                f'cell ({h.x},{h.y}) at ticks [{h.start},{h.end}]' for h in removed) + '.')
        if rev.route != previous.route:
            lines.append(f'SPATIAL REPAIR: route {previous.route} → {rev.route}; '
                         f'{len(previous.path)-1} → {len(rev.path)-1} movements.')
        if rev.waits != previous.waits:
            bits=[]
            for j, newwait in enumerate(rev.waits, 2):
                oldwait = previous.waits[j-2] if j-2 < len(previous.waits) else None
                if oldwait != newwait:
                    bits.append(f'w{j}: {oldwait if oldwait is not None else "—"} → {newwait}')
            lines.append('TEMPORAL REPAIR: ' + ', '.join(bits) +
                         '. Each changed wait changes its Timed Rebeca after(...) schedule.')
        if not (added or removed or rev.route != previous.route or rev.waits != previous.waits):
            lines.append('Same obstacle model, route and waits: checker evaluates this candidate.')
    lines.append('CANDIDATE: '+rev.route+', waits '+str(list(rev.waits))+
                 f', modeled worst-case arrival tick {rev.candidate().worst_case_goal_tick}.')
    ctx=rev.search_context
    if ctx:
        lines.append(f'GUIDED SEARCH: actual candidate check #{ctx.get("check_number", "?")} '
                     f'({ctx.get("mode", "unknown")}); certified earlier exclusions skipped '
                     f'{ctx.get("skipped_before_this_check",0)} candidate(s) since the previous check.')
    if rev.evidence_kind == 'FRESH_RMC':
        lines.append(f'RMC VERDICT: {rev.rmc_result.upper()}; '
                     f'{rev.rmc_states} reached states, {rev.rmc_transitions} transitions'+
                     (f', {rev.rmc_seconds:.3f}s.' if rev.rmc_seconds is not None else '.'))
    else:
        lines.append(f'ANALYTICAL PREDICTION ONLY: {rev.analytical}; '
                     'RMC has not certified this stage.' if rev.evidence_kind == 'NOT_CHECKED' else
                     f'ANALYTICAL/ORACLE ONLY: {rev.analytical}; no RMC certificate.')
    witness=rev.rmc_witness if rev.evidence_kind=='FRESH_RMC' else rev.oracle_witness
    if witness:
        hazard=witness.get('hazard',{})
        lines.append(f'COUNTEREXAMPLE ({witness.get("kind", "?")}): '
                     f'step {witness.get("failure_step", "?")}, cell '
                     f'{tuple(witness.get("failure_position",()))}, '
                     f'hazard [{hazard.get("start","?")},{hazard.get("end","?")}], '
                     f'ds={witness.get("chosen_ds","?")}, da={witness.get("chosen_da","?")}. '
                     'This is an unsafe *candidate model*, not a physical robot collision.')
    cut=rev.learned_cut if rev.evidence_kind=='FRESH_RMC' else rev.suggested_cut
    if cut:
        if cut.get('kind')=='arrival_prefix':
            step=cut['step'];lo=cut['min_prefix_sum'];hi=cut['max_prefix_sum']
            formula='fixed first-move collision' if step==1 else f'sum(w2..w{step}) in [{lo},{hi}]'
            lines.append(f'LEARNED EXCLUSION ({"RMC-CERTIFIED" if rev.learned_cut else "ORACLE-SUGGESTED"}): '
                         f'route {cut["route"]}, {formula}. The planner skips only candidates covered by this cut.')
        else:
            lines.append(f'LEARNED EXCLUSION ({"RMC-CERTIFIED" if rev.learned_cut else "ORACLE-SUGGESTED"}): '
                         'exact original wait vector only (residence-collision fallback).')
    if rev.rmc_result=='satisfied':
        lines.append('ACCEPT: no collision was found across the modeled nondeterministic runs; '
                     'the safety claim does not extend to physical robots.')
    elif witness:
        lines.append('REJECT: learn the validated exclusion and try the next least-cost candidate.')
    if ctx.get('search_status'):
        lines.append('SEARCH OUTCOME: '+str(ctx['search_status'])+
                     f'; {ctx.get("total_checks","?")} checks and '
                     f'{ctx.get("total_pruned","?")} pruned candidates across this search.')
    return '\n'.join(lines)


def presets() -> dict[str, ModelHistory]:
    """Three non-robot, scripted scenarios. Obstacle discovery is injected externally."""
    first = ModelHistory(title='A · Multi-wait and two timed hazards', max_routes=12)
    first.add_hazard(1, 2, 5, 6)
    first.add_hazard(3, 2, 4, 6)
    first.update_waits((0, 4, 0))

    second = ModelHistory(title='B · Moving occupancy schedule (known timed cells)')
    for x, y, a, b in ((2, 0, 1, 1), (2, 1, 2, 2), (2, 2, 3, 4), (2, 3, 5, 6)):
        second.add_hazard(x, y, a, b)
    # Pick a safe candidate from the existing bounded route domain.
    best = next((p for p in mw.ordered_candidates(second.paths, second.max_wait)
                 if not mw.analytical_unsafe(p, second.active.case())), None)
    if best is not None:
        second.append_candidate(best, 'Analytical safe candidate (not yet RMC-certified)')

    third = ModelHistory(title='C · Scripted obstacle discovery at tick 1')
    third.add_hazard(2, 2, 2, 80)
    third.update_waits((2, 0, 0))
    best = next((p for p in mw.ordered_candidates(third.paths, third.max_wait)
                 if not mw.analytical_unsafe(p, third.active.case())), None)
    if best is not None:
        third.append_candidate(best, 'Analytical repair candidate (not yet RMC-certified)')
    for x in (first, second, third):
        x.select(0)
    return {'A · Multi-wait': first, 'B · Moving timed cells': second, 'C · Discovery and repair': third}


def position_and_collision(rev: Revision, tick: int, ds: int = 0, da: int = 0) -> tuple[tuple[int,int], bool]:
    p = rev.candidate()
    if ds not in mw.DS or da not in mw.DA:
        raise ValueError('Invalid delay choice')
    last_step = 0
    for step in range(1, p.steps+1):
        if mw.time_at_step(p, step, ds, da) <= tick:
            last_step = step
    point = p.path[last_step]
    collision = any((h.x, h.y) == point and h.start <= tick <= h.end
                    for h in rev.hazards) if tick <= mw.time_at_step(p,p.steps,ds,da) else False
    return point, collision


def svg_snapshot(rev: Revision, tick: int = 3, ds: int = 0, da: int = 0) -> str:
    from html import escape
    n = rev.grid_size
    cell=54
    pad=42
    width=pad*2+n*cell
    pos,collision = position_and_collision(rev,tick,ds,da)
    active = {(h.x,h.y) for h in rev.hazards if h.start <= tick <= h.end}
    ever = {(h.x,h.y) for h in rev.hazards}
    lines=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{width+34}" viewBox="0 0 {width} {width+34}">',
           '<rect width="100%" height="100%" fill="#f8fafc"/>',
           f'<text x="{pad}" y="22" font-family="sans-serif" font-size="13" fill="#334155">{escape(rev.label)} · tick {tick} · ds={ds} da={da}</text>']
    for y in range(n):
        for x in range(n):
            fill = '#fecaca' if (x,y) in active else '#fef3c7' if (x,y) in ever else '#ffffff'
            lines.append(f'<rect x="{pad+x*cell}" y="{pad+y*cell}" width="{cell}" height="{cell}" fill="{fill}" stroke="#cbd5e1"/>')
    coords=' '.join(f'{pad+x*cell+cell//2},{pad+y*cell+cell//2}' for x,y in rev.path)
    lines.append(f'<polyline points="{coords}" fill="none" stroke="#2563eb" stroke-width="4" stroke-linecap="round" stroke-linejoin="round" opacity=".8"/>')
    for point,letter,color in ((rev.path[0],'S','#16a34a'),(rev.path[-1],'G','#9333ea'),(pos,'! ' if collision else 'R','#dc2626' if collision else '#0369a1')):
        x,y=point; xx=pad+x*cell+cell/2; yy=pad+y*cell+cell/2
        lines.append(f'<circle cx="{xx}" cy="{yy}" r="16" fill="{color}"/><text x="{xx}" y="{yy+5}" font-family="sans-serif" font-size="14" fill="white" text-anchor="middle" font-weight="bold">{letter.strip()}</text>')
    lines.append('</svg>')
    return '\n'.join(lines)+'\n'


# Keep the SVG tied to the exact same stage record as the .rebeca file.
_export_history_without_maps = export_history

def export_history(history: ModelHistory, folder: Path) -> Path:
    result = _export_history_without_maps(history, folder)
    for rev in history.revisions:
        path = folder / f'stage_{rev.index:03d}' / 'map.svg'
        path.write_text(svg_snapshot(rev, tick=min(3,rev.candidate().worst_case_goal_tick)), encoding='utf-8')
    return result
