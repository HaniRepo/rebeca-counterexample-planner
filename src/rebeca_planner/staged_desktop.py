"""Local, hardware-free Rebeca model evolution viewer.

Three staged examples. The native Tk GUI displays the exact generated models,
diffs, a grid graphic, simulated positions, and measured RMC statistics only
when verified or when archived reports match model hashes exactly.

No ROS, HTML server, browser, or modification to the verified core required.
"""
from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
import difflib
import hashlib
import json
from pathlib import Path
import queue
import sys
import threading
import time
from typing import Optional

from . import grid, model as m, rmc

REPO = Path(__file__).resolve().parents[2]
ARCHIVE_FILE = REPO / 'examples' / 'formal_evidence' / 'archive_evidence.json'
ARCHIVE_ROOT = REPO / 'examples' / 'formal_evidence' / 'archived_rmc'


@dataclass(frozen=True)
class Stage:
    key: str
    title: str
    detail: str
    case: m.Case
    candidate: m.Candidate
    note: str = ''


@dataclass(frozen=True)
class Story:
    key: str
    title: str
    description: str
    stages: tuple[Stage, ...]
    note: str = ''


def storyboards() -> tuple[Story, ...]:
    """Use the production model generator and actual candidate enumeration."""
    _, candidates = grid.make_candidates(5, 12, 4)
    pool = {p.id: p for p in candidates}
    direct, wait, alternate, detour = (pool[k] for k in (
        'direct_wait0', 'direct_wait3', 'auto_01_wait0', 'auto_02_wait0'))
    empty = m.Case('initial_incomplete_knowledge', 5, ())
    timed = m.Case('world_temporary', 5, (m.Hazard(2, 2, 2, 4),))
    trace = (
        m.Hazard(2, 0, 1, 1),
        m.Hazard(2, 1, 2, 2),
        m.Hazard(2, 2, 3, 4),
        m.Hazard(2, 3, 5, 6),
    )
    moving = lambda n: m.Case(f'forecast_{n}_cells', 5, trace[:n])
    return (
        Story('timed', '1 · Timed obstacle and waiting',
              'Known obstacle at (2,2) during ticks 2–4. Compare a direct route, a wait, and a detour.', (
            Stage('00_empty_direct','Initial empty environment','No hazard represented; shortest route is safe in this model.',empty,direct),
            Stage('01_obstacle_direct','Add timed obstacle','Insert (2,2), occupancy [2,4]; shortest route becomes unsafe.',timed,direct),
            Stage('02_obstacle_wait3','Change wait to 3','Same hazard and route, but the model now schedules a three-tick wait.',timed,wait,
                  'This waiting alternative is safe under the bounded model, but is not necessarily cheapest.'),
            Stage('03_obstacle_detour','Change route to detour','The six-move detour has wait 0 and avoids (2,2).',timed,detour),
        )),
        Story('moving', '2 · Moving timed obstacle',
              'A scripted moving object occupies successive grid cells at known times; forecasts are added incrementally.', (
            Stage('00_empty_direct','Initial empty environment','No timed cells are known.',empty,direct),
            Stage('01_first_cell','Add first occupancy','Obstacle at (2,0), tick 1.',moving(1),direct),
            Stage('02_second_cell','Add second occupancy','Also occupies (2,1), tick 2.',moving(2),direct),
            Stage('03_third_cell','Add third occupancy','Now (2,2) during ticks 3–4; direct route becomes unsafe.',moving(3),direct),
            Stage('04_complete_forecast','Complete the forecast','Also occupies (2,3) during ticks 5–6.',moving(4),direct),
            Stage('05_verified_detour','Propose a detour','Use a different route under the complete known timed forecast.',moving(4),detour),
        ), 'Moving means a *predefined occupancy schedule*, not autonomous obstacle messages inside Rebeca.'),
        Story('discovery','3 · Newly discovered obstacle',
              'A scripted observation is revealed at tick 1. Python regenerates Timed Rebeca models and proposes repairs.', (
            Stage('00_before_observation','Before observation','The incomplete model knows no hazards and accepts the straight route.',empty,direct),
            Stage('01_after_observation','Discover obstacle at tick 1','A Python observation adds (2,2), [2,4]; same route fails.',timed,direct,
                  'The actual paused state is NOT transferred; the regenerated model starts at (0,2).'),
            Stage('02_first_alternative','Try first alternative','An alternative candidate still reaches the hazardous cell at a bad time.',timed,alternate),
            Stage('03_accepted_detour','Accept safe detour','RMC can approve the detour under the updated bounded model.',timed,detour),
        ), 'The discover→hold→replan sequence is a staged Python harness, not a fully verified Rebeca sensor actor.'),
    )


