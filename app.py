import os, secrets, time, threading, json, csv, io
from contextlib import asynccontextmanager
import storage
from collections import deque
import logging
import asyncio
from datetime import datetime, timezone, date
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import Response, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from openpyxl import Workbook
import httpx
from pathlib import Path
from report import pdf
import calls
from parsers import catalog, records, pipeline, analysis
from webcheck import check
from triage import evaluate, valid_url, external, profile_url
from sources import CITIES,NICHES,osm,merge
from assistant_ai import Question,answer,config

load_dotenv()
DB=os.getenv('DATABASE_URL')
CODE=os.getenv('DEMO_CODE','')
CLOUD=bool(os.getenv('RENDER') or os.getenv('LEADFINDER_CLOUD'))
if CLOUD and (not DB or not CODE.isascii() or not CODE.isprintable() or len(CODE.strip())<24 or CODE!=CODE.strip()):
    raise RuntimeError('Set DATABASE_URL and a random ASCII DEMO_CODE (24+ characters)')
if CLOUD and not DB.startswith(('postgresql://','postgres://')):
    raise RuntimeError('Cloud storage requires PostgreSQL')
lock=threading.RLock()
chatlock=threading.Lock()
recent=[]
wake=threading.Event()
closing=threading.Event()
bad_codes=deque(maxlen=50)

def db():
    return storage.connection(DB)

try:
    with db() as sql:
        storage.init(sql,bool(DB))
except Exception:
    if DB:
        raise RuntimeError('PostgreSQL unavailable. Check DATABASE_URL, Session pooler and database permissions.') from None
    raise

def queue_loop():
    while not closing.is_set():
        wake.clear()
        delay=60
        try:
            with db() as sql:
                pending=sql("SELECT id FROM lf_runs WHERE status='Поиск' LIMIT 1").fetchone()
            if pending:
                with storage.job_lock(DB) as acquired:
                    if acquired:
                        with db() as sql:
                            row=sql("SELECT id,payload FROM lf_runs WHERE status='Поиск' ORDER BY created LIMIT 1").fetchone()
                        if row:
                            worker(row[0],json.loads(row[1]))
                delay=2
        except Exception as exc:
            logging.warning('Queue retry: %s',type(exc).__name__)
            delay=12
        wake.wait(delay)

@asynccontextmanager
async def lifespan(app):
    closing.clear()
    thread=threading.Thread(target=queue_loop,name='search',daemon=True)
    thread.start()
    try:
        yield
    finally:
        closing.set()
        wake.set()
        thread.join(timeout=2)

bulk_gate=asyncio.Semaphore(1)
app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None,lifespan=lifespan)

@app.middleware('http')
async def guard(req: Request,call_next):
    if req.url.path.startswith('/api/'):
        if not CODE and (req.url.hostname not in ('localhost','127.0.0.1','testserver') or req.client.host not in ('127.0.0.1','::1','testclient')):
            return JSONResponse({'detail':'Для удалённого доступа настройте DEMO_CODE'},403)
        if req.headers.get('sec-fetch-site')=='cross-site':
            return Response(status_code=403)
        if not secrets.compare_digest(req.headers.get('x-demo-code','').encode(), CODE.encode()):
            if req.headers.get('x-demo-code'):
                now=time.monotonic()
                if len(bad_codes)==bad_codes.maxlen and now-bad_codes[0]<60:
                    return JSONResponse({'detail':'Повторите вход через минуту'},429)
                bad_codes.append(now)
            return JSONResponse({'detail':'Введите код доступа'},401)
        if req.method=='POST':
            size=req.headers.get('content-length','')
            if not size.isdecimal() or int(size)>3000000 or 'transfer-encoding' in req.headers:
                return Response(status_code=413)
            if 'application/json' not in req.headers.get('content-type',''):
                return Response(status_code=415)
    if req.url.path.startswith(('/api/export','/api/state')):
        async with bulk_gate:
            res=await call_next(req)
    else:
        res=await call_next(req)
    if req.url.path.startswith('/api/'):
        res.headers['Cache-Control']='no-store'
    res.headers['X-Content-Type-Options']='nosniff'
    res.headers['Referrer-Policy']='no-referrer'
    res.headers['Content-Security-Policy']="default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'"
    return res

class Feedback(BaseModel):
    url:str=Field(max_length=1800)
    profile:str=Field(default='',max_length=500)
    site:str=Field(default='',max_length=500)
    posted:str=Field(default='',max_length=10)
    portfolio:bool=False
    paused:bool=False

