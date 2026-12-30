"""Company discovery from public search results. Never fetch the target profiles."""
import csv, io, os, re, threading
from datetime import date
from urllib.parse import urlparse
from itertools import chain
from fastapi import HTTPException
from fastapi.responses import Response
from openpyxl import Workbook
from pydantic import BaseModel, Field
from report import pdf
from triage import external, valid_url

SOURCES = {'Яндекс Карты':'yandex.ru/maps/org/', 'ВКонтакте':'vk.com',
           'Telegram':'t.me','Profi.ru':'profi.ru/profile/', 'Rusprofile':'rusprofile.ru/id/'}
PATHS = [r'/maps/org/(?:[^/]+/)?\d+/?', r'/(?!id\d+$|wall|video|photo|publications|feed|topic|market|search)[\w.]{3,}/?',
         r'/(?:s/)?(?!share|joinchat|proxy)[a-zA-Z]\w{3,}/?',r'/profile/[\w-]+/?',r'/id/\d+/?']
PHONE = re.compile(r'(?<!\d)(?:\+7|8)[\s(-]*(?:[3489]\d\d)(?:[()\s-]*\d){7}(?!\d)')
CLOSED = r'permanently closed|shut down|закрыто навсегда|закрыт[аоы]? навсегда|больше не работает|ликвидирован|временно закрыт|прекрати[лт]|ваканси|резюме|ищу работу'
BUSINESS = r'студи|фабрик|мастерск|компани|производ|салон|ателье|типограф|центр|команда|ооо\b|детейлинг|магазин|завод'
BUSY = threading.Lock()

class Search(BaseModel):
    niche:str=Field(min_length=2,max_length=75)
    city:str=Field(min_length=2,max_length=60)
    source:str=''
    page:int=Field(default=0,ge=0,le=9)

def profile(url):
    if not valid_url(url):
        return ''
    p=urlparse(url)
    for (name,target),pattern in zip(SOURCES.items(),PATHS):
        if p.netloc.lower().removeprefix('www.')==target.split('/')[0] and re.fullmatch(pattern,p.path,re.I):
            return name
    return ''

def phone(text):
    numbers={'+7'+re.sub(r'\D','',n)[-10:] for n in PHONE.findall(text)}
    return numbers.pop() if len(numbers)==1 else ''

def signals(text):
    patterns=[(r'наши работы|портфолио|завершили|выполнили|установили|готовый проект','Работы'),
              (r'\d+\s*(?:фото|photos)','Фото'),(r'\d+\s*(?:отзыв|оцен|ratings|reviews)','Отзывы'),
              (r'запис[ьи]|заявк|заказать|принимаем заказы','Запись'),
              (r'прайс|\d+\s*(?:₽|руб)|цены на','Цены')]
    return [label for pattern,label in patterns if re.search(pattern,text,re.I)]

def parse(hit,q):
    url=hit.get('link','').split('?')[0].split('#')[0]
    source=profile(url)
    if not source or (q.source and q.source!=source):
        return
    title=hit.get('title','')
    text=title+' '+hit.get('snippet','')
    if re.search(CLOSED,text,re.I) or re.search('example_excluded_company',text+url,re.I) or re.search('/(000000000001|000000000002)/',url):
        return
    city=q.city.lower()
    low=text.lower().replace('ё','е')
    if city not in low and not (city=='санкт-петербург' and re.search(r'спб|петербург|saint petersburg',low)):
        return
    stems=[w[:5] for w in re.findall(r'\w{3,}',q.niche.lower().replace('ё','е')) if not w.startswith(('производ','строит','студи','магазин'))]
    if stems and not any(w in low for w in stems) and not ('детей' in stems and 'detail' in low):
        return
    name=re.sub(r'^(Telegram: (View )?|ВКонтакте[: ]*)','',title,flags=re.I)
    if source=='Telegram' and name.startswith('@'):
        name=hit.get('snippet','').split(' ...')[0].split('.')[0][:65]
    name=re.split(r'[,|•]| [—–-] ',name)[0].strip()[:90]
    if not name or len(name)<2 or not re.search(BUSINESS,text,re.I):
        return
    if source=='Profi.ru' and not re.search(BUSINESS,name,re.I):
        return
    number=phone(text) if source not in ('Rusprofile','Profi.ru') else ''
    domains=re.findall(r'(?<![@\w.-])(?:https?://)?((?:[\w-]+\.)+(?:ru|рф|com|site|pro|su|online))\b',low)
    sites=['https://'+d for d in domains if not external('https://'+d) and 'rusprofile' not in d]
    inn=re.search(r'ИНН\s*:?\s*(\d{10})\b',text,re.I)
    return dict(inn=inn[1] if inn else '',name=name,city=q.city,niche=q.niche,phone=number,links=[url],site='',possible=next(iter(sites),''),
                signals=signals(text),checked=False,stamp=date.today().isoformat())

