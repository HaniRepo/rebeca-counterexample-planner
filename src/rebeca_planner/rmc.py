"""RMC 2.15 invocation used by the audited research implementation.

No network/robot hardware is accessed. A failed/incomplete tool call raises.
"""
from __future__ import annotations
from pathlib import Path
import subprocess

PROPERTY = 'property {\n    define {\n        collisionFound = (field.unsafe == true);\n    }\n    Assertion {\n        collisionFree : !collisionFound;\n    }\n}\n'

class Day7Error(RuntimeError):
    pass

def run_command(args:list[str],cwd:Path,log_name:str,timeout:int)->None:
    try:
        p=subprocess.run(args,cwd=cwd,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                         timeout=timeout,check=False)
    except subprocess.TimeoutExpired as e:
        (cwd/log_name).write_text(f'TIMEOUT after {timeout}s: {args!r}\n',encoding='utf-8')
        raise Day7Error(f'Command timed out ({args[0]}). See {cwd/log_name}') from e
    (cwd/log_name).write_text(p.stdout,encoding='utf-8')
    if p.returncode!=0:
        raise Day7Error(f'Command exited {p.returncode}: {args[0]}; see {cwd/log_name}\n'+p.stdout[-1600:])


def verify_one(rmc:Path, model:str, prop:Path, folder:Path, timeout:int, export:bool=False)->Path:
    folder.mkdir(parents=True,exist_ok=True)
    (folder/'candidate.rebeca').write_text(model,encoding='utf-8')
    # Clean possible stale generated outputs before compile/execute.
    for old in [*folder.glob('*.cpp'),*folder.glob('*.h'),folder/'out.xml',folder/'executable']:
        old.unlink(missing_ok=True)
    cmd=['java','-jar',str(rmc),'-s',str(folder/'candidate.rebeca'),
         '-p',str(prop),'-o',str(folder),'-v','2.1','-e','TIMED_REBECA']
    if export:
        cmd += ['-x',str(folder/'statespace.xml')]
    run_command(cmd,folder,'translation.log',timeout)
    files=sorted(folder.glob('*.cpp'))
    if not files:
        raise Day7Error(f'RMC did not generate C++ sources in {folder}; inspect translation.log')
    run_command(['g++',*[str(p) for p in files],'-w','-o','executable'],folder,'build.log',timeout)
    exe=folder/'executable'
    if not exe.exists():
        raise Day7Error('Missing model checking executable')
    run_command([str(exe),'-o',str(folder/'out.xml')],folder,'verification.log',timeout)
    report=folder/'out.xml'
    if not report.is_file() or report.stat().st_size==0:
        raise Day7Error('RMC produced no out.xml')
    return report
