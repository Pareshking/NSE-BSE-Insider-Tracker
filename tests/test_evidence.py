"""The verdict on a signal (insiders_clean/evidence.py): the average against peers with its range, and the ten-year test first."""
import pandas as pd

from insiders_clean import evidence


def summary(**signals):
    """{signal: {horizon: (cases, average, low, high)}}; the median is set against the average, so a verdict that read it shows."""
    return pd.DataFrame([{'signal': s, 'horizon': h, 'cases': n, 'mean_peer': m, 'low': lo, 'high': hi, 'median_peer': -m, 'beat_peer': 45.0}
                         for s, per in signals.items() for h, (n, m, lo, hi) in per.items()])


S = summary(
    cluster={'3M': (128, 3.0, 0.4, 5.5), '6M': (115, 5.6, 1.1, 9.8)},
    promoter_sell={'3M': (148, -4.6, -7.0, -2.0), '6M': (106, -5.6, -9.0, -1.5)},
    spotlight={'3M': (220, 4.0, 1.0, 7.0), '6M': (186, 5.0, -2.0, 12.0)},
    officer_buy={'3M': (26, 5.3, 1.0, 9.0), '6M': (24, 25.4, 5.0, 40.0)})


def test_ahead_needs_the_average_and_its_whole_range_above_zero():
    v = evidence.verdict(S, 'cluster')
    assert v['kind'] == 'leaning_positive' and v['tone'] == 'buy'      # though its median is below zero
    assert v['said'] == ('Average +5.6% against shares that trade about as much, over 6 months after costs, likely between +1.1% and '
                         '+9.8% (115 cases)')


def test_behind_is_the_same_below_zero():
    assert evidence.verdict(S, 'promoter_sell')['kind'] == 'drag'


def test_a_good_average_whose_range_crosses_zero_is_no_edge():
    v = evidence.verdict(S, 'spotlight')
    assert v['kind'] == 'no_edge' and v['tone'] == 'mute'


def test_under_thirty_cases_is_too_few_even_when_the_return_is_large():
    v = evidence.verdict(S, 'officer_buy')
    assert v['kind'] == 'few' and '26 cases' in v['text']


def test_unmeasured_missing_or_old_summary():
    old = pd.DataFrame([{'signal': 'cluster', 'horizon': '3M', 'cases': 90, 'median_excess': 3.0, 'beat_index': 60.0}])
    for s, sig in ((S, 'nothing'), (None, 'cluster'), (pd.DataFrame(), 'cluster'), (old, 'cluster')):
        assert evidence.verdict(s, sig)['kind'] == 'not_measured'


def test_six_month_row_with_few_cases_is_left_out_of_the_judgement():
    v = evidence.verdict(summary(x={'3M': (50, 2.0, 0.5, 3.0), '6M': (10, -9.0, -20.0, -1.0)}), 'x')
    assert v['kind'] == 'leaning_positive' and '6 months' not in v['said']


def test_a_range_that_could_not_be_drawn_is_no_edge():
    assert evidence.verdict(summary(x={'3M': (50, 9.0, float('nan'), float('nan'))}), 'x')['kind'] == 'no_edge'


def test_the_ten_year_test_outranks_our_own_year():
    long = pd.DataFrame([{'signal': s, 'part': 'all', 'horizon': '6M', 'verdict': v, 'mean': m, 'low': m - 1, 'high': m + 1, 'median': 0.0,
                          'beat': 50.0, 'cases': 900} for s, v, m in (('cluster', 'not shown to work', 1.5), ('spotlight', 'holds', 3.0),
                                                                      ('promoter_sell', 'holds', -4.0), ('random', 'not shown to work', 0.0))])
    s = evidence.with_ten_years(S, long)
    assert len(s) == len(S)
    assert evidence.verdict(s, 'cluster')['kind'] == 'no_edge'                  # our own year was ahead
    assert evidence.verdict(s, 'spotlight')['kind'] == 'leaning_positive'
    assert evidence.verdict(s, 'promoter_sell')['kind'] == 'drag'
    assert evidence.verdict(s, 'officer_buy')['kind'] == 'few'                  # not in the test: our own record speaks
    assert evidence.with_ten_years(S, None) is S