@app.post('/api/feedback')
def feedback(f:Feedback):
    if not valid_url(f.url) or (f.profile and not profile_url(f.profile)) or (f.site and (not valid_url(f.site) or external(f.site))):
        raise HTTPException(422,'Проверьте ссылку профиля и собственный сайт. Используйте https://')
    if f.posted:
        try:
            if date.fromisoformat(f.posted)>date.today() or not f.profile:
                raise ValueError
        except ValueError:
            raise HTTPException(422,'Укажите ссылку на профиль и дату не позже сегодняшней')
    with db() as sql:
        sql('INSERT INTO lf_feedback VALUES (?,?) ON CONFLICT(url) DO UPDATE SET payload=excluded.payload',(f.url,f.model_dump_json()))
    return {'ok':True}

def annotated(groups):
    with db() as sql:
        facts={url:json.loads(payload) for url,payload in sql('SELECT url,payload FROM lf_feedback').fetchall()}
    for group in groups:
        for x in group['rows']:
            f=facts.get(x['url'])
            if not f:
                continue
            x['feedback']=f
            if f['paused']:
                x.update(rank=0,action='Исключено вручную')
                continue
            if f['site'] and f['site']!=x['site']:
                x.update(site=f['site'],rank=2,action='Проверить найденный сайт')
            if f['profile']:
                x['profiles']=list(dict.fromkeys([f['profile']]+x.get('profiles',[])))
            if f['portfolio']:
                x.setdefault('reasons',[]).append('Вы отметили портфолио работ')
            if f['posted']:
                x.setdefault('reasons',[]).append('Последний пост по вашей проверке — '+f['posted'])
                if x.get('rank')!=0 and not x['site'] and f['portfolio'] and 0 <= (date.today()-date.fromisoformat(f['posted'])).days <=30:
                    x.update(rank=5,action='Проверить сайт и обсудить запуск')
        group['rows'].sort(key=lambda x:-x.get('rank',0))
    return groups

def runs():
    with db() as sql:
        result=[dict(json.loads(p),id=i,date=d,status=s) for i,d,s,p in
            sql('SELECT * FROM lf_runs ORDER BY created DESC LIMIT 100').fetchall()]

    annotated([r for r in result if r.get('source') not in records.SOURCES])
    for run in result:
        for k in ('_cache','_short','_found','_social','_prior_urls'):
            run.pop(k,None)
        run.pop('_candidates',None)
        run['contacts']=calls.combine(run)
        run.pop('extra',None)
        for x in run['contacts']:
            if not x.get('qualified'):
                continue
            run['rows'].append(dict(name=x['name'],city=x['city'],niche=x['niche'],address='',
                source=run['source'],site=x['site'],url=x['links'][0],links=x['links'],phone=x['phone'],
                profiles=x['links'][1:],action=x['group'],reasons=x['signals']+x.get('visual',{}).get('labels',[]),
                evidence=x['status'],rank={'К звонку':5,'Слабый сайт':4,'Сверить':2}.get(x['group'],1)))
    annotated([r for r in result if r.get('source') in records.SOURCES])
    return result

@app.get('/health')
def health():
    return {'ok':True}

def reset_applied():
    with db() as sql:
        return bool(sql("SELECT 1 FROM lf_documents WHERE id='reset-marker'").fetchone())

class ResetRequest(BaseModel):
    confirmation:str

@app.post('/api/reset-base')
def reset_base(request:ResetRequest):
    if request.confirmation!='СБРОСИТЬ':
        raise HTTPException(422,'Введите СБРОСИТЬ для подтверждения')
    with lock, db() as sql:
        if DB:
            sql('SELECT pg_advisory_xact_lock(6472313)')
        else:
            sql('BEGIN IMMEDIATE')
        if sql("SELECT 1 FROM lf_runs WHERE status='Поиск' LIMIT 1").fetchone() or calls.BUSY.locked():
            raise HTTPException(409,'Дождитесь окончания поиска')
        for table in ('lf_calls','lf_runs','lf_done','lf_feedback'):
            sql('DELETE FROM '+table)
        sql("DELETE FROM lf_documents WHERE id='review' OR id LIKE 'analysis-%' OR id LIKE 'visual-%' OR id LIKE 'screen-%'")
        sql("INSERT INTO lf_documents (id,payload) VALUES ('reset-marker','true') ON CONFLICT DO NOTHING")
    return {'ok':True}

