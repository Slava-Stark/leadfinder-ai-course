"""Discover business profiles through each network’s own search, then read public pages."""
import re
import asyncio
from . import deep
import time
from urllib.parse import urlparse
import httpx
import calls
from triage import valid_url,external
from . import catalog,native,telegram,vk,records
from .index import Unavailable

SERVICES={s.NAME:s for s in (telegram,vk)}

def inspect(client,service,url):
    try:
        with client.stream('GET',service.endpoint(url)) as response:
            if response.status_code in (403,429):
                wait=response.headers.get('Retry-After','')
                raise Unavailable(service.NAME+' ограничил запросы. Проверка остановлена.',max(900,int(wait[:7]) if wait.isdecimal() else 0))
            if service is telegram and response.status_code in (301,302) and telegram.canonical(response.headers.get('location',''))==url:
                return inspect_group(client,url)
            if response.status_code!=200:
                return
            body=bytearray()
            for chunk in response.iter_bytes(65536):
                body.extend(chunk)
                if len(body)>3000000:
                    return
            html=body.decode('utf-8','replace')
            if re.search(r'<title[^>]*>[^<]*(?:captcha|вы не робот|проверка доступа|just a moment)',html,re.I):
                raise Unavailable('Площадка запросила проверку доступа.',1800)
            return service.read(html,url)
    except (httpx.HTTPError,TypeError,ValueError,AttributeError,RecursionError):
        return

def inspect_group(client,url):
    with client.stream('GET',url) as r:
        if r.status_code in (403,429):
            raise Unavailable('Telegram ограничил запросы.',900)
        if r.status_code!=200:
            return
        data=bytearray()
        for block in r.iter_bytes(65536):
            data.extend(block)
            if len(data)>600000:
                return
        s=data.decode('utf8','replace')
        bio=re.search(r'class="tgme_page_description[^"]*"[^>]*>(.*?)</div>',s,re.S)
        extra=re.search(r'class="tgme_page_extra"[^>]*>(.*?)</div>',s,re.S)
        if not bio or not extra or not re.search('members|участник|subscribers|подписчик',extra[1],re.I):
            return
        return dict(bio=telegram.plain(bio[1]),text='',links=re.findall(r'href="(https?://[^"]+)"',bio[1]),
                    contact='',last='',signals=['Открытая группа','Лента не видна без вступления'])

def enrich(row,profile,source):
    bio=profile['bio']
    row['_image']=profile.get('image') or ''
    row['origin']=source+' · прямой поиск'
    row['last']=profile['last']
    facts=profile['signals'][:]
    if row['last']:
        facts.insert(0,'Последний пост · '+row['last'])
    facts.extend(calls.signals(bio+' '+profile['text']))
    row['phone']=row['phone'] or profile.get('phone') or calls.phone(bio)
    if source==vk.NAME and not row['phone']:
        for link,body,stamp in reversed(profile.get('posts',[])):
            if telegram.AD.search(body) or not telegram.CTA.search(body):
                continue
            number=calls.phone(body)
            if number:
                row['phone']=number
                profile['evidence']=link
                facts.insert(0,'Контакт из публикации')
                break
    if profile.get('evidence'):
        row['evidence_post']=profile['evidence']
    contact=profile['contact']
    if not contact and 'phone' not in profile:
        m=re.search(r'(?:записи|запись|заказа|заказ|связи|менеджер|руководитель|директор|владелец|пишите)[^@\n]{0,20}@([a-zA-Z]\w{3,31})\b',bio,re.I)
        if m and source==telegram.NAME:
            contact=telegram.canonical('https://t.me/'+m[1])
    if contact and contact not in row['links']:
        row['contact']=contact
        row['links'].append(contact)
    urls=profile['links']+re.findall(r'https?://[^\s<>"]+',bio)
    urls+=re.findall(r'(?<![@\w./-])(?:[\w-]+\.)+(?:ru|com|рф|pro|store|site|shop|online)\b',bio,re.I)
    for u in urls:
        u=u.strip().rstrip('.,!;)')
        if re.fullmatch(r'(?:[\w-]+\.)+[a-zA-Zа-яА-Я]{2,}(?:/[^ ]*)?',u):
            u='https://'+u
        if not valid_url(u) or external(u) or urlparse(u).hostname in ('max.ru','vk.me','youtu.be','youtube.com','www.youtube.com','t.me','t.ly','clck.ru','vk.cc'):
            continue
        if not row['site']:
            row['site']=u
        break
    row['checked']=True
    row['signals']=list(dict.fromkeys(facts))
    return bool(row['phone'] or row.get('contact'))

