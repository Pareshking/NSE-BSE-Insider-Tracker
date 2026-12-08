"""NSE Preferential Issue extraction using first-party corporate-filings APIs."""
from __future__ import annotations
import json, os, re, time
from datetime import date, timedelta, datetime
from pathlib import Path
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
import sys
sys.path.insert(0, str(__import__('pathlib').Path(__file__).resolve().parent))
from raw_capture import capture as _raw_capture  # exact bytes, before parsing
from selenium.webdriver.common.by import By
from selenium.common.exceptions import StaleElementReferenceException, TimeoutException

TARGET=date.fromisoformat(os.getenv('TARGET_DATE') or date.today().isoformat()); LOOKBACK=int(os.getenv('LOOKBACK_DAYS','90')); URL='https://www.nseindia.in/companies-listing/corporate-filings-PREF'; OUT=Path('artifacts/nse_validation/preferential'); OUT.mkdir(parents=True,exist_ok=True)
UA='Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/139 Safari/537.36'
APIS=['https://www.nseindia.in/api/corporate-further-issues-pref?index=FIPREFIP','https://www.nseindia.in/api/corporate-further-issues-pref?index=FIPREFLS']

def browser():
    o=Options()
    for x in ['--headless=new','--no-sandbox','--disable-dev-shm-usage','--disable-gpu','--window-size=1920,1080','--lang=en-US',f'--user-agent={UA}']: o.add_argument(x)
    o.set_capability('goog:loggingPrefs', {'performance':'ALL','browser':'ALL'}); return webdriver.Chrome(options=o)
def clean(v): return re.sub(r'\s+',' ',v or '').strip()
def _tables(d):
    out=[]
    for t in d.find_elements(By.TAG_NAME,'table'):
        rs=[]
        for tr in t.find_elements(By.TAG_NAME,'tr'):
            cells=[clean(c.text) for c in tr.find_elements(By.CSS_SELECTOR,'th,td')]
            if any(cells): rs.append(cells)
        if rs: out.append({'rows':rs,'row_count':max(0,len(rs)-1),'columns':rs[0]})
    return out
def _js_fetch_once(d,url):
    script="""const url=arguments[0], done=arguments[arguments.length-1]; const u=new URL(url); /* same site as the page: nseindia.com redirects to nseindia.in (18 Nov 2026) */ fetch(location.origin+u.pathname+u.search,{credentials:'include',headers:{'Accept':'application/json,text/plain,*/*'}}).then(async r=>done(JSON.stringify({status:r.status,url:r.url,text:await r.text()}))).catch(e=>done(JSON.stringify({status:0,url:url,error:String(e)})));"""
    raw=json.loads(d.execute_async_script(script,url));
    _raw_capture('nse','preferential_issue',raw.get('text',''),url=url,status=raw.get('status',0),content_type='application/json')
    try: raw['json']=json.loads(raw.get('text',''))
    except Exception: raw['json']=None
    return raw
def tables(d):
    # Diagnostic only (the API rows are the evidence): the page re-renders while cells are read.
    for _ in range(3):
        try: return _tables(d)
        except StaleElementReferenceException: time.sleep(2)
    return []
def js_fetch(d,url):
    d.set_script_timeout(60)
    for n in range(3):
        try: return _js_fetch_once(d,url)
        except TimeoutException: time.sleep(5*(n+1))
    return {'status':0,'url':url,'text':'','json':None,'error':'script timeout after 3 attempts'}
def flatten(obj):
    if isinstance(obj,list):
        if obj and all(isinstance(x,dict) for x in obj): return obj
        out=[]
        for x in obj: out.extend(flatten(x))
        return out
    if isinstance(obj,dict):
        out=[]
        for v in obj.values(): out.extend(flatten(v))
        return out
    return []
def date_values(r):
    vals=[]
    for k,v in r.items():
        if 'date' in str(k).lower() or 'dt' in str(k).lower() or 'timestamp' in str(k).lower():
            s=str(v or '')
            for f in ('%d-%b-%Y','%d-%m-%Y','%Y-%m-%d','%d/%m/%Y','%d-%b-%y'):
                try: vals.append(datetime.strptime(s[:11],f).date().isoformat()); break
                except: pass
    return vals
def dedup(rows):
    seen,out=set(),[]
    for r in rows:
        k=json.dumps(r,sort_keys=True,default=str)
        if k not in seen: seen.add(k); out.append(r)
    return out
def main():
    d=browser(); report={'source':'NSE','dataset':'preferential_issue','url':URL,'target_date':str(TARGET),'lookback_days':LOOKBACK,'api_endpoints':APIS,'windows':[]}
    widest_rows=[]
    try:
        for name,start in [('1d',TARGET),('7d',TARGET-timedelta(days=6)),('30d',TARGET-timedelta(days=29)),('90d',TARGET-timedelta(days=LOOKBACK-1))]:
            d.get(URL+f'?tabIndex=equity&from_date={start:%d-%m-%Y}&to_date={TARGET:%d-%m-%Y}'); time.sleep(6)
            api=[]; allrows=[]
            for u in APIS:
                x=js_fetch(d,u); rows=flatten(x.get('json')); api.append({'url':u,'status':x.get('status'),'bytes':len(x.get('text','')),'row_count':len(rows),'sample':rows[:3]}); allrows.extend(rows)
            ds=sorted({z for r in allrows for z in date_values(r)})
            allrows=dedup(allrows)
            report['windows'].append({'name':name,'start':str(start),'end':str(TARGET),'api':api,'api_rows':len(allrows),'api_distinct_dates':ds,'api_earliest_date':ds[0] if ds else None,'api_latest_date':ds[-1] if ds else None,'tables':tables(d),'body_prefix':clean(d.find_element(By.TAG_NAME,'body').text)[:2000],'rows':allrows})
            if name=='90d': widest_rows=allrows
    finally: d.quit()
    report['rows']=widest_rows
    report['count']=len(widest_rows)
    report['columns']=sorted(widest_rows[0].keys()) if widest_rows and isinstance(widest_rows[0],dict) else []
    (OUT/'report.json').write_text(json.dumps(report,indent=2,ensure_ascii=False)); print(json.dumps({k:v for k,v in report.items() if k!='windows'},indent=2,ensure_ascii=False))
if __name__=='__main__': main()
