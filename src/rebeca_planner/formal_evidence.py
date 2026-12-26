"""Reproducible, hardware-free Timed Rebeca evidence viewer.

Default mode validates and displays *archived* RMC 2.15 XML evidence from a
prior author-supplied run. It does NOT run the checker. --rmc rechecks six
specific generated models with the installed RMC JAR. --compare-rmc optionally
benchmarks guided and naive searches with real, independent RMC calls.

No existing planning or model-generation semantics are modified here.
"""
from __future__ import annotations

import argparse
import csv
import difflib
import hashlib
from html import escape
import json
from pathlib import Path
import sys
import time

from . import grid, model as m, rmc

REPO = Path(__file__).resolve().parents[2]
FIXTURE = REPO / 'examples' / 'formal_evidence'
BASE_CASE = m.Case('initial_incomplete_knowledge', 5, ())
UPDATED_CASE = m.Case('world_temporary', 5, (m.Hazard(2, 2, 2, 4),))
MOVING_CASE = m.Case('moving_timed_obstacle', 5, (
    m.Hazard(2, 0, 1, 1), m.Hazard(2, 1, 2, 2),
    m.Hazard(2, 2, 3, 4), m.Hazard(2, 3, 5, 6),
))


def selections():
    _, candidates = grid.make_candidates(5, 12, 4)
    pool = {c.id: c for c in candidates}
    return pool, [
        ('before', BASE_CASE, pool['direct_wait0']),
        ('after_direct', UPDATED_CASE, pool['direct_wait0']),
        ('after_alternative', UPDATED_CASE, pool['auto_01_wait0']),
        ('after_detour', UPDATED_CASE, pool['auto_02_wait0']),
        ('moving_direct', MOVING_CASE, pool['direct_wait0']),
        ('moving_detour', MOVING_CASE, pool['auto_02_wait0']),
    ]