def merge(rows):
    out=[]
    for item in rows:
        prior=next((x for x in out if set(item['links']).intersection(x['links']) or
                    (item.get('inn') and item['inn']==x.get('inn')) or
                    (item['phone'] and item['phone']==x['phone'] and not (item.get('inn') and x.get('inn') and item['inn']!=x['inn']))),None)
        if not prior:
            out.append(item.copy())
            continue
        if prior.get('link_only') and not item.get('link_only'):
            prior.pop('link_only',None)
        for key in ('links','signals'):
            prior[key]=list(dict.fromkeys(prior[key]+item[key]))
        for key in ('phone','site','possible','checked','known','last','inn','okved','description','origin','reviews','photos','searched'):
            if item.get(key) and not prior.get(key):
                prior[key]=item[key]
    return out

def group(x):
    if x.get('known'):
        return 'Уже в базе'
    if x.get('discussion'):
        return 'Из групп'
    if x.get('link_only'):
        return 'Только ссылка'
    if x.get('qualified') and x.get('issues'):
        return 'Слабый сайт'
    if x['site'] and not urlparse(x['site']).hostname.endswith('.clients.site'):
        return 'С сайтом'
    if x.get('qualified'):
        facts=' '.join(x['signals'])
        active=sum(bool(re.search(pat,facts,re.I)) for pat in ['Фото','Отзывы','Запись','Цены|прайс','Работы|портфолио','рост выручки'])
        if x.get('last'):
            age=(date.today()-date.fromisoformat(x['last'])).days
            if age>365:
                return 'Сверить'
            active+=int(0<=age<=90)
        if active<2:
            return 'Сверить'
    if x.get('possible') or not x['phone'] or not x['checked'] or len(x['signals'])<2:
        return 'Сверить'
    return 'К звонку'

