#!/usr/bin/env python3
"""Publish *actual* RMC-checked MuJoCo experiment media into the Git tree.

All three scenarios must have conclusive real-RMC evidence, a successful MuJoCo
experiment, a matching selected Rebeca source hash, and a real physics video.
Run from anywhere; repo root is inferred from this file's location.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import tempfile

SCENARIOS = ('temporary', 'persistent', 'discovery')


def load_json(path: Path) -> dict:
    if not path.is_file():
        raise ValueError(f'Missing required evidence: {path}')
    return json.loads(path.read_text(encoding='utf-8'))


def model_dir(folder: Path, name: str) -> Path:
    if name == 'discovery':
        return folder / 'phase1_after_observation' / 'rebeca_evidence'
    return folder / 'rebeca_evidence'


def validate_experiment(folder: Path, name: str) -> dict:
    """Strictly validate files, avoiding optimistic labels or canned previews."""
    manifest = load_json(folder/'experiment_manifest.json')
    status = load_json(folder/'run_status.json')
    physics = manifest.get('physics') or {}
    if (manifest.get('formal_checker_mode') != 'RMC'
            or manifest.get('formal_model_verified') is not True):
        raise ValueError(f'{name}: real RMC verification was not recorded')
    if status.get('status') != 'PHYSICS_FINISHED' or status.get('formal_model_verified') is not True:
        raise ValueError(f'{name}: real RMC + physics was not completed')
    if (manifest.get('simulation_engine') != 'MuJoCo'
            or physics.get('engine') != 'mujoco'
            or physics.get('physics_experiment_pass') is not True
            or status.get('physics_experiment_pass') is not True):
        raise ValueError(f'{name}: MuJoCo did not report a passing physics run')
    if physics.get('any_approximate_footprint_overlap') is not False:
        raise ValueError(f'{name}: simulated footprint overlap was recorded')
    evidence = model_dir(folder, name)
    selected_source = evidence/'selected_multiwait.rebeca'
    if not selected_source.is_file():
        raise ValueError(f'{name}: selected Rebeca source missing')
    h = hashlib.sha256(selected_source.read_bytes()).hexdigest()
    if h != manifest.get('source_sha256'):
        raise ValueError(f'{name}: selected Rebeca source SHA256 mismatch')
    result=load_json(evidence/'result.json')
    if result.get('mode') != 'RMC' or result.get('status') != 'SAFE_PLAN_SELECTED':
        raise ValueError(f'{name}: accepted RMC plan result missing')
    selected = result.get('selected') or {}
    chosen_id=selected.get('id')
    matches = [e for e in result.get('events', ())
               if e.get('candidate') == chosen_id and e.get('rmc_result') == 'satisfied'
               and e.get('decision') == 'CHECKED']
    if len(matches) != 1:
        raise ValueError(f'{name}: missing unique conclusive RMC candidate event')
    checked = evidence/'checked_models'/chosen_id
    checked_source = checked/'candidate.rebeca'
    checked_xml = checked/'out.xml'
    if not checked_source.is_file() or checked_source.read_bytes() != selected_source.read_bytes():
        raise ValueError(f'{name}: checked candidate source differs from selected model')
    if not checked_xml.is_file():
        raise ValueError(f'{name}: accepted RMC out.xml missing')
    # The report location in event is originally local absolute path. We compare
    # the exact copy, not a possibly stale location serialized inside result.json.
    movie=folder/'physics'/'mujoco_motion.mp4'
    gif=folder/'physics'/'mujoco_motion.gif'
    png=folder/'physics'/'mujoco_motion.png'
    for media in (movie,gif,png):
        if not media.is_file() or not media.stat().st_size:
            raise ValueError(f'{name}: real MuJoCo media missing: {media}')
    if movie.stat().st_size > 95*1024*1024:
        raise ValueError(f'{name}: MP4 exceeds recommended Git hosting limit; publish video as a Release asset')
    if gif.read_bytes()[:6] not in (b'GIF87a', b'GIF89a'):
        raise ValueError(f'{name}: invalid GIF file')
    # A basic MP4 brand check; not a full video decoder or a proof of provenance.
    with movie.open('rb') as stream:
        if b'ftyp' not in stream.read(32):
            raise ValueError(f'{name}: invalid MP4 header')
    return {
        'experiment': name,
        'formal_checker_mode': 'RMC',
        'model_relative_safety_only': True,
        'simulation_engine': 'MuJoCo',
        'selected_path': manifest.get('selected_path'),
        'selected_waits': manifest.get('selected_waits'),
        'rmc_checks': manifest.get('rmc_checks'),
        'certified_pruned_candidates': manifest.get('certified_pruned_candidates'),
        'selected_rebeca_sha256': h,
        'physics_experiment_pass': True,
        'max_waypoint_error_m': physics.get('max_waypoint_error_at_nominal_ticks_m'),
        'limitations': (
            'RMC verifies only bounded discrete point-grid collision safety. '
            'MuJoCo is a simplified planar physical proxy, not the Yahboom hardware. '
            'Discovery is scripted before departure, not an in-motion sensing proof.'
        ),
        'sources': {'mp4': movie, 'gif': gif, 'png': png,
                    'rebeca': selected_source, 'rmc_xml': checked_xml},
    }


def publish(results: Path, repo_root: Path, replace: bool = False) -> Path:
    results = results.expanduser().resolve()
    repo_root=repo_root.expanduser().resolve()
    if not (repo_root/'simulations'/'mujoco'/'run_demo.py').is_file():
        raise ValueError('The destination is not the Git-enabled Rebeca simulator folder')
    verified = [validate_experiment(results/n, n) for n in SCENARIOS]
    target=repo_root/'simulations'/'mujoco'/'media'
    if target.exists() and any(target.iterdir()) and not replace:
        raise FileExistsError(f'{target} contains files; use --replace for a full re-publication')
    # Validate all scenarios BEFORE changing anything in the destination.
    with tempfile.TemporaryDirectory(prefix='mujoco_publish_',dir=target.parent) as tmp:
        staged=Path(tmp)/'media'
        staged.mkdir()
        for item in verified:
            name=item['experiment']
            source=item.pop('sources')
            for ext, key in [('mp4','mp4'),('gif','gif'),('png','png'),('rebeca','rebeca'),('xml','rmc_xml')]:
                shutil.copyfile(source[key],staged/f'{name}.{ext}')
            (staged/f'{name}.json').write_text(
                json.dumps(item,indent=2,sort_keys=True)+'\n',encoding='utf-8')
            print(f'VALIDATED {name}: RMC satisfied / MuJoCo pass / SHA256 {item["selected_rebeca_sha256"][:12]}...')
        if target.exists():
            if not replace:
                raise FileExistsError('Refusing to overwrite existing media without --replace')
            shutil.rmtree(target)
        shutil.copytree(staged,target)
    print('PUBLISHED MEDIA:',target)
    return target


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--results',required=True,type=Path,
                        help='Directory containing temporary/, persistent/ and discovery/ results')
    parser.add_argument('--repo-root',default=Path(__file__).resolve().parents[2],type=Path,
                        help='Git checkout root; defaults to script parent repository')
    parser.add_argument('--replace',action='store_true',help='Replace an existing published video set in one batch')
    args=parser.parse_args(argv)
    try:
        publish(args.results,args.repo_root,args.replace)
    except (ValueError,FileNotFoundError,FileExistsError) as e:
        parser.exit(2, f'NOT PUBLISHED: {e}\n')
    return 0


if __name__=='__main__': raise SystemExit(main())