def review():
    if DB:
        with db() as sql:
            doc=sql("SELECT payload FROM lf_documents WHERE id='review'").fetchone()
        return annotated([json.loads(doc[0])])[0] if doc else dict(rows=[],date='')
    file = Path('data/review.json')
    if CODE or os.getenv('RENDER') or not file.exists() or reset_applied():
        return dict(rows=[],date='')
    return annotated([json.loads(file.read_text(encoding='utf-8'))])[0]

@app.get('/api/state')
def state():
    return dict(runs=runs(),review=review()["rows"],cities=list(CITIES),niches=list(NICHES),ai=config(),database='PostgreSQL' if DB else 'SQLite')

class Search(BaseModel):
    min_reviews:int=Field(default=0,ge=0,le=1000000)
    okved:str=Field(default='',pattern=r'^(?:\d{2}(?:\.\d{1,2}){0,2})?$')
    only_phone:bool=False
    ai:bool=False
    visual_auto:bool=False
    cursor:int|None=Field(default=None,ge=0,le=96)
    source:str='OpenStreetMap'
    page:int=Field(default=0,ge=0,le=9)
    audit:bool=False
    niche:str=Field(min_length=2,max_length=65,pattern=r'^[а-яА-ЯёЁa-zA-Z0-9 -]+$')
    city:str
    limit:int=Field(ge=1,le=100)
    site:str=Field(pattern='^(all|yes|no)$')

class Paused(Exception):
    pass

def checkpoint(i,p):
    if closing.is_set():
        raise Paused
    try:
        with db() as sql:
            updated=sql("UPDATE lf_runs SET payload=? WHERE id=? AND status='Поиск'",
                        (json.dumps(p,ensure_ascii=False),i)).rowcount
    except Exception as exc:
        raise Paused from exc
    if not updated:
        raise Paused

@app.get('/api/progress/{i}')
def progress(i:str):
    with db() as sql:
        row=sql("SELECT status,payload FROM lf_runs WHERE id=?",(i,)).fetchone()
    if not row:
        raise HTTPException(404)
    p=json.loads(row[1])
    return dict(status=row[0],trace=p.get('trace'),notes=p.get('notes',[]),attempts=p.get('attempts',0),stage=p.get('stage',row[0] if row[0]!='Поиск' else 'В очереди'))