def _json(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')


def _model(stage: Stage) -> str:
    return m.generate_model(stage.candidate, stage.case)


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def _archived_record(stage: Stage, model_code: str) -> dict | None:
    """Use historical RMC statistics only when model and XML exactly match."""
    if not ARCHIVE_FILE.is_file():
        return None
    info = json.loads(ARCHIVE_FILE.read_text(encoding='utf-8'))
    for key, record in info['archived_models'].items():
        if record['model_sha256'] != _digest(model_code):
            continue
        root = ARCHIVE_ROOT / key
        mdl, report = root / 'candidate.rebeca', root / 'out.xml'
        if not mdl.is_file() or not report.is_file():
            continue
        if mdl.read_text(encoding='utf-8') != model_code:
            raise AssertionError('Archived model hash matched but source differed')
        if hashlib.sha256(report.read_bytes()).hexdigest() != record['xml_sha256']:
            raise AssertionError('Archived RMC XML checksum mismatch')
        parsed = m.parse_report(report, stage.candidate, stage.case)
        if (record['result'], record['states'], record['transitions']) != (parsed['rmc_result'], parsed['states'], parsed['transitions']):
            raise AssertionError('Archived RMC report/manifest discrepancy')
        return {'source': 'ARCHIVED_RMC_2026_12_26', 'verdict': parsed['rmc_result'],
                'states': parsed['states'], 'transitions': parsed['transitions'],
                'seconds': None, 'witness': parsed.get('witness'),
                'note': f'Previously recorded RMC 2.15 report: {key}; not a new verification.'}
    return None


def _safe_cut(stage: Stage, report: dict) -> dict | None:
    if report['verdict'] != 'assertion failed':
        return None
    witness = report.get('witness')
    if not witness:
        return None
    lo, hi = m.learned_cut(stage.candidate, stage.case, witness, 4)
    return {'route': stage.candidate.route, 'min_wait': lo, 'max_wait': hi,
            'type': witness.get('kind', 'arrival')}


def displayed_delay(stage: Stage) -> tuple[int,int]:
    """For unsafe cases, display a genuinely colliding delay witness when possible."""
    arrival = next(m.collision_witnesses(stage.candidate,stage.case),None)
    if arrival is not None:
        return arrival[4],arrival[5]
    residence = next(m.residence_witnesses(stage.candidate,stage.case),None)
    if residence is not None:
        return residence[4],residence[5]
    return 0,0


def _active_hazards(stage: Stage, tick: int) -> set[tuple[int,int]]:
    return {(h.x,h.y) for h in stage.case.hazards if h.start <= tick <= h.end}


def position_at_tick(plan: m.Candidate, tick: int, ds: int = 0, da: int = 0) -> tuple[int,int]:
    # Deterministic visualization of one selected delay realization. Safety
    # verdicts (if any) quantify over all six allowed ds/da pairs.
    loc = plan.path[0]
    for j in range(1,len(plan.path)):
        if m.time_at_step(plan, j, ds, da) <= tick:
            loc = plan.path[j]
    return loc


def _svg(stage: Stage, tick: int = 3, size: int = 520) -> str:
    import html
    pad=52; side=(size-2*pad)/stage.case.n; rect=[]
    active = _active_hazards(stage,tick)
    for y in range(stage.case.n):
        for x in range(stage.case.n):
            col = '#fde3e7' if (x,y) in active else '#f7f9fc'
            xx, yy = pad + x*side, pad + y*side
            rect.append(f'<rect x="{xx}" y="{yy}" width="{side}" height="{side}" fill="{col}" stroke="#d5dce7"/>')
    for h in stage.case.hazards:
        xx, yy = pad+(h.x+.5)*side, pad+(h.y+.5)*side
        rect.append(f'<circle cx="{xx}" cy="{yy}" r="{side*.18}" fill="{ "#e11d48" if (h.x,h.y) in active else "#f6b6c8" }"/>')
    points=' '.join(f'{pad+(x+.5)*side},{pad+(y+.5)*side}' for x,y in stage.candidate.path)
    rect.append(f'<polyline points="{points}" fill="none" stroke="#2563eb" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/>')
    x,y=position_at_tick(stage.candidate,tick,*displayed_delay(stage))
    rect.append(f'<circle cx="{pad+(x+.5)*side}" cy="{pad+(y+.5)*side}" r="{side*.24}" fill="#0f766e" stroke="white" stroke-width="3"/>')
    for x in range(stage.case.n):
        rect.append(f'<text x="{pad+(x+.5)*side}" y="{pad-14}" text-anchor="middle" font-size="16" fill="#5b6779">{x}</text>')
    for y in range(stage.case.n):
        rect.append(f'<text x="{pad-19}" y="{pad+(y+.55)*side}" text-anchor="middle" font-size="16" fill="#5b6779">{y}</text>')
    rect.append(f'<text x="{pad}" y="24" font-size="17" font-family="Arial" fill="#25324d">{html.escape(stage.title)}  |  tick {tick}</text>')
    return f'<svg xmlns="http://www.w3.org/2000/svg" width="{size}" height="{size}" viewBox="0 0 {size} {size}"><rect width="100%" height="100%" fill="white"/>'+''.join(rect)+'</svg>\n'


def _stage_root(out: Path, story_key: str, stage: Stage) -> Path:
    return out / story_key / stage.key


def _read_report(root: Path) -> dict | None:
    p = root / 'verification.json'
    if not p.is_file(): return None
    return json.loads(p.read_text(encoding='utf-8'))


def _stat_line(stage: Stage, root: Path) -> dict:
    current = _read_report(root)
    archive = json.loads((root/'stage.json').read_text(encoding='utf-8')).get('archived_rmc')
    proof = current if current and current.get('status') == 'FRESH_RMC_PASSED' else archive
    return {'stage': stage.key, 'plan': stage.candidate.id,
            'hazard_count': len(stage.case.hazards),
            'predicted_oracle': 'assertion failed' if m.analytical_unsafe(stage.candidate,stage.case) else 'satisfied',
            'rmc_status': proof['verdict'] if proof else 'NOT_CHECKED',
            'evidence': proof['source'] if proof else 'NONE',
            'states': proof['states'] if proof else '',
            'transitions': proof['transitions'] if proof else '',
            'seconds': proof['seconds'] if proof and proof.get('seconds') is not None else '',
            'cut': proof.get('cut') if proof else None}


def _write_tables(out: Path) -> None:
    rows=[]
    for story in storyboards():
        for st in story.stages:
            root=_stage_root(out,story.key,st)
            if root.is_dir():
                rows.append({'example':story.key, **_stat_line(st,root)})
    if not rows:return
    columns=('example','stage','plan','hazard_count','predicted_oracle','rmc_status','evidence','states','transitions','seconds','cut')
    with (out/'model_statistics.csv').open('w',newline='',encoding='utf-8') as fp:
        wr=csv.DictWriter(fp,fieldnames=columns)
        wr.writeheader()
        for row in rows:
            r=dict(row);r['cut']=json.dumps(r['cut']) if r['cut'] else ''
            wr.writerow(r)
    _json(out/'summary.json',{'evidence_policy':'ARCHIVED requires exact code/XML hash; FRESH requires actual RMC 2.15 execution; oracle is NOT RMC', 'rows':rows})


def export_all(out: Path) -> dict:
    out.mkdir(parents=True,exist_ok=True)
    count=0
    for story in storyboards():
        previous=None
        for stage in story.stages:
            root=_stage_root(out,story.key,stage)
            root.mkdir(parents=True,exist_ok=True)
            code=_model(stage)
            (root/'candidate.rebeca').write_text(code,encoding='utf-8')
            (root/'collision.property').write_text(rmc.PROPERTY,encoding='utf-8')
            diff=''.join(difflib.unified_diff((previous or '').splitlines(True),code.splitlines(True),
                    fromfile='previous_model' if previous else '/dev/null',tofile='current_model'))
            (root/'changes_from_previous.diff').write_text(diff,encoding='utf-8')
            (root/'map.svg').write_text(_svg(stage),encoding='utf-8')
            archive=_archived_record(stage,code)
            if archive:
                archive['cut']=_safe_cut(stage,archive)
            _json(root/'stage.json', {'example':story.key,'title':stage.title,'description':stage.detail,
                 'candidate':stage.candidate.id,'path':stage.candidate.path,'wait':stage.candidate.wait,
                 'hazards':[h.as_dict() for h in stage.case.hazards],
                 'oracle_prediction':'assertion failed' if m.analytical_unsafe(stage.candidate,stage.case) else 'satisfied',
                 'model_sha256':_digest(code), 'archived_rmc':archive, 'caution':stage.note or story.description})
            previous=code
            count+=1
    _write_tables(out)
    return {'status':'MODELS_EXPORTED_NO_NEW_RMC','stages':count,'statistics':str(out/'model_statistics.csv')}


def verify_stage(out: Path, story_key: str, index: int, jar: Path, timeout: int = 180) -> dict:
    """Real checker call, recorded separately from all archived statistics."""
    story = next((s for s in storyboards() if s.key == story_key),None)
    if story is None: raise ValueError(f'Unknown story: {story_key}')
    if not 0 <= index < len(story.stages): raise IndexError(index)
    if not jar.is_file():raise FileNotFoundError(f'RMC jar missing: {jar}')
    st=story.stages[index]
    root=_stage_root(out,story.key,st)
    if not (root/'candidate.rebeca').is_file():
        export_all(out)
    code=_model(st)
    if (root/'candidate.rebeca').read_text(encoding='utf-8') != code:
        raise AssertionError('Staged model differs from current core generator')
    (root/'verification.json').unlink(missing_ok=True)
    start=time.perf_counter()
    try:
        report = rmc.verify_one(jar,code,root/'collision.property',root/'fresh_rmc',timeout)
        parsed = m.parse_report(report,st.candidate,st.case)
        if (parsed['rmc_result']=='assertion failed') != m.analytical_unsafe(st.candidate,st.case):
            raise AssertionError('RMC and analytical checker disagree')
        result={'status':'FRESH_RMC_PASSED','source':'FRESH_RMC_THIS_PC',
                'verdict':parsed['rmc_result'],'states':parsed['states'],
                'transitions':parsed['transitions'],'seconds':round(time.perf_counter()-start,3),
                'witness':parsed.get('witness'),'model_sha256':_digest(code),
                'report':'fresh_rmc/out.xml'}
        result['cut']=_safe_cut(st,result)
        _json(root/'verification.json',result)
        _write_tables(out)
        return result
    except Exception as exc:
        _json(root/'verification.json',{'status':'INCONCLUSIVE','message':str(exc),
                                      'seconds':round(time.perf_counter()-start,3),
                                      'model_sha256':_digest(code),
                                      'warning':'Do not treat this failure as a safe or unsafe RMC verdict'})
        _write_tables(out)
        raise


def _draw_canvas(canvas,stage:Stage,tick:int) -> None:
    canvas.delete('all')
    w=max(canvas.winfo_width(),460);h=max(canvas.winfo_height(),440)
    grid_sz=stage.case.n
    side=min((w-94)/grid_sz,(h-100)/grid_sz)
    left=(w-side*grid_sz)/2; top=48
    active=_active_hazards(stage,tick)
    for y in range(grid_sz):
        for x in range(grid_sz):
            x0=left+x*side;y0=top+y*side
            canvas.create_rectangle(x0,y0,x0+side,y0+side,outline='#cbd5e1',fill='#ffe4e6' if (x,y) in active else '#f8fafc')
    for hz in stage.case.hazards:
        cx=left+(hz.x+.5)*side; cy=top+(hz.y+.5)*side
        r=side*.19
        canvas.create_oval(cx-r,cy-r,cx+r,cy+r,fill='#e11d48' if (hz.x,hz.y) in active else '#f8aabb',outline='')
    coords=[]
    for x,y in stage.candidate.path:
        coords.extend([left+(x+.5)*side,top+(y+.5)*side])
    canvas.create_line(*coords,fill='#2563eb',width=4,smooth=False)
    for j,(x,y) in enumerate(stage.candidate.path):
        cx=left+(x+.5)*side;cy=top+(y+.5)*side
        canvas.create_text(cx,cy-19,text=str(j),font=('DejaVu Sans',9),fill='#64748b')
    x,y=position_at_tick(stage.candidate,tick,*displayed_delay(stage))
    cx=left+(x+.5)*side;cy=top+(y+.5)*side;r=side*.23
    canvas.create_oval(cx-r,cy-r,cx+r,cy+r,fill='#0f766e',outline='white',width=3)
    canvas.create_text(cx,cy,text='R',font=('DejaVu Sans',12,'bold'),fill='white')
    canvas.create_text(w/2,20,text=f'Logical tick {tick} · route {stage.candidate.route}, wait {stage.candidate.wait} · delay {displayed_delay(stage)}',font=('DejaVu Sans',12,'bold'))
    canvas.create_text(w/2,h-23,text='Blue: route · Green: robot · Red: active · Pink: inactive',fill='#334155',font=('DejaVu Sans',10))


def launch_gui(out: Path, jar: Path | None, timeout:int) -> None:
    try:
        import tkinter as tk
        from tkinter import ttk, messagebox
    except ImportError as exc:
        raise RuntimeError('Tkinter unavailable. Ubuntu: sudo apt install python3-tk') from exc
    root=tk.Tk()
    root.title('Timed Rebeca — model evolution and RMC evidence (local desktop)')
    root.geometry('1480x880')
    root.minsize(1000,700)
    style=ttk.Style(root)
    try:style.theme_use('clam')
    except tk.TclError:pass
    stories=storyboards()
    story_var=tk.StringVar(value=stories[0].key)
    stage_var=tk.IntVar(value=0)
    tick_var=tk.IntVar(value=3)
    code_mode=tk.StringVar(value='diff')
    status=tk.StringVar(value='Choose a stage. RMC results labeled ARCHIVED or FRESH; unchecked stages show no invented counts.')
    busy={'running':False}
    task_queue:queue.Queue=queue.Queue()
    timer={'id':None}
    top=ttk.Frame(root,padding=(15,12));top.pack(fill='x')
    ttk.Label(top,text='Rebeca model evolution',font=('DejaVu Sans',20,'bold')).pack(side='left')
    ttk.Label(top,text='Local GUI • No ROS • No website',font=('DejaVu Sans',11)).pack(side='right')
    opt=ttk.Frame(root,padding=(15,4));opt.pack(fill='x')
    ttk.Label(opt,text='Example:').pack(side='left')
    selector=ttk.Combobox(opt,state='readonly',width=38,values=[s.title for s in stories])
    selector.current(0);selector.pack(side='left',padx=8)
    ttk.Label(opt,text='Source view:').pack(side='left',padx=(20,4))
    ttk.Radiobutton(opt,text='Changes from previous',variable=code_mode,value='diff').pack(side='left')
    ttk.Radiobutton(opt,text='Full .rebeca file',variable=code_mode,value='full').pack(side='left',padx=8)
    ttk.Label(opt,text='Grid replays one delay witness; RMC checks all allowed delays',foreground='#64748b').pack(side='right')
    main=ttk.Panedwindow(root,orient='horizontal');main.pack(fill='both',expand=True,padx=12,pady=8)
    left=ttk.Frame(main);center=ttk.Frame(main);right=ttk.Frame(main)
    main.add(left,weight=1);main.add(center,weight=3);main.add(right,weight=4)
    # Deliberate starting widths: stage list ≈ 300, graphic ≈ 530, code the rest.
    root.after(350, lambda: (main.sashpos(0,300), main.sashpos(1,830)))
    ttk.Label(left,text='Model stages',font=('DejaVu Sans',13,'bold')).pack(anchor='w',pady=(0,8))
    stage_list=tk.Listbox(left,font=('DejaVu Sans',10),exportselection=False,width=30,height=11)
    stage_list.pack(fill='x')
    detail=tk.Text(left,wrap='word',height=11,font=('DejaVu Sans',10),bg='#f8fafc',relief='flat')
    detail.pack(fill='both',expand=True,pady=8)
    ttk.Label(center,text='Discrete grid and timed hazards',font=('DejaVu Sans',13,'bold')).pack(anchor='w')
    canvas=tk.Canvas(center,bg='white',highlightthickness=1,highlightbackground='#cbd5e1',height=490)
    canvas.pack(fill='both',expand=True,pady=8)
    tickbar=ttk.Frame(center);tickbar.pack(fill='x')
    ttk.Label(tickbar,text='Time').pack(side='left')
    slider=ttk.Scale(tickbar,from_=0,to=10,orient='horizontal',command=lambda v:(tick_var.set(round(float(v))),redraw()))
    slider.pack(side='left',fill='x',expand=True,padx=8)
    tlabel=ttk.Label(tickbar,text='tick 3');tlabel.pack(side='right')
    ttk.Label(right,text='Generated Timed Rebeca (actual model source)',font=('DejaVu Sans',13,'bold')).pack(anchor='w')
    code=tk.Text(right,wrap='none',font=('DejaVu Sans Mono',10),bg='#101827',fg='#e2e8f0',insertbackground='white')
    scroll=ttk.Scrollbar(right,orient='vertical',command=code.yview)
    hscroll=ttk.Scrollbar(right,orient='horizontal',command=code.xview)
    code.configure(yscrollcommand=scroll.set,xscrollcommand=hscroll.set)
    scroll.pack(side='right',fill='y');hscroll.pack(side='bottom',fill='x');code.pack(fill='both',expand=True,pady=8)
    code.tag_configure('added',foreground='#86efac')
    code.tag_configure('removed',foreground='#fca5a5')
    code.tag_configure('header',foreground='#93c5fd')
    bottom=ttk.Frame(root,padding=(12,3));bottom.pack(fill='x')
    ttk.Label(bottom,text='RMC evidence per stage',font=('DejaVu Sans',12,'bold')).pack(anchor='w')
    columns=('stage','oracle','rmc','source','states','transitions','seconds','cut')
    table=ttk.Treeview(bottom,columns=columns,show='headings',height=5)
    widths=(170,100,130,130,75,90,75,125)
    for k,width in zip(columns,widths):
        table.heading(k,text=k.replace('_',' ').title());table.column(k,width=width,stretch=True,anchor='w')
    table.pack(fill='x',expand=True)
    actions=ttk.Frame(root,padding=(12,7));actions.pack(fill='x')
    def selected_story():return next(s for s in stories if s.key==story_var.get())
    def selected_stage():return selected_story().stages[stage_var.get()]
    def redraw(*_):
        if not root.winfo_exists():return
        st=selected_stage();_draw_canvas(canvas,st,tick_var.get());tlabel.configure(text=f'tick {tick_var.get()}')
    def stop_animation():
        if timer['id'] is not None:
            root.after_cancel(timer['id']);timer['id']=None
    def fill_table():
        for key in table.get_children():table.delete(key)
        st=selected_story()
        for i,s in enumerate(st.stages):
            r=_stat_line(s,_stage_root(out,st.key,s))
            result=r['rmc_status'].upper()
            cut=r.get('cut'); cut_label=f"{cut['route']}: {cut['min_wait']}..{cut['max_wait']}" if cut else ''
            table.insert('',tk.END,iid=str(i),values=(s.key,r['predicted_oracle'],result,
                   'ARCHIVED' if r['evidence'].startswith('ARCHIVED') else 'FRESH' if r['evidence'].startswith('FRESH') else '—',
                   r['states'],r['transitions'],r['seconds'],cut_label))
        if str(stage_var.get()) in table.get_children():table.selection_set(str(stage_var.get()))
    def choose(idx):
        stop_animation(); st=selected_story()
        idx=max(0,min(idx,len(st.stages)-1));stage_var.set(idx)
        stage_list.selection_clear(0,tk.END);stage_list.selection_set(idx);stage_list.see(idx)
        curr=st.stages[idx]; max_t=max(8,curr.candidate.worst_case_goal_tick+1)
        slider.configure(to=max_t);tick_var.set(min(3,max_t));slider.set(tick_var.get())
        detail.configure(state='normal');detail.delete('1.0',tk.END)
        detail.insert(tk.END,curr.title+'\n\n'+curr.detail+'\n\n'+(curr.note or st.note or st.description)+'\n')
        detail.configure(state='disabled')
        update_code();fill_table();redraw()
    def update_code(*_):
        file=_stage_root(out,selected_story().key,selected_stage())/('changes_from_previous.diff' if code_mode.get()=='diff' and stage_var.get()>0 else 'candidate.rebeca')
        txt=file.read_text(encoding='utf-8')
        code.configure(state='normal');code.delete('1.0',tk.END)
        for line in txt.splitlines(True):
            tag='added' if line.startswith('+') and not line.startswith('+++') else 'removed' if line.startswith('-') and not line.startswith('---') else 'header' if line.startswith('@@') else ''
            code.insert(tk.END,line,tag)
        code.configure(state='disabled')
    def switch_story(_=None):
        story_var.set(stories[selector.current()].key)
        stage_list.delete(0,tk.END)
        for s in selected_story().stages:stage_list.insert(tk.END,s.title)
        choose(0)
    def step_play():
        timer['id']=None; st=selected_stage();last=max(8,st.candidate.worst_case_goal_tick+1)
        nxt=(tick_var.get()+1)%(last+1)
        tick_var.set(nxt);slider.set(nxt);redraw()
        timer['id']=root.after(700,step_play)
    def verify_selected():
        if not jar:
            messagebox.showinfo('RMC not configured','Relaunch with --rmc /path/to/rmc-2.15.jar to enable fresh verification.');return
        if busy['running']:return
        i=stage_var.get();sk=selected_story().key
        busy['running']=True
        status.set(f'Running real RMC for {sk} stage {i}; user interface remains responsive...')
        def worker():
            try:task_queue.put(('success',sk,i,verify_stage(out,sk,i,jar,timeout)))
            except Exception as exc:task_queue.put(('failure',sk,i,str(exc)))
        threading.Thread(target=worker,daemon=True).start()
    def check_worker():
        try:
            while True:
                kind,sk,i,data=task_queue.get_nowait();busy['running']=False
                if kind=='success':
                    status.set(f"FRESH RMC: {sk} / {i}: {data['verdict']} · {data['states']} states · {data['transitions']} transitions · {data['seconds']} s")
                else:
                    status.set(f'RMC INCONCLUSIVE: {sk}/{i}: {data}')
                    messagebox.showerror('RMC incomplete',str(data))
                fill_table()
        except queue.Empty:pass
        root.after(250,check_worker)
    ttk.Button(actions,text='← Previous model',command=lambda:choose(stage_var.get()-1)).pack(side='left')
    ttk.Button(actions,text='Next model →',command=lambda:choose(stage_var.get()+1)).pack(side='left',padx=8)
    ttk.Button(actions,text='▶ Play robot',command=lambda:(stop_animation(),step_play())).pack(side='left',padx=8)
    ttk.Button(actions,text='⏸ Stop',command=stop_animation).pack(side='left')
    ttk.Button(actions,text='Verify THIS stage with RMC',command=verify_selected).pack(side='left',padx=18)
    ttk.Label(actions,textvariable=status,foreground='#1d4ed8',wraplength=570).pack(side='left',fill='x',expand=True)
    selector.bind('<<ComboboxSelected>>',switch_story)
    stage_list.bind('<<ListboxSelect>>',lambda ev:choose(stage_list.curselection()[0]) if stage_list.curselection() and stage_list.curselection()[0]!=stage_var.get() else None)
    code_mode.trace_add('write',update_code)
    canvas.bind('<Configure>',lambda ev:redraw())
    switch_story();check_worker();root.mainloop()


def main(argv=None):
    p=argparse.ArgumentParser(description='Native desktop GUI with 3 Timed Rebeca examples, source diffs, RMC statistics and animated grid.')
    p.add_argument('--out',type=Path,default=Path('results/local_rebeca_stages'))
    p.add_argument('--rmc',type=Path,help='Local RMC 2.15 JAR; enables fresh verification')
    p.add_argument('--timeout',type=int,default=180)
    p.add_argument('--export-only',action='store_true',help='Only export .rebeca, diff, SVG, CSV; no GUI required')
    p.add_argument('--verify-all',action='store_true',help='Run fresh RMC for every stage (requires --rmc)')
    args=p.parse_args(argv)
    if args.timeout<10 or args.timeout>3600:p.error('timeout must be 10..3600 seconds')
    jar=args.rmc.expanduser().resolve() if args.rmc else None
    if args.verify_all and jar is None:p.error('--verify-all requires --rmc')
    if jar is not None and not jar.is_file():p.error(f'RMC jar not found: {jar}')
    out=args.out.expanduser().resolve()
    try:
        result=export_all(out)
        print(json.dumps(result,indent=2))
        if args.verify_all:
            for story in storyboards():
                for i,stage in enumerate(story.stages):
                    verdict=verify_stage(out,story.key,i,jar,args.timeout)
                    print(f"RMC {story.key} / {stage.key} — {verdict['verdict']} | {verdict['states']} states, {verdict['transitions']} transitions | {verdict['seconds']}s",flush=True)
        if not args.export_only:
            launch_gui(out,jar,args.timeout)
    except Exception as exc:
        print(f'STAGED_DESKTOP_HALTED: {exc}',file=sys.stderr)
        return 2
    return 0

if __name__=='__main__':raise SystemExit(main())
