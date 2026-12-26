"""Ideas cards (insiders_clean/cards.py) on cases shaped like the week read by hand for the sample front page of
17 Dec 2026: what goes to buy, research, avoid and "not a signal", and why."""
import pandas as pd

from insiders_clean import cards

REF = pd.Timestamp('2026-12-16')


def tr(isin, sym, person, role, side, qty, price, day, mcap=5000e7, before=None, cross=None, place=None, prior=False):
    v = qty * price
    return {'isin': isin, 'company': sym.title(), 'nse_symbol': sym, 'person_id': f'{sym}:{person}', 'person_name': person,
            'person_role': role, 'side': side, 'quantity': qty, 'value': v, 'signed_value': v if side == 'BUY' else -v,
            'pct_of_mcap': v / mcap * 100, 'market_cap': mcap, 'seen': pd.Timestamp(day), 'trade_date_to': pd.Timestamp(day),
            'trade_date_from': pd.Timestamp(day), 'is_token': False, 'holding_before': before, 'cross_with': cross,
            'placement_buyers': place, 'split_factor': 1.0}


# a track summary: director buys and promoter buys ahead, director sales behind, fund deal buys behind
SUMMARY = pd.DataFrame([
    {'signal': s, 'horizon': h, 'cases': n, 'mean_peer': m, 'low': m - 1, 'high': m + 1, 'median_peer': m, 'beat_peer': b} for s, h, n, m, b in [
        ('officer_buy', '3M', 47, 5.4, 62), ('officer_buy', '6M', 40, 15.8, 68),
        ('promoter_buy', '3M', 496, 1.6, 55), ('promoter_buy', '6M', 300, 6.5, 60),
        ('promoter_buy_far_below_high', '3M', 240, 1.3, 52), ('promoter_buy_far_below_high', '6M', 150, 5.3, 55),
        ('promoter_buy_near_high', '3M', 46, 1.2, 59), ('promoter_buy_near_high', '6M', 46, 13.6, 77),
        ('officer_sell', '3M', 73, -4.7, 36), ('officer_sell', '6M', 50, -1.6, 45),
        ('promoter_sell', '3M', 248, -2.8, 48), ('promoter_sell', '6M', 150, 1.2, 51),
        ('fund_deal_buy', '3M', 181, -4.2, 42), ('fund_deal_buy', '6M', 120, -7.0, 42)]])


def prices(rows):
    return pd.DataFrame([{'isin': i, 'symbol': s, 'latest_close': c, 'high_52w': h, 'pct_off_high': c / h - 1, 'market_cap': m,
                          'mcap_bucket': 'Micro', 'adv_20d': adv} for i, s, c, h, m, adv in rows])


def sh(rows):
    return pd.DataFrame([{'isin': i, 'symbol': s, 'quarter_end': '2026-09-30', 'promoter_holding_pct': ph, 'public_holding_pct': 100 - ph,
                          'promoter_pledge_pct': pl, 'total_shares': tot, 'promoter_shares': tot * ph / 100} for i, s, ph, pl, tot in rows])


def results(isin, rev_now, rev_ago, prof_now, prof_ago):
    return [{'isin': isin, 'period_end': '2026-09-30', 'consolidated': 'Consolidated', 'quarter_revenue': rev_now, 'quarter_profit': prof_now,
             'broadcast_at': '2026-11-10T10:00:00Z'},
            {'isin': isin, 'period_end': '2025-09-30', 'consolidated': 'Consolidated', 'quarter_revenue': rev_ago, 'quarter_profit': prof_ago,
             'broadcast_at': '2025-11-10T10:00:00Z'}]


