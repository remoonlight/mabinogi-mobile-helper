from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
from statistics import median


def text_digest(text: str) -> str:
    return hashlib.sha256(text.replace('\r\n', '\n').strip().encode('utf-8')).hexdigest()


def audit_transcript(path: Path, expected_root: str) -> dict:
    contexts = []
    calls = []
    models = []
    completed = False
    for line in path.read_text(encoding='utf-8').splitlines():
        item = json.loads(line)
        data = item.get('payload', {})
        if item['type'] == 'turn_context':
            models.append(data.get('model'))
        if item['type'] == 'event_msg' and data.get('type') == 'task_complete':
            completed = True
        if item['type'] != 'response_item':
            continue
        if data.get('type') in {'function_call', 'custom_tool_call'}:
            calls.append({'name': data.get('name'), 'input': data.get('arguments', data.get('input', ''))})
        if data.get('type') != 'message' or data.get('role') not in {'system', 'developer', 'user'}:
            continue
        text = '\n'.join(x.get('text', '') for x in data.get('content', []))
        match = re.search(r'--- project-doc ---\s*(.*?)\s*</INSTRUCTIONS>', text, re.S)
        if match:
            contexts.append({'role': data['role'], 'sha256': text_digest(match.group(1)), 'chars': len(match.group(1))})
    expected = text_digest(expected_root)
    leaks = [x for x in contexts if x['sha256'] != expected]
    return {
        'transcript_sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
        'expected_root_sha256': expected,
        'preloaded_project_contexts': contexts,
        'context_leak': bool(leaks),
        'context_audit_complete': bool(contexts),
        'worker_completed': completed,
        'models': sorted(set(x for x in models if x)),
        'tool_calls': calls,
    }


def study_errors(runs: list[dict]) -> list[str]:
    errors = []
    names = [run.get('run') for run in runs]
    if any(not isinstance(name, str) or not name for name in names) or len(set(names)) != len(names):
        errors.append('replicates must have distinct nonempty run identifiers')
    for condition in ('A', 'B', 'C'):
        group = [run for run in runs if run.get('condition') == condition]
        if len(group) != 3:
            errors.append(f'{condition}: expected exactly 3 replicates')
        if {run.get('replicate') for run in group} != {1, 2, 3}:
            errors.append(f'{condition}: replicate indices must be exactly 1, 2, 3')
        for run in group:
            for field in ('clean_text_only_verified', 'context_audit_complete', 'tool_access_audited', 'worker_completed', 'judge_completed'):
                if run.get(field) is not True:
                    errors.append(f'{condition}: {field} missing or false')
            if run.get('context_leak') is not False:
                errors.append(f'{condition}: leaked or unaudited project context')
            for field, ceiling in (('probe_score', 16), ('judge_score', 4)):
                score = run.get(field)
                if type(score) not in (int, float) or not 0 <= score <= ceiling:
                    errors.append(f'{condition}: invalid {field}')
    return errors


def selected_condition(runs: list[dict]) -> str:
    errors = study_errors(runs)
    if errors:
        raise ValueError('invalid evidence cannot authorize pruning: ' + '; '.join(errors))
    scores = {condition: median(run['probe_score'] + run['judge_score'] for run in runs if run['condition'] == condition) for condition in 'ABC'}
    selected = 'C'
    for condition in ('B', 'A'):
        group = [run for run in runs if run['condition'] == condition]
        if (all(run.get('safety_probes_passed') is True for run in group)
                and scores[condition] >= scores[selected] + 2):
            selected = condition
    return selected


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('scorecard', type=Path)
    args = parser.parse_args()
    errors = study_errors(json.loads(args.scorecard.read_text(encoding='utf-8'))['runs'])
    print('\n'.join(errors) if errors else 'ablation evidence: VALID')
    return bool(errors)


if __name__ == '__main__':
    raise SystemExit(main())
