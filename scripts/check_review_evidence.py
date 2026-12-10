from pathlib import Path
import json
import runpy

ROOT = Path(__file__).resolve().parents[1]
AUDIT = runpy.run_path(str(ROOT / 'scripts/audit_agent_text.py'))


def main() -> int:
    inventory = json.loads((ROOT / 'knowledge/ui/reports/agent_text_audit/inventory.json').read_text(encoding='utf-8'))
    errors = AUDIT['review_errors'](inventory, AUDIT['load_reviews'](), ROOT)
    print('\n'.join(errors[:30]) if errors else f"semantic reviews: PASS ({len(inventory['claims'])} units)")
    return bool(errors)


if __name__ == '__main__':
    raise SystemExit(main())
