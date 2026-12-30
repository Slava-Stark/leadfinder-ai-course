"""Legal entities only. No extraction of staff, founders or individual profiles."""
import re
from urllib.parse import urlparse

NAME='Rusprofile'
DOMAIN='rusprofile.ru/id/'

def canonical(url):
    p=urlparse(url)
    m=re.fullmatch(r'/id/(\d+)/?',p.path)
    if p.hostname not in ('rusprofile.ru','www.rusprofile.ru') or not m:
        return ''
    return 'https://www.rusprofile.ru/id/'+m[1]

def fields(data,text):
    m=re.search(r'\bИНН\D{0,6}(\d{10})\b',text,re.I)
    inn=str(data.get('inn') or (m[1] if m else ''))
    if not re.fullmatch(r'\d{10}',inn):
        inn=''
    code=str(data.get('okved') or '')
    if not code:
        m=re.search(r'ОКВЭД\D{0,8}(\d\d(?:\.\d{1,2}){0,2})',text,re.I)
        code=m[1] if m else ''
    if not re.fullmatch(r'\d{2}(?:\.\d{1,2}){0,2}',code):
        code=''
    facts=[]
    if re.search('действующ|работает с ',text,re.I):
        facts.append('Действующее юрлицо')
    if code:
        facts.append('ОКВЭД '+code)
    if re.search(r'рост выручки|выручка выросла',text,re.I):
        facts.append('Указан рост выручки')
    return dict(inn=inn,okved=code,signals=facts)

def title(value):
    return re.split(r'\s+\(?(?:ИНН|ОГРН)|, | — | \| ',value,flags=re.I)[0].strip()
