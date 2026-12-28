import pandas as pd
def run(read, keys):
    pd.set_option('display.max_rows', 300, 'display.width', 230, 'display.max_columns', 40, 'display.max_colwidth', 60)
    C='clean/current/'
    I={'INE089C01029':'Sterlite Tech','INE864I01014':'MTAR','INE1CDF01017':'Vedanta Alu','INE0M4D01010':'Standard Eng','INE367G01038':'Prime Focus','INE246B01019':'Ramco Sys'}
    p=read('artifacts/price_history.parquet'); p=p[p['isin'].isin(list(I))].assign(date=lambda d:pd.to_datetime(d['date'])); p=p[p['date'].ge('2025-10-01')].sort_values(['isin','date'])
    p['r']=p.groupby('isin')['close'].pct_change()
    for i,g in p.groupby('isin'):
        x=g.loc[g['r'].idxmax()]
        print(I[i],'days',len(g),'largest one-day rise %',round(x['r']*100,1),str(x['date'])[:10],'first',g['close'].iloc[0],'last',g['close'].iloc[-1])
    for t in ('actions','bse_actions'):
        a=read(C+t+'.parquet'); a=a[a['isin'].isin(list(I))]
        print(t,len(a)); print(a[[c for c in a.columns if any(w in c.lower() for w in ('isin','date','purpose','subject','kind','ratio','type'))]].to_string())
    for t in ('shareholding','bse_shareholding'):
        a=read(C+t+'.parquet'); a=a[a['isin'].isin(list(I))]
        c=[c for c in a.columns if c in('isin','quarter_end') or ('total' in c.lower() and 'share' in c.lower())]
        print(t,list(a.columns)[:60]); print(a[c].sort_values(['isin','quarter_end']).to_string())
    H=read(C+'mf_holdings.parquet'); H=H[H['isin'].isin(list(I))].assign(month=lambda d:d['month'].astype(str))
    for i,m0,m1 in (('INE089C01029','2026-04','2026-05'),('INE864I01014','2026-03','2026-04'),('INE1CDF01017','2026-05','2026-06'),('INE0M4D01010','2026-05','2026-06'),('INE367G01038','2025-11','2025-12'),('INE246B01019','2026-05','2026-06')):
        w=H[H['isin'].eq(i)].pivot_table(index='amc',columns='month',values='shares_gross',aggfunc='sum')
        w=w.reindex(columns=[m0,m1]).dropna(); r=w[m1]/w[m0]
        print(I[i],m0,m1,'houses in both',len(w),'unchanged',int(r.sub(1).abs().lt(.001).sum()),'median ratio',round(r.median(),3))
