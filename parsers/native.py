"""Independent, source-specific keyword discovery."""
import asyncio
import os
from pathlib import Path
import sys
from urllib.parse import urlencode,urlparse
from .index import Unavailable
from . import vk,telegram

SESSION=Path('data/leadfinder-telegram.session')

def browser(pw):
    return pw.chromium.launch(headless=True,channel='chrome' if sys.platform=='win32' else None,
        executable_path='/usr/bin/chromium' if sys.platform=='linux' else None,
        args=['--disable-dev-shm-usage','--disable-background-networking'])

def vk_search(query):
    from playwright.sync_api import sync_playwright,Error
    try:
        with sync_playwright() as pw:
            b=browser(pw)
            page=b.new_page(locale='ru-RU',service_workers='block')
            def route(r):
                host=urlparse(r.request.url).hostname or ''
                if r.request.resource_type not in ('image','media','font') and any(host==d or host.endswith('.'+d) for d in ('vk.ru','vk.com','vkuser.net','userapi.com','vk-cdn.net','vk-portal.net','vkuseraudio.net','vkuserphoto.ru')):
                    r.continue_()
                else:
                    r.abort()
            page.route('**/*',route)
            response=page.goto('https://vk.ru/search/communities?'+urlencode({'q':query}),wait_until='domcontentloaded',timeout=25000)
            if not response or response.status in (403,429):
                raise Unavailable('ВКонтакте ограничил доступ к поиску.',900)
            try:
                page.wait_for_function("""() => document.querySelectorAll('a[href^="/"]').length>15 || /Войдите, чтобы|Ничего не найдено|Проверка безопасности/i.test(document.body.innerText)""",timeout=12000)
            except Error:
                pass
            body=page.locator('body').inner_text(timeout=3000)
            if 'Проверка безопасности' in body or 'captcha' in page.url:
                raise Unavailable('ВКонтакте запросил проверку доступа.',900)
            links=page.locator('a[href]').evaluate_all("""els=>els.map(a=>[a.href,a.innerText.trim(),(a.parentElement.parentElement.parentElement.innerText||'').slice(0,240)])""")
            b.close()
    except Error:
        raise Unavailable('Не удалось загрузить поиск ВК в браузере.',60) from None
    results={}
    for href,name,summary in links:
        url=vk.canonical(href)
        if url and name and name!='Перейти' and url.split('/')[-1] not in ('games','verify','services','friends','feed','groups','login','join','about','help','support','legal','apps','settings','terms','privacy','search','restore','music','clips','download','mail','im','audio','market','mobile','blog','ads','dev','jobs'):
            results.setdefault(url,(url,name[:110],summary))
    if not results and 'Ничего не найдено' not in body:
        raise Unavailable('ВК не показал публичные результаты. Возможна необходимость входа.',120)
    return list(results.values())[:40]

def tg_config():
    return os.getenv('TG_API_ID','').strip(),os.getenv('TG_API_HASH','').strip()

async def _tg_once(api,secret,query,group):
    from telethon import TelegramClient,functions
    client=TelegramClient(str(SESSION),int(api),secret,timeout=8,connection_retries=0,request_retries=0,flood_sleep_threshold=0,receive_updates=False)
    try:
        await client.connect()
        # Let the API distinguish an expired session from a temporary network failure.
        await client(functions.updates.GetStateRequest())
        if group:
            from telethon.tl.types import Channel
            handle=group.rsplit('/',1)[-1]
            entity=await client.get_entity(handle)
            if not (isinstance(entity,Channel) and entity.megagroup and
                    (entity.username or '').lower()==handle and not entity.restricted):
                return []
            # Only public messages. No join, participant list, or sender lookup.
            messages=await client.get_messages(entity,limit=35)
            return [(group+'/'+str(m.id),m.message,m.date.date().isoformat())
                    for m in messages if m.message and not m.fwd_from and not m.via_bot_id]
        found=await client(functions.contacts.SearchRequest(q=query,limit=40))
        public={getattr(peer,'channel_id',None) for peer in found.results}
        return [('https://t.me/'+g.username.lower(),g.title,'') for g in found.chats if g.id in public
                if getattr(g,'username',None) and not getattr(g,'restricted',False)]
    finally:
        await client.disconnect()


async def tg_search(query, *, group=None, on_retry=None):
    api,secret=tg_config()
    if not api.isdigit() or not secret or not SESSION.exists():
        raise Unavailable('Для поиска Telegram подключите отдельный аккаунт через ConnectTelegram.cmd. Другие источники не используются.')
    from telethon import errors
    # Only read operations are retried. Close the old client before opening a new one.
    for attempt,delay in enumerate((0,1,3),start=1):
        if delay:
            if on_retry:
                on_retry(attempt)
            await asyncio.sleep(delay)
        try:
            async with asyncio.timeout(18):
                return await _tg_once(api,secret,query,group)
        except (errors.ChannelPrivateError,errors.UsernameNotOccupiedError):
            if group:
                return []
            raise Unavailable('Telegram не дал доступ к поиску.',60) from None
        except errors.FloodWaitError as exc:
            raise Unavailable(f'Telegram ограничил частоту запросов. Пауза {max(60,exc.seconds)} с.',max(60,exc.seconds)) from None
        except (errors.UnauthorizedError,errors.AuthKeyDuplicatedError):
            raise Unavailable('Сессия Telegram недействительна. Повторите вход через ConnectTelegram.cmd.') from None
        except (ConnectionError,TimeoutError,OSError) as exc:
            if attempt==3:
                raise Unavailable('Telegram не ответил после 3 попыток. Проверьте подключение к интернету и VPN. Можно сразу повторить поиск. ('+type(exc).__name__+')') from None
        except (ValueError,errors.RPCError,RuntimeError) as exc:
            raise Unavailable('Ошибка запроса Telegram · '+type(exc).__name__) from None

def search(service,query,*,on_retry=None):
    if service is telegram:
        return asyncio.run(tg_search(query,on_retry=on_retry))
    if service is vk:
        return vk_search(query)
    raise Unavailable('Неизвестный источник')
