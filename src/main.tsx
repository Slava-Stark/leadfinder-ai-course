import React,{useEffect,useRef,useState} from 'react'
import {createRoot} from 'react-dom/client'
import {Search,Database,History,Sparkles,Settings2,MapPin,Globe2,ArrowUpRight,ArrowUp,Paperclip,Download,Moon,Sun,Menu,X,ChevronRight,ScanSearch,Building2,SlidersHorizontal,Trash2,ArrowDownUp,LoaderCircle,Check,Plus,ChevronDown,MessageSquareText,PanelLeft,FileSpreadsheet} from 'lucide-react'
import './style.css'
import Calls,{type Row,type Params} from './Calls'

type Lead={feedback?:{profile:string;posted:string;site:string;portfolio:boolean;paused:boolean};source:string;rank?:number;action?:string;reasons?:string[];profiles?:string[];niche?:string;evidence?:string;name:string;city:string;site:string;address:string;url:string;links:string[]}
type Run={stage?:string;contacts:Row[];notes?:string[];source?:string;page?:number;audit?:boolean;attempts?:number;id:string;date:string;status:string;niche:string;city:string;limit:number;site:string;rows:Lead[];error?:string;scanned?:number;matched?:number}
type State={review:Lead[];cities:string[];niches:string[];ai:string[];database:string;runs:Run[]}
type Msg={role:'assistant'|'user';content:string;image?:string;model?:string}
const titles=['Поиск','База клиентов','История поисков','AI-чат','Настройки']
const icons=[ScanSearch,Database,History,Sparkles,Settings2]
const date=(v:string)=>new Date(v).toLocaleString('ru',{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'})
async function api(url:string,body?:unknown){
 const r=await fetch('/api/'+url,{headers:{'X-Demo-Code':sessionStorage.code||'','Content-Type':'application/json'},method:body?'POST':'GET',body:body?JSON.stringify(body):undefined})
 if(r.status===401)throw Error('Код доступа')
 if(!r.ok){const d=await r.json().catch(()=>({})); throw Error(typeof d.detail==='string'?d.detail:'Не удалось выполнить запрос. Проверьте параметры.')}
 return url.startsWith('export')?r.blob():r.json()
}
function ResetBase({busy}:{busy:boolean}){
 const [open,show]=useState(false),[value,type]=useState(''),[pending,wait]=useState(false),[message,report]=useState('')
 async function reset(){
  if(busy||pending||value!=='СБРОСИТЬ')return
  wait(true)
  try{
   await api('reset-base',{confirmation:value})
   localStorage.removeItem('lfCallsDone')
   location.reload()
  }catch(e){report((e as Error).message);wait(false)}
 }
 return <section className="settings"><h2>Сброс базы</h2>
 <p>Удалит результаты всех площадок, историю поиска, импортированные карточки, отметки и ручные правки. Исходные файлы останутся на диске. Компании можно будет найти заново. Ключи и вход в Telegram сохранятся.</p>
 {open?<><p>Действие необратимо. Сохраните нужные контакты и введите СБРОСИТЬ.</p>
 <div className="calllinks"><input className="field" aria-label="Подтверждение сброса" placeholder="СБРОСИТЬ" value={value} onChange={e=>type(e.target.value)}/>
 <button className="bordered" disabled={pending} onClick={()=>{show(false);type('');report('')}}>Отмена</button>
 <button className="primary" style={{background:'#b42335'}} disabled={busy||pending||value!=='СБРОСИТЬ'} onClick={reset}>Удалить данные</button></div>
 {message&&<p role="alert">{message}</p>}</>:<button className="bordered" disabled={busy} onClick={()=>show(true)}>Сбросить базу</button>}</section>
}
function App(){
 const [s,set]=useState<State>(),[page,go]=useState(0),[dark,theme]=useState(localStorage.dark==='true'),[menu,toggle]=useState(false)
 const [err,error]=useState(''),[code,login]=useState(''),[id,pick]=useState(''),[busy,B]=useState(false)
 const [filter,F]=useState(''),[sort,order]=useState(false),[selected,select]=useState<string[]>([]),[detail,show]=useState<Lead>(),[drop,D]=useState(false)
 const [messages,M]=useState<Msg[]>([]),[draft,T]=useState(''),[waiting,W]=useState(false),[image,I]=useState(''),[chatError,E]=useState('')

 const [imported,chooseImport]=useState(false),[group,groupBy]=useState("all")
 async function saveReview(e:React.FormEvent<HTMLFormElement>){
  e.preventDefault()
  const form=new FormData(e.currentTarget)
  try{
   await api('feedback',{url:detail!.url,profile:form.get('profile'),site:form.get('site'),posted:form.get('posted'),portfolio:form.has('portfolio'),paused:form.has('paused')})
   await refresh();show(undefined);select([])
  }catch(e){window.alert((e as Error).message)}
 }
 const last=useRef<HTMLDivElement>(null)
 async function refresh(){try{const next:State=await api('state');set(next);if(!s)pick(next.runs.find(r=>r.status==='Поиск')?.id||'');error('')}catch(e){error((e as Error).message)}}
 useEffect(()=>{api('state').then((data:State)=>{set(data);pick(data.runs.find(r=>r.status==='Поиск')?.id||'')}).catch(e=>error(e.message))},[])
 useEffect(()=>{document.documentElement.classList.toggle('dark',dark);localStorage.dark=String(dark)},[dark])
 useEffect(()=>{last.current?.scrollIntoView({behavior:'smooth'})},[messages,waiting,page])
 const history=s?.runs||[],active=history.find(r=>r.status==='Поиск'),run=history.find(r=>r.id===id)
 useEffect(()=>{
  if(!active)return
  let stale=false
  let timer:number
  async function poll(){
   try{
    const progress=await api('progress/'+active!.id)
    if(stale)return
    if(progress.status!=='Поиск'){await refresh();return}
    error('')
    set(prev=>prev&&({...prev,runs:prev.runs.map(r=>r.id===active!.id?{...r,...progress}:r)}))
   }catch{if(!stale)error('Восстанавливаем соединение с сервером…')}
   finally{if(!stale)timer=window.setTimeout(poll,1000)}
  }
  timer=window.setTimeout(poll,400)
  return()=>{stale=true;clearTimeout(timer)}
 },[active?.id])
 function nav(i:number){groupBy('all');go(i);toggle(false);show(undefined);F('');select([]);D(false);error('')}
 async function start(params:Params){groupBy('all');B(true);error('');try{const a=await api('search',params);F('');select([]);await refresh();pick(a.id)}catch(e){error((e as Error).message)}finally{B(false)}}
 function restore(r:Run){pick(r.id);nav(0)}
 async function send(){
  if(waiting||!draft.trim())return
  const next:Msg[]=[...messages,{role:'user',content:draft.trim(),image}]
  M(next);W(true);E('');T('');I('')
  try{const a=await api('chat',{messages:next.slice(-8).map(({role,content})=>({role,content})),image});M([...next,{role:'assistant',content:a.text,model:a.model}])}
  catch(e){E((e as Error).message);M(messages);T(draft);I(image)}finally{W(false)}
 }
 async function download(fmt:string){
  D(false)
  const urls=selected.length?selected:rows.map(x=>x.url)
  try{const blob=await api('export/'+fmt+'?ids='+urls.map(u=>review?'import:'+s!.review.findIndex(x=>x.url===u):u.split('/').slice(-2).join(':')).join(',')+'&batch='+(review?'review':''));const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download='LeadFinder.'+fmt;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)}catch(e){error((e as Error).message)}
 }
 if(!s)return <main className="login"><h2>LeadFinder AI</h2>{err&&err!=='Код доступа'&&<p role="alert">{err}</p>}{err==='Код доступа'&&sessionStorage.code&&<p role="alert">Проверьте код доступа</p>}{err==='Код доступа'?<form onSubmit={e=>{e.preventDefault();sessionStorage.code=code.trim();refresh()}}><input type="password" autoComplete="current-password" placeholder="Код доступа" value={code} onChange={e=>login(e.target.value)}/><button className="primary">Войти</button></form>:err?<button onClick={refresh}>Повторить подключение</button>:<LoaderCircle className="spin"/>}</main>
 const all=Array.from(new Map(history.flatMap(r=>r.rows).reverse().map(x=>[x.url,x])).values()).reverse()
 const review=page===1&&imported
 const base=page===1?(review?s.review:all):run?.rows||[]
 const rows=base.filter(x=>[x.name,x.niche,x.action,x.evidence,x.city].join(' ').toLowerCase().includes(filter.toLowerCase())&&(group==='all'||(group==='priority'?(x.rank||0)>=3:group==='archive'?x.rank===0:group==='weak'?x.rank===4:!x.site&&x.rank!==0)))
 if(!sort&&page===1)rows.sort((a,b)=>(b.rank??1)-(a.rank??1))
 if(sort)rows.sort((a,b)=>a.name.localeCompare(b.name,'ru'))
 const ai=s.ai[0],local=ai==='Ollama',chosen=image?(local?'qwen3-vl:2b':ai==='Z.ai'?'glm-4.6v-flash':''):s.ai[1]
 return <div className="app">
 {menu&&<div className="veil" onClick={()=>toggle(false)}/>}
 <aside className={menu?'open':''}>
 <div className="brand"><span className="mark"><ScanSearch size={24}/></span>LeadFinder <b>AI</b></div>
 <small>РАБОЧЕЕ ПРОСТРАНСТВО</small>
 {[0,1,2,4].map(i=>{const Icon=icons[i],v=titles[i];return <button key={i} className={'nav '+(page===i?'current':'')} onClick={()=>nav(i)}><Icon/>{v}{i===1&&<em>{all.length}</em>}</button>})}
 <div className="sidefoot"><div className="profile"><i>LF</i><div>Команда проекта<span>Учебная версия</span></div></div></div>
 </aside>
 <div className="workspace">
 <header><button className="mobile" aria-label="Меню" onClick={()=>toggle(true)}><Menu/></button><PanelLeft className="desktop"/>LeadFinder <ChevronRight size={14}/><strong>{titles[page]}</strong><button className="ml-auto" title="Сменить тему" onClick={()=>theme(!dark)}>{dark?<Sun/>:<Moon/>}</button>{page===4&&<button className="subtle" onClick={()=>nav(3)}><Sparkles/>AI-чат</button>}</header>
 <main>
 {page===0?<Calls key={run?.id||'saved'} api={api} niches={s.niches} cities={s.cities} run={id?run:undefined} busy={busy||!!active} start={start} errorText={err} reset={()=>pick('')} stop={active?()=>api('stop/'+active.id,{}).then(refresh).catch(e=>error(e.message)):undefined}/>:<>
 <div className="heading"><div><h1>{titles[page]}</h1><p>{['Найдите компании по нише и городу, затем изучите их сайты.','Уникальные карточки из последних 100 поисков.','Откройте любой запуск, чтобы посмотреть его результаты.',s.ai[1]?(local?'Локальная модель Ollama':'Облачная модель Z.ai'):'Нужен серверный ключ','Подключения и параметры рабочего пространства.'][page]}</p></div>
 {page===3?<button disabled={waiting} className="bordered" onClick={()=>{M([]);T('');I('');E('')}}><Plus/>Новый чат</button>:page>0&&page<3?<button className="primary" onClick={()=>{pick(active?.id||"");nav(0)}}><Plus/>Новый поиск</button>:null}</div>
 {err&&<div className="warning">{err}</div>}
 {page===1&&<section>
 {page===1&&s.review.length>0&&<div className="tools"><button className={!review?'subtle':'bordered'} onClick={()=>{chooseImport(false);nav(1)}}>Из поиска</button><button className={review?'subtle':'bordered'} onClick={()=>{chooseImport(true);nav(1)}}>Мои примеры · {s.review.length}</button></div>}
 <div className="tools"><h2>{page?'Компании':'Результаты'} <em>{rows.length}</em></h2>
 <div className="field mini"><select aria-label="Отбор" value={group} onChange={e=>{groupBy(e.target.value);select([])}}><option value="all">Все карточки</option><option value="priority">Проверить сначала</option><option value="weak">Редизайн и запуск</option><option value="missing">Сайт не подтверждён</option><option value="archive">Исключены и клиенты</option></select><ChevronDown/></div>
 <div className="field mini"><Search/><input placeholder="Поиск по названию" value={filter} onChange={e=>{F(e.target.value);select([])}}/></div>
 <div className="relative"><button className="bordered" disabled={!rows.length} onClick={()=>D(!drop)}><Download/>Экспорт {selected.length||''}<ChevronDown size={14}/></button>{drop&&<div className="drop">{['pdf','xlsx','csv'].map(x=><button key={x} onClick={()=>download(x)}><FileSpreadsheet/>{x.toUpperCase()}</button>)}</div>}</div></div>
 {rows.length?<div className="scroll"><table><thead><tr><th><input type="checkbox" checked={selected.length===rows.length} onChange={e=>select(e.target.checked?rows.map(x=>x.url):[])}/></th><th><button onClick={()=>order(!sort)}>Компания <ArrowDownUp size={14}/></button></th><th>Следующий шаг</th><th>Город</th><th>Сайт в карточке</th><th>Источник</th><th/></tr></thead><tbody>
 {rows.map((x,i)=><tr key={x.url}><td><input type="checkbox" checked={selected.includes(x.url)} onChange={e=>select(e.target.checked?[...selected,x.url]:selected.filter(y=>y!==x.url))}/></td><td><button className="company" onClick={()=>show(x)}><i className={'tone'+i%4}>{x.name[0]}</i><div>{x.name}{x.niche&&<p>{x.niche}</p>}{x.address&&<p>{x.address}</p>}</div></button></td><td><button className="step" onClick={()=>show(x)}>{x.action||'Проверить вручную'}</button></td><td>{x.city||'—'}</td><td>{x.site?<a href={x.site} target="_blank" rel="noreferrer">{new URL(x.site).hostname}<ArrowUpRight size={14}/></a>:<span className="pill">Не подтверждён</span>}</td><td><a className="osm" href={x.url} target="_blank" rel="noreferrer">{x.source} <ArrowUpRight size={14}/></a></td><td><button onClick={()=>show(x)}><ChevronRight/></button></td></tr>)}</tbody></table></div>:<div className="empty"><span className="big"><ScanSearch size={38}/></span> {filter||group!=='all'?<><h2>Нет совпадений по фильтрам</h2><button className="bordered" onClick={()=>{F('');groupBy('all')}}>Сбросить фильтры</button></>:<h2>База пока пуста</h2>}</div>}
 </section>}
 {page===2&&<section>{history.length?history.map(r=><button key={r.id} className="history" onClick={()=>restore(r)}><History/><div>{r.niche}<p>{r.source||"Архив"} · {r.city} · {date(r.date)} · до {r.limit}</p></div><span className="pill">{r.status}</span><b>{r.contacts.length}</b><ChevronRight/></button>):<div className="empty">Вы ещё не запускали поиск</div>}</section>}
 {page===3&&<section className="chat"><div className="messages">
 {!messages.length&&<div className="empty"><span className="big"><Sparkles size={32}/></span><h2>Чем помочь с клиентами?</h2><p>Приложите скриншот сайта или выберите вопрос.</p>{['Как проверить, есть ли у компании сайт?','Составь план первого звонка мебельной студии','На что обратить внимание при редизайне?'].map(x=><button key={x} className="bordered" onClick={()=>T(x)}>{x}<ArrowUpRight/></button>)}</div>}
 {messages.map((x,i)=><div className={x.role} key={i}>{x.image&&<img src={x.image}/>}{x.content}{x.model&&<p className="mt-2">{x.model}</p>}</div>)}
 {waiting&&<p className="flex gap-2"><LoaderCircle className="spin"/>Модель готовит ответ…</p>}<div ref={last}/></div>
 {chatError&&<div className="warning">{chatError}</div>}
 <div className="composer">{image&&<button onClick={()=>I('')}><img src={image}/><X/></button>}<textarea maxLength={4000} disabled={waiting} value={draft} onChange={e=>T(e.target.value)} onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();send()}}} placeholder="Напишите сообщение…"/><div className="flex items-center gap-3"><label title="Прикрепить скриншот"><Paperclip/><input className="hidden" type="file" accept="image/png,image/jpeg" disabled={waiting} onChange={e=>{const f=e.target.files?.[0];if(!f)return;e.target.value='';if(f.size>2000000){E('Максимальный размер — 2 МБ');return}const reader=new FileReader();reader.onload=()=>{I(String(reader.result));E('')};reader.readAsDataURL(f)}}/></label><p>{chosen||ai}</p><button className="primary ml-auto" aria-label="Отправить" title="Отправить" disabled={waiting||!draft.trim()||!s.ai[1]} onClick={send}><ArrowUp/></button></div></div>
 <p className="text-center">{local?'Сообщения обрабатываются на этом компьютере.':'Текст и снимки отправляются в Z.ai.'} Чат хранится до обновления страницы.</p></section>}
 {page===4&&<><section className="settings"><h2>Сервисы</h2>{[['Модель',ai+' '+s.ai[1]],['Хранилище',s.database],['Карты, Telegram и ВКонтакте','Поиск и импорт по трём источникам']].map(([k,v])=><div key={k}>{k}<p>{v}</p></div>)}<h2>Как работает поиск</h2><p>Карты и ВКонтакте используют открытые страницы. Telegram использует API и открытые страницы. Архив служит для исключения повторов. Каждая площадка ищет самостоятельно. Telegram требует локального подключения аккаунта. Скрытые контакты не извлекаются. Для Z.ai нужен ZAI_API_KEY. Нейросеть оценивает только краткий набор признаков, без телефонов и названий. В Картах и ВК доступные фото и снимки страниц отправляются в Z.ai автоматически. Telegram обрабатывается локально. Прошлые поиски доступны в истории.</p>{sessionStorage.code&&<button className="bordered" onClick={()=>{sessionStorage.removeItem('code');location.reload()}}>Выйти</button>}<h2>Оформление</h2><button className="bordered" onClick={()=>theme(!dark)}>{dark?'Светлая':'Тёмная'} тема</button></section><ResetBase busy={busy||!!active}/></>}
 <footer>Данные © <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap contributors · ODbL</a></footer>
 </>} </main></div>
 {detail&&<div className="veil" onClick={()=>show(undefined)}><section className="drawer" onClick={e=>e.stopPropagation()}><button className="ml-auto" onClick={()=>show(undefined)}><X/></button><h1>{detail.name}</h1><p>{detail.city} {detail.address}</p>{detail.evidence&&<><h2>Основание</h2><p>{detail.evidence}</p></>}<h2>{detail.action||'Проверить вручную'}</h2>{detail.reasons?.map(t=><p key={t}>• {t}</p>)}{detail.profiles?.map(u=><a href={u} key={u} target="_blank" rel="noreferrer">{u}<ArrowUpRight/></a>)}<h2>Сайт в каталоге</h2>{detail.site?<a href={detail.site} target="_blank" rel="noreferrer">{detail.site}<ArrowUpRight/></a>:<p>Собственный сайт не подтверждён. Нужна дополнительная проверка.</p>}<h2>Источник</h2>{detail.links.map(l=><a key={l} href={l} target="_blank" rel="noreferrer">{detail.source}<ArrowUpRight/></a>)}<button className="primary" disabled={waiting} onClick={()=>{T('Компания «'+detail.name+'», '+detail.city+'. '+(detail.site?'В каталоге указан сайт '+detail.site:'В каталоге нет ссылки на сайт')+'. Данные для проверки: '+(detail.reasons||[]).join(', ')+'. Раздели факты и предположения. Предложи один конкретный вопрос для проверки спроса. Не приписывай компании бюджет или интерес к покупке.');nav(3)}}><Sparkles/>Обсудить в чате</button>
 <form className="feedback" onSubmit={saveReview}>
 <h2>Моя проверка</h2>
 <label>Ссылка на профиль<input type="url" placeholder="https://t.me/…" name="profile" defaultValue={detail.feedback?.profile||''}/></label>
 <label>Последняя публикация<input type="date" name="posted" defaultValue={detail.feedback?.posted||''}/></label>
 <label>Подтверждённый сайт<input type="url" placeholder="https://…" name="site" defaultValue={detail.feedback?.site||''}/></label>
 <label><input type="checkbox" name="portfolio" defaultChecked={detail.feedback?.portfolio}/> Есть примеры выполненных работ</label>
 <label><input type="checkbox" name="paused" defaultChecked={detail.feedback?.paused}/> Исключить из новых поисков</label>
 <button className="bordered">Сохранить проверку</button>
 </form></section></div>}
 </div>
}
createRoot(document.getElementById('root')!).render(<App/>)