def _write_json(path: Path, obj: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')


def _check_archived() -> dict:
    """Strictly verify identity and parse archived XML; never label it a new run."""
    info = json.loads((FIXTURE / 'archive_evidence.json').read_text(encoding='utf-8'))
    _, entries = selections()
    for key, case, plan in entries[:4]:
        root = FIXTURE / 'archived_rmc' / key
        original = (root / 'candidate.rebeca').read_bytes()
        report_bytes = (root / 'out.xml').read_bytes()
        record = info['archived_models'][key]
        if original != m.generate_model(plan, case).encode('utf-8'):
            raise AssertionError(f'Archived Rebeca source differs from generator: {key}')
        if hashlib.sha256(original).hexdigest() != record['model_sha256']:
            raise AssertionError(f'Archived source SHA-256 mismatch: {key}')
        if hashlib.sha256(report_bytes).hexdigest() != record['xml_sha256']:
            raise AssertionError(f'Archived XML SHA-256 mismatch: {key}')
        parsed = m.parse_report(root / 'out.xml', plan, case)
        for name, field in [('result', 'rmc_result'), ('states', 'states'), ('transitions', 'transitions')]:
            if record[name] != parsed[field]:
                raise AssertionError(f'Archived RMC verdict mismatch: {key}/{name}')
        if (parsed['rmc_result'] == 'assertion failed') != m.analytical_unsafe(plan, case):
            raise AssertionError(f'Checker/oracle disagreement: {key}')
        if 'derived_certified_cut' in record:
            lo, hi = m.learned_cut(plan, case, parsed['witness'], 4)
            if (lo, hi) != (record['derived_certified_cut']['min_wait'],
                            record['derived_certified_cut']['max_wait']):
                raise AssertionError(f'Counterexample cut mismatch: {key}')
    if (FIXTURE / 'collision.property').read_text() != rmc.PROPERTY:
        raise AssertionError('Collision property differs from checked property')
    return info


def _analytical_comparison() -> dict:
    _, plans = grid.make_candidates(5, 12, 4)
    naive = m.run_strategy('naive', plans, UPDATED_CASE,
                           lambda p: m.oracle_verifier(p, UPDATED_CASE), 4)
    guided = m.run_strategy('guided', plans, UPDATED_CASE,
                            lambda p: m.oracle_verifier(p, UPDATED_CASE), 4)
    if naive['selected'] != guided['selected']:
        raise AssertionError('Naive and guided selected different plans')
    return {'label': 'ANALYTICAL_ORACLE_ONLY', 'naive_evaluations': naive['rmc_calls'],
            'guided_evaluations': guided['rmc_calls'],
            'pruned_candidates': guided['pruned'],
            'selected': guided['selected'],
            'warning': 'These are Python analytical oracle calls, NOT measured RMC calls.'}


def _run_rmc(out: Path, jar: Path, timeout: int) -> dict:
    """Six *real* RMC checks with re-generated Timed Rebeca sources."""
    if not jar.is_file():
        raise FileNotFoundError(f'RMC JAR not found: {jar}')
    out.mkdir(parents=True, exist_ok=True)
    property_path = out / 'collision.property'
    property_path.write_text(rmc.PROPERTY, encoding='utf-8')
    rows = {}
    _, entries = selections()
    for key, case, plan in entries:
        folder = out / 'fresh_rmc' / key
        start = time.perf_counter()
        report = rmc.verify_one(jar, m.generate_model(plan, case), property_path, folder, timeout)
        verdict = m.parse_report(report, plan, case)
        if (verdict['rmc_result'] == 'assertion failed') != m.analytical_unsafe(plan, case):
            raise AssertionError(f'Fresh RMC disagrees with analytical oracle: {key}')
        rows[key] = {'result': verdict['rmc_result'], 'states': verdict['states'],
                     'transitions': verdict['transitions'],
                     'seconds': round(time.perf_counter() - start, 3),
                     'candidate': plan.id, 'case_name': case.name,
                     'model_sha256': hashlib.sha256(m.generate_model(plan, case).encode()).hexdigest(),
                     'xml_path': f'fresh_rmc/{key}/out.xml'}
    return {'status': 'FRESH_RMC_CHECKS_SUCCEEDED', 'results': rows}


def _compare_rmc(out: Path, jar: Path, timeout: int) -> dict:
    """Run each candidate independently for naive and guided; no cached verdicts."""
    _, pool = grid.make_candidates(5, 12, 4)
    out.mkdir(parents=True, exist_ok=True)
    prop = out / 'collision.property'
    prop.write_text(rmc.PROPERTY, encoding='utf-8')
    comparison = {}
    for strategy in ('naive', 'guided'):
        count = [0]
        def verify(candidate):
            count[0] += 1
            folder = out / 'benchmark_rmc' / strategy / f'{count[0]:02d}_{candidate.id}'
            start = time.perf_counter()
            report = rmc.verify_one(jar, m.generate_model(candidate, UPDATED_CASE), prop, folder, timeout)
            ans = m.parse_report(report, candidate, UPDATED_CASE)
            ans['seconds'] = round(time.perf_counter() - start, 6)
            return ans
        result = m.run_strategy(strategy, pool, UPDATED_CASE, verify, 4)
        comparison[strategy] = {'calls': result['rmc_calls'], 'pruned': result['pruned'],
                                'failed': result['failed'], 'states_sum': result['states_sum'],
                                'transitions_sum': result['transitions_sum'],
                                'elapsed_seconds': result['build_verify_seconds'],
                                'selected': result['selected'],
                                'learned_cuts': result['learned_cuts']}
    if comparison['naive']['selected'] != comparison['guided']['selected']:
        raise AssertionError('Fresh RMC benchmark strategies select different plans')
    return {'status': 'FRESH_RMC_NAIVE_VS_GUIDED_MEASURED',
            'caution': 'Benchmarked on this machine; costs depend on hardware and RMC compilation time.',
            'strategies': comparison}


def _render_evidence_html(info: dict, oracle: dict, out: Path, fresh: dict | None,
                          benchmark: dict | None) -> str:
    records = info['archived_models']
    names = [('before', 'Before observation', 'Initial model, no known hazard'),
             ('after_direct', 'After observation: direct', 'Unsafe after hazard added'),
             ('after_alternative', 'First alternative', 'Unsafe route candidate'),
             ('after_detour', 'Verified detour', 'Selected safe candidate')]
    lines = []
    for key, name, sub in names:
        d = records[key]
        status = 'SATISFIED' if d['result'] == 'satisfied' else 'ASSERTION FAILED'
        cls = 'safe' if status == 'SATISFIED' else 'bad'
        witness = d.get('witness') or {}
        wt = '' if not witness else f"<p class='small'>Counterexample: {escape(witness['kind'])} at step {witness['failure_step']}, tick {witness['failure_move_time']}.</p>"
        lines.append(f'''<article class="card"><p class="eyebrow">{escape(sub)}</p><h3>{escape(name)}</h3>
        <p class="status {cls}">{status}</p>
        <p><strong>{d['states']}</strong> states &nbsp;·&nbsp; <strong>{d['transitions']}</strong> transitions</p>
        {wt}
        <p class="filelinks"><a href="{escape(f'../../../examples/formal_evidence/archived_rmc/{key}/candidate.rebeca')}">Rebeca source</a> · 
        <a href="{escape(f'../../../examples/formal_evidence/archived_rmc/{key}/out.xml')}">RMC XML</a></p></article>''')
    # Prefer self-contained relative links to *copied* evidence for portability.
    links=''.join(lines).replace('../../../examples/formal_evidence/archived_rmc/', 'archived_rmc/')
    source_before=(out/'models'/'before.rebeca').read_text(encoding='utf-8')
    source_after=(out/'models'/'after_direct.rebeca').read_text(encoding='utf-8')
    source_safe=(out/'models'/'after_detour.rebeca').read_text(encoding='utf-8')
    before_field=source_before.split('reactiveclass Robot',1)[0].split('reactiveclass ObstacleField',1)[1]
    after_field=source_after.split('reactiveclass Robot',1)[0].split('reactiveclass ObstacleField',1)[1]
    unified=(out/'model_before_after.diff').read_text(encoding='utf-8')
    cards = ''.join(f'<div class="barrow"><span>{escape(nm)}</span><div class="meter"><div class="fill" style="width:{(records[k][field]/max(records[z][field] for z in records))*100:.1f}%"></div></div><b>{records[k][field]}</b></div>' for field,nm in [('states','States'),('transitions','Transitions')] for k in ('before','after_direct','after_alternative','after_detour'))
    ordered_names=['Before','Direct, now unsafe','Alternative, unsafe','Detour, safe']
    groups=''.join(f'<div class="barlabel">{escape(ordered_names[i])}</div>'+''.join(f'<div class="barrow"><span>{escape(field.capitalize())}</span><div class="meter"><div class="fill {"warn" if records[k]["result"] != "satisfied" else ""}" style="width:{records[k][field]*100/127:.1f}%"></div></div><b>{records[k][field]}</b></div>' for field in ('states','transitions')) for i,k in enumerate(['before','after_direct','after_alternative','after_detour']))
    def escape_script(text): return escape(text)
    fresh_note='<p>No new RMC calls were made when generating this page. The XML reports below were recorded in the archived author run.</p>' if fresh is None else '<p class="safe">Fresh RMC checks succeeded. See <code>fresh_rmc/</code> and <code>fresh_rmc_summary.json</code> for current-machine reports.</p>'
    benchmarks='' if benchmark is None else '<h3>Fresh naive vs guided RMC benchmark</h3><pre>'+escape(json.dumps(benchmark['strategies'],indent=2))+'</pre>'
    return f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>Formal Timed Rebeca Evidence — Before / After</title><style>
:root{{font-family:ui-sans-serif,system-ui,-apple-system,Segoe UI,sans-serif;color:#192945;background:#f2f5fa}}
*{{box-sizing:border-box}}body{{margin:0}}main{{max-width:1180px;margin:36px auto;padding:0 24px 70px}}
h1{{font-size:clamp(28px,4vw,45px);margin:4px 0 12px}}h2{{margin:32px 0 14px}}h3{{margin:10px 0}}p{{line-height:1.55}}
a{{color:#205eb2;text-decoration:none}}a:hover{{text-decoration:underline}}
.hero{{border-radius:16px;padding:27px;background:#183150;color:white}}.hero p{{color:#d8e6f4}}.hero a{{color:#b4d7ff}}
.eyebrow{{font-size:12px;font-weight:700;letter-spacing:.065em;text-transform:uppercase;color:#627492}}
.hero .eyebrow{{color:#b4cee6}}.cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:12px}}
.card,.panel{{padding:19px;border:1px solid #d6e0ea;border-radius:12px;background:white}}
.card p{{margin:8px 0}}.status{{font-weight:800;font-size:13px}}.safe{{color:#187654}}.bad{{color:#b44343}}
.small,.muted{{color:#60708c;font-size:14px}}.twocol{{display:grid;grid-template-columns:1fr 1fr;gap:12px}}
pre{{background:#0d1b2b;color:#e5edf8;border-radius:10px;padding:17px;white-space:pre;overflow:auto;line-height:1.48;font-size:12px;max-height:520px}}
.filelinks{{font-size:14px}}code{{background:#e8eef5;padding:2px 4px;border-radius:4px}}
.meter{{height:10px;background:#e8edf4;border-radius:9px;overflow:hidden;flex:1}}.fill{{height:100%;background:#2863ab}}.fill.warn{{background:#c87648}}
.barrow{{display:flex;align-items:center;gap:9px;margin:5px 0}}.barrow span{{width:92px;font-size:12px;color:#5a6c85}}.barrow b{{font-size:12px;min-width:24px;text-align:right}}
.barlabel{{font-weight:600;margin-top:12px}}table{{border-collapse:collapse;width:100%}}td,th{{text-align:left;padding:10px;border-bottom:1px solid #e5e9f1}}
.stat{{font-size:26px;font-weight:700}}.pill{{display:inline-block;padding:6px 10px;border-radius:7px;background:#e8f4ec;color:#22754d;font-weight:600;font-size:13px}}
@media (max-width:780px){{.twocol{{grid-template-columns:1fr}}}}
</style></head><body><main>
<section class="hero"><p class="eyebrow">RMC 2.15 · real archived XML evidence · Timed Rebeca</p>
<h1>What actually changes in Rebeca?</h1><p>Exactly the same model generator and language. Before discovery, the generated <b>ObstacleField</b> has no known hazard. After the external observation, a new Timed Rebeca candidate is generated with the hazard schedule; RMC rejects the direct path and accepts a verified detour.</p>
<span class="pill">Archived model sources exactly match the generator</span></section>
<h2>1. Verified RMC results (archived run)</h2><p class="muted">The following counts come from the original <code>out.xml</code> reports, not from the Python visualizer.</p>
<div class="cards">{links}</div>
<h2>2. Old vs updated Timed Rebeca source</h2><p>The essential change is in <code>ObstacleField.checkPosition</code>. Both versions below are the real generated code, not simplified pseudocode. <a href="model_before_after.diff">Download unified diff</a>.</p>
<div class="twocol"><section class="panel"><h3>Before: incomplete environment</h3><pre>{escape_script(before_field)}</pre><a href="models/before.rebeca">Full model</a></section>
<section class="panel"><h3>After: observed timed hazard</h3><pre>{escape_script(after_field)}</pre><a href="models/after_direct.rebeca">Full model</a></section></div>
<h2>3. Counterexample-derived repair</h2><div class="panel"><p><b>Direct route:</b> the updated model violates <code>collisionFree</code>. The parsed counterexample certifies route-specific wait exclusion <code>direct: 0..2</code>. The first alternative also fails, while <code>auto_02_wait0</code> satisfies the property.</p>
<p><a href="models/after_detour.rebeca">View the full accepted detour source</a> · <a href="collision.property">View collisionFree property</a></p>
<pre>{escape_script(source_safe.split('reactiveclass Robot',1)[0].split('reactiveclass ObstacleField',1)[1])}</pre></div>
<h2>4. State-space statistics</h2><p class="muted">RMC reached-state and transition counts are not runtime-complexity bounds; counterexample detection may terminate exploration earlier. These are counts from four separately checked models.</p>
<div class="panel">{groups}</div>
<h2>5. Search work: analytical comparison vs actual RMC</h2><div class="twocol"><div class="panel"><p class="eyebrow">Analytical oracle, same candidate ordering</p>
<p class="stat">{oracle['naive_evaluations']} vs {oracle['guided_evaluations']}</p><p>Naive vs guided <b>Python oracle evaluations</b>, not RMC calls. Guided skips {oracle['pruned_candidates']} certified candidates.</p></div>
<div class="panel"><p class="eyebrow">Archived guided RMC run</p><p class="stat">{info['archived_guided_search']['rmc_checks']} checks · {info['archived_guided_search']['certified_pruned_candidates']} pruned</p><p>Real RMC checks after observation in the supplied run; not a measured RMC naive-vs-guided speedup.</p></div></div>
{fresh_note}{benchmarks}
<h2>6. Moving-obstacle source models</h2><div class="panel"><p>The moving case is encoded as <b>four known timed-cell occupancy windows</b>, not a Rebeca actor that changes its trajectory nondeterministically. Its generated models are provided here, but are <b>not</b> part of the four archived RMC checks above.</p><p><a href="models/moving_direct.rebeca">Moving hazard + direct route</a> · <a href="models/moving_detour.rebeca">Moving hazard + detour</a>. Pass <code>--rmc</code> to obtain fresh XML checks for these models.</p></div>
<h2>7. Research scope</h2><div class="panel"><p><b>Important:</b> Obstacle discovery is injected by an external Python simulation at tick 1. The updated RMC model is freshly generated from the original initial state. This does not verify sensing as a Rebeca protocol, stop/resume from a paused global state, arbitrary robot dynamics or physical execution. Arrival and residence safety are bounded by the chosen grid/time model and delay domain.</p>
<p>Evidence provenance and SHA-256 digests: <a href="formal_report.json">formal_report.json</a>; exact archived XML: <a href="archived_rmc/before/out.xml">before</a>, <a href="archived_rmc/after_direct/out.xml">direct unsafe</a>, <a href="archived_rmc/after_detour/out.xml">detour satisfied</a>. <a href="README.md">Experiment instructions</a>.</p></div>
</main></body></html>'''


def run(output: Path, jar: Path | None = None, timeout: int = 180, compare_rmc: bool = False) -> dict:
    if compare_rmc and jar is None:
        raise ValueError('--compare-rmc requires --rmc')
    if jar is not None and not jar.is_file():
        raise FileNotFoundError(f'RMC JAR does not exist: {jar}')
    info = _check_archived()
    oracle = _analytical_comparison()
    output.mkdir(parents=True, exist_ok=True)
    (output / 'models').mkdir(exist_ok=True)
    (output / 'archived_rmc').mkdir(exist_ok=True)
    _, entries = selections()
    for key, case, plan in entries:
        (output / 'models' / (key+'.rebeca')).write_text(m.generate_model(plan, case), encoding='utf-8')
    for key in info['archived_models']:
        target=output / 'archived_rmc' / key
        target.mkdir(exist_ok=True)
        for name in ('candidate.rebeca','out.xml'):
            (target/name).write_bytes((FIXTURE/'archived_rmc'/key/name).read_bytes())
    (output/'collision.property').write_text(rmc.PROPERTY,encoding='utf-8')
    before=(output/'models'/'before.rebeca').read_text().splitlines(keepends=True)
    after=(output/'models'/'after_direct.rebeca').read_text().splitlines(keepends=True)
    (output/'model_before_after.diff').write_text(''.join(difflib.unified_diff(before,after,fromfile='before.rebeca',tofile='after_direct.rebeca')),encoding='utf-8')
    fresh = None
    benchmark = None
    # Fail closed: if any optional checker invocation throws, no success report is written.
    if jar is not None:
        fresh = _run_rmc(output, jar, timeout)
    if compare_rmc:
        benchmark = _compare_rmc(output, jar, timeout)
    if fresh is not None:
        _write_json(output/'fresh_rmc_summary.json',fresh)
    if benchmark is not None:
        _write_json(output/'fresh_rmc_benchmark.json',benchmark)
    result={'status':'ARCHIVED_RMC_EVIDENCE_VALIDATED'+('_AND_FRESH_RMC_SUCCEEDED' if fresh else ''),
            'reference_evidence':info,'analytical_search_comparison':oracle,
            'fresh_rmc':fresh,'fresh_rmc_benchmark':benchmark,
            'warning':'The archived RMC results and Python analytical evaluations are separate evidence sources.'}
    _write_json(output/'formal_report.json',result)
    with (output/'rmc_statistics.csv').open('w',newline='',encoding='utf-8') as fp:
        writer=csv.writer(fp)
        writer.writerow(['case','candidate','verdict','states','transitions','evidence_origin'])
        for key,d in info['archived_models'].items():
            writer.writerow([key,d['candidate'],d['result'],d['states'],d['transitions'],'archived_RMC_2026-12-26'])
        if fresh:
            for key,d in fresh['results'].items():
                writer.writerow([key,d['candidate'],d['result'],d['states'],d['transitions'],'fresh_RMC_local'])
    (output/'README.md').write_text((FIXTURE/'README.md').read_text(encoding='utf-8'),encoding='utf-8')
    (output/'index.html').write_text(_render_evidence_html(info,oracle,output,fresh,benchmark),encoding='utf-8')
    return {'status': result['status'],
            'archived_rmc_models':len(info['archived_models']),
            'fresh_rmc_models':len(fresh['results']) if fresh else 0,
            'analytical_comparison':oracle,
            'html':str(output/'index.html')}


def main(argv=None) -> int:
    parser=argparse.ArgumentParser(description='Show authentic before/after Timed Rebeca source, archived RMC XML and reproducible search statistics.')
    parser.add_argument('--out',type=Path,default=Path('results/formal_evidence'))
    parser.add_argument('--rmc',type=Path,help='Optional RMC 2.15 JAR; run fresh model checks (Java + g++ required)')
    parser.add_argument('--timeout',type=int,default=180)
    parser.add_argument('--compare-rmc',action='store_true',help='Extra fresh naive-vs-guided full RMC benchmark')
    args=parser.parse_args(argv)
    if not 10<=args.timeout<=3600:
        parser.error('timeout must be 10..3600 seconds')
    try:
        report=run(args.out.expanduser().resolve(),
                   args.rmc.expanduser().resolve() if args.rmc else None,
                   args.timeout,args.compare_rmc)
    except Exception as exc:
        print('FORMAL_EVIDENCE_FAILED:',str(exc),file=sys.stderr)
        return 2
    print(json.dumps(report,indent=2))
    return 0

if __name__ == '__main__':
    raise SystemExit(main())
