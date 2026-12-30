"""Public company directory. Only legal entities, no masked contact extraction."""
import re
import time
from html import unescape

import httpx
import calls
from triage import external,valid_url
from . import catalog,records,rusprofile
from .index import Unavailable

HOST='https://www.rusprofile.ru'
# Directory branches are broad. Never infer a specialty solely from a broad code.
CODES={
    'Мебель':'31','Мебель на заказ':'31.09.2','Производство мебели':'31',
    'Кухни':'31.02','Шкафы и гардеробные':'31.09','Мягкая мебель':'31.09',
    'Строительство':'41.2','Строительство бань и саун':'41.2','Загородные дома':'41.2',
    'Промышленное строительство':'41.2','Ремонт квартир':'43.3','Инженерные системы':'43.22',
    'Логистика':'49.4','Грузоперевозки':'49.41','Складская логистика':'52.10',
    'Международная логистика':'52.29','Спецтехника':'77.32',
    'Производство':'25','Металлообработка':'25.62','Типографии и полиграфия':'18.12',
    'Промышленное оборудование':'28','Столярные изделия':'16.23',
    'Авто':'45.2','Детейлинг':'45.20.3','Автосервис':'45.20','Автотюнинг':'45.20',
    'Услуги':'96','Салоны красоты':'96.02','Компьютерные клубы':'93.29','Дизайн интерьера':'74.10'
}
NARROW={
    'Строительство бань и саун':r'\b(?:бан[яиюье]|банн|саун|бань|банстро|банхаус|banya|sauna)',
    'Загородные дома':r'коттедж|загород|домостр|каркас|сруб|дачн',
    'Промышленное строительство':r'промстро|ангар|промышл|склад',
    'Шкафы и гардеробные':r'шкаф|гардероб|купе',
    'Мягкая мебель':r'диван|мягк|кресл|софа',
    'Детейлинг':r'дет[еэ]йл|detail|оклейк|полировк',
    'Автотюнинг':r'тюнинг|tuning','Компьютерные клубы':r'кибер|компьютер|gaming|cyber',
    'Международная логистика':r'международ|тамож|экспорт|импорт',
    'Дизайн интерьера':r'интерьер|interior'
}

def path(code,page):
    if not re.fullmatch(r'\d{2}(?:\.\d{1,2})?(?:\.\d{1,2})?',code) or not 0<=page<=9:
        raise Unavailable('Выберите отрасль или укажите код ОКВЭД, например 31.02.')
    return '/codes/'+code.replace('.','').ljust(6,'0')+('/'+str(page+1) if page else '')

def fetch(client,route):
    if not re.fullmatch(r'/(?:codes/\d{6}(?:/\d+)?|id/\d+)',route):
        raise Unavailable('Неверная ссылка на каталог.')
    try:
        with client.stream('GET',HOST+route) as r:
            if r.status_code!=200:
                wait=r.headers.get('Retry-After','')
                pause=max(900,int(wait[:7]) if wait.isdecimal() else 0)
                raise Unavailable(f'Rusprofile · HTTP {r.status_code}. Сбор остановлен.',pause if r.status_code in (403,429) else 120)
            buf=bytearray()
            for chunk in r.iter_bytes(65536):
                buf.extend(chunk)
                if len(buf)>4_000_000:
                    raise Unavailable('Страница Rusprofile слишком велика.',300)
            doc=buf.decode('utf-8','replace')
            if re.search(r'<title[^>]*>[^<]*(?:captcha|проверка доступа|вы не робот|доступ ограничен|just a moment)',doc,re.I):
                raise Unavailable('Rusprofile запросил проверку доступа. Сбор остановлен.',1800)
            return doc
    except httpx.HTTPError:
        raise Unavailable('Нет ответа от Rusprofile.',120) from None

def plain(value):
    return ' '.join(unescape(re.sub('<[^>]+>',' ',value)).split())

def field(pattern,block):
    m=re.search(pattern,block,re.S)
    return plain(m[1]) if m else ''

