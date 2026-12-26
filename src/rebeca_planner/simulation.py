"""Hardware-free, reproducible discrete-time planner simulation and visualization.

This module deliberately does not invoke RMC or control a robot. It uses the
independent analytical occupancy oracle already present in the frozen core.
Its output is *not* an RMC safety certificate.
"""
from __future__ import annotations

import argparse
import csv
from html import escape
import json
from pathlib import Path
import sys
from . import model as m, grid
from .cli import load_configuration

MODE = 'ANALYTICAL_SIMULATION_NOT_RMC'


def selected_plan(case: m.Case, k_paths: int, max_wait: int):
    paths, candidates = grid.make_candidates(case.n, k_paths, max_wait)
    result = m.run_strategy('guided', candidates, case,
                            lambda candidate: m.oracle_verifier(candidate, case), max_wait)
    selected = result.get('selected')
    if not selected:
        return candidates, result, None
    matching = [p for p in candidates if p.route == selected['route'] and p.wait == selected['wait']]
    if len(matching) != 1:
        raise AssertionError('Selected plan is not unique')
    plan = matching[0]
    if m.analytical_unsafe(plan, case):
        raise AssertionError('Analytical oracle selected an unsafe plan')
    return candidates, result, plan


def timeline(plan: m.Candidate, case: m.Case, ds: int, da: int) -> list[dict]:
    if ds not in m.DS or da not in m.DA:
        raise ValueError(f'Admissible delays are ds={m.DS}, da={m.DA}')
    steps = [(0, plan.path[0])] + [
        (m.time_at_step(plan, i, ds, da), cell)
        for i, cell in enumerate(plan.path[1:], 1)
    ]
    if any(steps[i][0] <= steps[i-1][0] for i in range(1, len(steps))):
        raise AssertionError('Movement times must strictly increase')
    out = []
    for t in range(steps[-1][0]+1):
        j = max(i for i, (ts, _) in enumerate(steps) if ts <= t)
        x,y = steps[j][1]
        active = [h.as_dict() for h in case.hazards if h.start <= t <= h.end]
        hit = any(h['x'] == x and h['y'] == y for h in active)
        out.append({'tick':t,'step':j,'x':x,'y':y,'active_hazards':active,
                    'collision':hit,'goal':j==plan.steps})
    # The analytical oracle and the discrete replay must agree on existence of a
    # collision for this *particular* delay realization.
    oracle_hit = any(w[4] == ds and w[5] == da for w in m.collision_witnesses(plan, case)) or \
                 any(w[4] == ds and w[5] == da for w in m.residence_witnesses(plan, case))
    if any(row['collision'] for row in out) != oracle_hit:
        raise AssertionError('Discrete replay differs from analytical collision predicate')
    return out


def prepare(input_file: Path, ds: int, da: int) -> dict:
    case,k,w = load_configuration(input_file)
    candidates, search, chosen = selected_plan(case,k,w)
    naive_search = m.run_strategy('naive', candidates, case,
        lambda candidate: m.oracle_verifier(candidate, case), w)
    if naive_search['selected'] != search['selected']:
        raise AssertionError('Naive and guided searches select different plans')
    baseline = next(p for p in candidates if p.route=='direct' and p.wait==0)
    baseline_frames = timeline(baseline, case, ds, da)
    chosen_frames = timeline(chosen,case,ds,da) if chosen else []
    data = {
        'mode': MODE,
        'case': {'name':case.name, 'grid_size':case.n,
                 'hazards':[h.as_dict() for h in case.hazards]},
        'model_assumptions': {
            'type':'point robot, integer time, bounded cardinal grid',
            'delay_scope':'only second movement is nondeterministically delayed',
            'sensor_delays':list(m.DS), 'actuator_delays':list(m.DA),
            'simulation_delay_realization':{'ds':ds,'da':da},
            'safety_horizon':'first tick through goal arrival; no post-goal parking'
        },
        'search': {
            'candidate_count':len(candidates),
            'analytical_checks':search['rmc_calls'],
            'pruned':search['pruned'],
            'failed_checks':search['failed'],
            'cuts':search['learned_cuts'],
            'naive_checks':naive_search['rmc_calls'],
            'guided_checks':search['rmc_calls'],
            'checks_saved':naive_search['rmc_calls']-search['rmc_calls'],
            'oracle_only':True,
        },
        'baseline': {
            'name': baseline.id, 'path':[list(cell) for cell in baseline.path],
            'wait':baseline.wait,'frames':baseline_frames,
            'collision':any(f['collision'] for f in baseline_frames),
            'goal_tick':baseline_frames[-1]['tick'],
        },
        'selected': None if chosen is None else {
            'name':chosen.id, 'route':chosen.route,
            'path':[list(cell) for cell in chosen.path],
            'wait':chosen.wait, 'steps':chosen.steps,
            'worst_case_goal_tick':chosen.worst_case_goal_tick,
            'frames':chosen_frames,
            'collision':any(f['collision'] for f in chosen_frames),
            'goal_tick':chosen_frames[-1]['tick']
        }
    }
    return data


