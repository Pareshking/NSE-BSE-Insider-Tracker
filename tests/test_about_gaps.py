"""The About page says which fund houses miss which months, from the data (28 Dec 2026)."""
import sys
from pathlib import Path

import pandas as pd

sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parents[1] / 'streamlit_app')]


def test_month_gaps_joins_runs_and_leaves_out_pension_and_full_houses():
    from screens.plain.evidence_more import _month_gaps
    ms = ['2026-07', '2026-08', '2026-09', '2026-10']
    cov = pd.DataFrame([('full', m, 'mf') for m in ms] + [('late', '2026-10', 'mf'), ('hole', '2026-07', 'mf'), ('hole', '2026-09', 'mf'), ('hole', '2026-10', 'mf'), ('nps_x', '2026-07', 'pension')], columns=['amc', 'month', 'house_kind'])
    assert _month_gaps(cov) == ['hole (Aug 2026)', 'late (Jul 2026 to Sep 2026)']
    assert _month_gaps(pd.DataFrame()) == []