def discover(q,client,old,cache=None,save=None):
    if q.source and q.source not in SOURCES:
        raise HTTPException(422,'Выберите источник')
    key=os.getenv('SERPAPI_KEY','').strip()
    if not key:
        raise HTTPException(409,'Для нового поиска нужен SERPAPI_KEY')
    def get(path,**params):
        r=client.get('https://serpapi.com/'+path,params=dict(api_key=key,**params))
        payload=r.json() if r.status_code==200 else {}
        if not payload or payload.get('error'):
            raise HTTPException(503,'Поиск остановлен. Проверьте ключ и остаток запросов SerpApi.')
        return payload
    account=get('account.json')
    targets=[SOURCES[q.source]] if q.source else SOURCES.values()
    if not (str(account.get('plan_name','')).lower().startswith('free') or account.get('plan_id')=='free') or float(account.get('plan_monthly_price',-1))!=0:
        raise HTTPException(409,'Поиск разрешён только на бесплатном тарифе SerpApi')
    left=int(account.get('plan_searches_left',0))
    if cache is None:
        cache={}
    if left+len(cache)<len(targets)+1:
        raise HTTPException(409,'Недостаточно запросов бесплатного тарифа')
    def search(query,start=0):
        nonlocal left
        if query not in cache:
            if left<=0:
                return []
            hits=get('search.json',engine='google',hl='ru',q=query,start=start).get('organic_results',[])
            cache[query]=[{k:(h.get(k) or '')[:1800] for k in ('title','link','snippet')} for h in hits[:15]]
            left-=1
            if save:
                save()
        return cache[query]
    rows=[]
    for target in targets:
        for hit in search(f'site:{target} {q.niche} {q.city} контакты',10*q.page):
            row=parse(hit,q)
            if row:
                rows.append(row)
    rows=merge(rows)
    rows.sort(key=lambda x:(bool(x['phone']),len(x['signals'])),reverse=True)
    pending=[]
    for x in rows:
        prior=next((y for y in old if y['checked'] and y['stamp']==x['stamp'] and set(y['links']).intersection(x['links'])),None)
        if prior:
            for field in ('checked','site','possible','phone'):
                if prior.get(field):
                    x[field]=prior[field]
        else:
            pending.append(x)
    for x in pending[:5]:
        hits=search(f'"{x["name"]}" {q.city} официальный сайт контакты {x["phone"] or x["inn"]}')
        x['checked']=any(valid_url(h.get('link','')) and not profile(h['link']) for h in hits)
        for hit in hits:
            url=hit.get('link','')
            text=hit.get('title','')+' '+hit.get('snippet','')
            if not valid_url(url) or x['name'].lower() not in text.lower() or re.search(CLOSED,text,re.I):
                continue
            confirmed_inn=x['inn'] and re.search(r'(?<!\d)'+x['inn']+r'(?!\d)',text)
            if confirmed_inn and not x['phone'] and re.search('телефон|контакты',text,re.I) and not external(url):
                x['phone']=phone(text)
            same=x['phone'] and phone(text)==x['phone']
            if profile(url):
                if same and profile(url) not in ('Profi.ru','Rusprofile'):
                    x['signals']=list(dict.fromkeys(x['signals']+signals(text)))
                    x['links'].append(url)
                continue
            if external(url) or re.search(r'rusprofile|sprav|zoon\.|yell\.|rting\.|flamp\.|otzovik|avito|gdeservisy|maps\.|list\.ru|vk\.ru',urlparse(url).hostname):
                continue
            if (same or confirmed_inn) and re.search(r'контакты|официальный сайт|наши услуги',text,re.I):
                x['site']=url
                break
            if not x.get('possible') and not re.search('справочник|отзывы о|рейтинг организаций',text,re.I):
                x['possible']=url
    return merge(rows)

OSM='OpenStreetMap'

def label(url):
    host=urlparse(url).hostname or ''
    if host=='t.me' and re.fullmatch(r'/[a-zA-Z0-9_]+/\d+',urlparse(url).path):
        return 'Telegram'
    if host=='vk.com' and re.fullmatch(r'/wall-\d+_\d+',urlparse(url).path):
        return 'ВКонтакте'
    if host=='vk.me':
        return 'Написать в ВК'
    return OSM if host=='www.openstreetmap.org' else profile(url) or host.removeprefix('www.')

def combine(run):
    cards=[]
    for row in run['rows']:
        if row.get('rank')==0:
            continue
        cards.append(dict(name=row['name'],city=row['city'],niche=run['niche'],
            site=row['site'],phone=row.get('phone',''),checked=False,
            links=list(dict.fromkeys(row['links']+row.get('profiles',[]))),
            signals=row.get('reasons',[])[:3],stamp=run['date'][:10]))
    merged=merge(chain(run.get('extra',[]),cards))
    out=[decorate(x) for x in merged if run['site']=='all' or bool(x['site'])==(run['site']=='yes')]
    if run.get('source') in ('Яндекс Карты','Rusprofile','ВКонтакте','Telegram') and any(x.get('qualified') for x in out):
        return out[:run['limit']]
    out.sort(key=lambda x:(x['group']!='К звонку',bool(x.get('known')),not x['phone'],bool(x['site']),-len(x['signals'])))
    return out[:run['limit']]