def directory(doc,p,code):
    blocks=re.split(r'<div\s+class="list-element"\s*>',doc)[1:]
    if not blocks:
        raise Unavailable('Rusprofile не вернул список организаций. Проверьте код ОКВЭД и доступ к каталогу.',180)
    stats=dict(total=len(blocks),city=0,excluded=0,narrow=0)
    result=[]
    niche=p['niche']
    for block in blocks:
        block=block[:3000].split('list-element__row-info',1)
        if len(block)!=2:
            continue
        header,info=block
        addr=field(r'class="list-element__address"[^>]*>(.*?)</div>',header)
        if not catalog.location(p['city'],addr):
            continue
        stats['city']+=1
        if re.search(r'attention-text|__text warning|ликвидирован|в процессе ликвидации|банкротств',header,re.I):
            stats['excluded']+=1
            continue
        link=re.search(r'<a\b[^>]*href="(/id/\d+)"[^>]*>(.*?)</a>',header,re.S)
        inn=field(r'ИНН:\s*(\d{10})\b',info)
        if not link or not inn:
            continue
        name=plain(link[2])
        activity=field(r'class="list-element__text"[^>]*>(.*?)</span>',header)
        if niche in NARROW and not re.search(NARROW[niche],name+' '+activity,re.I):
            stats['narrow']+=1
            continue
        if niche not in CODES and not catalog.match(catalog.variants(niche),name+' '+activity):
            stats['narrow']+=1
            continue
        row=records.record(dict(name=name,link=HOST+link[1],inn=inn,city=p['city'],
            niche=activity or niche,description=activity,okved=code),rusprofile)
        if row:
            row.update(origin='Rusprofile · HTML',signals=['Раздел ОКВЭД '+code],contact_state='pending')
            result.append(row)
    return result,stats

def enrich(row,doc):
    if not re.search(r'(?<!\d)'+row['inn']+r'(?!\d)',doc):
        return
    status=field(r'class="company-header__icon[^"]*"[^>]*>(.*?)</span>',doc)
    if re.search(r'ликвид|банкрот|прекра|реорганиз|исключен',status,re.I):
        row['exclude']=True
        return
    if 'действующ' in status.lower():
        row['signals'].append('Действующее юрлицо')
    if 'id="contacts-row"' not in doc:
        return
    area=doc.split('id="contacts-row"',1)[1].split('class="company-row"',1)[0][:12000]
    row['contact_state']='viewed'
    for m in re.finditer(r'class="company-info__contact (phone|site) iconer"(.*?)(?=class="company-info__contact \w+ iconer"|</section>|$)',area,re.S):
        kind,section=m.groups()
        if 'data-quemask' in section:
            row[kind+'_hidden']=True
            continue
        for href in re.findall(r'href="([^"]+)"',section):
            href=unescape(href)
            if kind=='phone' and href.startswith('tel:'):
                row['phone']=calls.phone(href[4:])
            if kind=='site' and valid_url(href) and not external(href) and 'rusprofile.ru' not in href:
                row.update(site=href,checked=True)
                break

def discover(p,save,client,known):
    t=p['trace']
    code=p.get('okved') or CODES.get(p['niche'],'')
    pool=p.setdefault('_found',[])
    stats=t.setdefault('directory',dict(total=0,city=0,excluded=0,narrow=0))
    t.setdefault('details',0)
    while t['pages']<3 and (not t['pages'] or t.get('more')):
        if t['pages'] and sum(not known(row) for row in pool)>=p['limit']:
            break
        page=p['page']+t['pages']
        route=path(code,page)
        p['stage']=f"Rusprofile · ОКВЭД {code} · страница {page+1}"
        save()
        if t['pages']:
            time.sleep(2)
            save()
        doc=fetch(client,route)
        batch,part=directory(doc,p,code)
        pool=p['_found']=calls.merge(pool+batch)
        for key in stats:
            stats[key]+=part[key]
        p['scanned']=stats['total']
        t.update(scanned=p['scanned'],pages=t['pages']+1,indexed=len(pool),code=code,
                 more=page<9 and 'href="'+path(code,page+1)+'"' in doc,nextPage=page+1)
        t['queries'].append(f"Страница {page+1} · город совпал у {part['city']} · предупреждений {part['excluded']} · вне подниши {part['narrow']}")
        save()
    for row in pool:
        if t['details']>=min(5,p['limit']):
            break
        if known(row) or row.get('visited'):
            continue
        p['stage']='Rusprofile · '+row['name'][:65]
        save()
        time.sleep(2)
        save()
        enrich(row,fetch(client,row['links'][0][len(HOST):]))
        row['visited']=True
        t['details']+=1
        t['masked']=sum(bool(x.get('site_hidden')) for x in pool)
        t['queries'].append(row['name'][:65]+' · '+('телефон открыт' if row['phone'] else 'нет открытого номера')+' · '+('сайт открыт' if row['site'] else 'сайт скрыт' if row.get('site_hidden') else 'сайт не подтверждён'))
        save()
    return pool