def week():
    t = [tr('INE_GOK', 'GOKEX', 'Sivaramakrishnan Ganapathi', 'director', 'BUY', 457000, 863.6, '2026-12-10', mcap=6815e7, before=1400000),
         tr('INE_TC', 'THOMASCOOK', 'Fairfax Financial', 'promoter', 'BUY', 7700000, 133.3, '2026-12-08', mcap=6497e7),
         tr('INE_HERO', 'HEROMOTORS', 'Keshav Misra', 'director', 'SELL', 2386000, 112.36, '2026-12-11', mcap=5104e7, before=4093000),
         tr('INE_STX', 'STEELXIND', 'Steel Exchange Promoter', 'promoter', 'BUY', 24800000, 9.5, '2026-12-12', mcap=1267e7,
            cross='IDBI Trusteeship Services Limited'),
         tr('INE_EMB', 'EMBDL', 'Embassy Promoter', 'promoter', 'BUY', 804000, 49.5, '2026-12-09', mcap=7188e7),
         tr('INE_ONX', 'ONIXSOLAR', 'Abhishek Kamdar', 'promoter', 'BUY', 1880000, 303.0, '2026-12-15', mcap=1500e7,
            cross='Abhishek Kamdar HUF'),
         tr('INE_EMC', 'EMCURE', 'Satish Mehta', 'promoter', 'SELL', 9000000, 1360.0, '2026-12-05', mcap=26000e7),
         tr('INE_LIN', 'LINCOLN', 'Lincoln Promoter', 'promoter', 'BUY', 133600, 537.4, '2026-12-16', mcap=1084e7),
         tr('INE_AAR', 'AARNAV', 'Aarnav Promoter', 'promoter', 'BUY', 600000, 36.9, '2026-12-15', mcap=600e7)]
    px = prices([('INE_AAR', 'AARNAV', 37.53, 37.6, 600e7, 0.5e7), ('INE_GOK', 'GOKEX', 930.0, 932.0, 6815e7, 8e7), ('INE_TC', 'THOMASCOOK', 138.13, 180.0, 6497e7, 20e7),
                 ('INE_HERO', 'HEROMOTORS', 112.36, 150.0, 5104e7, 5e7), ('INE_STX', 'STEELXIND', 9.93, 14.0, 1267e7, 2e7),
                 ('INE_EMB', 'EMBDL', 51.69, 90.0, 7188e7, 30e7), ('INE_ONX', 'ONIXSOLAR', 302.8, 1110.0, 1500e7, 5e7),
                 ('INE_EMC', 'EMCURE', 1380.0, 1500.0, 26000e7, 50e7), ('INE_LIN', 'LINCOLN', 541.35, 758.0, 1084e7, 1.8e7),
                 ('INE_XPRO', 'XPROINDIA', 1191.3, 1300.0, 2796e7, 6e7)])
    s = sh([('INE_GOK', 'GOKEX', 9.2, 96.3, 7.33e7), ('INE_TC', 'THOMASCOOK', 63.8, 0.0, 47e7), ('INE_HERO', 'HEROMOTORS', 60.0, 0.0, 45e7),
            ('INE_STX', 'STEELXIND', 50.0, 99.9, 120e7), ('INE_EMB', 'EMBDL', 60.0, 54.5, 139e7), ('INE_ONX', 'ONIXSOLAR', 70.0, 94.5, 5e7),
            ('INE_EMC', 'EMCURE', 77.8, 0.0, 19e7), ('INE_LIN', 'LINCOLN', 49.0, 0.0, 2e7)])
    res = pd.DataFrame(results('INE_GOK', 1100e7, 975e7, 41e7, 8e7) + results('INE_TC', 2000e7, 2134e7, 50e7, 66e7)
                       + results('INE_LIN', 180e7, 154e7, 19.3e7, 18.9e7))
    deals = pd.DataFrame([{'isin': 'INE_XPRO', 'company': 'Xpro India', 'nse_symbol': 'XPROINDIA', 'client_id': 'vq', 'client_name': 'VQ Fastercap Fund II',
                           'client_type': 'pms_aif', 'side': 'BUY', 'quantity': 391000, 'value': 391000 * 1162.0, 'pct_of_mcap': 1.65,
                           'market_cap': 2796e7, 'date': pd.Timestamp('2026-12-15'), 'is_primary': True, 'client_is_market_maker': False,
                           'client_is_promoter': False}])
    return pd.DataFrame(t), px, s, res, deals


