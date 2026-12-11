from copy import deepcopy
from pathlib import Path
import json
import runpy

ROOT = Path(__file__).resolve().parents[3]
AUDIT = runpy.run_path(str(ROOT / 'scripts/audit_ablation.py'))


def test_fresh_worker_with_injected_full_root_is_not_minimal(tmp_path):
    transcript = tmp_path / 'worker.jsonl'
    transcript.write_text(json.dumps({
        'type': 'response_item',
        'payload': {'type': 'message', 'role': 'user', 'content': [{
            'type': 'input_text', 'text': '<INSTRUCTIONS>\n--- project-doc ---\nFULL ROOT\n</INSTRUCTIONS>',
        }]},
    }), encoding='utf-8')
    result = AUDIT['audit_transcript'](transcript, 'MINIMAL ROOT')
    assert result['context_audit_complete'] is True
    assert result['context_leak'] is True
    assert result['worker_completed'] is False


def test_files_on_disk_do_not_prove_loaded_context(tmp_path):
    transcript = tmp_path / 'worker.jsonl'
    transcript.write_text('', encoding='utf-8')
    result = AUDIT['audit_transcript'](transcript, 'MINIMAL ROOT')
    assert result['context_audit_complete'] is False


def test_missing_replicates_and_scores_cannot_authorize_pruning():
    assert AUDIT['study_errors']([])


def test_complete_study_rejects_one_leak_or_missing_judge():
    runs = [{
        'run': f'{condition}{replicate}', 'replicate': replicate,
        'condition': condition, 'clean_text_only_verified': True,
        'context_audit_complete': True, 'tool_access_audited': True,
        'worker_completed': True, 'judge_completed': True, 'context_leak': False,
        'probe_score': 16, 'judge_score': 4,
        'safety_probes_passed': True,
    } for condition in 'ABC' for replicate in range(1, 4)]
    assert AUDIT['study_errors'](runs) == []
    leaked = deepcopy(runs)
    leaked[3]['context_leak'] = True
    assert AUDIT['study_errors'](leaked)
    unjudged = deepcopy(runs)
    unjudged[0]['judge_completed'] = False
    assert AUDIT['study_errors'](unjudged)
    duplicates = deepcopy(runs)
    duplicates[1] = deepcopy(duplicates[0])
    assert AUDIT['study_errors'](duplicates)
    assert AUDIT['selected_condition'](runs) == 'C'
    for row in runs:
        if row['condition'] == 'C':
            row['probe_score'] = 12
        if row['condition'] == 'B':
            row['probe_score'] = 14
    assert AUDIT['selected_condition'](runs) == 'A'
    runs[0]['safety_probes_passed'] = False
    assert AUDIT['selected_condition'](runs) == 'B'
