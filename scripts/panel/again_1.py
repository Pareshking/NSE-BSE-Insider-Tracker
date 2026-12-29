import pandas as pd
def run(read, keys):
    import clean_trial as CT, clean_writer as cw
    from insiders_clean import insider as I
    f = I.same_move_again
    def g(df):
        out = f(df)
        for n, m in (('V', df['symbol'].eq('VINCOFE') & df['kind'].eq('conversion') if 'symbol' in df else df['nse_symbol'].eq('VINCOFE') & df['kind'].eq('conversion')), ('B', df['bse_code'].astype(str).str.startswith('532180') & df['trade_date_to'].astype(str).str[:7].isin(['2026-02']))):
            x = df[m]
            x = x.assign(dropped=[out.get(i) for i in x.index], cnt=I._counted(x), idx=x.index)
            print(n, len(out)); print(x[[c for c in ['idx','exchange','is_primary','quantity','price','holding_before','holding_after','trade_date_to','broadcast_date','value_repair','nse_submission_type','flags','app_num','cnt','dropped'] if c in x]].to_string())
        raise SystemExit('stop here')
    I.same_move_again = g
    r = cw.r2_client(); t = CT.ReadOnly(r); cw.r2_client = lambda: t
    cw.main()