def discover(p,save,client,known):
    service=SERVICES[p['source']]
    t=p['trace']
    t['native']=True
    def retry(attempt):
        p['stage']=f'Telegram · восстанавливаем соединение · попытка {attempt} из 3'
        t['queries'].append(p['stage'])
        save()
    words=catalog.variants(p['niche'])
    queries=deep.plan(p['niche'],p['city'])
    start=(p.get('cursor') if p.get('cursor') is not None else p['page']*3)%len(queries)
    t.update(plan=len(queries),budget=deep.MAX_QUERIES,cap=deep.MAX_PROFILES)
    for key in ('unread','unreachable','numbers','managers','from_posts','links_only','groups','messages','requests','weak'):
        t.setdefault(key,0)
    pool=p.setdefault('_found',[])
    queue=p.setdefault('_social',[])
    seen={x[0] for x in queue}
    seen.update(p.get('_prior_urls',[]))
    for key in ('details','skipped','prior','linked','irrelevant'):
        t.setdefault(key,0)
    def cursor():
        # Revisit a partially read query. Already saved profiles will be skipped.
        pos=start+t['pages']
        if t['details']<len(queue) and t['pages']:
            pos-=1
        t['more']=pos<len(queries)
        t['nextCursor']=pos if t['more'] else 0
    cursor()
    while True:
        while t['details']<len(queue) and t['details']<deep.MAX_PROFILES:
            url,name,summary=queue[t['details']]
            p['stage']=f"{service.NAME} · {t['details']+1} из {min(len(queue),deep.MAX_PROFILES)} · {name[:55]}"
            save()
            if t['details']:
                time.sleep(1)
                save()
            profile=inspect(client,service,url)
            note='нет открытой ленты или группы'
            if not profile and service is telegram and deep.GROUP.search(name) and t['groups']<6:
                # A public group can lack a description or a web preview.
                profile=dict(bio='',text='',posts=[])
            if not profile:
                t['unread']+=1
                t['skipped']+=1
            if profile:
                name=profile.get('name') or name
                text=' '.join((name,summary,profile['bio'],profile['text'][:4500]))
                row=records.record(dict(name=name,link=url,niche=p['niche'],city=p['city']),service)
                if deep.GROUP.search(name):
                    messages=profile.get('posts',[])
                    if service is telegram and not messages and t['groups']<6:
                        p['stage']='Публичная группа · '+name[:55]
                        save()
                        messages=asyncio.run(native.tg_search('',group=url,on_retry=retry))
                    t['groups']+=1
                    t['messages']+=len(messages)
                    matches=list(deep.posts(service,url,name,messages,p,words,known))
                    pool.extend(matches)
                    t['requests']+=len(matches)
                    note=f'публикаций {len(messages)} · совпадений {len(matches)}'
                elif not row or not catalog.location(p['city'],text) or not catalog.match(words,text):
                    note='не подтверждён город или ниша'
                    t['irrelevant']+=1
                else:
                    direct=enrich(row,profile,service.NAME)
                    if known(row):
                        t['prior']+=1
                        note='повтор'
                    elif deep.NOISE.search(name) or (not direct and not deep.recent_business(profile,name)):
                        t['weak']+=1
                        note='мало признаков работающего бизнеса'
                    else:
                        if not direct:
                            row['link_only']=True
                            row['signals'].insert(0,'Связь нужно проверить вручную')
                            t['links_only']+=1
                            note='только ссылка · проверить вручную'
                        else:
                            note='телефон' if row['phone'] else 'ссылка для связи'
                        pool.append(row)
                        t['numbers']+=bool(row['phone'])
                        t['managers']+=bool(row.get('contact'))
                        t['from_posts']+=bool(row.get('evidence_post'))
                        if row.get('evidence_post'):
                            note+=' · из публикации'
            t['details']+=1
            cursor()
            t['queries'].append(name[:55]+' · '+note)
            t['indexed']=len(pool)
            eligible=[x for x in pool if (not p.get('only_phone') or x['phone'])
                      and (p['site']=='all' or (p['site']=='yes')==bool(x['site']))]
            merged=calls.merge(eligible)
            t['suitable']=len(merged)
            save()
            if sum(not x.get('link_only') for x in merged)>=p['limit']:
                t['finish']='Набран лимит карточек с прямой связью'
                return pool
        if t['details']>=deep.MAX_PROFILES or t['pages']>=deep.MAX_QUERIES or start+t['pages']>=len(queries):
            t['finish']='Проверены все формулировки' if not t['more'] else 'Завершена партия поиска'
            break
        query=queries[start+t['pages']]
        p['stage']=service.NAME+f" · запрос {t['pages']+1} из {min(deep.MAX_QUERIES,len(queries)-start)} · «{query}»"
        save()
        if t['pages'] and service is telegram:
            time.sleep(2)
            save()
        hits=native.search(service,query,on_retry=retry) if service is telegram else native.search(service,query)
        t['queries'].append('«'+query+'» · найдено '+str(len(hits)))
        t['pages']+=1
        t['scanned']+=len(hits)
        p['scanned']=t['scanned']
        for link,name,summary in hits:
            url=service.canonical(link)
            if not url or url in seen:
                continue
            seen.add(url)
            t['linked']+=1
            if known(dict(links=[url])):
                p.setdefault('_prior_urls',[]).append(url)
                t['prior']+=1
                continue
            queue.append((url,name,summary))
        cursor()
        save()
    return pool