def worker(i,p):
    try:
        source=p.setdefault('source',calls.OSM)
        p.setdefault('page',0)
        p.setdefault('notes',[])
        if source in records.SOURCES:
            pipeline.run(p,lambda:checkpoint(i,p),db,chat,seen_rows,lambda url:check(url,visual=source!='Telegram' and config()[0]=='Z.ai'))
            p.pop('stage',None)
            with db() as sql:
                updated=sql("UPDATE lf_runs SET status='Готово',payload=? WHERE id=? AND status='Поиск'",(json.dumps(p,ensure_ascii=False),i))
                if updated.rowcount:
                    for card in p['extra']:
                        sql('INSERT INTO lf_calls (id,payload) VALUES (?,?) ON CONFLICT(id) DO NOTHING',
                            (card['links'][0],json.dumps(card,ensure_ascii=False)))
            return
        if source!=calls.OSM and 'extra' not in p:
            p['stage']='Проверка площадок'
            checkpoint(i,p)
            data=contacts()
            if data['enabled']:
                try:
                    data=collect(calls.Search(niche=p['niche'],city=p['city'],source=source,page=p['page']),
                                 p.setdefault('_cache',{}),lambda:checkpoint(i,p))
                    p['notes'].append('Поиск по площадкам выполнен')
                except HTTPException as e:
                    p['notes'].append(str(e.detail))
            p['extra']=calls.saved_matches(data['rows'],p['niche'],p['city'],source)
            if data.get('matches'):
                fresh=set(data['matches'])
                p['extra']=[x for x in data['rows'] if x['links'][0] in fresh or (not p['page'] and x in p['extra'])]
            elif p['page']:
                p['extra']=[]
            if not data['enabled'] or 'matches' not in data:
                p['notes'].append('По площадкам доступны только сохранённые контакты')
            p['extra']=p['extra'][:100]
            p.pop('_cache',None)
            checkpoint(i,p)
        candidates=[]
        if '_candidates' in p:
            candidates=p['_candidates']
        elif source in ('',calls.OSM) and p['city'] in CITIES and not p['page']:
            p['stage']='Поиск на карте'
            checkpoint(i,p)
            try:
                candidates,p['scanned']=osm(p['niche'],p['city'],60)
                p['notes'].append('OpenStreetMap · проверено '+str(p['scanned']))
            except Exception:
                p['notes'].append('OpenStreetMap сейчас недоступен')
                if not p.get('extra'):
                    raise
        elif not source and p['city'] not in CITIES:
            p['notes'].append('Город вне зоны поиска OpenStreetMap')
        rows = candidates if '_candidates' in p else merge(candidates)
        p['_candidates']=rows
        p['stage']='Проверка сайтов' if p.get('audit') else 'Отбор компаний'
        checkpoint(i,p)
        p['matched'] = len(rows)
        if p.get('audit') and p['site']!='no':
            checked=p.get('attempts',0)
            for idx,x in enumerate(rows):
                if idx<p.get('_next',0):
                    continue
                if not x['site'] or checked>=min(p['limit'],5):
                    continue
                with db() as sql:
                    if sql('SELECT status FROM lf_runs WHERE id=?',(i,)).fetchone()[0]!='Поиск':
                        break
                try:
                    details=check(x['site'])
                    x['profiles']=list(dict.fromkeys(x.get('profiles',[])+details.get('profiles',[])))[:3]
                    x['signals']=x.get('reasons',[])+details.get('signals',[])
                    x['issues']=details.get('issues',[])
                    evaluate(x)
                except Exception:
                    x.setdefault('reasons',[]).append('Ошибка разбора HTML')
                checked+=1
                p['attempts']=checked
                p['_next']=idx+1
                checkpoint(i,p)
        original={x['url']:x for x in rows}
        ranked=annotated([dict(rows=json.loads(json.dumps(rows)))])[0]['rows']
        ranked=[x for x in ranked if x.get('rank')!=0]
        p['matched']=len(ranked)
        p['rows']=[original[x['url']] for x in ranked if p['site']=='all' or bool(x['site'])==(p['site']=='yes')][:p['limit']]
        status='Готово'
    except Paused:
        return
    except Exception as exc:
        status='Ошибка'
        p['error']=('Источник вернул HTTP '+str(exc.response.status_code) if isinstance(exc,httpx.HTTPStatusError)
            else 'Источник не ответил вовремя или прислал некорректные данные')
    for key in ('_cache','_next','_candidates','stage','_short','_found','_social'):
        p.pop(key,None)
    with db() as sql:
        sql("UPDATE lf_runs SET status=?,payload=? WHERE id=? AND status='Поиск'",(status,json.dumps(p,ensure_ascii=False),i))

@app.post('/api/search')
def search(q:Search):
    if (q.source==calls.OSM and q.city not in CITIES) or q.source not in ('',calls.OSM,*calls.SOURCES) or not q.niche.strip() or not 2<=len(q.city.strip())<=60:
        raise HTTPException(422,'Проверьте город и нишу')
    with lock:
        now=time.monotonic()
        recent[:]=[t for t in recent if now-t<60]
        if len(recent)>=6 or (recent and now-recent[-1]<3):
            raise HTTPException(429,'Подождите завершения запроса или повторите через минуту')
        i=secrets.token_hex(8)
        p=dict(q.model_dump(),rows=[])
        if q.source in ('Яндекс Карты','Telegram','ВКонтакте'):
            p.update(ai=q.source!='Telegram',audit=True,visual_auto=q.source!='Telegram')
        with db() as sql:
            if DB:
                sql('SELECT pg_advisory_xact_lock(6472313)')
            if sql("SELECT 1 FROM lf_runs WHERE status='Поиск' LIMIT 1").fetchone():
                raise HTTPException(429,'Уже идёт поиск')
            if q.source in ('Telegram','ВКонтакте') and q.cursor is None:
                p['cursor']=q.page*3
                if not q.page:
                    for payload, in sql("SELECT payload FROM lf_runs WHERE status='Готово' ORDER BY created DESC LIMIT 100"):
                        prev=json.loads(payload)
                        if all(prev.get(k)==p.get(k) for k in ('source','niche','city','site','only_phone')):
                            p['cursor']=prev.get('trace',{}).get('nextCursor',0)
                            break
            sql('INSERT INTO lf_runs VALUES(?,?,?,?)',(i,datetime.now(timezone.utc).isoformat(),'Поиск',json.dumps(p,ensure_ascii=False)))
        recent.append(now)
        wake.set()
        return {'id':i}

