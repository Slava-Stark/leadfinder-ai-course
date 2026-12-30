"""Read the public search page. No browser sessions, private endpoints or API keys."""
import json
import re
import time
from urllib.parse import urlparse

import httpx
import calls
from triage import valid_url, external
from . import catalog, records, yandex
from .index import Unavailable

URL='https://yandex.ru/maps/'

def items(html):
    if re.search(r'<title[^>]*>[^<]*(?:captcha|вы не робот|are you a robot|подтвердите)',html,re.I):
        raise Unavailable('Яндекс запросил проверку доступа. Сбор остановлен.',3600)
    script=re.search(r'<script\b[^>]*\bclass=["\']state-view["\'][^>]*>(.*?)</script>',html,re.S)
    if script:
        try:
            state=json.loads(script[1])
            for layer in state['stack']:
                result=layer.get('results') or {}
                if isinstance(result,dict) and isinstance(result.get('items'),list):
                    return [x for x in result['items'] if isinstance(x,dict) and x.get('type')=='business']
        except (ValueError,TypeError,KeyError,AttributeError,RecursionError):
            pass
    raise Unavailable('В HTML Карт нет распознаваемого списка. Проверьте выдачу в браузере.',300)

def parse(x,p,words):
    oid=str(x.get('id',''))
    if not oid.isdecimal() or x.get('status') in ('closed','permanently_closed','temporarily_closed'):
        return
    address=str(x.get('fullAddress') or x.get('address') or '')
    if not catalog.location(p['city'],address):
        return
    categories=', '.join(c.get('name','') for c in x.get('categories') or [] if isinstance(c,dict))
    desc=' '.join((categories,str(x.get('description') or '')))
    name=str(x.get('title') or '')
    if not catalog.match(words,name+' '+desc):
        return
    number=''
    for phone in x.get('phones') or []:
        if isinstance(phone,dict):
            number=calls.phone(str(phone.get('number') or phone.get('value') or ''))
            if number:
                break
    rating=x.get('ratingData') or {}
    site=next((url for url in x.get('urls') or [] if isinstance(url,str) and valid_url(url)
               and not external(url) and urlparse(url).hostname), '')
    data=dict(name=name,link=URL+'org/'+oid+'/',phone=number,site=site,city=p['city'],
              niche=p['niche'],description=desc,reviews=rating.get('reviewCount'),
              photos=(x.get('photos') or {}).get('count'),rating=rating.get('ratingValue'))
    row=records.record(data,yandex)
    if row:
        row['origin']='Яндекс Карты · HTML'
        template=(x.get('photos') or {}).get('urlTemplate')
        if isinstance(template,str) and template.startswith('https://avatars.mds.yandex.net/'):
            row['_image']=template.replace('%s','orig')
        row['name']=name[:110]
        if x.get('hasStories'):
            row['signals'].append('Есть истории')
        for link in x.get('socialLinks') or []:
            url=link.get('href') if isinstance(link,dict) else ''
            if isinstance(url,str) and valid_url(url) and calls.profile(url) in ('ВКонтакте','Telegram') and url not in row['links']:
                row['links'].append(url)
        return row

def fetch(client,phrase):
    try:
        with client.stream('GET',URL,params={'text':phrase}) as response:
            status=response.status_code
            if status!=200:
                wait=response.headers.get('Retry-After','')
                pause=max(900,int(wait[:7]) if wait.isdecimal() else 0)
                raise Unavailable(f'Яндекс Карты · HTTP {status}. Сбор остановлен.',pause if status in (403,429) or 300<=status<400 else 120)
            body=bytearray()
            for chunk in response.iter_bytes(65536):
                body.extend(chunk)
                if len(body)>6_000_000:
                    raise Unavailable('Страница Карт превышает 6 МБ.',300)
            return items(body.decode('utf-8','replace'))
    except httpx.HTTPError:
        raise Unavailable('Нет ответа от Яндекс Карт. Проверьте подключение.',120) from None

def discover(p,save,client,known):
    words=catalog.variants(p['niche'])
    t=p['trace']
    pool=p.setdefault('_found',[])
    start=p['page']*3
    queries=words[start:start+3]
    t['more']=start+3<len(words)
    for n,word in enumerate(queries):
        if n<t['pages']:
            continue
        p['stage']='Яндекс Карты · '+word+' · '+p['city']
        save()
        if n:
            time.sleep(2)
            save()
        cards=fetch(client,word+' '+p['city'])
        batch=[]
        for x in cards:
            try:
                row=parse(x,p,words)
            except (TypeError,AttributeError,ValueError):
                continue
            if row:
                batch.append(row)
        pool=p['_found']=calls.merge(pool+batch)
        t['pages']+=1
        t['scanned']+=len(cards)
        p['scanned']=t['scanned']
        t['indexed']=len(pool)
        t['queries'].append(f'«{word}» · организаций {len(cards)} · город и ниша совпали у {len(batch)}')
        save()
        usable=[x for x in pool if not known(x) and (not p.get('only_phone') or x['phone'])
                and x['reviews']>=p.get('min_reviews',0)
                and (p['site']=='all' or (p['site']=='yes')==bool(x['site']))]
        if len(usable)>=p['limit']:
            break
    return pool