def by_company(out):
    return {r['nse_symbol']: r for r in out.to_dict('records')}


def test_the_week_sorts_into_buy_research_avoid_and_not_a_signal():
    t, px, s, res, deals = week()
    out = cards.build(t, REF, s, px, deals, None, res, SUMMARY)
    c = by_company(out)
    # Gokaldas: a director's first buy, ahead in our own year; since 26 Dec only near-high and cluster buys are worth reading -> research
    assert c['GOKEX']['verdict'] == 'research' and 'a weaker kind of buy' in c['GOKEX']['open'] and c['GOKEX']['signal'] == 'officer_buy' and c['GOKEX']['evidence_kind'] == 'leaning_positive'
    assert 'Director buy · first in 12 months' == c['GOKEX']['label'] and 'average +15.8% against shares that trade about as much, over 6 months' in c['GOKEX']['evidence']
    assert any('96.3% of promoter shares pledged' in x for x in c['GOKEX']['check']) and any('Already at its 52-week high' in x for x in c['GOKEX']['check'])
    assert c['GOKEX']['lakh_shares'] == 107 and round(c['GOKEX']['move_since'], 1) == round((930 / 863.6 - 1) * 100, 1)
    # Thomas Cook: the largest promoter buy, but revenue is falling -> research, and the card says why; its thin record is
    # said too, after the real question
    assert c['THOMASCOOK']['verdict'] == 'research' and c['THOMASCOOK']['open'].startswith('revenue -6.3%')
    assert 'a thin edge for this kind' in c['THOMASCOOK']['open']
    # Hero Motors: a director's sale of Rs 26.8 Cr, the warning that holds in the record -> avoid
    assert c['HEROMOTORS']['verdict'] == 'avoid' and c['HEROMOTORS']['signal'] == 'officer_sell'
    assert c['HEROMOTORS']['evidence_kind'] == 'drag' and '58.3% of their own holding' in c['HEROMOTORS']['what']
    assert c['HEROMOTORS']['side'] == 'SELL' and not c['HEROMOTORS']['split_adjusted']
    # Steel Exchange: the "buy" came from a lender's trustee; Embassy: buying under a 54.5% pledge; Onix: from the buyer's own HUF
    assert c['STEELXIND']['verdict'] == 'avoid' and "lender's trustee" in c['STEELXIND']['open']
    assert c['EMBDL']['verdict'] == 'avoid' and 'defending it' in c['EMBDL']['open'] and c['EMBDL']['check'] == []
    assert c['EMBDL']['chips'] == [('54% pledged', 'dn')]   # chips are warnings only: the evidence has its own line
    assert c['ONIXSOLAR']['verdict'] == 'avoid' and 'own family' in c['ONIXSOLAR']['open']
    # Emcure: the promoters hold 77.8%, over the cap: their sale is supply, not a view
    assert c['EMCURE']['verdict'] == 'not_a_signal' and 'over the 75% cap' in c['EMCURE']['open']
    # Lincoln: a promoter's first buy, 30% under the high, revenue up, profit flat; promoter buys lead Nifty 500 by only
    # +6.5% at 6 months (+5.3% far under the high), its only question -> also bought (real data, 17 Dec: 41 of 51 "buys"
    # were such; owner, 18 Dec: "move thin-edge and routine buys into an also bought list")
    assert c['LINCOLN']['verdict'] == 'also_bought' and c['LINCOLN']['signal'] == 'promoter_buy'
    assert 'a thin edge for this kind in our record (+6.5% against similar shares at 6 months, 10 needed)' in c['LINCOLN']['open']
    assert any('times a normal day' in x for x in c['LINCOLN']['why'])
    # Xpro: a fund's 1.65% in a deal -> research, with the record against fund deal buys in small caps said
    assert c['XPROINDIA']['verdict'] == 'research' and 'buy on the business, not the deal' in c['XPROINDIA']['open']
    buys = out[out['verdict'] == 'buy'].sort_values('rank')
    assert list(buys['nse_symbol']) == ['AARNAV'] and c['AARNAV']['signal'] in cards.BUY_KINDS


