"""Idempotently add a minimal local GUI section without replacing README."""
from pathlib import Path
repo = Path(__file__).resolve().parents[1]
readme = repo / 'README.md'
marker = '<!-- NFM2027_LOCAL_STAGED_REBECA -->'
if readme.is_file():
    body = readme.read_text(encoding='utf-8')
    if marker not in body:
        body += f'''\n\n{marker}\n## Local desktop: three step-by-step Timed Rebeca examples\n\n![Stages of Timed Rebeca model evolution](docs/assets/staged_rebeca_preview.gif)\n\nRun the **native desktop viewer** (no website, ROS 2, or robot needed):\n\n```bash\nsudo apt install python3-tk\npython -m rebeca_planner.staged_desktop --rmc /absolute/path/to/rmc-2.15.jar\n```\n\nSelect among timed waiting, a scripted moving obstacle, and unknown-obstacle\ndiscovery; step through actual generated `.rebeca` sources and diffs, inspect\nthe grid, and run fresh RMC checks with state/transition statistics.\nSee [instructions and limitations](docs/LOCAL_REBECA_DESKTOP.md).\nHistorical counts are labeled **ARCHIVED**, not fresh model checking.\n'''
        readme.write_text(body,encoding='utf-8')
        print('Appended local GUI documentation to README.md')
    else:
        print('README already includes the local GUI section')
else:
    print('README not found; desktop documentation is in docs/LOCAL_REBECA_DESKTOP.md')
ignore = repo / '.gitignore'
text = ignore.read_text(encoding='utf-8') if ignore.exists() else ''
pattern='!examples/formal_evidence/archived_rmc/*/out.xml'
if pattern not in text:
    text+='\n# Public, checksum-validated historic RMC evidence (not arbitrary generated XML)\n'+pattern+'\n'
    ignore.write_text(text,encoding='utf-8')
    print('Enabled tracked archived RMC XML in .gitignore')