def photos(rows,p,save,db,chat):
    import base64
    from fastapi import HTTPException
    from . import analysis
    t=p['trace']
    t.setdefault('images',0)
    with httpx.Client(timeout=8,follow_redirects=False) as client:
        for x in rows:
            if t['images']>=3:
                break
            url=x.pop('_image','')
            if not isinstance(url,str) or ('yandex.net' in url and not url.startswith('https://avatars.mds.yandex.net/')) or not re.fullmatch(r'https://(?:[a-zA-Z0-9-]+\.)+(?:cdn-telegram\.org|userapi\.com|vkuserphoto\.ru|yandex\.net)/[^\s\\]+',url):
                continue
            t['images']+=1
            p['stage']='Фото · '+x['name'][:55]
            save()
            try:
                with client.stream('GET',url) as r:
                    if r.status_code!=200:
                        raise ValueError
                    content=bytearray()
                    for chunk in r.iter_bytes(65536):
                        content.extend(chunk)
                        if len(content)>1900000:
                            raise ValueError
                image='data:image/jpeg;base64,'+base64.b64encode(content).decode()
                x['visual']=analysis.photo(image,db,chat)
                t['audits'].append(x['name'][:55]+' · '+', '.join(x['visual']['labels']))
            except HTTPException as e:
                t['audits'].append('Фото · '+str(e.detail))
                if e.status_code!=422:
                    break
            except (ValueError,httpx.HTTPError):
                t['audits'].append('Фото недоступно · '+x['name'][:55])
            save()
    if rows and not t['images']:
        t['audits'].append('Открытых фото для автоматической проверки нет.')