def test_a_company_with_no_results_has_a_check_and_a_routine_buyer_is_also_bought():
    t = pd.DataFrame([tr('INE_KOV', 'KOVAI', 'Palaniswami', 'director', 'BUY', 20000, 6899.0, '2026-12-07', mcap=7803e7)]
                     + [tr('INE_NCL', 'NCLIND', 'Ncl Promoter', 'promoter', 'BUY', 200000, 168.0, '2026-12-10', mcap=763e7)]
                     + [tr('INE_NCL', 'NCLIND', 'Ncl Promoter', 'promoter', 'BUY', 1000, 160.0, f'2026-{m:02d}-15', mcap=763e7) for m in range(2, 10)])
    px = prices([('INE_KOV', 'KOVAI', 7131.5, 7285.0, 7803e7, 3e7), ('INE_NCL', 'NCLIND', 168.59, 200.0, 763e7, 1e7)])
    out = by_company(cards.build(t, REF, None, px, None, None, pd.DataFrame(), SUMMARY))
    assert out['KOVAI']['verdict'] == 'research' and any('No results in our data' in x for x in out['KOVAI']['check'])
    assert out['NCLIND']['verdict'] == 'also_bought' and 'routine buying (8 of the 12 months before)' in out['NCLIND']['open']


def test_surveillance_sends_a_buy_to_research_and_gsm_to_avoid():
    t = pd.DataFrame([tr('INE_A', 'AAA', 'Dir A', 'director', 'BUY', 100000, 500.0, '2026-12-10'),
                      tr('INE_B', 'BBB', 'Dir B', 'director', 'BUY', 100000, 500.0, '2026-12-10')])
    px = prices([('INE_A', 'AAA', 510.0, 700.0, 5000e7, 1e7), ('INE_B', 'BBB', 510.0, 700.0, 5000e7, 1e7)])
    trad = pd.DataFrame({'isin': ['INE_A', 'INE_B'], 'trade_flags': [['LT-ASM II', 'T2T'], ['GSM II']]})
    out = by_company(cards.build(t, REF, None, px, None, trad, None, SUMMARY))
    assert out['AAA']['verdict'] == 'research' and 'LT-ASM II' in out['AAA']['open'] and ('T2T', 'wn') in out['AAA']['chips']
    assert out['BBB']['verdict'] == 'avoid' and 'GSM II' in out['BBB']['open']


def test_nothing_to_show_is_an_empty_frame_with_the_columns():
    out = cards.build(pd.DataFrame(), REF)
    assert out.empty and set(cards.COLUMNS) <= set(out.columns)


def test_the_ledger_stamps_buy_and_avoid_once_a_month_per_company_and_verdict():
    t, px, s, res, deals = week()
    out = cards.build(t, REF, s, px, deals, None, res, SUMMARY)
    run = pd.Timestamp('2026-12-16T20:00:00Z')
    first = cards.ledger_rows(out, None, run)
    assert set(first['verdict']) == {'buy', 'avoid'} and (first['cards_version'] == cards.CARDS_VERSION).all()
    assert cards.ledger_rows(out, first, run + pd.Timedelta(days=1)).empty                 # stamped yesterday: not again
    later = cards.ledger_rows(out, first, run + pd.Timedelta(days=cards.STAMP_GAP_DAYS + 1))
    assert len(later) == len(first)


def test_a_company_that_files_results_with_bse_only_says_so_in_the_check():
    t = pd.DataFrame([tr('INE_KOV', 'KOVAI', 'Palaniswami', 'director', 'BUY', 20000, 6899.0, '2026-12-07', mcap=7803e7)])
    px = prices([('INE_KOV', 'KOVAI', 7131.5, 7285.0, 7803e7, 3e7)])
    filed = pd.DataFrame({'isin': ['INE_KOV', 'INE_KOV'], 'broadcast_date': ['2026-08-12', '2026-11-13']})
    c = by_company(cards.build(t, REF, None, px, None, None, pd.DataFrame(), SUMMARY, bse_filed=filed))['KOVAI']
    assert any('filed with BSE only (latest on 13 Nov)' in x for x in c['check'])
    assert not any('No results in our data' in x for x in c['check'])


