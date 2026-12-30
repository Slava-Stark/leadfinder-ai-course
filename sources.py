import json
import re
import time
from functools import lru_cache
from urllib.parse import urlparse
import httpx
from calls import phone
from triage import external, valid_url, evaluate, closed, profiles

CITIES = {
    'Москва':'55.70,37.50,55.80,37.70',
    'Санкт-Петербург':'59.86,30.22,60.01,30.46',
    'Казань':'55.73,49.05,55.87,49.25',
    'Екатеринбург':'56.78,60.48,56.91,60.72',
    'Новосибирск':'54.95,82.83,55.10,83.03',
}
NICHES = {
    'Мебельные магазины':'["shop"="furniture"]',
    'Производство мебели':'["craft"~"^(cabinet_maker|furniture_maker)$"]',
    'Студии дизайна интерьера':'["craft"="interior_design"]',
    'Детейлинг и автомойки':'["amenity"="car_wash"]',
    'Ремонт квартир':'["name"~"ремонт квартир",i]',
    'Строительство бань и саун':'["name"~"строительство бань|бани под ключ",i]',
    'Строительство загородных домов':'["name"~"строительство домов|дома под ключ",i]',
}

SPECIAL = {
    'Детейлинг': '[Дд]ет[еэ][йи]линг|[Dd]etail|[Кк]ерамика авто|[Аа]нтигравийн|[Аа]втовинил',
    'Типографии и полиграфия': '[Тт]ипограф|[Пп]олиграф|[Оо]перативная печать|[Пп]ечати и штампы|[Пп]олноцветная печать',
    'Компьютерные клубы': '[Кк]омпьютерный клуб|[Кк]иберспор|[Кк]иберклуб|[Cc]yberclub',
    'Салоны красоты и ногтевые студии': '[Сс]алон красоты|[Нн]огтевая студия|[Мм]аникюр|[Nn]ail',
    'Автотюнинг и мотосервис': '[Тт]юнинг|[Мм]отосервис|[Tt]uning',
    'Металлообработка': '[Мм]еталлообработ|[Мм]еталлопрокат|[Мм]еталлоконструкц',
    'Складская логистика': '[Сс]кладская логистика|[Лл]огистический центр|[Оо]тветственное хранение',
    'Промышленное оборудование': '[Пп]ромышленное оборудование|[Кк]онтрольно-измерительные приборы',
    'Вентиляция и кондиционирование': '[Вв]ентиляция|[Кк]ондиционирование',
    'Мебель на заказ': '[Мм]ебель на заказ|[Кк]ухни на заказ|[Мм]ебельная мастерская',
    'Бассейны и СПА-оборудование': '[Оо]борудование для бассейн|[Сс]троительство бассейн',
    'Оптовая торговля': '[Оо]птовая торговля|[Оо]птовые поставки',
    'ИТ-интеграция': '[Сс]истемная интеграция|[Ии]нтеграция CRM',
}
NICHES.update(SPECIAL)

def fetch(url, **params):
    headers={'User-Agent':'LeadFinderAI-UniversityResearch/0.2 (small educational queries)','Accept-Encoding':'identity'}
    with httpx.stream('GET',url,params=params,headers=headers,timeout=25) as r:
        r.raise_for_status()
        data=bytearray()
        for block in r.iter_bytes(chunk_size=65536):
            if len(data)+len(block)>4000000:
                raise ValueError('Response too large')
            data.extend(block)
        return json.loads(data)

def website(raw):
    value = (raw or '').strip()
    if not value:
        return ''
    if '://' not in value:
        value = 'https://' + value
    try:
        if not valid_url(value) or external(value):
            return ''
        p = urlparse(value)
        if p.scheme not in ('http','https') or not p.hostname or '.' not in p.hostname or p.username:
            return ''
        if any(p.hostname == x or p.hostname.endswith('.'+x) for x in ('vk.com','vk.ru','t.me','instagram.com','avito.ru','facebook.com')):
            return ''
        return value
    except ValueError:
        return ''

BATH = 'Строительство бань и саун'
BATH_REGION = '59.72,29.9,60.12,30.65'
BATH_WORD = r'\b(?:бан[яиьюе]|баням|банями|банных комплексов|саун[аыуе]?)\b'
BUILD = r'\b(?:строим|строительство|строительству|производство|изготовление|монтаж|проектирование|строительств[аое]|строят|изготавливаем|производим|возведение)\b'
BATH_SERVICE = re.compile(
    rf'{BUILD}.{{0,45}}?{BATH_WORD}|{BATH_WORD}.{{0,25}}?(?:под ключ|{BUILD})|'
    r'\b(?:бани и дома|дома и бани|бани из бруса|бан[ия][ -]бочк[аи])\b', re.I)

def bath_evidence(tags):
    if tags.get('amenity') in ('public_bath','bank','spa') or tags.get('leisure') in ('sauna','fitness_centre'):
        return ''
    for key in ('name','description'):
        match = BATH_SERVICE.search(tags.get(key,''))
        if match:
            return match.group()
    return ''

