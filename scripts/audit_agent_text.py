from __future__ import annotations

import argparse
import ast
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re

EXCLUDED = {'.git', '.venv', '__pycache__', '.pytest_cache', '.mypy_cache', '.ruff_cache', '.tox', 'build', 'dist', 'scratch', 'logs', '_ref', 'node_modules'}
SUFFIXES = {'.md', '.mdc', '.rst'}
CLASSES = ('restates_code', 'mechanically_enforceable', 'irreducible_judgment')
REVIEW_ACTIONS = {'prior_review', 'retain', 'retain_evidence', 'delete', 'condense', 'structured_evidence'}
ROOT = Path(__file__).resolve().parents[1]
DEFAULT_REVIEWS = ROOT / 'knowledge/ui/reports/agent_text_audit/semantic_reviews.json'


def documents(root: Path) -> list[Path]:
    found = []
    for directory, children, files in os.walk(root):
        children[:] = sorted(x for x in children if x not in EXCLUDED)
        found.extend(Path(directory) / name for name in files if Path(name).suffix.lower() in SUFFIXES)
    return sorted(found)


def statements(text: str):
    fenced = False
    frontmatter = text.startswith('---\n') or text.startswith('---\r\n')
    for line_no, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if line == '---' and (frontmatter or line_no == 1):
            if line_no != 1:
                frontmatter = False
            continue
        if frontmatter:
            continue
        if line.startswith(('```', '~~~')):
            fenced = not fenced
            continue
        if not line or line.startswith('#') or re.fullmatch(r'[| :\-]+', line):
            continue
        parts = [line] if fenced or line.startswith('|') else re.split(r'(?<=[。；！？])', line)
        for part in parts:
            part = part.strip()
            if part:
                yield line_no, part, 'example' if fenced else 'data' if line.startswith('|') else 'claim'


def classify(path: str, line: int, text: str, kind: str) -> dict:
    decision = {'category': 'irreducible_judgment', 'review': 'candidate', 'reason': 'requires semantic review; no executable equivalence established', 'evidence': []}
    if path.startswith(('knowledge/archive/', 'knowledge/ui/reports/')) or path in {'docs/HISTORY.md', 'docs/STATUS.md'} or kind == 'data':
        decision.update(reason='provenance or recorded data; requires per-unit review', subtype='evidence_not_instruction')
    elif re.search(r'\btest_[A-Za-z0-9_]+', text):
        decision.update(category='restates_code', reason='references regression behavior; not proof of equivalence')
    elif re.search(r'必须|禁止|不得|最长|上限|须同时|FAIL.CLOSED', text):
        decision.update(category='mechanically_enforceable', reason='constraint candidate; executable evidence required before deletion')
    elif kind == 'example' or re.search(r'\b(?:src/|mm_assist\.|def |class )', text):
        decision.update(category='restates_code', reason='implementation/example candidate; not proof of equivalence')
    return decision


def load_reviews(path: Path = DEFAULT_REVIEWS) -> dict:
    return json.loads(path.read_text(encoding='utf-8')) if path.exists() else {'claims': {}, 'reasons': {}}


def apply_review(claim: dict, digest: str, reviews: dict) -> None:
    entry = reviews.get('claims', {}).get(claim['id'])
    if not entry or entry.get('source_sha256') != digest or entry.get('text_sha256') != hashlib.sha256(claim['text'].encode('utf-8')).hexdigest():
        return
    reason = reviews.get('reasons', {}).get(entry.get('reason'))
    if (not reason or reason.get('category') not in CLASSES
            or reason.get('action') not in REVIEW_ACTIONS
            or not reason.get('reason') or not isinstance(reason.get('evidence'), list)):
        return
    claim.update(category=reason['category'], review='reviewed', reason=reason['reason'], evidence=reason['evidence'], decision=reason['action'], review_id=entry['reason'])
    if claim['category'] != 'irreducible_judgment':
        claim.pop('subtype', None)
    elif reason['action'] in {'retain_evidence', 'structured_evidence'}:
        claim['subtype'] = 'evidence_not_instruction'


def _regression_path(root: Path, path: str) -> Path:
    target = root / path
    if target.is_file():
        return target
    manifest = root / 'knowledge/archive/test_evidence_manifest.json'
    if manifest.is_file():
        for entry in json.loads(manifest.read_text('utf8')).get('files', []):
            archived = root / entry['archive']
            if (entry['original'] == path and archived.resolve().is_relative_to((root / '_ref/ui_archive').resolve())
                    and archived.is_file() and hashlib.sha256(archived.read_bytes()).hexdigest() == entry['archive_sha256']):
                return archived
    return target


