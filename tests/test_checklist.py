"""The checklist names a table that lost rows (scripts/checklist_peek.py)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import checklist_peek as C  # noqa: E402


def test_a_table_that_lost_rows_is_named():
    text = (ROOT / 'docs' / 'DATA_CHECKLIST.md').read_text()
    assert len(C.fell(dict.fromkeys(('deals', 'depository_trades', 'price_history'), 1), text)) == 2   # price_history keeps 13 months
    assert C.fell({'deals': 10**9, 'not_a_table': 1}, text) == []
