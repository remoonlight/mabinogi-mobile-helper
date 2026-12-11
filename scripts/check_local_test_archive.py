from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / 'knowledge/archive/test_evidence_manifest.json'


def main():
    parser = argparse.ArgumentParser(description='检查本地归档测试原件并显式运行，不加入云端回归')
    parser.add_argument('--verify-only', action='store_true')
    args = parser.parse_args()
    entries = json.loads(MANIFEST.read_text('utf8'))['files']
    paths = []
    for entry in entries:
        path = ROOT / entry['archive']
        if not path.is_file():
            parser.error(f'本地归档缺失：{path}')
        if hashlib.sha256(path.read_bytes()).hexdigest() != entry['archive_sha256']:
            parser.error(f'本地归档已变化，须重新审阅并登记：{path}')
        paths.append(str(path))
    if args.verify_only:
        print(f'{len(paths)} 份归档原件校验通过')
        return 0
    env=os.environ.copy()
    env['PYTHONPATH']=str(ROOT/'tests')+os.pathsep+env.get('PYTHONPATH','')
    return subprocess.call([sys.executable, '-m', 'pytest', '-c', str(ROOT / 'pyproject.toml'), *paths], cwd=ROOT, env=env)


if __name__ == '__main__':
    raise SystemExit(main())
