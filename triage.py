"""Evidence-based queue. Missing fields are unknown. No outbound traffic."""
from datetime import date
import re
from urllib.parse import urlparse
from html.parser import HTMLParser

SOCIAL = ('vk.ru','vk.com','t.me','telegram.me','profi.ru','avito.ru','ok.ru','instagram.com','taplink.cc','wa.me','yandex.ru','2gis.ru')

def valid_url(value):
    try:
        p = urlparse(value)
        return bool(p.scheme in ('http','https') and p.hostname and '.' in p.hostname
                    and not p.username and not p.password and not re.search(r'[\s\\\x00-\x1f]',value))
    except ValueError:
        return False

def external(value):
    host = urlparse(value).hostname or ''
    return any(host == d or host.endswith('.'+d) for d in SOCIAL)

def profile_url(url):
    if not valid_url(url) or not external(url):
        return False
    p=urlparse(url)
    if p.hostname.endswith('yandex.ru'):
        return p.hostname in ('yandex.ru','www.yandex.ru') and '/maps/' in p.path
    return bool(p.path.strip('/')) and not re.search('share|intent|login|widget|/joinchat',url,re.I)

def profiles(tags):
    links = []
    for key in ('contact:vk','vk','contact:telegram','telegram','website','contact:website','contact:instagram'):
        value = tags.get(key,'').strip()
        if not value:
            continue
        if key.endswith(('vk','telegram')) and re.fullmatch(r'@?[\w.]+',value):
            value = ('https://vk.com/' if key.endswith('vk') else 'https://t.me/')+value.lstrip('@')
        elif '://' not in value:
            value = 'https://'+value
        if profile_url(value) and value not in links:
            links.append(value)
    return links

def closed(tags):
    return any(tags.get(k,'').lower() in ('yes','closed','vacant') for k in ('disused','abandoned','closed','vacant','shop','office')) or bool(re.search(
        r'закрыт[аоы]? навсегда|приостановили деятельность|больше не работает',tags.get('description',''),re.I))

class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.count={}
        self.viewport=False
        self.hide=0
        self.title=False
        self.heading=[]
        self.text=[]
        self.social=[]
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag in ('script','style','template'):
            self.hide+=1
        if tag=='title':
            self.title=True
        if tag=='meta' and (a.get('name') or '').lower()=='viewport':
            self.viewport=True
        if tag=='a':
            href=a.get('href') or ''
            if profile_url(href) and href not in self.social:
                self.social.append(href)
        self.count[tag]=self.count.get(tag,0)+1
    def handle_endtag(self,tag):
        if tag in ('script','style','template'):
            self.hide=max(0,self.hide-1)
        if tag=='title':
            self.title=False
    def handle_data(self,data):
        if not self.hide:
            (self.heading if self.title else self.text).append(data)

def audit(html):
    page=Page()
    page.feed(html[:2500000])
    title=' '.join(page.heading).strip()
    body=' '.join(' '.join(page.text).split())
    issues=[]
    if re.search(r'captcha|подтвердите, что вы не робот|just a moment|access denied',title,re.I):
        return {'issues':[], 'signals':['Доступ ограничен'], 'profiles':[]}
    if re.search(r'(сайт|страница) (?:находится )?(?:в разработке|на реконструкции|на доработке)|under construction',title+' '+body[:600],re.I):
        issues.append('Заглушка или реконструкция')
    if page.count.get('frameset'):
        issues.append('Фреймовая структура')
    if title.lower() in ('create next app','vite + react','react app'):
        issues.append('Заголовок шаблона разработки')
    if not page.viewport and (len(body)>100 or issues):
        issues.append('Не указан мобильный viewport')
    if len(body)<1200 and 'ИНН' in body and ('ОГРН' in body or 'КПП' in body) and not re.search(r'каталог|портфолио|проекты|заказать',body,re.I):
        issues.append('Вместо предложения преобладают реквизиты')
    signals=['HTML: форм — %d, H1 — %d'%(page.count.get('form',0),page.count.get('h1',0))]
    if re.search('каталог|портфолио|услуги|прайс|оборудование',body,re.I):
        signals.append('Есть описание предложения')
    return dict(issues=issues,signals=signals,profiles=page.social[:3])

def evaluate(x,tags=None):
    t=tags or {}
    reasons=list(x.get('signals',[]))
    issues=x.get('issues',[])
    active=False
    if t.get('opening_hours'):
        reasons.append('Указан режим работы')
    if any(t.get(k) for k in ('phone','contact:phone','email','contact:email')):
        reasons.append('В карточке есть контакт')
    if x.get('profiles'):
        reasons.append('Ссылки на внешние профили')
    if t.get('description'):
        reasons.append('Есть описание')
    for key in ('check_date','survey:date'):
        try:
            if 0 <= (date.today()-date.fromisoformat(t.get(key,''))).days <= 90:
                reasons.append('Недавняя проверка карты, не бизнеса')
                break
        except ValueError:
            pass
    if x.get('last_post'):
        try:
            active=0 <= (date.today()-date.fromisoformat(x['last_post'])).days <= 30
            if active: reasons.append('Публикация за 30 дней')
        except ValueError:
            pass
    if closed(t) or x.get('exclude'):
        rank,action=0,'Исключено'
    elif issues:
        rank,action=4,('Уточнить стадию запуска' if 'Заглушка' in issues[0] else 'Проверить редизайн')
    elif not x['site'] and active and len(reasons)>=3:
        rank,action=5,'Проверить сайт и обсудить запуск'
    elif not x['site'] and (x.get('profiles') or len(reasons)>=2):
        rank,action=3,'Проверить активность и сайт'
    elif x['site']:
        rank,action=2,'Проверить сайт вручную'
    else:
        rank,action=1,'Мало данных'
    x.update(rank=rank,action=action,reasons=list(dict.fromkeys(issues+reasons)))
    return x
