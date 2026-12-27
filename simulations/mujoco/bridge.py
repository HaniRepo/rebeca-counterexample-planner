"""The only interface to the unchanged, installed Rebeca multiwait planner.

No local copies of the planning or formal verification algorithm live here.
"""
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
from typing import Any
import hashlib
import json


@dataclass(frozen=True)
class AcceptedPlan:
    path: tuple[tuple[int, int], ...]
    waits: tuple[int, ...]
    mode: str                         # RMC or ORACLE_ONLY_NOT_RMC
    status: str                       # selected plan and checker mode
    checks: int
    pruned: int
    evidence_dir: Path
    source_sha256: str
    scenario: dict[str, Any]


def require_real_evidence(manifest: dict, result: dict, allow_oracle: bool) -> None:
    """Never turn analytical safety or inconclusive RMC into a verification claim."""
    if result.get('status') != 'SAFE_PLAN_SELECTED' or not result.get('selected'):
        raise RuntimeError('No selected safe candidate: physics execution blocked')
    if allow_oracle:
        if manifest.get('status') != 'ORACLE_ONLY_NOT_RMC' or result.get('mode') != 'ORACLE_ONLY_NOT_RMC':
            raise RuntimeError('Inconsistent analytical-only evidence')
    else:
        if manifest.get('status') != 'RMC_VERIFIED_PLAN' or result.get('mode') != 'RMC':
            raise RuntimeError('Real conclusive RMC evidence is required')
        matches=[e for e in result.get('events', [])
                 if e.get('rmc_result') == 'satisfied' and e.get('decision') == 'CHECKED'
                 and e.get('candidate') == result['selected']['id']]
        if len(matches) != 1 or not matches[0].get('report'):
            raise RuntimeError('Missing accepted-candidate RMC report')
        report_path=Path(matches[0]['report'])
        if not report_path.is_file() or report_path.name!='out.xml':
            raise RuntimeError('Missing accepted-candidate XML report on disk')


def plan_and_verify(scenario_path: Path, output_dir: Path,
                    rmc_jar: Path | None, timeout: int,
                    allow_oracle: bool, max_checks: int = 300) -> AcceptedPlan:
    try:
        from rebeca_planner import multiwait_cli as cli
    except ImportError as exc:
        raise RuntimeError('Install the existing rebeca-counterexample-planner with pip install -e .') from exc
    if not allow_oracle and (rmc_jar is None or not rmc_jar.is_file()):
        raise FileNotFoundError('Real RMC 2.15 JAR required, or use explicit --oracle-only for a non-verified test')
    if max_checks < 1:
        raise ValueError('candidate-limit must be positive')
    scenario_path = scenario_path.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    evidence = output_dir / 'rebeca_evidence'
    # Detect and refuse accidental reuse: never let stale check results support new simulation.
    if evidence.exists() and any(evidence.iterdir()):
        raise FileExistsError(f'{evidence} already has results. Choose a new --out directory.')
    config = json.loads(scenario_path.read_text(encoding='utf-8'))
    output = cli.run(scenario_path, evidence, rmc_jar, timeout, allow_oracle,
                     max_checks, 'guided', compare_scalar=False)
    manifest = json.loads((evidence/'manifest.json').read_text(encoding='utf-8'))
    require_real_evidence(manifest, output, allow_oracle)
    selected = output['selected']
    source = evidence/'selected_multiwait.rebeca'
    if not source.is_file():
        raise RuntimeError('Selected Rebeca source is missing')
    if not allow_oracle:
        checked= evidence/'checked_models'/selected['id']/'candidate.rebeca'
        if not checked.is_file() or checked.read_bytes()!=source.read_bytes():
            raise RuntimeError('The selected source does not match the model actually sent to RMC')
        report_path=Path(next(e['report'] for e in output['events']
                         if e.get('candidate')==selected['id'] and e.get('rmc_result')=='satisfied'))
        if report_path.resolve().parent != checked.resolve().parent:
            raise RuntimeError('RMC XML result is not associated with selected candidate folder')
    return AcceptedPlan(
        path=tuple(tuple(c) for c in output['selected_path']),
        waits=tuple(selected['waits']),
        mode=output['mode'], status=output['status'],
        checks=int(output['checks']), pruned=int(output['pruned']),
        evidence_dir=evidence,
        source_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),
        scenario=config,
    )


def export_manifest(out: Path, plan: AcceptedPlan, physics_report: dict) -> Path:
    record = {
        'simulation_engine': 'MuJoCo' if physics_report.get('engine') == 'mujoco' else physics_report.get('engine'),
        'formal_checker_mode': plan.mode,
        'formal_model_verified': plan.mode == 'RMC',
        'model_relative_safety_only': True,
        'not_verified': ['continuous-space footprint', 'physical execution and stop protocol',
                         'obstacle perception', 'dynamic robot model calibration'],
        'source_sha256': plan.source_sha256,
        'selected_path': [list(p) for p in plan.path],
        'selected_waits': list(plan.waits),
        'rmc_checks': plan.checks if plan.mode == 'RMC' else None,
        'analytical_checks': plan.checks if plan.mode != 'RMC' else None,
        'certified_pruned_candidates': plan.pruned if plan.mode == 'RMC' else None,
        'physics': physics_report,
    }
    out.mkdir(parents=True, exist_ok=True)
    path = out/'experiment_manifest.json'
    path.write_text(json.dumps(record, indent=2, sort_keys=True)+'\n', encoding='utf-8')
    return path
