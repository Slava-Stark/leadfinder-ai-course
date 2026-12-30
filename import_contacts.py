"""Local import: first column URLs only. Optional reviewed notes and saved HTML."""
import json, sys, re, hashlib
from datetime import date
from pathlib import Path
from urllib.parse import urlparse
from openpyxl import load_workbook
from triage import audit, evaluate, valid_url, external

def canonical(url):
    if not valid_url(url):
        return ''
    p=urlparse(url)
    if p.hostname in ('yandex.ru','yandex.com') and '/maps/org/' in p.path:
        return 'https://yandex.ru'+p.path.rstrip('/')+'/'
    return p._replace(query='').geturl() if p.query.startswith('utm_source=') else url

def prepare(url, note, html=None):
    p=urlparse(url)
    source='Яндекс Карты' if '/maps/org/' in url else 'Rusprofile' if 'rusprofile.ru' in p.netloc else p.hostname
    site='' if external(url) or source=='Rusprofile' else url
    override=note.get('site','')
    if valid_url(override) and not external(override):
        site=override
    x=dict(name=note.get('name') or (p.path.split('/')[-3].replace('_',' ').title() if source=='Яндекс Карты' else p.hostname),
           city=note.get('city',''),address='',source=source,site=site,url=url,links=[url],
           niche=note.get('niche','Импорт'),evidence=note.get('note',''),last_post=note.get('last_post',''),
           exclude=note.get('exclude',False))
    if html and site:
        x.update(audit(html))
    x['profiles']=list(dict.fromkeys(x.get('profiles',[])+[s for s in note.get('profiles',[]) if valid_url(s) and s!=site]))
    x['signals']=x.get('signals',[])+note.get('signals',[])
    x['issues']=x.get('issues',[])+note.get('issues',[])
    evaluate(x)
    if note.get('client'):
        x.update(action='Уже работали',rank=0)
    if note.get('action') and x['rank']:
        x.update(action=note['action'],rank=note.get('rank',x['rank']))
    return x

def main(book):
    base=Path('data')
    base.mkdir(exist_ok=True)
    file=base/'notes.json'
    notes=json.loads(file.read_text(encoding='utf-8-sig')) if file.exists() else {}
    records={}
    sheet=load_workbook(book,read_only=True,data_only=True).active
    for (value,) in sheet.iter_rows(max_col=1,values_only=True):
        url=canonical(str(value or '').strip())
        if url:
            records[url]=notes.get(url,{})
    records.update({k:v for k,v in notes.items() if v.get('include') and valid_url(k)})
    result=[]
    for url,note in records.items():
        path=base/(hashlib.sha256(url.encode()).hexdigest()+'.html')
        html=None
        if path.exists():
            raw=path.read_bytes()
            try: html=raw.decode()
            except UnicodeDecodeError: html=raw.decode('cp1251','replace')
        result.append(prepare(url,note,html))
    result.sort(key=lambda x:-x['rank'])
    (base/'review.json').write_text(json.dumps(dict(date=date.today().isoformat(),rows=result),ensure_ascii=False),encoding='utf-8')
    print(len(result),'records')
if __name__=='__main__':
    main(sys.argv[1])
