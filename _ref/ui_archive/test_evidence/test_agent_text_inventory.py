from pathlib import Path
import runpy

ROOT = Path(__file__).resolve().parents[3]
AUDIT = runpy.run_path(str(ROOT / 'scripts/audit_agent_text.py'))


def test_inventory_excludes_generated_and_external_text_but_finds_local_skills(tmp_path):
    for name in ('AGENTS.md', '.cursor/skills/local/SKILL.md', '.pytest_cache/README.md',
                 '.venv/README.md', 'scratch/clone/AGENTS.md', '_ref/vendor/README.md'):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('规则。', encoding='utf-8')
    found = {p.relative_to(tmp_path).as_posix() for p in AUDIT['documents'](tmp_path)}
    assert found == {'AGENTS.md', '.cursor/skills/local/SKILL.md'}


def test_candidate_labels_are_not_reported_as_completed_semantic_review(tmp_path):
    before, after = tmp_path / 'before', tmp_path / 'after'
    before.mkdir()
    after.mkdir()
    (before / 'AGENTS.md').write_text('先核对当前授权。', encoding='utf-8')
    result = AUDIT['inventory'](before, after)
    assert result['summary']['files'] == 1
    assert result['files'][0]['bytes_after'] == 0
    assert result['semantic_review_complete'] is False
    assert result['claims'][0]['review'] == 'candidate'


def test_historical_data_cannot_be_called_mechanically_redundant():
    result = AUDIT['classify']('knowledge/archive/data.md', 1, '历史版本价格为100。', 'data')
    assert result['category'] == 'irreducible_judgment'
    assert result['subtype'] == 'evidence_not_instruction'
    assert result['review'] == 'candidate'


def test_empty_source_is_not_a_completed_audit(tmp_path):
    result = AUDIT['inventory'](tmp_path, tmp_path, reviews={'claims': {}, 'reasons': {}})
    assert result['semantic_review_complete'] is False
