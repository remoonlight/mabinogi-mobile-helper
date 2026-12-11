from copy import deepcopy
from pathlib import Path
import hashlib
import json
import runpy

ROOT = Path(__file__).resolve().parents[3]
AUDIT = runpy.run_path(str(ROOT / 'scripts/audit_agent_text.py'))


def test_all_frozen_units_have_exact_source_and_text_bound_decisions():
    inventory = json.loads((ROOT / 'knowledge/ui/reports/agent_text_audit/inventory.json').read_text(encoding='utf-8'))
    assert AUDIT['review_errors'](inventory, AUDIT['load_reviews'](), ROOT) == []
    assert len(inventory['claims']) == 4690
    assert inventory['semantic_review_complete'] is True


def test_changed_text_or_file_never_inherits_review_status():
    claim = {'id': 'doc:3:1', 'text': '原判断。', 'review': 'candidate'}
    reviews = {'claims': {claim['id']: {'source_sha256': 'original',
        'text_sha256': hashlib.sha256(claim['text'].encode()).hexdigest(), 'reason': 'r'}},
        'reasons': {'r': {'category': 'irreducible_judgment', 'reason': '已核对', 'evidence': [], 'action': 'retain'}}}
    accepted = deepcopy(claim)
    AUDIT['apply_review'](accepted, 'original', reviews)
    assert accepted['review'] == 'reviewed'
    changed = deepcopy(claim)
    changed['text'] += '新增要求。'
    AUDIT['apply_review'](changed, 'original', reviews)
    assert changed['review'] == 'candidate'
    AUDIT['apply_review'](claim, 'changed_file', reviews)
    assert claim['review'] == 'candidate'


def test_missing_or_stale_or_fabricated_decisions_fail_validation(tmp_path):
    claim = {'id': 'doc:1:1', 'path': 'doc.md', 'text': '证据。', 'review': 'reviewed',
             'category': 'mechanically_enforceable', 'decision': 'delete', 'evidence': ['tests/missing.py']}
    inventory = {'files': [{'path': 'doc.md', 'sha256_before': 'source'}], 'claims': [claim]}
    reviews = {'claims': {claim['id']: {'source_sha256': 'source',
        'text_sha256': hashlib.sha256(claim['text'].encode()).hexdigest(), 'reason': 'r'}},
        'reasons': {'r': {'category': claim['category'], 'reason': '检查', 'evidence': claim['evidence'], 'action': 'delete'}}}
    assert any('regression missing' in error for error in AUDIT['review_errors'](inventory, reviews, tmp_path))
    assert any('missing review' in error for error in AUDIT['review_errors'](inventory, {'claims': {}, 'reasons': {}}, tmp_path))
    reviews['claims'][claim['id']]['text_sha256'] = 'wrong'
    assert any('stale review' in error for error in AUDIT['review_errors'](inventory, reviews, tmp_path))


def test_empty_report_cannot_pass_the_evidence_gate(tmp_path):
    assert AUDIT['review_errors']({'files': [], 'claims': []}, {'claims': {}, 'reasons': {}}, tmp_path)