def _svg_body(data: dict, tick: int | None=None, mode: str='selected') -> str:
    """Use a deterministic static SVG map (also embedded into the HTML replay)."""
    n=data['case']['grid_size']
    size=66; ox=72; oy=66
    width=ox*2+n*size; height=oy*2+n*size
    if data['selected'] is None:
        mode='baseline'
    rec=data[mode]
    frames=rec['frames']
    if tick is None:
        tick=frames[-1]['tick'] if frames else 0
    tick=min(max(0,tick),frames[-1]['tick']) if frames else 0
    row=frames[tick]
    def loc(x,y):return ox+(x+.5)*size, oy+(y+.5)*size
    path=rec['path']
    out=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="Discrete grid simulation">',
         f'<rect width="{width}" height="{height}" fill="#fcfcfd"/>',
         f'<text x="{ox}" y="31" font-family="Arial,sans-serif" font-size="18" font-weight="bold" fill="#1f2937">{escape(data["case"]["name"])} — tick {tick}</text>']
    for y in range(n):
        for x in range(n):
            px=ox+x*size; py=oy+y*size
            out.append(f'<rect x="{px}" y="{py}" width="{size}" height="{size}" fill="#ffffff" stroke="#d7dee8"/>')
            out.append(f'<text x="{px+7}" y="{py+15}" font-family="Arial,sans-serif" font-size="10" fill="#7b8795">{x},{y}</text>')
    for hz in data['case']['hazards']:
        active=hz['start']<=tick<=hz['end']
        px=ox+hz['x']*size; py=oy+hz['y']*size
        hazard_fill = '#fda4af' if active else '#fef3c7'
        out.append(f'<rect x="{px+3}" y="{py+3}" width="{size-6}" height="{size-6}" rx="4" fill="{hazard_fill}" fill-opacity="0.85"/>')
        out.append(f'<text x="{px+size/2}" y="{py+size-9}" font-family="Arial,sans-serif" font-size="10" text-anchor="middle" fill="#7c2d12">[{hz["start"]},{hz["end"]}]</text>')
    # Show all of the planned route and the portion already traveled.
    coords=' '.join(f'{loc(x,y)[0]},{loc(x,y)[1]}' for x,y in path)
    out.append(f'<polyline points="{coords}" fill="none" stroke="#2563eb" stroke-width="3" stroke-dasharray="6 5" opacity="0.65"/>')
    traveled=' '.join(f'{loc(x,y)[0]},{loc(x,y)[1]}' for x,y in path[:row['step']+1])
    if row['step']>0:
        out.append(f'<polyline points="{traveled}" fill="none" stroke="#1d4ed8" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/>')
    gx,gy=loc(*path[-1]);sx,sy=loc(*path[0])
    out.append(f'<circle cx="{sx}" cy="{sy}" r="10" fill="#a7f3d0" stroke="#047857" stroke-width="2"/>')
    out.append(f'<circle cx="{gx}" cy="{gy}" r="9" fill="none" stroke="#047857" stroke-width="3"/>')
    x,y=loc(row['x'],row['y'])
    robot_fill = '#dc2626' if row['collision'] else '#2563eb'
    out.append(f'<circle cx="{x}" cy="{y}" r="17" fill="{robot_fill}" stroke="white" stroke-width="3"/>')
    out.append(f'<circle cx="{x}" cy="{y}" r="4" fill="white"/>')
    out.append(f'<text x="{ox}" y="{height-28}" font-family="Arial,sans-serif" font-size="13" fill="#374151">{escape(mode)} route | moves: {rec.get("steps",len(path)-1)} | wait: {rec["wait"]} | status: {"COLLISION" if row["collision"] else "no collision at this tick"}</text>')
    out.append('</svg>')
    return ''.join(out)


