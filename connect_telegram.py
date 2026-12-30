"""Interactive setup only. Never run from a web request."""
from getpass import getpass
import asyncio
from dotenv import load_dotenv,set_key
from telethon import TelegramClient
from parsers.native import SESSION,tg_config

async def main():
    load_dotenv()
    api,secret=tg_config()
    print('Для отдельного аккаунта откройте https://my.telegram.org → API development tools.')
    if not api or not secret:
        api=input('API ID: ').strip()
        secret=getpass('API hash (ввод скрыт): ').strip()
    SESSION.parent.mkdir(exist_ok=True)
    async with TelegramClient(str(SESSION),int(api),secret,receive_updates=False) as client:
        if await client.is_user_authorized():
            set_key('.env','TG_API_ID',api)
            set_key('.env','TG_API_HASH',secret)
            print('Telegram подключён. Перезапустите LeadFinder. Не передавайте .env и файл сессии.')
if __name__=='__main__':
    asyncio.run(main())
