import json
import time
from datetime import datetime
import httpx
from fastapi import HTTPException
import calls
from . import analysis,index,records,maps_html,yandex,rusprofile_html,social

def store(rows,db):
    with db() as sql:
        for x in rows:
            prior=sql('SELECT payload FROM lf_calls WHERE id=?',(x['links'][0],)).fetchone() if x.get('origin')=='Индекс' else None
            if prior:
                old=json.loads(prior[0])
                x=calls.merge([old,x] if old.get('origin')=='Импорт' else [x,old])[0]
            sql('INSERT INTO lf_calls (id,payload) VALUES (?,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload',
                (x['links'][0],json.dumps(x,ensure_ascii=False)))

def prepare(x,source):
    out=dict(x)
    out['links']=sorted(x['links'],key=lambda u:calls.label(u)!=source)
    out['score']=records.priority(out)+out.get('visual',{}).get('bonus',0)
    out['qualified']=True
    return calls.decorate(out)

def sort(rows):
    rows.sort(key=lambda x:(bool(x.get('link_only')),x['group']!='К звонку',x['group']=='С сайтом',not x['phone'],-x['score']))

def run(p,save,db,chat,saved,check):
    source=p['source']
    if source=='Telegram':
        p.update(ai=False,visual_auto=False)
    notes=p['notes']
    if '_short' not in p:
        maps=source==yandex.NAME
        t=p.setdefault('trace',dict(queries=[],audits=[],pages=0,indexed=0,scanned=0,saved=0,city=0,niche=0))
        network=source in social.SERVICES
        t['mode']='social' if network else 'maps' if maps else 'rusprofile'
        p['stage']='Проверка источника'
        save()
        links,phones,inns=set(),set(),set()
        for x in saved():
            links.update(records.SOURCES[source].canonical(u) or u for u in x.get('links',[]) if u)
            if x.get('phone'):
                phones.add(x['phone'])
            if x.get('inn'):
                inns.add(x['inn'])
        def known(row):
            return bool(links.intersection(row['links']) or row.get('phone') in phones or row.get('inn') in inns)
        found=p.get('_found',[])
        pause=source+'-pause' if network else 'maps-pause' if maps else 'rusprofile-pause'
        deadline=analysis.get(db,pause) or 0
        if deadline>time.time():
            notes.append('Источник на паузе до '+datetime.fromtimestamp(deadline).strftime('%H:%M')+' по времени сервера')
        elif not calls.BUSY.acquire(False):
            notes.append('Другой поиск уже идёт')
        else:
            try:
                with httpx.Client(timeout=15,follow_redirects=False) as client:
                    discover=social.discover if network else maps_html.discover if maps else rusprofile_html.discover
                    found=discover(p,save,client,known)
            except index.Unavailable as exc:
                notes.append(str(exc))
                found=p.get('_found',[])
                if exc.seconds:
                    analysis.put(db,pause,time.time()+exc.seconds)
            finally:
                calls.BUSY.release()
        t['access']=notes[-1] if notes else ''
        p['stage']='Исключаем уже найденные компании'
        save()
        rows=[x for x in calls.merge(found) if not known(x) and not x.get('exclude')]
        t['fresh']=t['unique']=len(rows)
        t['repeated']=len(found)-len(rows)+t.get('prior',0)
        with db() as sql:
            done={k[0] for k in sql('SELECT id FROM lf_done')}
            feedback={u:json.loads(j) for u,j in sql('SELECT url,payload FROM lf_feedback')}
            excluded={u for u,j in feedback.items() if j.get('paused')}
        for row in rows:
            for link in list(row['links']):
                fact=feedback.get(link)
                if not fact:
                    continue
                if fact.get('site'):
                    row.update(site=fact['site'],checked=True,possible='')
                if fact.get('posted'):
                    row['last']=fact['posted']
                if fact.get('portfolio') and 'Портфолио' not in row['signals']:
                    row['signals'].append('Портфолио')
                if fact.get('profile') and fact['profile'] not in row['links']:
                    row['links']=row['links']+[fact['profile']]
        rows=[x for x in rows if not (set(x['links']) & (excluded|done) or x['phone'] in done or x.get('known'))]
        notes.append(f"Просмотрено {t['scanned']} · новых {t['fresh']} · повторов {t['repeated']}")
        t['eligible']=len(rows)
        if p.get('only_phone'):
            rows=[x for x in rows if x['phone']]
        t['phone']=len(rows)
        if source=='Яндекс Карты' and p.get('min_reviews'):
            rows=[x for x in rows if x.get('reviews',0)>=p['min_reviews']]
        if source=='Rusprofile' and p.get('okved'):
            rows=[x for x in rows if x.get('okved','').startswith(p['okved'])]
        t['criteria']=len(rows)
        t['hidden']=sum(bool(x.get('site_hidden') and not x['site']) for x in rows)
        t['sites']=sum(bool(x['site']) for x in rows)
        rows=[prepare(x,source) for x in rows if p['site']=='all' or (p['site']=='yes' and x['site']) or (p['site']=='no' and not x['site'] and not x.get('site_hidden') and x.get('contact_state')!='pending')]
        sort(rows)
        p['matched']=t['matched']=len(rows)
        if not rows:
            if t['criteria']:
                reason='Все оставшиеся карточки исключил фильтр сайта. Выберите «Любой».'
            elif t['phone']:
                reason='Нет карточек с указанным ОКВЭД или код неизвестен.' if source=='Rusprofile' else 'Отзывы не указаны или их меньше выбранного минимума.'
            elif t['eligible']:
                reason='Нет открытых номеров в проверенных карточках. Снимите «Требовать телефон».'
            elif network and t.get('prior') and not t.get('details'):
                reason='Все найденные ссылки уже в базе. Откройте сохранённые или продолжите поиск.'
            elif network and t.get('weak'):
                reason='Недостаточно признаков действующего бизнеса. Проверьте другие запросы.'
            elif network and t.get('unreachable'):
                reason='У подходящих сообществ не нашли телефон или ссылку для связи. Попробуйте другие формулировки.'
            elif network and t.get('irrelevant'):
                reason='Не удалось подтвердить город и нишу у сообществ с доступными контактами.'
            elif network and t.get('skipped'):
                reason='Среди проверенных ссылок нет открытых сообществ с доступным способом связи.'
            elif network and t['pages'] and not t.get('linked'):
                reason='Площадка не вернула открытых сообществ по этим запросам.'
            elif t['unique'] or t['repeated']:
                reason='Все совпадения уже известны, обработаны или исключены. Повторный анализ не запускался.'
            elif not maps and t.get('directory',{}).get('narrow'):
                reason='В названии и виде деятельности нет признаков выбранной подниши. Попробуйте следующую страницу или Яндекс Карты.'
            elif not t['pages'] and network and t.get('access'):
                reason='Поиск на площадке не выполнен.'
            elif not t['pages']:
                reason='Новые данные не получены. База используется только для исключения повторов.'
            else:
                reason='В полученной выдаче нет совпадений по городу и нише. Попробуйте все подниши.'
            t['reason']=reason
            t['ai']='Запрос в Z.ai не отправлялся.'

        if not p.get('visual_auto'):
            for x in rows:
                x.pop('_image',None)
        p['_short']=rows[:max(p['limit'],30)]
        p.pop('_found',None)
        p.pop('_social',None)
        p.pop('_prior_urls',None)
        p.pop('_cache',None)
        p['stage']='Отбор компаний'
        save()
    t=p.setdefault('trace',dict(queries=[],audits=[]))
    rows=p['_short']
    if p.get('audit'):
        for x in rows[:p['limit']]:
            if p.get('attempts',0)>=5:
                break
            if not x['site'] or x.get('audited'):
                continue
            p['stage']='Проверка сайта · '+x['name'][:55]
            save()
            try:
                audit=check(x['site'])
                x['issues']=audit.get('issues',[])
                if audit.get('_screen') and p.get('visual_auto'):
                    p['stage']='Z.ai · снимок сайта · '+x['name'][:55]
                    save()
                    try:
                        result=analysis.photo(audit['_screen'],db,chat,site=True)
                        x['issues']=list(dict.fromkeys(x['issues']+result['issues']))
                        t['audits'].append(x['name'][:55]+' · снимок проверен '+result['model'])
                    except HTTPException as e:
                        t['audits'].append('Снимок · '+str(e.detail))
                elif p.get('visual_auto'):
                    t['audits'].append(x['name'][:55]+' · снимок недоступен')
                x['signals']=list(dict.fromkeys(x['signals']+x['issues']+audit.get('signals',[])))
            except (ValueError,TypeError,httpx.HTTPError,OSError):
                x['signals'].append('HTML недоступен')
            detail='страница не проверена' if any(s.startswith(('HTML недоступен','HTML не проверен','Пропуск по правилам','Повторный домен')) for s in x['signals']) else ', '.join(x.get('issues',[])[:3]) or 'явных проблем в HTML не найдено'
            t['audits'].append(x['name'][:55]+' · '+detail)
            x['audited']=True
            p['attempts']=p.get('attempts',0)+1
            save()
    rows=[prepare(x,source) for x in rows]
    sort(rows)
    if rows and p.get('ai'):
        p['stage']='Сравнение признаков активности в Z.ai'
        save()
        try:
            notes.append(analysis.assess(rows[:p['limit']],db,chat))
        except HTTPException as e:
            notes.append('ИИ · '+str(e.detail))
        t['ai']=notes[-1]
    elif rows:
        t['ai']='Telegram · отбор по правилам, без передачи данных в Z.ai.' if source=='Telegram' else 'Оценка Z.ai выключена.'
    if p.get('visual_auto') and analysis.config()[0]=='Z.ai':
        social.photos(rows[:p['limit']],p,save,db,chat)
    for x in rows:
        x.pop('_image',None)
    p['extra']=[prepare(x,source) for x in rows]
    sort(p['extra'])
    p['extra']=p['extra'][:p['limit']]
    t['shown']=len(p['extra'])
    p.pop('_short',None)
    notes.append(f"После отбора {p['matched']} · показано {len(p['extra'])}")
