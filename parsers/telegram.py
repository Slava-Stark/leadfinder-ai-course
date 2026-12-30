import re
from datetime import date
from html import unescape
from urllib.parse import urlparse

NAME='Telegram'
DOMAIN='t.me'

def canonical(url):
    p=urlparse(url)
    m=re.fullmatch(r'/(?:s/)?([a-zA-Z][a-zA-Z0-9_]{3,31})/?',p.path)
    if p.hostname not in ('t.me','telegram.me') or not m or m[1].lower() in ('share','joinchat','proxy','login','addstickers','contact','socks','boost'):
        return ''
    return 'https://t.me/'+m[1].lower()

def endpoint(url):
    return url.replace('t.me/','t.me/s/')

def plain(s):
    return ' '.join(unescape(re.sub('<[^>]*>',' ',s)).split())

# Short searches match channel titles. Verify the full specialty locally.
def queries(niche,city,short,words):
    broad={'мебель на заказ':'мебель','производство мебели':'мебель',
           'кухни на заказ':'кухни','строительство бань':'бани',
           'строительство домов':'дома','аренда спецтехники':'спецтехника',
           'столярная мастерская':'столярка','салон красоты':'красота'}
    primary=words[0].lower()
    simple=broad.get(primary,primary)
    places=[short,city]
    if short.casefold()=='спб':
        places.extend(['Питер','Петербург'])
    candidates=[simple+' '+short,primary+' '+short,simple+' '+city,niche+' '+city]
    candidates.extend(w+' '+loc for w in dict.fromkeys([simple,*words]) for loc in places)
    return list(dict.fromkeys(q.casefold() for q in candidates))[:30]

CTA=re.compile(r'заказ|запис|звон|телефон|тел\.|контакт|менеджер|консультац|пишит|связ|обращай|расч[её]т|заявк|whatsapp|ватсап|директор|вопрос|📞|☎|📲',re.I)
AD=re.compile(r'#реклама\b|\bреклама\b|erid\s*[:=]|ваканси|резюме|рекламодател|наш[иу]м? партн[её]р',re.I)

def contacts(bio,posts,url):
    import calls
    from collections import Counter
    scores={k:Counter() for k in ('phone','contact','domain')}
    links={}
    for i,(html,post) in enumerate([(bio,'')]+list(reversed(posts))):
        if not html:
            continue
        text=plain(html).translate(str.maketrans('–—‑−','----'))
        if i and AD.search(text):
            continue
        hrefs=[unescape(h) for h in re.findall(r"""href=['"]([^'"]+)['"]""",html,re.I)]
        text+=' '+' '.join(h[4:] for h in hrefs if h.startswith('tel:'))
        text+=' '+' '.join('+'+m[1] for h in hrefs if (m:=re.match(r'https?://wa\.me/(7\d{10})\b',h)))
        def vote(key,value,weight):
            if value and value!=url:
                scores[key][value]+=weight
                links.setdefault((key,value),post)
        intent=CTA.search(text)
        # Prefer the profile. A single post needs a call to action, otherwise
        # require the same contact in at least two separate posts.
        weight=100 if not i else 3 if intent else 1
        for number in dict.fromkeys(calls.phone(n) for n in calls.PHONE.findall(text)):
            vote('phone',number,weight)
        handles=[canonical(h) for h in hrefs if h.startswith(('https://t.me/','https://telegram.me/'))]
        handles.extend('https://t.me/'+m.lower() for m in re.findall(r'(?<![\w.])@([a-zA-Z][a-zA-Z0-9_]{3,31})\b',text))
        for h in dict.fromkeys(handles):
            if h and not h.endswith('bot') and (intent or i):
                vote('contact',h,weight)
        if i:
            for h in dict.fromkeys(hrefs):
                try:
                    host=urlparse(h).hostname
                except ValueError:
                    continue
                if host and h.startswith(('https://','http://')) and not re.search(r'(^|\.)(t\.me|telegram\.me|wa\.me|vk\.ru|vk\.com|youtube\.com|youtu\.be|yandex\.ru|2gis\.ru|taplink\.cc|clck\.ru|whatsapp\.com|max\.ru|instagram\.com|bit\.ly)$',host):
                    vote('domain',h.split('?')[0],3 if re.search(r'наш сайт|на нашем сайте|сайт\s*[:—-]',text,re.I) else 1)
    result={}
    for key,counter in scores.items():
        if counter:
            value,count=counter.most_common(1)[0]
            if count>=2:
                result[key]=value
                result[key+'_post']=links[key,value]
    return result

def read(s,url):
    handle=url.split('/')[-1]
    chunks=re.split(r'data-post="'+re.escape(handle)+r'/\d+"',s,flags=re.I)
    if len(chunks)<2:
        return
    header=chunks[0]
    desc=re.search(r'class="tgme_channel_info_description[^"]*"[^>]*>(.*?)</div>',header,re.S)
    bio=desc[1] if desc else ''
    facts=[]
    counts=re.findall(r'class="counter_value">([^<]+)</span>\s*<span class="counter_type">([^<]+)',header)
    for count,label in counts:
        if re.search('subscribers|подписчик',label,re.I):
            facts.append('Подписчики · '+plain(count)[:15])
    posts=chunks[1:][-20:]
    days=set()
    for msg in posts:
        times=re.findall(r'<time[^>]+datetime="([0-9-]{10})',msg)
        if times:
            try:
                d=date.fromisoformat(times[-1])
                if d<=date.today():
                    days.add(d)
            except ValueError:
                pass
    facts.append('Постов в открытой ленте · '+str(len(posts)))
    if days:
        facts.append('Дней с публикациями за 30 дней · '+str(sum((date.today()-d).days<30 for d in days)))
    photos=sum('tgme_widget_message_photo_wrap' in msg for msg in posts)
    if photos:
        facts.append('Постов с фото · '+str(photos))
    views=re.findall(r'class="tgme_widget_message_views">([^<]+)',s)
    if views:
        facts.append('Просмотры последнего поста · '+plain(views[-1])[:12])
    reactions=re.findall(r'class="tgme_widget_message_reaction_count">([\d ]+)<',s)
    if reactions:
        facts.append('Реакции в ленте · '+str(sum(int(v.strip().replace(' ','') or 0) for v in reactions)))
    hrefs=[unescape(x) for x in re.findall(r'href="(https?://[^"]+)"',bio)]
    ids=re.findall(r'data-post="'+re.escape(handle)+r'/(\d+)"',s,flags=re.I)
    entries=[]
    stamps=[]
    for msg,num in zip(posts,ids[-len(posts):]):
        if 'tgme_widget_message_forwarded_from' in msg:
            continue
        block=re.search(r'class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>',msg,re.S)
        if block:
            entries.append((block[1],url+'/'+num))
            dt=re.search(r'<time[^>]+datetime="([0-9-]{10})',msg)
            try:
                stamps.append(date.fromisoformat(dt[1]).isoformat() if dt else '')
            except ValueError:
                stamps.append('')
    info=contacts(bio,entries,url)
    if info.get('domain'):
        hrefs.append(info['domain'])
    evidence=info.get('phone_post') or info.get('contact_post')
    if evidence:
        facts.insert(0,'Контакт из публикации')
    text=' '.join(plain(m) for m,_ in reversed(entries) if not AD.search(plain(m)))
    return dict(posts=[(link,plain(body),stamp) for (body,link),stamp in zip(entries,stamps) if stamp],
                bio=plain(bio),text=text,links=hrefs,contact=info.get('contact',''),
                phone=info.get('phone',''),evidence=evidence,signals=facts,
                last=max(days).isoformat() if days else '')
