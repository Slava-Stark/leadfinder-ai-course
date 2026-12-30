"""Local search plans and selection of explicit public business posts."""
import re
from datetime import date
from . import catalog, telegram, records

MAX_QUERIES=12
MAX_PROFILES=80
GROUP=re.compile(r'предпринимат|бизнес.?чат|бизнес.?клуб|нетворкинг|чат\b|бизнес сообществ|сообщество предпринимателей|бизнес\s+(?:спб|мск|москв|петербург)',re.I)
DEMAND=re.compile(r'(?:нужен|ищу|ищем|посоветуйте|порекомендуйте|кто (?:сделает|может)|хочу заказать|нужно).{0,70}(?:сайт|лендинг|веб.?разработ|интернет.?магазин)',re.I)
OWNER=re.compile(r'у (?:меня|нас)|наш[аеия]?\s+(?:компани|производ|мастерск|бизнес|студи|фабрик)|владелец|основатель|занимаюсь|занимаемся|производим|изготавливаем|делаем на заказ|принимаем заказы',re.I)
SALES=re.compile(r'заказ|изготов|производ|портфолио|мастерск|фабрик|прайс|консультаци|наши работы|записаться|выезд|[₽]|руб\.|услуги|доставк|замер|проект|монтаж|заявк|студия|стоимость|цены',re.I)
NOISE=re.compile(r'ищу работу|вакансии|барахолка|объявления|бесплатные объявления|аренда канала|продам канал|резюме',re.I)

def plan(niche,city):
    words=catalog.variants(niche)
    short={'санкт петербург':'СПб','москва':'МСК'}.get(catalog.norm(city),city)
    first=telegram.queries(niche,city,short,words)
    terms=first[:3]
    for loc in dict.fromkeys([short,city]):
        terms+=['предприниматели '+loc]
        terms+=[w+' '+loc for w in words[:3]]
        terms+=['бизнес чат '+loc,'чат '+words[0]+' '+loc]
        terms+=[w+' '+loc for w in words[3:]]
    terms+=first[3:]
    terms+=[prefix+' '+words[0]+' '+short for prefix in ('студия','мастерская','услуги','компания','производство','заказать')]
    terms+=[city+' '+w for w in words]
    return list(dict.fromkeys(q.casefold() for q in terms))[:96]

def recent_business(profile,name):
    stamp=profile.get('last')
    if stamp and (date.today()-date.fromisoformat(stamp)).days>365:
        return False
    if NOISE.search(name):
        return False
    evidence=profile['bio']+' '+profile['text'][:2500]
    return bool((stamp or profile['bio'].strip()) and (SALES.search(evidence) or OWNER.search(evidence)
                or ('Бизнес-сообщество' in profile['signals'] and SALES.search(name))))

def posts(service,url,name,messages,p,words,known):
    for link,body,stamp in messages:
        text=' '.join(body.split())[:1800]
        if not text or NOISE.search(text) or telegram.AD.search(text) or not catalog.match(words,text):
            continue
        if not catalog.location(p['city'],text+' '+name):
            continue
        if stamp and (date.today()-date.fromisoformat(stamp)).days>90:
            continue
        demand=DEMAND.search(text)
        if not demand and not (OWNER.search(text) and SALES.search(text)):
            continue
        if re.search(r'делаем сайты|разрабатыва[юе]м? сайты|предлагаю создание сайтов|ищу клиентов на сайты',text,re.I):
            continue
        row=records.record(dict(name=name,link=url,niche=p['niche'],city=p['city']),service)
        if not row:
            continue
        label='Запрос на сайт' if demand else 'Автор о своём бизнесе'
        row.update(links=[link],name=label+' · '+name[:65],origin=service.NAME+' · сообщение',
                   signals=[label,'Публичная публикация'],discussion=True,link_only=True,
                   last=stamp,checked=False)
        if not known(row):
            yield row
