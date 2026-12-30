"""Yandex Maps references in licensed files or search-index results."""
import re
from urllib.parse import urlparse

NAME='Яндекс Карты'
DOMAIN='yandex.ru/maps/org/'

def canonical(url):
    p=urlparse(url)
    m=re.fullmatch(r'/maps/org/(?:[^/]+/)?(\d+)(?:/.*)?',p.path)
    if p.hostname not in ('yandex.ru','www.yandex.ru','yandex.com','www.yandex.com','yandex.kz','yandex.by') or not m:
        return ''
    return 'https://yandex.ru/maps/org/'+m[1]+'/'

def fields(data,text):
    def count(key,pattern):
        m=re.search(pattern,text,re.I)
        return re.sub(r'\D','',str(data.get(key) or (m[1] if m else '')))[:7]
    reviews=count('reviews',r'(\d+)\s*(?:отзыв|reviews)')
    photos=count('photos',r'(\d+)\s*(?:фото|photos)')
    rating=str(data.get('rating') or '').replace(',','.')
    facts=[]
    if reviews and int(reviews)>0:
        facts.append('Отзывы · '+reviews)
    if photos and int(photos)>0:
        facts.append('Фото · '+photos)
    if re.fullmatch(r'[1-5](?:\.\d)?',rating) and float(rating)<=5:
        facts.append('Рейтинг · '+rating)
    return dict(signals=facts,inn='',okved='',reviews=int(reviews or 0),photos=int(photos or 0))

def title(value):
    return re.split(r', | — | \| | - Яндекс',value)[0].strip()
