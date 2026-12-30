import json
from html import unescape
import re
from datetime import date,datetime,timezone
from urllib.parse import urlparse

NAME='ВКонтакте'
DOMAIN='vk.com'

def canonical(url):
    p=urlparse(url)
    slug=p.path.strip('/').lower()
    if p.hostname not in ('vk.ru','vk.com','m.vk.com','m.vk.ru','www.vk.com','www.vk.ru') or not re.fullmatch(r'[a-z0-9_][a-z0-9_.]{2,63}',slug):
        return ''
    if re.match(r'id\d+$|wall|video|photo|publications|feed|topic|market|search|away\.php|login|im$',slug):
        return ''
    return 'https://vk.com/'+slug

def endpoint(url):
    return url.replace('vk.com/','vk.ru/')

def read(s,url):
    slug=url.split('/')[-1]
    decoder=json.JSONDecoder()
    for m in re.finditer(r'\{\s*"id"\s*:\s*(\d+)\s*,',s):
        if '"screen_name"' not in s[m.start():m.start()+40000]:
            continue
        try:
            g=decoder.raw_decode(s,m.start())[0]
        except (ValueError,RecursionError):
            continue
        if g.get('type') not in ('group','page') or g.get('is_closed') or g.get('deactivated'):
            continue
        if slug not in (str(g.get('screen_name','')).lower(),'club'+m[1],'public'+m[1]) or 'members_count' not in g:
            continue
        facts=['Подписчики · '+str(g['members_count'])[:12]]
        if g.get('cover',{} ) and isinstance(g['cover'],dict) and g['cover'].get('enabled'):
            facts.append('Есть обложка')
        if g.get('is_business'):
            facts.append('Бизнес-сообщество')
        if g.get('action_button'):
            facts.append('Кнопка действия')
        dates=[]
        text=[]
        posts=[]
        for num,item in re.findall(r'data-post-id="-'+m[1]+r'_(\d+)"(.{0,16000}?)</article>',s,re.S)[:20]:
            stamp=re.search(r'data-date="(\d{10})"',item)
            if stamp:
                d=datetime.fromtimestamp(int(stamp[1]),timezone.utc).date()
                if d<=date.today():
                    dates.append(d)
            body=unescape(re.sub('<[^>]+>',' ',item))
            text.append(body)
            if stamp and d<=date.today():
                posts.append(('https://vk.com/wall-'+m[1]+'_'+num,body,d.isoformat()))
        facts.append('Постов в HTML · '+str(len(dates)) if dates else 'Лента недоступна без входа')
        bio=' '.join(str(g.get(k) or '') for k in ('description','status','phone'))
        cover=g.get('cover') or {}
        pics=cover.get('images',[]) if isinstance(cover,dict) else []
        image=next((x.get('url') for x in reversed(pics or []) if isinstance(x,dict) and x.get('url')),g.get('photo_200',''))
        return dict(posts=posts,name=g.get('name'),image=image,bio=bio,text=' '.join(text),links=[str(g.get('site') or '')],signals=facts,
                    contact='https://vk.me/'+slug if g.get('can_message') else '',last=max(dates).isoformat() if dates else '')