def test_from_tables_prepares_like_the_site_and_keeps_the_universe():
    t, px, s, res, deals = week()
    raw = t.drop(columns=['seen', 'split_factor', 'is_token']).assign(
        is_market=True, is_primary=True, needs_review=False, broadcast_date=t['seen'] + pd.Timedelta(days=1))
    clean = {'insider_trades': raw, 'shareholding': s, 'deals': deals, 'results': res,
             'securities': pd.DataFrame({'isin': ['INE_GOK'], 'display_name': ['Gokaldas Exports']})}
    every = cards.from_tables(clean, px, SUMMARY)
    assert {'GOKEX', 'THOMASCOOK', 'HEROMOTORS', 'XPROINDIA'} <= set(every['nse_symbol'])
    assert every.set_index('nse_symbol').loc['GOKEX', 'company'] == 'Gokaldas Exports'
    # cut the way the site's store cuts: the day of the data is the latest filing left (Lincoln's, made public 17 Dec)
    cut = cards.from_tables(clean, px, SUMMARY, universe={'INE_GOK', 'INE_LIN', 'INE_XPRO'})
    assert set(cut['nse_symbol']) == {'GOKEX', 'LINCOLN', 'XPROINDIA'}
    assert cards.from_tables({}, px, SUMMARY).empty


def test_buying_while_others_sold_needs_one_percent_of_the_company():
    t, px, s, res, _ = week()
    sale = lambda isin, sym, pct, mcap: {'isin': isin, 'company': sym.title(), 'nse_symbol': sym, 'client_id': 'sf', 'client_name': 'Some Fund',  # noqa: E731
                                         'client_type': 'mf', 'side': 'SELL', 'quantity': 1000, 'value': pct / 100 * mcap,
                                         'pct_of_mcap': pct, 'market_cap': mcap, 'date': pd.Timestamp('2026-11-20'),
                                         'is_primary': True, 'client_is_market_maker': False, 'client_is_promoter': False}
    deals = pd.DataFrame([sale('INE_GOK', 'GOKEX', 1.2, 6815e7), sale('INE_LIN', 'LINCOLN', 0.3, 1084e7)])
    c = by_company(cards.build(t, REF, s, px, deals, None, res, SUMMARY))
    assert any('while others sold' in x and '1.2% of the company' in x for x in c['GOKEX']['why'])
    assert not any('while others sold' in x for x in c['LINCOLN']['why'])


def test_a_promoter_buy_near_the_high_is_a_buy_and_one_already_far_above_their_price_is_research():
    t = pd.DataFrame([tr('INE_AAR', 'AARNAV', 'Aarnav Promoter', 'promoter', 'BUY', 600000, 36.9, '2026-12-15', mcap=600e7),
                      tr('INE_UP', 'UPUP', 'Dir Up', 'director', 'BUY', 100000, 155.0, '2026-11-18', mcap=1669e7)])
    px = prices([('INE_AAR', 'AARNAV', 37.53, 37.6, 600e7, 0.5e7), ('INE_UP', 'UPUP', 204.0, 300.0, 1669e7, 3e7)])
    c = by_company(cards.build(t, REF, None, px, None, None, None, SUMMARY))
    assert c['AARNAV']['verdict'] == 'buy' and c['AARNAV']['signal'] == 'promoter_buy_near_high'
    assert c['UPUP']['verdict'] == 'research' and 'already +31.6% above their price' in c['UPUP']['open']


def test_a_government_offer_for_sale_is_still_said_as_supply():
    t, px, s, *_ = week()
    gov = pd.DataFrame([tr('INE_LIN', 'LINCOLN', 'President of India', 'promoter', 'SELL', 1_000_000, 540.0, '2026-12-14', mcap=1084e7)])
    gov = gov.assign(kind='offer_for_sale', is_market=False, is_primary=True, needs_review=False, broadcast_date=gov['seen'])
    c = cards.build(cards.with_government_sales(t.iloc[:0], gov, s, px), REF, s, px)
    r = c[c['nse_symbol'].eq('LINCOLN')].iloc[0]
    assert r['verdict'] == 'not_a_signal' and r['open'] == 'a government stake sale'
    assert cards.with_government_sales(t, gov.iloc[:0], s, px) is t