def _html(data:dict)->str:
    # Escape sequences which could terminate a script tag in embedded JSON.
    embedded=json.dumps(data,ensure_ascii=True).replace('<','\\u003c').replace('>','\\u003e').replace('&','\\u0026')
    initial_svg=_svg_body(data,0)
    return '''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Offline Timed Rebeca Planning Simulation</title>
<style>
:root{color-scheme:light}body{font-family:system-ui,-apple-system,Segoe UI,sans-serif;margin:0;background:#f4f6fa;color:#17233a}
main{max-width:1050px;margin:26px auto;padding:0 20px}.panel{background:white;border:1px solid #dfe4ec;border-radius:12px;padding:20px;margin-top:16px}
small,.muted{color:#5d6a80}.tag{display:inline-block;background:#ffedd5;color:#92400e;padding:5px 9px;border-radius:12px;font-size:12px;font-weight:700}
.grid{display:grid;grid-template-columns: minmax(0,2fr) minmax(260px,1fr);gap:20px}@media(max-width:750px){.grid{grid-template-columns:1fr}}
#plot svg{width:100%;height:auto}.controls{display:flex;flex-wrap:wrap;gap:12px;align-items:center;margin-top:14px}
button,select{padding:9px 14px;border:1px solid #b5c3d6;border-radius:8px;background:white;cursor:pointer}
button:hover{background:#e5eefa}input[type=range]{width:100%} .metric{font-size:23px;font-weight:700;margin:5px 0 15px}
.legend{font-size:13px;margin:12px 0;line-height:1.75} .mono{font-family:ui-monospace,monospace;font-size:12px;overflow-wrap:anywhere}
</style></head>
<body><main>
<h1>Counterexample-guided spatial–temporal planning</h1>
<p class="muted">Reproducible, hardware-free discrete-time simulation.</p>
<p><span class="tag">ANALYTICAL SIMULATION — NOT RMC VERIFIED</span></p>
<div class="grid"><section class="panel"><div id="plot">''' + initial_svg + '''</div>
<div class="controls"><label for="route">Replay</label><select id="route"><option value="selected">Selected safe plan</option><option value="baseline">Unsafe/naive direct baseline</option></select>
<button id="play" type="button">▶ Play</button><button id="back" type="button">↺ Restart</button><span id="ticklabel">Tick 0</span></div>
<input id="tick" type="range" min="0" max="10" value="0" aria-label="Simulation tick">
<div class="legend">🔵 Robot &nbsp; 🟥 Active hazard &nbsp; 🟨 Inactive timed hazard &nbsp; ━ Planned grid route</div>
</section><aside class="panel"><h2>Run summary</h2><p class="muted">Selected path</p><p id="path" class="mono"></p>
<p class="muted">Frame status</p><p id="status" class="metric"></p><p class="muted">Planning results</p><div id="metrics"></div>
<p class="muted"><small>The hazards are specified before planning; this replay does not implement simulated sensor discovery or dynamic map updates. The solver checks every admitted delay combination analytically. The playback shows one explicitly chosen realization. No ROS, Yahboom, Java, or RMC is used. Physical safety and tool-verified safety are not claimed.</small></p></aside></div>
<p class="muted">Generated by <code>rebeca-sim</code>. Open this HTML file directly in any modern browser; no web server or internet connection is necessary.</p>
</main><script>const DATA = '''+embedded+''';
const NS='http://www.w3.org/2000/svg';const $=id=>document.getElementById(id);
let i=0,timer=null;
function make(name,attrs={},txt){let e=document.createElementNS(NS,name); for(const [k,v] of Object.entries(attrs))e.setAttribute(k,String(v));if(txt!==undefined)e.textContent=txt;return e;}
function redraw(){const n=DATA.case.grid_size,sz=66,ox=72,oy=66; let rec=DATA[$('route').value];
if(!rec){$('route').value='baseline';rec=DATA.baseline;}const frames=rec.frames;i=Math.max(0,Math.min(i,frames.length-1));
const r=frames[i],sv=make('svg',{viewBox:`0 0 ${ox*2+n*sz} ${oy*2+n*sz}`,role:'img','aria-label':'Replayed grid plan'});
sv.appendChild(make('rect',{width:'100%',height:'100%',fill:'#fcfcfd'}));
sv.appendChild(make('text',{x:ox,y:30,fill:'#243047','font-size':18,'font-weight':700}, DATA.case.name+' — tick '+i));
for(let y=0;y<n;y++)for(let x=0;x<n;x++){sv.appendChild(make('rect',{x:ox+x*sz,y:oy+y*sz,width:sz,height:sz,stroke:'#d7dee8',fill:'white'}));sv.appendChild(make('text',{x:ox+x*sz+7,y:oy+y*sz+15,fill:'#7b8795','font-size':10},`${x},${y}`));}
for(const h of DATA.case.hazards){let active=h.start<=i&&i<=h.end;sv.appendChild(make('rect',{x:ox+h.x*sz+3,y:oy+h.y*sz+3,width:sz-6,height:sz-6,rx:4,fill:active?'#fda4af':'#fef3c7',opacity:.9}));sv.appendChild(make('text',{x:ox+(h.x+.5)*sz,y:oy+(h.y+1)*sz-9,'text-anchor':'middle','font-size':10,fill:'#7c2d12'},`[${h.start},${h.end}]`));}
const pos=p=>[ox+(p[0]+.5)*sz,oy+(p[1]+.5)*sz];const points=ps=>ps.map(p=>pos(p).join(',')).join(' ');
sv.appendChild(make('polyline',{points:points(rec.path),fill:'none',stroke:'#2563eb','stroke-width':3,'stroke-dasharray':'6 5',opacity:.7}));
if(r.step>0)sv.appendChild(make('polyline',{points:points(rec.path.slice(0,r.step+1)),fill:'none',stroke:'#1d4ed8','stroke-width':5,'stroke-linecap':'round','stroke-linejoin':'round'}));
const start=pos(rec.path[0]),goal=pos(rec.path[rec.path.length-1]);sv.appendChild(make('circle',{cx:start[0],cy:start[1],r:10,fill:'#a7f3d0',stroke:'#047857','stroke-width':2}));sv.appendChild(make('circle',{cx:goal[0],cy:goal[1],r:9,fill:'none',stroke:'#047857','stroke-width':3}));
const robot=pos([r.x,r.y]);sv.appendChild(make('circle',{cx:robot[0],cy:robot[1],r:17,fill:r.collision?'#dc2626':'#2563eb',stroke:'white','stroke-width':3}));sv.appendChild(make('circle',{cx:robot[0],cy:robot[1],r:4,fill:'white'}));
$('plot').replaceChildren(sv);$('tick').max=frames.length-1;$('tick').value=i;$('ticklabel').textContent='Tick '+i;$('status').textContent=r.collision?'Collision at this tick':r.goal?'Goal reached':'Moving / waiting';
$('status').style.color=r.collision?'#b91c1c':'#047857';$('path').textContent=rec.path.map(p=>'('+p.join(',')+')').join(' → ');
$('metrics').textContent=`Candidates: ${DATA.search.candidate_count} | Naive oracle checks: ${DATA.search.naive_checks} | Guided oracle checks: ${DATA.search.guided_checks} | Checks saved: ${DATA.search.checks_saved} | Learned cuts: ${DATA.search.cuts.length} | Pruned: ${DATA.search.pruned} | Replay delays: ds=${DATA.model_assumptions.simulation_delay_realization.ds}, da=${DATA.model_assumptions.simulation_delay_realization.da}`;
}
function stop(){if(timer){clearInterval(timer);timer=null;}$('play').textContent='▶ Play';}
$('route').onchange=()=>{stop();i=0;redraw();};$('tick').oninput=e=>{stop();i=Number(e.target.value);redraw();};$('back').onclick=()=>{stop();i=0;redraw();};
$('play').onclick=()=>{if(timer){stop();return;}if(i>=DATA[$('route').value].frames.length-1)i=0;$('play').textContent='Ⅱ Pause';timer=setInterval(()=>{if(i>=DATA[$('route').value].frames.length-1){stop();return;}i++;redraw();},650);redraw();};
if(!DATA.selected){$('route').value='baseline';$('route').options[0].disabled=true;}redraw();</script></body></html>'''