def build_query(niche, city, limit):
    if niche == BATH:
        box = BATH_REGION if city == 'Санкт-Петербург' else CITIES[city]
        words = '[Бб]ан[яиьн]|[Сс]аун|[Bb]an[yi]|[Ss]aun'
        return (f'[out:json][timeout:24];(nwr["name"~"{words}"]["leisure"!="sauna"]["amenity"!="public_bath"]({box});'
                f'nwr["description"~"{words}"]["name"]({box}););out tags 350;')
    if niche in SPECIAL:
        box = BATH_REGION if city == 'Санкт-Петербург' else CITIES[city]
        words = SPECIAL[niche]
        extra = {'Типографии и полиграфия':'["craft"="printer"]',
                 'Салоны красоты и ногтевые студии':'["shop"="beauty"]',
                 'Детейлинг':'["service:vehicle:detailing"="yes"]'}.get(niche)
        tag = f'node{extra}["name"]({box});' if extra else ''
        return (f'[out:json][timeout:24];(node["name"~"{words}"]({box});'
                f'node["description"~"{words}"]["name"]({box});{tag});out tags 250;')
    filt = NICHES.get(niche) or f'["name"~"{re.escape(niche).replace(chr(92), chr(92)*2)}",i]'
    return f'[out:json][timeout:12];node{filt}["name"]({CITIES[city]});out tags {limit};'

@lru_cache(maxsize=3)
def overpass(query, time_window):
    try:
        result = fetch('https://maps.vk.com/osm/tools/overpass/api/interpreter', data=query)
    except (httpx.TransportError,httpx.HTTPStatusError) as err:
        if isinstance(err,httpx.HTTPStatusError) and err.response.status_code < 500:
            raise
        result = fetch('https://overpass.private.coffee/api/interpreter', data=query)
    if result.get('remark'):
        raise TimeoutError
    return result['elements']

def osm(niche, city, limit):
    elements = overpass(build_query(niche, city, limit), int(time.time() // 900))
    rows = []
    for entry in elements:
        t = entry['tags']
        if closed(t) or not t.get('name','').strip():
            continue
        evidence = ''
        if niche in SPECIAL:
            if t.get('addr:city') and normalize(t['addr:city'])!=normalize(city):
                continue
            if any(k in t for k in ('historic','public_transport','highway','railway','memorial','abandoned:shop')) or t.get('tourism')=='artwork':
                continue
            if re.search(r'проезд$|^памятник|полиграфмаш|ремонт (iphone|(?:мобильных )?телефон)|сервис центр iphone|^мемориал',t['name'],re.I):
                continue
            match = re.search(SPECIAL[niche],t['name']+' '+t.get('description',''),re.I)
            evidence = match.group() if match else 'Профильный тег на карте'
            if niche=='Детейлинг' and not re.search('дет[еэ][йи]линг|detailing|автовинил|антигравийн|керамика авто',t['name']+' '+t.get('description',''),re.I) and t.get('service:vehicle:detailing')!='yes':
                continue
        if niche == BATH:
            evidence = bath_evidence(t)
            if not evidence or (t.get('addr:city') and normalize(t['addr:city']) != normalize(city)):
                continue
        kind = entry['type']
        if kind not in ('node','way','relation'):
            continue
        rows.append(evaluate(dict(phone=phone(t.get('contact:phone','')) or phone(t.get('phone','')),
            profiles=profiles(t),name=t['name'],city=t.get('addr:city') or city,
            address=' '.join(t.get('addr:'+k,'') for k in ('street','housenumber')).strip(),
            site=website(t.get('website')) or website(t.get('contact:website')),
            evidence=evidence,source='OpenStreetMap',url=f'https://www.openstreetmap.org/{kind}/'+str(int(entry['id']))),t))
    return rows, len(elements)

def wiki(niche, city, limit):
    if city != 'Россия' or niche != 'Производство мебели':
        raise ValueError('Только производство мебели по России')
    query = """SELECT DISTINCT ?item ?site WHERE {
    VALUES ?industry { wd:Q11990434 wd:Q1957814 }
    ?item wdt:P17 wd:Q159; wdt:P452 ?industry.
    FILTER NOT EXISTS { ?item wdt:P576 ?end }
    OPTIONAL { ?item wdt:P856 ?site }
    } LIMIT """ + str(limit)
    items = fetch('https://query.wikidata.org/sparql',query=query,format='json')['results']['bindings']
    ids = {x['item']['value'].split('/')[-1]: x.get('site',{}).get('value') for x in items}
    if not ids:
        return []
    data = fetch('https://www.wikidata.org/w/api.php',action='wbgetentities',ids='|'.join(ids),
        props='labels',languages='ru|en',format='json')['entities']
    rows = []
    for key, site in ids.items():
        labels = data[key].get('labels',{})
        label = labels.get('ru') or labels.get('en')
        if label:
            rows.append(dict(name=label['value'],city='',address='',site=website(site),
                source='Wikidata',url='https://www.wikidata.org/wiki/'+key))
    return rows

def normalize(value):
    return re.sub(r'[^а-яa-z0-9]', '',value.casefold().replace('ё','е'))

def merge(rows):
    unique = {}
    for row in rows:
        key = (normalize(row['name']),normalize(row['city']),normalize(row['address']))
        if not all(key):
            key = row['url']
        if key in unique and unique[key]['site'] and row['site'] and unique[key]['site'] != row['site']:
            key = row['url']
        if key not in unique:
            unique[key] = dict(row,links=[row['url']])
        else:
            unique[key]['phone'] = unique[key].get('phone') or row.get('phone','')
            unique[key]['profiles'] = list(dict.fromkeys(unique[key].get('profiles',[])+row.get('profiles',[])))
            unique[key]['site'] = unique[key]['site'] or row['site']
            if row['url'] not in unique[key]['links']:
                unique[key]['links'].append(row['url'])
    return list(unique.values())
