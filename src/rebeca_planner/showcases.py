"""Three synthetic, hardware-free demonstrations of the bounded planner.

1. Timed obstacle with an RMC-verifiable model.
2. A scripted moving obstacle, encoded as known timed occupied cells.
3. An externally revealed obstacle at the fixed first-waypoint checkpoint.

With --rmc, candidate models are checked by actual RMC. Without --rmc, all
planning decisions come from the analytical occupancy oracle; the resulting
replay must not be interpreted as a Rebeca model-checking certificate.
"""
from __future__ import annotations

import argparse
import csv
from html import escape
import json
from pathlib import Path
import sys

from . import grid, model as m
from .cli import load_configuration, solve
from .simulation import prepare, save_simulation, _svg_body

HERE = Path(__file__).resolve().parents[2]  # editable local project root
DEFAULT_EXAMPLES = HERE / 'examples'


def _json(path: Path, value: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')


def _assert_match(oracle_data:dict, checked_doc:dict):
    expected=oracle_data.get('selected')
    got=checked_doc.get('selected')
    if (expected is None) != (got is None):
        raise AssertionError('RMC and analytical simulator disagree on candidate existence')
    if expected and (got.get('route'),got.get('wait')) != (expected['route'],expected['wait']):
        raise AssertionError('RMC and analytical simulator disagree on selected route/wait')


def _verify(config:Path, folder:Path, jar:Path|None, timeout:int, oracle_data:dict):
    if jar is None:
        return {'status':'ANALYTICAL_ONLY_NOT_RMC', 'selected':oracle_data['selected']['name']
                if oracle_data['selected'] else None}
    manifest,doc=solve(config,folder,jar,timeout,oracle_only=False)
    _assert_match(oracle_data,doc)
    return {'status':manifest['status'],
            'selected':None if not doc['selected'] else
                f"{doc['selected']['route']}_wait{doc['selected']['wait']}",
            'rmc_calls':doc['replanning']['rmc_calls'],
            'model_reports_path':str(folder/'checked_models'),
            'manifest_path':str(folder/'manifest.json')}


def _staged_frames(data:dict):
    """Fixed-prefix replay. Observation does NOT occur inside the Rebeca Sensor.

    This is a staged demonstration, not verified paused-state continuation.
    While verifying, simulated tick is frozen at 1. The updated Rebeca model
    is regenerated from the original start, as in the audited Day 12 experiment.
    """
    if data['selected'] is None:
        raise ValueError('This showcase requires an analytically safe updated candidate')
    b=data['baseline']['frames']
    a=data['selected']['frames']
    if (b[0]['x'],b[0]['y'],b[1]['x'],b[1]['y']) != (0,2,1,2):
        raise AssertionError('Initial prefix is not the fixed Day 12 checkpoint')
    if (a[1]['x'],a[1]['y']) != (1,2):
        raise AssertionError('Selected route does not share checkpoint prefix')
    original_map={**data,'case':{**data['case'],'hazards':[]}}
    events=[
        {'phase':'INITIAL', 'tick':0,'caption':'Initially unknown obstacle: model contains no hazard',
         'position':[0,2], 'svg':_svg_body(original_map,0,'baseline'), 'model':'initial (empty)'},
        {'phase':'APPROACH', 'tick':1,'caption':'Robot reaches (1,2) before the second command',
         'position':[1,2], 'svg':_svg_body(original_map,1,'baseline'), 'model':'initial (empty)'},
        {'phase':'OBSERVE_AND_HOLD', 'tick':1,
         'caption':'Scripted observation reveals the timed hazard; robot is held',
         'position':[1,2],'svg':_svg_body(data,1,'baseline'), 'model':'updated'},
        {'phase':'REPLAN_AND_CHECK', 'tick':1,
         'caption':'Generate updated Rebeca model and check a replacement candidate; simulation tick stays 1',
         'position':[1,2],'svg':_svg_body(data,1,'selected'), 'model':'updated'},
    ]
    for r in a[2:]:
        events.append({'phase':'RESUME' if not r['goal'] else 'GOAL', 'tick':r['tick'],
                       'caption':('Goal reached by the simulated continuation' if r['goal']
                                  else 'Following the selected detour or waiting'),
                       'position':[r['x'],r['y']],
                       'svg':_svg_body(data,r['tick'],'selected'), 'model':'updated'})
    if any(r['collision'] for r in a):
        raise AssertionError('Selected simulated route collides')
    return events


def _staged_html(steps:list[dict], data:dict, evidence:str)->str:
    # All embedded SVG is generated from our validated integer-grid data.
    docs=[{k:v for k,v in x.items()} for x in steps]
    embedded=json.dumps(docs,ensure_ascii=True).replace('<','\\u003c').replace('>','\\u003e').replace('&','\\u0026')
    initial=steps[0]['svg']
    return '''<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Unknown obstacle: staged model regeneration</title><style>
body{font-family:system-ui,-apple-system,Segoe UI,sans-serif;background:#f4f6fa;color:#17233a;margin:0}
main{max-width:980px;margin:26px auto;padding:0 20px}.panel{background:#fff;border:1px solid #dfe4ec;border-radius:12px;padding:20px;margin-top:16px}
#plot svg{max-width:100%;height:auto}button{padding:9px 14px;border:1px solid #b5c3d6;border-radius:7px;background:white;cursor:pointer;margin-right:8px}
input{width:100%;margin-top:16px}.label{font-weight:bold;color:#1d4ed8}.muted{color:#516177}.tag{display:inline-block;background:#ffedd5;color:#92400e;padding:5px 9px;border-radius:8px}
</style></head><body><main><h1>Scripted unknown-obstacle replanning</h1>
<p class="muted">A preconfigured observation is revealed at the fixed first waypoint. The obstacle is NOT sensed by a Rebeca actor or a physical robot.</p>
<p class="tag">'''+escape(evidence)+''' — does not verify the entire reactive stop/restart protocol</p>
<section class="panel"><div id="plot">'''+initial+'''</div>
<div><button id="play">▶ Play</button><button id="restart">↺ Restart</button><button id="next">Next stage →</button></div>
<input id="slider" type="range" min="0" max="'''+str(len(steps)-1)+'''" value="0">
<p class="label" id="phase"></p><p id="status"></p><p class="muted" id="clock"></p>
</section><section class="panel"><b>Formal boundary</b><p>This is an offline staged experiment with an exact scripted observation. The updated checker model restarts at (0,2), while the replay holds the simulated robot at (1,2). RMC, when enabled, verifies each generated candidate model separately. Actual paused-state preservation, wall-clock verification latency, and robot safety remain outside this demonstration.</p></section>
</main><script>const STEPS='''+embedded+''';let i=0,timer=null;
const $=id=>document.getElementById(id);
function stop(){if(timer){clearInterval(timer);timer=null;}$('play').textContent='▶ Play';}
function show(){let s=STEPS[i];$('plot').innerHTML=s.svg;$('phase').textContent=s.phase;
$('status').textContent=s.caption;$('clock').textContent=`Logical tick: ${s.tick} | Position: (${s.position.join(',')}) | Model: ${s.model}`;$('slider').value=i;}
$('slider').oninput=e=>{stop();i=Number(e.target.value);show()};
$('restart').onclick=()=>{stop();i=0;show()};
$('next').onclick=()=>{stop();i=Math.min(STEPS.length-1,i+1);show()};
$('play').onclick=()=>{if(timer){stop();return;}if(i===STEPS.length-1)i=0;$('play').textContent='Ⅱ Pause';
timer=setInterval(()=>{if(i===STEPS.length-1){stop();return;}i++;show();},900);show();};show();
</script></body></html>'''


def run_showcases(examples:Path, output:Path, jar:Path|None=None, timeout:int=180)->dict:
    if jar is not None and not jar.is_file():
        raise FileNotFoundError(f'RMC JAR not found: {jar}')
    output.mkdir(parents=True,exist_ok=True)
    records=[]
    scenarios=[('timed',examples/'temporary_hazard.json'),
               ('moving',examples/'moving_timed_obstacle.json'),
               ('discovery',examples/'newly_discovered_obstacle.json')]
    for name,file in scenarios:
        if not file.is_file():
            raise FileNotFoundError(file)
        folder=output/name
        data=prepare(file,1,0)
        save_simulation(data,folder)
        if name=='discovery':
            world,k,w=load_configuration(file)
            if data['selected'] is None:
                raise ValueError('No safe continuation in scripted discovery scenario')
            if len(world.hazards)!=1 or (world.hazards[0].x,world.hazards[0].y)!=(2,2):
                raise ValueError('This staged showcase assumes one hazard revealed at (2,2)')
            cfg=json.loads(file.read_text(encoding='utf-8'))
            if cfg.get('observation_tick') != 1:
                raise ValueError('This staged showcase has fixed observation tick 1')
            before={k:v for k,v in cfg.items() if k != 'observation_tick'}
            before['name']='before_discovery';before['hazards']=[]
            before_file=folder/'initial_model.json'
            _json(before_file,before)
            initial_data=prepare(before_file,1,0)
            if initial_data['selected']['name']!='direct_wait0':
                raise AssertionError('Empty model does not select straight initial route')
            pre=_verify(before_file,folder/'rmc_before',jar,timeout,initial_data)
            post=_verify(file,folder/'rmc_after',jar,timeout,data)
            events=_staged_frames(data)
            (folder/'staged_replay.html').write_text(
                _staged_html(events,data,post['status'] if jar else 'ANALYTICAL STAGED SIMULATION, NO RMC'),encoding='utf-8')
            _json(folder/'staged_result.json',{
                'status':'SCRIPTED_DISCOVERY_NOT_END_TO_END_VERIFIED',
                'model_checker':{'before':pre,'after':post},
                'observation_tick':1,
                'observation':world.hazards[0].as_dict(),
                'selected':data['selected']['name'],
                'events':[{k:v for k,v in e.items() if k!='svg'} for e in events],
                'claims':'RMC checks only the initial/updated candidate models, not the stop/restart protocol'
            })
            with (folder/'staged_trajectory.csv').open('w',newline='',encoding='utf-8') as fp:
                wr=csv.writer(fp)
                wr.writerow(['stage','logical_tick','x','y','known_environment'])
                for e in events:
                    wr.writerow([e['phase'],e['tick'],*e['position'],e['model']])
            records.append({'case':'scripted_discovery','selected':data['selected']['name'],
                            'verification':{'before':pre,'after':post},
                            'replay':'discovery/staged_replay.html'})
        else:
            evidence=_verify(file,folder/'rmc_checked',jar,timeout,data)
            records.append({'case':name,'selected':data['selected']['name'] if data['selected'] else None,
                            'verification':evidence,'replay':f'{name}/simulation.html'})
    result={'mode':'RMC_AND_ANALYTICAL_REPLAYS' if jar else 'ANALYTICAL_ONLY_NOT_RMC',
            'experimental_scope':'Known timed hazards and scripted one-time discovery; point-grid and bounded integer delays',
            'scenarios':records}
    _json(output/'showcase_summary.json',result)
    # Generate a simple navigable entry point for offline opening.
    cards=[]
    for r in records:
        v=r['verification'];status=v['status'] if 'status' in v else v['after']['status']
        cards.append(f'<li><a href="{escape(r["replay"])}">{escape(r["case"].replace("_"," ").title())}</a> — {escape(status)}</li>')
    (output/'index.html').write_text('''<!doctype html><html lang="en"><meta charset="utf-8"><title>Rebeca planning showcases</title>
<style>body{font:17px system-ui;background:#f4f6fa;color:#17233a;max-width:760px;margin:60px auto;padding:20px}li{padding:14px;background:white;margin:10px 0;border-radius:8px}a{color:#1d4ed8}</style>
<h1>Rebeca planning: three synthetic showcases</h1>
<p>Interactive replays use a Python analytical trajectory. Where RMC was enabled, the corresponding generated Rebeca models were checked separately. No physical or end-to-end reactive guarantee is implied.</p>
<ul>'''+''.join(cards)+'''</ul><p>Inspect <code>showcase_summary.json</code> and scenario folders for verification evidence.</p></html>''',encoding='utf-8')
    return result


def main(argv=None):
    p=argparse.ArgumentParser(description='Three synthetic planning demonstrations; --rmc performs actual Timed Rebeca checking.')
    p.add_argument('--examples',type=Path,default=DEFAULT_EXAMPLES)
    p.add_argument('--out',type=Path,default=Path('results/showcases'))
    p.add_argument('--rmc',type=Path,help='Optional local RMC 2.15 JAR; triggers real model checking')
    p.add_argument('--timeout',type=int,default=180)
    args=p.parse_args(argv)
    if not 10<=args.timeout<=3600:p.error('timeout must be 10..3600 seconds')
    try:
        result=run_showcases(args.examples.expanduser().resolve(),args.out.expanduser().resolve(),
                             args.rmc.expanduser().resolve() if args.rmc else None,args.timeout)
    except Exception as exc:
        print('SHOWCASES_HALTED:',str(exc),file=sys.stderr)
        return 2
    print(json.dumps({'mode':result['mode'],'cases':[
        {'name':c['case'],'selected':c['selected'],'replay':c['replay']} for c in result['scenarios']]},indent=2))
    return 0

if __name__=='__main__':raise SystemExit(main())