def review_errors(inventory: dict, reviews: dict, root: Path) -> list[str]:
    errors = []
    if not inventory.get('files') or not inventory.get('claims'):
        errors.append('empty source/report is not a completed semantic audit')
    claims = {claim['id']: claim for claim in inventory['claims']}
    sources = {entry['path']: entry['sha256_before'] for entry in inventory['files']}
    for claim_id in sorted(set(reviews.get('claims', {})) - set(claims)):
        errors.append(f'orphan review: {claim_id}')
    for claim_id, claim in claims.items():
        entry = reviews.get('claims', {}).get(claim_id)
        if not entry:
            errors.append(f'missing review: {claim_id}')
            continue
        if entry.get('source_sha256') != sources[claim['path']] or entry.get('text_sha256') != hashlib.sha256(claim['text'].encode('utf-8')).hexdigest():
            errors.append(f'stale review: {claim_id}')
        reason = reviews.get('reasons', {}).get(entry.get('reason'), {})
        if reason.get('category') not in CLASSES or not reason.get('reason') or reason.get('action') not in REVIEW_ACTIONS:
            errors.append(f'invalid decision: {claim_id}')
        if (claim.get('review') != 'reviewed' or claim.get('category') != reason.get('category')
                or claim.get('decision') != reason.get('action') or claim.get('evidence') != reason.get('evidence')):
            errors.append(f'inventory/decision mismatch: {claim_id}')
    for name, reason in reviews.get('reasons', {}).items():
        if reason.get('category') != 'mechanically_enforceable':
            continue
        tests = [path for path in reason.get('evidence', []) if path.startswith('tests/') and path.endswith('.py')]
        if not tests:
            errors.append(f'{name}: missing executable regression reference')
        for path in tests:
            target = _regression_path(root, path)
            if not target.is_file():
                errors.append(f'{name}: regression missing: {path}')
            elif not any(isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith('test_')
                         for node in ast.walk(ast.parse(target.read_text(encoding='utf-8-sig')))):
                errors.append(f'{name}: no executable regression: {path}')
    return sorted(set(errors))


def inventory(source: Path, current: Path, reviews: dict | None = None) -> dict:
    reviews = load_reviews() if reviews is None else reviews
    files = []
    claims = []
    for path in documents(source):
        rel = path.relative_to(source).as_posix()
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        text = raw.decode('utf-8-sig')
        target = current / rel
        files.append({'path': rel, 'bytes_before': len(raw), 'bytes_after': target.stat().st_size if target.is_file() else 0, 'sha256_before': digest, 'kind': 'skill' if path.name == 'SKILL.md' else 'rule' if path.suffix == '.mdc' or path.name == 'AGENTS.md' else 'document'})
        for number, (line, text, kind) in enumerate(statements(text), 1):
            claim = {'id': f'{rel}:{line}:{number}', 'path': rel, 'line': line, 'unit': kind, 'text': text, **classify(rel, line, text, kind)}
            apply_review(claim, digest, reviews)
            claims.append(claim)
    return {
        'schema_version': 2,
        'scope': 'First-party repository Markdown/rules/rst, including ignored local instruction directories; excludes logs, scratch, local dumps, dependencies and host skills outside this repository.',
        'classification_limit': 'Sentence/table-row/example-line units. Only explicit per-unit source/text digests authorize a reviewed label; changed or new source remains candidate. Historical facts/data are marked evidence_not_instruction under the residual category. Review completeness describes the frozen 38-file source scope, not empirical instruction usefulness.',
        'semantic_review_complete': bool(claims) and all(x['review'] == 'reviewed' for x in claims),
        'files': files,
        'summary': {'files': len(files), 'bytes_before': sum(x['bytes_before'] for x in files), 'bytes_after': sum(x['bytes_after'] for x in files), 'skills': sum(x['kind'] == 'skill' for x in files), 'claim_units': len(claims), 'classifications': dict(Counter(x['category'] for x in claims)), 'review_status': dict(Counter(x['review'] for x in claims))},
        'claims': claims,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--current', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--reviews', type=Path, default=DEFAULT_REVIEWS)
    parser.add_argument('--require-reviewed', action='store_true')
    args = parser.parse_args()
    result = inventory(args.source.resolve(), args.current.resolve(), load_reviews(args.reviews))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(result['summary'], ensure_ascii=False))
    return int(args.require_reviewed and not result['semantic_review_complete'])


if __name__ == '__main__':
    raise SystemExit(main())