@app.post('/api/stop/{i}')
def stop(i:str):
    with db() as sql:
        sql("UPDATE lf_runs SET status='Остановлен' WHERE id=? AND status='Поиск'",(i,))
    return {'ok':True}

def reserve_request():
    day=datetime.now(timezone.utc).date().isoformat()
    with db() as sql:
        sql('INSERT INTO lf_quota VALUES (?,0) ON CONFLICT(day) DO NOTHING',(day,))
        if not sql('UPDATE lf_quota SET used=used+1 WHERE day=? AND used<?',(day,min(50,int(os.getenv('AI_MAX_REQUESTS_PER_DAY','30'))))).rowcount:
            raise HTTPException(429,'Дневной лимит приложения исчерпан')

@app.post('/api/chat')
def chat(q:Question):
    if not chatlock.acquire(False):
        raise HTTPException(429,'Дождитесь ответа на предыдущий запрос')
    try:
        return answer(q, reserve_request)
    finally:
        chatlock.release()

@app.get('/api/export/{fmt}')
def export(fmt:str,ids:str='',batch:str=''):
    keys=set(ids.split(','))
    seen=set()
    cards=[]
    table=[['Название','Ниша','Город','Адрес','Сайт','Статус','Источник','Дата','Лицензия','Действие','Основания','Профили']]
    pool = [review()] if batch=='review' else [r for r in runs() if not batch or r['id']==batch]
    for p in pool:
        for idx,x in enumerate(p['rows']):
            kind, oid = ('import',str(idx)) if batch=='review' else x['url'].split('/')[-2:]
            if x['url'] in seen or (ids and f'{kind}:{oid}' not in keys and not (kind=='node' and oid in keys)):
                continue
            seen.add(x['url'])
            niche=x.get('niche') or p.get('niche','')
            cards.append((x,niche,p['date']))
            row=[x['name'],niche,x['city'],x['address'],x['site'],'Указан' if x['site'] else 'Не подтверждён',
                ' '.join(x['links']),p['date'],'© OpenStreetMap contributors · https://www.openstreetmap.org/copyright' if x['source']==calls.OSM else '',
                x.get('action',''), ' · '.join([x.get('evidence','')]+x.get('reasons',[])), ' '.join(x.get('profiles',[]))]
            table.append(["'"+s if s.lstrip().startswith(('=','+','-','@')) else s for s in row])
    if fmt=='pdf':
        return Response(pdf(cards),media_type='application/pdf',headers={'Content-Disposition':'attachment; filename="LeadFinder.pdf"'})
    if fmt=='xlsx':
        book=Workbook()
        for row in table:
            book.active.append(row)
        book.active.freeze_panes='A2'
        out=io.BytesIO()
        book.save(out)
        content=out.getvalue()
    elif fmt=='csv':
        out=io.StringIO()
        csv.writer(out,delimiter=';').writerows(table)
        content=out.getvalue().encode('utf-8-sig')
    else:
        raise HTTPException(404)
    return Response(content,media_type='application/octet-stream')


def seen_rows():
    path=Path('data/contacts.json')
    if not (CODE or DB or os.getenv('RENDER')) and path.exists() and not reset_applied():
        yield from json.loads(path.read_text('utf8'))
    with db() as sql:
        for payload, in sql('SELECT payload FROM lf_calls'):
            yield json.loads(payload)
        for payload, in sql("SELECT payload FROM lf_runs WHERE status='Готово'"):
            data=json.loads(payload)
            yield from data.get('extra',[])
            for row in data.get('rows',[]):
                yield dict(links=[row.get('url','')],phone=row.get('phone',''))

def call_rows(source=''):
    path=Path('data/contacts.json')
    local=json.loads(path.read_text('utf8')) if not (CODE or DB or os.getenv('RENDER')) and path.exists() and not reset_applied() else []
    with db() as sql:
        saved=[json.loads(r[0]) for r in sql('SELECT payload FROM lf_calls')]
    pool=local+saved
    if source:
        pool=[x for x in pool if any(calls.label(u)==source for u in x['links'])]
    return [calls.decorate(x) for x in calls.merge(pool)]

@app.get('/api/calls')
def contacts():
    with db() as sql:
        done=[r[0] for r in sql('SELECT id FROM lf_done')]
    return dict(done=done,rows=call_rows(),enabled=bool(os.getenv('SERPAPI_KEY','').strip()),sources={k:v.DOMAIN for k,v in records.SOURCES.items() if k!='Rusprofile'},catalog=catalog.TREE,branches=pipeline.rusprofile_html.CODES,ai=config()[0]=='Z.ai')

