import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import blind_sample
import blind_wide


def test_when_the_monthly_sample_turns_red():
    assert not blind_sample.too_many({'right': 28, 'differs': 1}) and not blind_sample.too_many({'right': 10, 'differs': 2, 'not read': 3})
    assert blind_sample.too_many({'right': 7, 'differs': 3}) and blind_sample.too_many({'not read': 15})
    assert not blind_wide.off({'right': 200, 'ONLY WITH US': 1}) and blind_wide.off({'right': 90, 'NOT WITH US': 10}) and blind_wide.off({})


def test_a_right_figure_is_not_called_wrong():     # the first monthly run, 2 Jan 2027: four such rows
    j = blind_sample.judge
    f = {'a': {'RevenueFromOperations': '34012.21', 'LevelOfRounding': 'Lakhs'}}
    assert j('results', {'quarter_revenue': 3401221000.0}, f)[0] == 'right' and j('results', {'quarter_revenue': 3501221000.0}, f)[0] == 'differs'
    assert j('results', {'quarter_revenue': 3401221000.0}, {'a': {'RevenueFromOperations': '34012.21'}})[0] == 'differs'
    f = {'a': {'Number': '40'}, 'b': {'Number': '60'}}
    assert j('preferential', {'stage': 'in_principle', 'securities_proposed': 100}, f)[0] == 'right' and j('preferential', {'stage': 'in_principle', 'securities_proposed': 90}, f)[0] == 'differs'
    assert j('preferential', {'stage': 'listing', 'securities_proposed': 90, 'shares_allotted': 40}, f)[0] == 'right'


def test_nse_s_web_page_in_place_of_the_deals_file_is_asked_again(monkeypatch):
    import pytest
    waits, said = [], ['not CSV from x', 'not CSV from x', None]
    monkeypatch.setattr(blind_wide.time, 'sleep', waits.append)

    def ask():
        x = said.pop(0)
        if x:
            raise RuntimeError(x)
        return 'rows'
    assert blind_wide.again(ask) == 'rows' and waits == [60, 60]
    said[:] = ['HTTP 403']
    with pytest.raises(RuntimeError):
        blind_wide.again(ask)
