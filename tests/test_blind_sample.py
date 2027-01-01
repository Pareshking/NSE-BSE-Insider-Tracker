import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import blind_sample
import blind_wide


def test_when_the_monthly_sample_turns_red():
    assert not blind_sample.too_many({'right': 28, 'differs': 1}) and not blind_sample.too_many({'right': 10, 'differs': 2, 'not read': 3})
    assert blind_sample.too_many({'right': 7, 'differs': 3}) and blind_sample.too_many({'not read': 15})
    assert not blind_wide.off({'right': 200, 'ONLY WITH US': 1}) and blind_wide.off({'right': 90, 'NOT WITH US': 10}) and blind_wide.off({})