def save_simulation(data:dict, out:Path)->dict:
    out.mkdir(parents=True,exist_ok=True)
    (out/'simulation.json').write_text(json.dumps(data,indent=2)+'\n',encoding='utf-8')
    (out/'simulation.html').write_text(_html(data),encoding='utf-8')
    # Preserve a deterministic preview for README/GitHub, with no external libs.
    (out/'simulation.svg').write_text(_svg_body(data,mode='selected'),encoding='utf-8')
    with (out/'comparison.csv').open('w',newline='',encoding='utf-8') as f:
        wr=csv.writer(f)
        wr.writerow(['strategy','oracle_evaluations','selected','evidence'])
        wr.writerow(['naive',data['search']['naive_checks'],data['selected']['name'] if data['selected'] else '',MODE])
        wr.writerow(['guided',data['search']['guided_checks'],data['selected']['name'] if data['selected'] else '',MODE])
    with (out/'trajectory.csv').open('w',newline='',encoding='utf-8') as f:
        wr=csv.writer(f)
        wr.writerow(['route','tick','step','x','y','collision','goal','active_hazard_count'])
        for mode in ('baseline','selected'):
            record=data.get(mode)
            if record:
                for r in record['frames']:
                    wr.writerow([mode,r['tick'],r['step'],r['x'],r['y'],int(r['collision']),int(r['goal']),len(r['active_hazards'])])
    return {'status':MODE,'case':data['case']['name'],'selected':data['selected']['name'] if data['selected'] else None,
            'analytical_checks':data['search']['analytical_checks'],
            'files':['simulation.html','simulation.svg','simulation.json','trajectory.csv','comparison.csv']}


def main(argv=None):
    p=argparse.ArgumentParser(description='Offline analytical planning simulation; NEVER an RMC certificate.')
    p.add_argument('--input',required=True,type=Path,help='JSON grid/hazards file')
    p.add_argument('--out',required=True,type=Path,help='Output directory')
    p.add_argument('--ds',default=1,type=int,choices=m.DS,help='Sensor delay used in visual replay (default: 1)')
    p.add_argument('--da',default=0,type=int,choices=m.DA,help='Actuator delay used in visual replay (default: 0)')
    args=p.parse_args(argv)
    try:
        data=prepare(args.input.expanduser().resolve(),args.ds,args.da)
        result=save_simulation(data,args.out.expanduser().resolve())
    except Exception as exc:
        print('SIMULATION_FAILED:',str(exc),file=sys.stderr)
        return 2
    print(json.dumps(result,indent=2))
    return 0

if __name__=='__main__':raise SystemExit(main())