def test_an_owner_filed_as_director_is_read_on_the_owners_record():
    """26 Dec 2026: Hatsun's founder (55% of the company) and M.K. Exim's Murlidhar Dialani (11%) filed as Director and
    were 'buys' on the record of director buys. Gokaldas's director, under 2%, still is."""
    t = pd.DataFrame([tr('INE_HAT', 'HATSUN', 'R G Chandramogan', 'director', 'BUY', 259350, 1112.93, '2026-12-03', mcap=24790e7, before=123293204),
                      tr('INE_MKE', 'MKEXIM', 'Murlidhar Dialani', 'director', 'BUY', 65910, 53.01, '2026-12-10', mcap=214e7, before=4535409),
                      tr('INE_GOK', 'GOKEX', 'Sivaramakrishnan Ganapathi', 'director', 'BUY', 457000, 863.6, '2026-12-10', mcap=6815e7, before=1400000)])
    px = prices([('INE_HAT', 'HATSUN', 1016.2, 1270.0, 22636e7, 22e7), ('INE_MKE', 'MKEXIM', 46.0, 69.7, 600e7, 8e6),
                 ('INE_GOK', 'GOKEX', 930.0, 932.0, 6815e7, 8e7)])
    c = by_company(cards.build(t, REF, None, px, None, None, pd.DataFrame(), SUMMARY))
    assert c['HATSUN']['verdict'] == c['MKEXIM']['verdict'] == 'also_bought'
    assert c['HATSUN']['signal'].startswith('promoter_buy') and c['HATSUN']['label'].startswith('Owner-director buy')
    assert c['GOKEX']['verdict'] == 'research' and c['GOKEX']['signal'] == 'officer_buy' and c['GOKEX']['label'].startswith('Director buy')


def test_near_the_high_is_read_on_the_day_the_buy_was_public_not_today():
    """The ten-year test reads the distance on the day of the filing. RAN bought 20% under and has since reached its high; HELD
    bought at the high and has slipped 10%."""
    t = pd.DataFrame([tr(i, s, f'{s} Promoter', 'promoter', 'BUY', 600000, 80.0 if s == 'RAN' else 100.0, '2026-12-01', mcap=1000e7)
                      for i, s in (('INE_RAN', 'RAN'), ('INE_HELD', 'HELD'))])
    px = prices([('INE_RAN', 'RAN', 90.0, 90.0, 1000e7, 1e7), ('INE_HELD', 'HELD', 90.0, 100.0, 1000e7, 1e7)])
    d = pd.bdate_range(end=REF, periods=260)
    old = d <= pd.Timestamp('2026-12-01')
    h = pd.concat([pd.DataFrame({'isin': 'INE_RAN', 'date': d, 'close': [100.0] * 200 + [80.0 if o else 100.0 for o in old[200:]]}),
                   pd.DataFrame({'isin': 'INE_HELD', 'date': d, 'close': [100.0 if o else 90.0 for o in old]})])
    c = by_company(cards.build(t, REF, None, px, None, None, None, SUMMARY, history=h))
    assert c['HELD']['signal'] == 'promoter_buy_near_high' and c['HELD']['verdict'] == 'buy'
    assert c['RAN']['signal'] == 'promoter_buy' and c['RAN']['verdict'] != 'buy'
    assert by_company(cards.build(t, REF, None, px, None, None, None, SUMMARY))['RAN']['signal'] == 'promoter_buy_near_high'