def saved_matches(rows,niche,city,source):
    def norm(s):
        return ' '.join(s.casefold().replace('ё','е').split())
    return [x for x in rows if norm(city)==norm(x['city'])
            and (norm(niche) in norm(x['niche']) or norm(niche) in norm(x['name']))
            and (not source or source in x['sources'])]

def decorate(x):
    status='Сайт найден' if x['site'] else 'Возможный сайт' if x.get('possible') else 'Сайт не подтверждён' if x['checked'] else 'Сайт не проверен'
    if not x['site'] and x.get('origin','').endswith('прямой поиск'):
        status='Сайт не указан в профилях'
    if not x['site'] and x.get('site_hidden'):
        status='Сайт скрыт в Rusprofile'
    elif not x['site'] and x.get('contact_state')=='viewed':
        status='Открытой ссылки нет'
    if x.get('searched') and not x['site'] and not x.get('possible'):
        status='Сайт не найден в выдаче'
    if x.get('issues'):
        status='Есть замечания к сайту'
    if '.clients.site' in x['site']:
        status='Страница Яндекса'
    return dict(x,group=group(x),status=status,sources=[label(u) for u in x['links']])

def export(rows,fmt):
    if not rows:
        raise HTTPException(422,'Нет контактов')
    rows=[dict(x,signals=x['signals']+x.get('visual',{}).get('labels',[])) for x in rows]
    if fmt=='pdf':
        return Response(pdf([(dict(x,source=x['sources'][0],address='',action=x['status'],site=x['site'] or x.get('possible',''),evidence=' · '.join(x['signals']) or 'Активность не подтверждена'),x['niche'],x['stamp']) for x in rows]),media_type='application/pdf')
    columns=list(dict.fromkeys([*SOURCES,OSM]+[s for x in rows for s in x['sources']]))
    table=[['Компания','Телефон','Город','Ниша','Сайт','Адрес сайта','Признаки','Дата сбора']+columns+['Лицензия']]
    for x in rows:
        values=[x['name'],x['phone'],x['city'],x['niche'],x['status'],x['site'] or x.get('possible',''),' · '.join(x['signals']),x['stamp']]+[next((u for u in x['links'] if label(u)==s),'') for s in columns]+['© OpenStreetMap contributors · https://www.openstreetmap.org/copyright' if OSM in x['sources'] else '']
        table.append(values)
    if any(x.get('contact') for x in rows):
        table[0].append('Написать')
        for cells,x in zip(table[1:],rows):
            cells.append(x.get('contact',''))
    if fmt=='csv':
        buf=io.StringIO()
        csv.writer(buf,delimiter=';').writerows([["'"+v if v.lstrip().startswith(('=','+','-','@')) else v for v in row] for row in table])
        return Response(buf.getvalue().encode('utf-8-sig'),media_type='text/csv')
    if fmt!='xlsx':
        raise HTTPException(404)
    book=Workbook()
    sheet=book.active
    sheet.freeze_panes='B2'
    for row in table:
        sheet.append(row)
    for col in sheet.columns:
        sheet.column_dimensions[col[0].column_letter].width=min(52,max(18,max(len(c.value) for c in col)+3))
        for c in col:
            c.data_type='s'
            if valid_url(c.value) or (c.column==2 and c.value.startswith('+7')):
                c.hyperlink=('tel:' if c.column==2 else '')+c.value
                c.style='Hyperlink'
    sheet.auto_filter.ref=sheet.dimensions
    buf=io.BytesIO()
    book.save(buf)
    return Response(buf.getvalue(),media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
