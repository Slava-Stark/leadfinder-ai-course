"""Budgeted discovery. Only requests to the configured external search index."""
import os
import re
from urllib.parse import urlparse
import httpx
import calls
from triage import valid_url, external
from .catalog import variants, norm, location
from .records import SOURCES,record,priority

class Unavailable(Exception):
    def __init__(self,message,seconds=0):
        self.seconds=seconds
        super().__init__(message)

def verify(row,hits):
    name=re.sub(r'^(?:ооо|ао|пао|зао) ','',norm(row['name']))
    if len(name)<3:
        return
    for hit in hits:
        url=hit.get('link','')
        if not valid_url(url) or external(url):
            continue
        host=urlparse(url).hostname
        if re.search(r'rusprofile|sprav|zoon\.|yell\.|rting\.|flamp\.|otzovik|avito|gdeservisy|maps\.|list\.ru|vk\.ru|checko|list-org|sbis\.|audit-it|companies\.|spark-interfax|focus\.kontur|zachestnyibiznes|tbank|synapsenet',host):
            continue
        text=hit['title']+' '+hit['snippet']
        if name not in norm(text) or re.search(calls.CLOSED+'|справочник|рейтинг организаций|отзывы о',text,re.I):
            continue
        phone=calls.phone(text)
        inn=row.get('inn')
        same=bool((inn and re.search(r'(?<!\d)'+inn+r'(?!\d)',text)) or (row['phone'] and phone==row['phone']))
        if not same and not location(row['city'],text):
            continue
        if same and re.search('контакт|официальный сайт|наши услуги|телефон',text,re.I):
            row.update(site=url,possible='',checked=True,phone=row['phone'] or phone)
            return
        if not row.get('possible'):
            row['possible']=url
    if hits:
        row['searched']=True

def discover(p,save,client,known=lambda row:False):
    src=SOURCES[p['source']]
    api_key=os.getenv('SERPAPI_KEY','').strip()
    if not api_key:
        raise Unavailable('Ключ SerpApi не задан')
    def get(path,params):
        try:
            r=client.get('https://serpapi.com/'+path,params={**params,'api_key':api_key})
            if r.status_code in (403,429):
                wait=r.headers.get('Retry-After','')
                raise Unavailable('Индекс ограничил доступ. Запросы приостановлены.',max(900,int(wait[:7]) if wait.isdecimal() else 0))
            if r.status_code!=200:
                raise Unavailable(f'Индекс вернул HTTP {r.status_code}',120)
            data=r.json()
            if not isinstance(data,dict) or data.get('error'):
                raise Unavailable('Индекс отклонил запрос. Проверьте доступ.',300)
            return data
        except (ValueError,httpx.HTTPError):
            raise Unavailable('Индекс недоступен. Сохранены полученные данные.',120) from None
    acc=get('account.json',{})
    if not (str(acc.get('plan_name','')).lower().startswith('free') or acc.get('plan_id')=='free') or acc.get('plan_monthly_price')!=0:
        raise Unavailable('Разрешён только бесплатный тариф SerpApi')
    left=acc.get('plan_searches_left')
    if not isinstance(left,int) or left<1:
        raise Unavailable('Бесплатные запросы закончились')
    memo=p.setdefault('_cache',{})
    def search(key,query,start=0):
        nonlocal left
        if key in memo:
            return memo[key]
        if not left or len(memo)>=10:
            return []
        save()
        data=get('search.json',dict(engine='google',hl='ru',q=query,start=start))
        left-=1
        hits=data.get('organic_results',[])
        if not isinstance(hits,list) or (hits and not any(isinstance(h,dict) and h.get('link') for h in hits)):
            raise Unavailable('Формат поисковых данных изменился. Нужна проверка.',1800)
        memo[key]=[{k:str(h.get(k) or '')[:900] for k in ('title','link','snippet')} for h in hits[:15] if isinstance(h,dict)]
        save()
        return memo[key]
    words=variants(p['niche'])
    pool=[]
    for n in range(5):
        page=p['page']*5+n
        phrase=words[page%len(words)]
        p['stage']='Поиск · '+phrase
        hits=search('query'+str(n),f"site:{src.DOMAIN} {phrase} {p['city']}",10*(page//len(words)))
        for hit in hits:
            item=record(hit,src,p['city'],words,p['niche'])
            if item:
                pool.append(item)
        pool=calls.merge(pool)
        p['_found']=pool
        if 'trace' in p:
            p['trace']['pages']=n+1
            p['trace']['indexed']=len(pool)
            p['trace']['queries'].append(f'«{phrase}» · ссылок {len(hits)} · подходящих всего {len(pool)}')
        p['scanned']=sum(len(v) for k,v in memo.items() if k.startswith('query'))
        if 'trace' in p:
            p['trace']['scanned']=p['scanned']
        save()
        count=sum(p['site']=='all' or (p['site']=='yes')==bool(x['site']) for x in pool)
        if count>=p['limit'] and n>=1:
            break
    pool.sort(key=priority,reverse=True)
    for i,x in enumerate([row for row in pool if not known(row)][:5]):
        p['stage']=f'Проверка сайта · {i+1} из {min(len(pool),5)}'
        hits=search('site'+str(i),f'"{x["name"]}" {x["city"]} официальный сайт контакты {x.get("inn") or x["phone"]}')
        verify(x,hits)
        if 'trace' in p:
            state='сайт найден' if x['site'] else 'есть возможный сайт' if x.get('possible') else 'сайт не подтверждён'
            p['trace']['queries'].append(x['name'][:55]+' · '+state)
        save()
    return pool
