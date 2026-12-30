import {useEffect,useState} from 'react'
import {Phone,Download,Search,Check} from 'lucide-react'
export type Row={discussion?:boolean;link_only?:boolean;evidence_post?:string;contact?:string;phone_hidden?:boolean;contact_state?:string;name:string;phone:string;links:string[];sources:string[];group:string;site:string;possible:string;status:string;signals:string[];niche:string;city:string;stamp:string;manual?:boolean;origin?:string;inn?:string;okved?:string;ai_bonus?:number;ai_model?:string;visual?:{labels:string[];model:string};qualified?:boolean}
type Data={branches:Record<string,string>;catalog:Record<string,Record<string,string[]>>;ai:boolean;done:string[];rows:Row[];sources:Record<string,string>;enabled:boolean;matches?:string[]}
const tabs=['Все','К звонку','Слабый сайт','Сверить','Только ссылка','Из групп','С сайтом','Уже в базе','Обработано']
const find=(query:string)=>'https://yandex.ru/search/?text='+encodeURIComponent(query)
export type Params={cursor?:number;visual_auto?:boolean;min_reviews:number;okved:string;only_phone:boolean;ai:boolean;niche:string;city:string;source:string;limit:number;site:string;audit:boolean;page:number}
type Result=Partial<Params>&{trace?:Trace;stage?:string;attempts?:number;id:string;status:string;contacts:Row[];notes?:string[];error?:string}
type Trace={nextCursor?:number;plan?:number;finish?:string;weak?:number;messages?:number;groups?:number;requests?:number;links_only?:number;suitable?:number;numbers?:number;managers?:number;unread?:number;unreachable?:number;from_posts?:number;linked?:number;skipped?:number;prior?:number;native?:boolean;irrelevant?:number;mode?:'social'|'maps'|'index'|'rusprofile';directory?:{city:number;excluded:number;narrow:number};details?:number;nextPage?:number;masked?:number;code?:string;more?:boolean;repeated?:number;queries:string[];audits:string[];pages:number;scanned:number;indexed:number;access?:string;fresh?:number;saved:number;city:number;niche:number;available?:number;unique?:number;eligible:number;phone:number;criteria:number;sites:number;matched?:number;shown?:number;reason?:string;ai?:string}
function SearchReport({run:r}:{run:Result}){
 const t=r.trace, live=r.status==='Поиск'
 const [secs,tick]=useState(0)
 useEffect(()=>{
  if(!live)return
  const timer=setInterval(()=>tick(v=>v+1),1000)
  return ()=>clearInterval(timer)
 },[live])
 if(!t&&!live)return <section className="searchTrace"><strong>Ход поиска · {r.source} · {r.status}</strong>
 {r.notes?.some(n=>n.includes('Нет ключа SerpApi'))&&<p className="traceNotice">В этом поиске приложение не получало новые ссылки из интернета.</p>}
 {r.notes?.map((n,i)=><p key={i}>{n}</p>)}{!r.notes?.length&&<p>Для этого поиска подробности не сохранены.</p>}</section>
 const counters=[
  [t?.mode==='social'?(t.native?'Результатов поиска':'Карточек Карт'):t?.mode==='maps'||t?.mode==='rusprofile'?'Карточек в HTML':'Ссылок из интернета',t?.scanned],[t?.mode?'Уже в базе':'В базе по площадке',t?.mode?t.repeated??t.prior:t?.available===undefined?undefined:t.saved],
  [live&&t?.native?'По фильтрам':'Прошли отбор',t?.matched??(t?.native?t.suitable??t.indexed:undefined)],['В выдаче',t?.shown]
 ] as const
 return <section className="searchTrace">
  <div className="traceHead"><strong>Ход поиска · {r.source}</strong><span>{r.niche} · {r.city}</span></div>
  <div className="traceState" role="status">{live?<><span className="traceDot"/>{r.stage||'В очереди'} · {secs} с на экране</>:r.status==='Готово'?(t?.reason||'Поиск завершён'):r.status}</div>
  {t?.access&&<p className="traceNotice">{t.access}</p>}
  <div className="traceStats">{counters.map(([k,v])=><div key={k}><b>{v??'—'}</b>{k}</div>)}</div>
  {t&&<ol>
   {!!t.pages&&<li>{t.mode==='social'?(t.native?r.source:'Исторический поиск через Карты'):t.mode==='maps'?'Яндекс Карты · HTML':t.mode==='rusprofile'?'Rusprofile · HTML':'Поисковый индекс'} · {t.native?'запросов':'страниц'} {t.pages} · подходящих карточек {t.indexed} {t.fresh!==undefined&&'· новых '+t.fresh}</li>}
   {t.plan!==undefined&&<><li>В плане {t.plan} формулировок · уникальных ссылок {t.linked||0} · проверено страниц {t.details||0} · вне города или ниши {t.irrelevant||0} · мало признаков бизнеса {t.weak||0}</li>
   <li>Только ссылка {t.links_only||0} · групп {t.groups||0} · прочитано публикаций {t.messages||0} · совпадений в группах {t.requests||0}</li>
   {t.finish&&<li>{t.finish}{t.more?' · можно продолжить поиск':''}</li>}</>}
   {t.mode==='social'&&t.plan===undefined&&<li>Ссылок на {r.source} · {t.linked||0} · проверено страниц {t.details||0} · вне города или ниши {t.irrelevant||0} · без открытого сообщества или связи {t.skipped||0}</li>}
   {t.numbers!==undefined&&<li>С телефоном {t.numbers} · можно написать {t.managers} · контакт из поста {t.from_posts}{t.plan===undefined&&' · нет контакта '+t.unreachable} · не удалось открыть {t.unread}</li>}
   {t.directory&&<li>ОКВЭД {t.code} · город совпал у {t.directory.city} · исключено по статусу {t.directory.excluded} · вне подниши {t.directory.narrow} · открыто карточек {t.details} · скрытых сайтов {t.masked||0}</li>}
   {t.available!==undefined&&<li>В базе по этой площадке {t.saved} → город совпал у {t.city} → ниша у {t.niche} → доступны {t.available}.{!!r.page&&' На следующих страницах ищем только в индексе.'}</li>}
   {t.unique!==undefined&&<li>После объединения дублей {t.unique} → осталось {t.eligible} после исключения известных и обработанных
    {r.only_phone&&' → с телефоном '+t.phone}{!!r.min_reviews&&' → с нужным количеством отзывов '+t.criteria}{!!r.okved&&' → с нужным ОКВЭД '+t.criteria}.</li>}
   {t.criteria>0&&<li>Сайт указан у {t.sites}, не подтверждён у {t.criteria-t.sites}. Фильтр сайта исключил {t.criteria-(t.matched??t.criteria)}.</li>}
   {t.queries.length>0&&<li><details><summary>Запросы и проверка ссылок · {t.queries.length}</summary>{t.queries.map((q,i)=><p key={i}>{q}</p>)}</details></li>}
   {t.audits.map((a,i)=><li key={i}>{a}</li>)}
   {t.shown!==undefined&&!!t.matched&&!t.audits.length&&<li>{!r.audit?'Проверка содержимого сайтов выключена.':'Нет подтверждённых ссылок для проверки страниц.'}</li>}
   {t.ai&&<li>{t.ai}</li>}
   {t.shown!==undefined&&t.matched!==undefined&&t.matched>t.shown&&<li>Лимит выдачи · показано {t.shown} из {t.matched}.</li>}
  </ol>}
 </section>
}
type Props={api:(path:string,body?:unknown)=>Promise<any>;niches:string[];cities:string[];run?:Result;busy:boolean;start:(q:Params)=>Promise<void>;stop?:()=>void;reset:()=>void;errorText:string}
export default function Calls({api,niches,cities,run,busy,start,stop,reset,errorText}:Props){
 const [data,set]=useState<Data>(),[err,error]=useState('')
 const sources=['Яндекс Карты','Telegram','ВКонтакте']
 const [source,S]=useState(sources.find(s=>s===run?.source)||sources[0])
 const [niche,N]=useState(run?.niche||'Мебель на заказ'),[city,C]=useState(run?.city||'Санкт-Петербург')
 const [section,choose]=useState('Мебель')
 const [message,notify]=useState(''),[loading,load]=useState('')
 const [custom,customize]=useState(false),[archive,showArchive]=useState(false)
 const catalog=data?.catalog||{}
 const options=catalog[section]||{}
 const [onlyPhone,phones]=useState(false)
 const [minimum,minimumSet]=useState(run?.min_reviews||0),[requirePhone,needPhone]=useState(!!run?.only_phone)
 const viewing=!!run&&!archive
 const [limit,L]=useState(run?.limit||20),[site,A]=useState(run?.site||'all')
 const [tab,T]=useState('Все'),[filter,F]=useState('')
 const [done,D]=useState<string[]>(()=>JSON.parse(localStorage.lfCallsDone||'[]'))
 useEffect(()=>{api('calls').then((v:Data)=>{
  set(v)
  const category=Object.keys(v.catalog).find(k=>k===niche||Object.hasOwn(v.catalog[k],niche))
  if(category)choose(category)
  else customize(true)
  const legacy:string[]=JSON.parse(localStorage.lfCallsDone||'[]')
  D([...new Set([...v.done,...legacy])])
  if(legacy.length)void (async()=>{
   for(const id of legacy)if(!v.done.includes(id))await api('done',{id,done:true})
   localStorage.removeItem('lfCallsDone')
  })().catch(()=>error('Не удалось перенести старые отметки'))
 }).catch(e=>error(e.message))},[])
 const id=(x:Row)=>x.phone||x.links[0]
 const category=(x:Row)=>done.includes(id(x))?'Обработано':x.group
 async function mark(x:Row){
  const next=done.includes(id(x))?done.filter(k=>k!==id(x)):[...done,id(x)]
  try{await api('done',{id:id(x),done:next.includes(id(x))});D(next)}catch(e){error((e as Error).message)}
 }
 function search(page=0,cursor?:number){
  error('')
  start({cursor,visual_auto:source!==sources[1],min_reviews:source===sources[0]?minimum:0,okved:'',only_phone:requirePhone,niche:niche.trim(),city:city.trim(),source,limit,site,audit:true,ai:source!==sources[1],page})
 }
 async function ingest(file:File){
  error('');notify('');load('Импорт')
  try{
   if(file.size>1900000)throw Error('Разделите файл на части до 1,9 МБ')
   const result=await api('import',{source,content:await file.text()})
   set(await api('calls'));showArchive(true);T('Все');F('')
   notify('Обработано '+result.imported+' · пропущено '+result.rejected+' · дублей '+result.duplicates)
  }catch(e){error((e as Error).message)}finally{load('')}
 }
 function sample(){
  const header='Название;Ссылка;Город;Ниша;Телефон;Сайт;Сайт проверен;Статус;Описание;Последняя активность;'+'Фото;Отзывы;Рейтинг'
  const a=document.createElement('a')
  a.href=URL.createObjectURL(new Blob(['\ufeff'+header+'\r\n'],{type:'text/csv;charset=utf-8'}))
  a.download=source+'.csv';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000)
 }
 const rows=(viewing?run!.contacts:(data?.rows||[]).filter(x=>x.sources.includes(source))).filter(x=>(!onlyPhone||!!x.phone)&&[x.name,x.phone,x.niche,x.city,x.inn].join(' ').toLowerCase().includes(filter.trim().toLowerCase()))
 const visible=rows.filter(x=>tab==='Все'||category(x)===tab)
 async function save(fmt:string){
  try{
   const a=document.createElement('a')
   a.href=URL.createObjectURL(await api('export-calls/'+fmt+(viewing?'?batch='+run!.id:''),visible.map(x=>x.links[0])))
   a.download='Контакты — '+tab+'.'+fmt;a.click();setTimeout(()=>URL.revokeObjectURL(a.href),2000)
  }catch(e){error((e as Error).message)}
 }
 const pending=run?.status==='Поиск'
 const blocked=busy||!!loading

 const query=encodeURIComponent(niche+' '+city)
 return <div className="calls">
 <h1>Поиск</h1>
 <p>Выберите площадку, направление и город. Компании с контактами и признаками активности будут выше.</p>
 <section>
 <div className="platforms">{sources.map((v,i)=><button type="button" disabled={blocked} aria-pressed={source===v} key={v} onClick={()=>{if(source!==v){S(v);showArchive(true);T('Все');F('');notify('');error('')}}}><strong>{v}</strong><small>{['Отзывы и фото','Каналы и публикации','Сообщества и контакты'][i]}</small></button>)}</div>
 <form className="finder" onSubmit={e=>{e.preventDefault();if(!blocked)search()}}>
 <label>Направление<select className="field" disabled={blocked} value={section} onChange={e=>{choose(e.target.value);N(e.target.value);customize(false)}}>{Object.keys(catalog).map(k=><option key={k}>{k}</option>)}</select></label>
 <label>Подниша<select className="field" disabled={blocked} value={custom?'custom':niche} onChange={e=>{customize(e.target.value==='custom');N(e.target.value==='custom'?'':e.target.value)}}><option value={section}>Все подниши</option>{Object.keys(options).map(k=><option key={k}>{k}</option>)}<option value="custom">Свой запрос…</option></select></label>
 <label>Город<input required minLength={2} maxLength={60} disabled={blocked} className="field" list="cc" value={city} onChange={e=>C(e.target.value)}/></label>
 <datalist id="cc">{cities.map(c=><option key={c}>{c}</option>)}</datalist>
 <label>Сайт<select disabled={blocked} className="field" value={site} onChange={e=>A(e.target.value)}><option value="all">Любой</option><option value="no">Не указан</option><option value="yes">Указан</option></select></label>
 <label>Лимит<input required type="number" min={1} max={100} className="field" disabled={blocked} value={limit||''} onChange={e=>L(+e.target.value)}/></label>
 <button className="primary" disabled={blocked}><Search size={18}/>{busy?'Ищем…':'Найти'}</button>
 {custom&&<label className="customtopic">Свой запрос<input className="field" required minLength={2} maxLength={65} disabled={blocked} placeholder="Например, лестницы из дерева" value={niche} onChange={e=>N(e.target.value)}/></label>}
 </form>
 <div className="calllinks">
 <label><input type="checkbox" checked={requirePhone} disabled={blocked} onChange={e=>needPhone(e.target.checked)}/> Требовать телефон</label>
 {source===sources[0]?<label>Отзывов от <input className="criterion" type="number" min={0} max={1000000} disabled={blocked} value={minimum||''} placeholder="0" onChange={e=>minimumSet(Math.max(0,Math.floor(+e.target.value)))}/></label>:null}
 {source===sources[0]&&<a href={'https://yandex.ru/maps/?text='+query} target="_blank" rel="noreferrer">Открыть поиск на Картах ↗</a>}
 {source===sources[2]&&<a href={'https://vk.ru/search/communities?q='+query} target="_blank" rel="noreferrer">Открыть поиск ВК ↗</a>}
 </div>
 {source!==sources[0]&&<p>До 12 запросов и 80 страниц за запуск. Ищем также в открытых группах. Карточки без прямой связи попадают в «Только ссылка», сообщения — в «Из групп». При требовании телефона обе категории исключаются.</p>}
 {source===sources[1]?<p>Ищем в Telegram по нише и городу. Проверяем описание и до 20 открытых публикаций на канал, затем до 5 сайтов. Данные в Z.ai не передаём.</p>:<p>{source===sources[0]?'Ищем в Яндекс Картах.':'Ищем непосредственно в сообществах ВКонтакте.'} Только новые компании. Автоматически проверяем до 5 сайтов, отправляем в Z.ai доступные снимки, до 3 фото и данные до 10 компаний.</p>}
 {source!==sources[1]&&data&&!data.ai&&<p role="alert">Z.ai не подключён. Доступна только проверка по правилам.</p>}
 <details><summary>Импортировать данные · {source}</summary>
 <p>Только разрешённые данные. Обязательны название, ссылка на карточку, город и ниша. Дата активности — ГГГГ-ММ-ДД. «Сайт проверен» — «да» при ручной проверке. До 1 500 строк.</p>
 <div className="calllinks"><button className="bordered" onClick={sample}>Скачать шаблон CSV</button>
 <label className="bordered filepick">Загрузить в архив · CSV, JSON или HTML с JSON-LD<input hidden type="file" disabled={blocked} accept=".csv,.json,.html,.htm,.tsv" onChange={e=>{const file=e.target.files?.[0];if(file)ingest(file);e.target.value=''}}/></label></div>
 </details>
 {message&&<p role="status">{message}</p>}
 </section>
  {(err||errorText)&&<p role="alert">{err||errorText}</p>}
 {viewing&&run&&<SearchReport run={run}/>}
 {stop&&<button className="bordered" onClick={stop}>Остановить поиск</button>}
 <div className="callbar"><h2>{viewing?'Результаты · '+rows.length:'Архив · '+source}</h2>
 {run&&!busy&&<button className="bordered" onClick={()=>{if(archive)S(sources.find(s=>s===run.source)||sources[0]);showArchive(!archive);T('Все');F('')}}>{viewing?'Сохранённые':'Вернуться к выдаче'}</button>}
 <label><input type="checkbox" checked={onlyPhone} onChange={e=>phones(e.target.checked)}/> Только с телефоном</label>
 {viewing&&run&&run.trace?.more&&run.source!=='OpenStreetMap'&&(run.trace.nextCursor!==undefined||(run.page||0)<9)&&!busy&&run.niche===niche&&run.city===city&&run.source===source&&<button className="bordered" onClick={()=>run.trace?.nextCursor!==undefined?search(0,run.trace.nextCursor):search(run.trace?.nextPage??((run.page||0)+1))}>Продолжить поиск</button>}
 <input className="field" placeholder="Название, город, телефон" value={filter} onChange={e=>F(e.target.value)}/>
 {['pdf','xlsx','csv'].map(fmt=><button className="bordered" disabled={!visible.length} key={fmt} onClick={()=>save(fmt)}><Download size={15}/>{fmt.toUpperCase()}</button>)}</div>
 {viewing&&run&&<p>{run.niche} · {run.city} · {run.source??'OpenStreetMap'}{!run.source&&run.source!==undefined?'Все источники':''} · {run.status}</p>}

 {viewing&&run?.error&&<p role="alert">{run.error}</p>}
 <div className="calltabs">{tabs.filter(v=>!(viewing&&run?.trace?.native&&v==='Уже в базе')&&(!['Только ссылка','Из групп'].includes(v)||source!==sources[0])).map(v=><button className={v===tab?'subtle':'bordered'} key={v} onClick={()=>T(v)}>{v} · {v==='Все'?rows.length:rows.filter(x=>category(x)===v).length}</button>)}</div>
 <section>{visible.map(x=><div className="callrow" key={x.links[0]}>
 <div><strong>{x.name}</strong><p>{x.city} · {x.niche}</p>
 <div className="calllinks">{x.links.map((u,i)=><a key={u} href={u} target="_blank" rel="noreferrer">{x.discussion?'Открыть сообщение':x.contact===u?'Написать':x.sources[i]} ↗</a>)}{x.evidence_post&&/^https:\/\/(?:t\.me\/\w+\/\d+|vk\.com\/wall-\d+_\d+)$/.test(x.evidence_post)&&<a href={x.evidence_post} target="_blank" rel="noreferrer">Пост с контактом ↗</a>}</div></div>
 {x.phone?<a href={'tel:'+x.phone}><Phone size={15}/>{x.phone.replace(/(\+7)(...)(...)(..)(..)/,'$1 $2 $3-$4-$5')}</a>:<span>{x.phone_hidden?'Номер скрыт':x.contact_state==='pending'?'Номер не проверен':'Нет открытого номера'}</span>}
 <div><a target="_blank" rel="noreferrer" href={x.site||x.possible||(['ВКонтакте','Telegram'].includes(x.sources[0])?x.links[0]:find(x.name+' '+x.city+' '+(x.inn||'')+' официальный сайт'))}>{x.status} ↗</a>
 {x.inn&&<p>ИНН {x.inn}</p>}
 {x.ai_bonus!==undefined&&<p title={x.ai_model}>Z.ai · активность {x.ai_bonus}/5</p>}
 {x.visual&&<p>{x.visual.labels.join(' · ')}</p>}

 {x.signals.length>5?<details><summary>{x.signals.slice(0,3).join(' · ')}</summary><p>{x.signals.slice(3).join(' · ')}</p></details>:<p>{x.signals.join(' · ')||'Активность не подтверждена'}</p>}
 <p>{x.manual?'Ручная подборка':x.origin|| (x.sources.includes('OpenStreetMap')?'OpenStreetMap':'Индекс')} · {x.stamp}</p></div>
 <button className="bordered" onClick={()=>mark(x)}><Check size={15}/>{category(x)==='Обработано'?'Вернуть':'Готово'}</button>
 </div>)}
 {!visible.length&&<p className="p-6">{pending?(run?.stage||'Идёт поиск компаний…')+(run?.attempts?' · Проверено сайтов '+run.attempts:''):viewing&&run&&!run.contacts.length?(run.trace?.reason?'Причина указана в разделе «Ход поиска».':'Нет результатов по этому запросу.'):'Нет контактов в этой группе. Проверьте другие вкладки и фильтры.'}</p>}</section>
 <p>Дата означает день сбора. Фото, цены и отзывы не гарантируют, что компания работает сегодня. Отметки «Готово» сохраняются в базе.</p>
 {visible.some(x=>x.sources.includes('OpenStreetMap'))&&<footer>Данные © <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">OpenStreetMap contributors · ODbL</a></footer>}
 </div>
}
