"""Source-specific normalization of business records from files and an external index."""
import csv
from datetime import date
from html.parser import HTMLParser
import io
import json
import re
from urllib.parse import urlparse
import calls
from triage import valid_url, external
from . import yandex,rusprofile,telegram,vk
from .catalog import norm,location,match,variants

SOURCES={m.NAME:m for m in (yandex,rusprofile,telegram,vk)}
ALIASES={
    'name':'компания|название|наименование|организация|title|legalName',
    'link':'ссылка|карточка|яндекс карты|rusprofile|url|profile|sameAs',
    'city':'город|населенный пункт|addressLocality',
    'niche':'ниша|отрасль|категория|вид деятельности|рубрика|category',
    'site':'адрес сайта|сайт|website','phone':'телефон|рабочий телефон|telephone',
    'inn':'инн','okved':'оквэд','description':'описание|услуги|snippet',
    'photos':'фото|фотографии','reviews':'отзывы','rating':'рейтинг',
    'last':'последняя активность|дата публикации|last_post','status':'статус|состояние',
    'checked':'сайт проверен','address':'адрес',
}

class StructuredHTML(HTMLParser):
    def __init__(self):
        super().__init__()
        self.records=[]
        self.buf=None
    def handle_starttag(self,tag,attrs):
        if tag=='script' and dict(attrs).get('type')=='application/ld+json':
            self.buf=[]
    def handle_data(self,data):
        if self.buf is not None:
            self.buf.append(data)
    def handle_endtag(self,tag):
        if tag=='script' and self.buf is not None:
            try:
                self.records.extend(unpack(json.loads(''.join(self.buf))))
            except (ValueError,TypeError):
                pass
            self.buf=None

def unpack(obj):
    if isinstance(obj,dict):
        obj=next((obj[k] for k in ('rows','items','@graph','itemListElement','organic_results') if isinstance(obj.get(k),list)),[obj])
    if not isinstance(obj,list):
        raise ValueError
    return [v.get('item',v) for v in obj if isinstance(v,dict)]

def read(content):
    content=content.lstrip('\ufeff \r\n\t')
    if content.startswith(('[','{')):
        return unpack(json.loads(content))
    if content.startswith('<'):
        parser=StructuredHTML()
        parser.feed(content)
        return parser.records
    first=content.splitlines()[0] if content else ''
    return list(csv.DictReader(io.StringIO(content),delimiter=max((';',',','\t'),key=first.count)))

def normalize(data,src):
    fields={norm(k):v for k,v in data.items() if k}
    result={}
    for k,names in ALIASES.items():
        value=next((fields[norm(n)] for n in [k,*names.split('|')] if fields.get(norm(n))),'')
        if isinstance(value,list):
            value=next((u for u in value if isinstance(u,str) and valid_url(u) and src.canonical(u)),'')
        if isinstance(value,dict):
            value=value.get('addressLocality','')
        result[k]=str(value).strip()[:1200]
    if not result['city']:
        result['city']=result['address']
    agg=data.get('aggregateRating')
    if isinstance(agg,dict):
        result['rating']=str(agg.get('ratingValue',''))
        result['reviews']=str(agg.get('reviewCount',''))
    return result

def record(data,src,city='',words=None,query=''):
    indexed=words is not None
    d=normalize(data,src)
    link=src.canonical(d['link']) if valid_url(d['link']) else ''
    if not link:
        return None
    text=' '.join(d[k] for k in ('name','description','niche','status','city'))
    if re.search(calls.CLOSED+r'|ликвидаци[ия]|недействующ|исключен[оа]? из егрюл|банкротств|деятельность прекращена',text,re.I):
        return None
    if re.search(r'example_excluded_company|/(000000000001|000000000002)/',text+link,re.I):
        return None
    if indexed and (not location(city,text) or not match(words,text)):
        return None
    name=getattr(src,'title',yandex.title)(d['name'])[:110]
    if len(name)<2 or re.match(r'^ип\b|индивидуальный предприниматель',name,re.I):
        return None
    if not indexed and (not d['city'] or not d['niche']):
        return None
    info=getattr(src,'fields',yandex.fields)(d,text)
    signals=info.pop('signals')
    for s in calls.signals(text):
        if not any(t.startswith(s) for t in signals):
            signals.append(s)
    last=''
    try:
        posted=date.fromisoformat(d['last'])
        if posted<=date.today():
            last=posted.isoformat()
    except ValueError:
        pass
    if last:
        signals.append('Активность '+last)
    number=calls.phone(text) if indexed and src is yandex else calls.phone(d['phone'])
    site=d['site']
    if site and '://' not in site:
        site='https://'+site
    possible=''
    if indexed and not site:
        for host in re.findall(r'(?<![@\w.-])(?:https?://)?((?:[\w-]+\.)+(?:ru|рф|com|site|pro|su|online))\b',text.lower()):
            candidate='https://'+host
            if valid_url(candidate) and not external(candidate) and 'rusprofile.ru' not in host:
                possible=candidate
                break
    if not valid_url(site) or not urlparse(site).netloc or external(site) or 'rusprofile.ru' in urlparse(site).netloc:
        site=''
    return dict(name=name,city=city or d['city'][:80],niche=query or d['niche'][:90],
                links=[link],site=site,possible=possible,phone=number,signals=signals,
                checked=bool(site) or (not indexed and norm(d['checked']) in ('да','yes','1','true')),
                stamp=date.today().isoformat(),origin='Индекс' if indexed else 'Импорт',
                description=d['description'][:380],last=last,**info)

def candidates(rows,source,niche,city,stats=None):
    words=variants(niche)
    for x in rows:
        if source not in x['sources']:
            continue
        if stats is not None:
            stats['saved']+=1
        if not location(city,x['city']):
            continue
        if stats is not None:
            stats['city']+=1
        if not match(words,' '.join([x['niche'],x['name'],x.get('description',''),x.get('okved','')])):
            continue
        if stats is not None:
            stats['niche']+=1
        if x.get('known') or x.get('exclude'):
            continue
        yield dict(x,signals=list(x['signals']))

def priority(x):
    labels=' '.join(x['signals'])
    score=0
    if x['phone']:
        score+=20
    if x.get('origin','').endswith('прямой поиск'):
        if not x['site']:
            score+=14
        if x.get('contact'):
            score+=5
        if 'Есть обложка' in labels:
            score+=3
    if x.get('issues'):
        score+=24
    elif x['site'] and not urlparse(x['site']).hostname.endswith('.clients.site'):
        score-=20
    elif x['checked'] and not x.get('possible'):
        score+=18
    if x.get('last'):
        age=(date.today()-date.fromisoformat(x['last'])).days
        score+=22 if age<=30 else 10 if age<=90 else -10 if age>365 else 0
    for pattern,value in [('Работы|портфолио',10),('Запись',7),('Цены|прайс',6),('Отзывы',5),('Фото',5),('рост выручки',6)]:
        if re.search(pattern,labels,re.I):
            score+=value
    return score+min(5,max(0,x.get('ai_bonus',0)))