class Done(BaseModel):
    id:str=Field(min_length=1,max_length=2000)
    done:bool

@app.post('/api/done')
def mark_done(change:Done):
    with db() as sql:
        if change.done:
            sql('INSERT INTO lf_done VALUES (?) ON CONFLICT DO NOTHING',(change.id,))
        else:
            sql('DELETE FROM lf_done WHERE id=?',(change.id,))
    return {'ok':True}

@app.post('/api/calls/search')
def search_contacts(q:calls.Search):
    return collect(q)

def collect(q,cache=None,save=None):
    if not calls.BUSY.acquire(False):
        raise HTTPException(409,'Поиск уже идёт')
    try:
        old=call_rows()
        try:
            with httpx.Client(timeout=12) as client:
                results=calls.discover(q,client,old,cache,save)
        except (httpx.HTTPError,ValueError,TypeError,KeyError,AttributeError):
            raise HTTPException(503,'Поисковый сервис недоступен или вернул неожиданные данные') from None
        with db() as sql:
            for x in results:
                sql('INSERT INTO lf_calls (id,payload) VALUES (?,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload',
                    (x['links'][0],json.dumps(x)))
        links={u for x in results for u in x['links']}
        data=contacts()
        data['matches']=[x['links'][0] for x in data['rows'] if links.intersection(x['links'])]
        return data
    finally:
        calls.BUSY.release()

@app.post('/api/export-calls/{fmt}')
def export_contacts(fmt:str,ids:list[str],batch:str=''):
    rows=next((r['contacts'] for r in runs() if r['id']==batch),[]) if batch else call_rows()
    lookup={x['links'][0]:x for x in rows}
    return calls.export([lookup[u] for u in dict.fromkeys(ids) if u in lookup],fmt)

class Batch(BaseModel):
    source:str
    content:str=Field(min_length=1,max_length=2000000)

@app.post('/api/import')
def import_batch(batch:Batch):
    src=records.SOURCES.get(batch.source)
    if not src:
        raise HTTPException(422,'Выберите источник')
    try:
        values=records.read(batch.content)
        if not 1<=len(values)<=1500:
            raise ValueError
        parsed=[records.record(v,src) for v in values if isinstance(v,dict)]
    except (ValueError,TypeError,AttributeError,RecursionError,csv.Error):
        raise HTTPException(422,'Нужен корректный CSV, JSON или HTML с JSON-LD, от 1 до 1500 строк')
    valid=[x for x in parsed if x]
    if not valid:
        raise HTTPException(422,'Нет подходящих карточек. Проверьте источник, название, ссылку, город и нишу.')
    merged=calls.merge(valid)
    pipeline.store(merged,db)
    return dict(imported=len(merged),rejected=len(values)-len(valid),duplicates=len(valid)-len(merged))

class Picture(BaseModel):
    batch:str=Field(max_length=32)
    link:str=Field(max_length=1800)
    image:str=Field(max_length=2700000)

@app.post('/api/photo')
def photo(q:Picture):
    def result(sql):
        row=sql("SELECT payload FROM lf_runs WHERE id=? AND status='Готово'",(q.batch,)).fetchone()
        data=json.loads(row[0]) if row else {}
        item=next((x for x in data.get('extra',[]) if x.get('qualified') and x['links'][0]==q.link),None)
        if not item:
            raise HTTPException(404,'Карточка не найдена в этом поиске')
        if data.get('source')=='Telegram':
            raise HTTPException(422,'Фото из Telegram не отправляются в Z.ai')
        return data,item
    with db() as sql:
        result(sql)
    if not q.image.startswith(('data:image/png;base64,','data:image/jpeg;base64,')):
        raise HTTPException(422,'Нужен PNG или JPEG')
    visual=analysis.photo(q.image,db,chat)
    with db() as sql:
        if DB:
            sql('SELECT id FROM lf_runs WHERE id=? FOR UPDATE',(q.batch,))
        else:
            sql('BEGIN IMMEDIATE')
        data,item=result(sql)
        item['visual']=visual
        item.update(pipeline.prepare(item,data['source']))
        pipeline.sort(data['extra'])
        sql('UPDATE lf_runs SET payload=? WHERE id=?',(json.dumps(data,ensure_ascii=False),q.batch))
    return calls.combine(data)

app.mount('/',  StaticFiles(directory='dist',html=True,check_dir=False))
