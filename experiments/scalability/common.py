"""Shared, fail-closed RMC measurement for scalability experiments.

This file lives outside the planner core; no core source is modified.
"""
from __future__ import annotations
import csv
import hashlib
import json
from pathlib import Path
import time
from unittest.mock import patch

from rebeca_planner import multiwait as mw, model, grid, rmc
from rebeca_planner.cli import load_configuration


def digest_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def digest_file(p: Path) -> str:
    return digest_bytes(Path(p).read_bytes())


def save_json(p: Path, data: dict):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, sort_keys=True, indent=2) + '\n', encoding='utf-8')


def load_world(path: Path):
    case,k,w=load_configuration(Path(path))
    paths=grid.k_shortest_prefix_paths(case.n,k)
    return case,paths,w


def world_digest(case, paths, max_wait: int) -> str:
    return digest_bytes(json.dumps({
        'n':case.n, 'hazards':sorted((h.as_dict() for h in case.hazards),
                                   key=lambda h:(h['x'],h['y'],h['start'],h['end'])),
        'paths':[list(p) for p in paths], 'max_wait':max_wait,
        'DS':list(mw.DS),'DA':list(mw.DA),
    },sort_keys=True).encode())


def profile_rmc(candidate: mw.MultiWaitCandidate, case, jar: Path, prop: Path,
                folder: Path, timeout: int) -> dict:
    # rmc.verify_one() changes cwd to the candidate output directory.  Paths
    # passed to Java, g++ and the generated executable MUST therefore be
    # absolute; otherwise the relative prefix is applied a second time.
    jar = Path(jar).expanduser().resolve(strict=True)
    prop = Path(prop).expanduser().resolve(strict=True)
    folder = Path(folder).expanduser().resolve()
    if not jar.is_file():
        raise FileNotFoundError(f'RMC JAR not present: {jar}')
    t0=time.perf_counter()
    source=mw.generate_model(candidate,case)
    generate_s=time.perf_counter()-t0
    phases={}
    old_command=rmc.run_command
    def timed(args,cwd,log_name,timeout):
        start=time.perf_counter()
        try: return old_command(args,cwd,log_name,timeout)
        finally: phases[{'translation.log':'translation_s',
                         'build.log':'compilation_s',
                         'verification.log':'exploration_s'}[log_name]]=time.perf_counter()-start
    with patch.object(rmc,'run_command',timed):
        report=rmc.verify_one(jar,source,prop,folder,timeout)
    verdict=mw.parse_report(report,candidate,case)
    verdict.update(phases)
    verdict.update(generation_s=generate_s,
                   seconds=time.perf_counter()-t0,
                   source_sha256=digest_bytes(source.encode()),
                   report_sha256=digest_file(report))
    return verdict


def compute_reference(case,paths,max_wait,limit=200000):
    # Used for analytical preflight only. Never report as RMC evidence.
    return {strategy:mw.solve_guided(
       case,paths,max_wait,lambda p:mw.oracle_verifier(p,case),
       candidate_limit=limit,strategy=strategy)
       for strategy in ('naive','exact','guided')}


def machine_info() -> dict:
    import platform
    import subprocess
    import sys
    def first_line(args):
        try:
            p=subprocess.run(args,capture_output=True,text=True,timeout=10)
            if p.returncode==0 and (p.stdout or p.stderr):
                return (p.stdout or p.stderr).splitlines()[0]
        except Exception:pass
        return None
    return {'system':platform.platform(),'processor':platform.processor(),
            'python':sys.version.split()[0], 'compiler':first_line(['g++','--version']),
            'java':first_line(['java','-version']), 'z3':first_line(['z3','-version'])}