def test_a_plain_owner_buy_that_held_in_the_ten_years_goes_to_research():
    s = SUMMARY.copy()
    s.loc[s['signal'].eq('promoter_buy') & s['horizon'].eq('6M'), 'mean_peer'] = 12.0
    t = pd.DataFrame([tr('INE_P', 'PLAIN', 'Plain Promoter', 'promoter', 'BUY', 600000, 80.0, '2026-12-10', mcap=1000e7)])
    px = prices([('INE_P', 'PLAIN', 80.0, 100.0, 1000e7, 1e7)])
    c = by_company(cards.build(t, REF, None, px, None, None, None, s))['PLAIN']
    assert c['verdict'] == 'research' and 'a weaker kind of buy' in c['open']


def test_research_is_ranked_by_the_strength_of_the_signal_and_deals_carry_their_ten_year_result():
    from insiders_clean import evidence
    long = pd.DataFrame([{'signal': s, 'part': 'all', 'horizon': '6M', 'verdict': v, 'mean': m, 'low': m - 1, 'high': m + 1, 'median': 0.0, 'beat': 50.0,
                          'cases': 400} for s, v, m in (('promoter_buy', 'holds', 3.8), ('promoter_buy_near_high', 'holds', 11.2),
                                                        ('officer_buy', 'not shown to work', 4.5), ('person_buy', 'not shown to work', -6.9))])
    ten = evidence.with_ten_years(SUMMARY, long)
    assert evidence.ten_years(ten, 'person_buy')['mean'] == -6.9
    t = pd.DataFrame([tr('INE_D', 'DIRBIG', 'Dir', 'director', 'BUY', 5000000, 100.0, '2026-12-10', mcap=1000e7),       # 5% of the company
                      tr('INE_P', 'OWNER', 'Owner Promoter', 'promoter', 'BUY', 600000, 80.0, '2026-12-10', mcap=1000e7),
                      tr('INE_H', 'HIGH', 'High Promoter', 'promoter', 'BUY', 400000, 80.0, '2026-12-10', mcap=1000e7)])  # near the high, 25% up since
    px = prices([('INE_D', 'DIRBIG', 100.0, 200.0, 1000e7, 1e7), ('INE_P', 'OWNER', 80.0, 100.0, 1000e7, 1e7), ('INE_H', 'HIGH', 100.0, 101.0, 1000e7, 1e7),
                 ('INE_X', 'DEALCO', 50.0, 80.0, 1000e7, 1e7)])
    deals = pd.DataFrame([{'isin': 'INE_X', 'company': 'Dealco', 'nse_symbol': 'DEALCO', 'client_id': 'p', 'client_name': 'Some Person', 'client_type': 'individual',
                           'side': 'BUY', 'quantity': 12000000, 'value': 60e7, 'pct_of_mcap': 6.0, 'market_cap': 1000e7, 'date': pd.Timestamp('2026-12-14'),
                           'is_primary': True, 'client_is_market_maker': False, 'client_is_promoter': False, 'price': 50.0}])
    out = cards.build(t, REF, None, px, deals, None, None, ten)
    r = out[out['verdict'] == 'research'].sort_values('rank')
    assert list(r['nse_symbol']) == ['HIGH', 'OWNER', 'DIRBIG', 'DEALCO']
    assert 'made 6.9% less than similar shares' in r.iloc[-1]['open']


def test_a_company_under_500_crore_or_of_unknown_size_is_research_not_worth_reading():
    t = pd.DataFrame([tr(f'INE_{s}', s, f'{s} Promoter', 'promoter', 'BUY', 600000, 80.0, '2026-12-10', mcap=600e7) for s in ('BIG', 'SMALL', 'NOSIZE')])
    px = prices([('INE_BIG', 'BIG', 80.0, 80.0, 500e7, 1e7), ('INE_SMALL', 'SMALL', 80.0, 80.0, 499e7, 1e7), ('INE_NOSIZE', 'NOSIZE', 80.0, 80.0, None, 1e7)])
    c = by_company(cards.build(t, REF, None, px, None, None, None, SUMMARY))
    assert c['BIG']['verdict'] == 'buy'
    assert c['SMALL']['verdict'] == 'research' and 'worth ₹499.00 Cr: only companies of ₹500 Cr or more' in c['SMALL']['open']
    assert c['NOSIZE']['verdict'] == 'research' and 'market cap not known' in c['NOSIZE']['open']
