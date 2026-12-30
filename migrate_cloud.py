"""Run locally only. No secret in CLI arguments, Git, Docker or stdout."""
from getpass import getpass
import json
from pathlib import Path
import sqlite3
import storage

ROOT=Path(__file__).resolve().parent

def migrate(url,root=ROOT):
    counts={}
    local=sqlite3.connect((root/'leads.sqlite').as_uri()+'?mode=ro',uri=True)
    try:
        with storage.connection(url) as sql:
            storage.init(sql,True)
            names={t for t, in local.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            for t in storage.TABLES:
                if t not in names:
                    continue
                count=0
                for row in local.execute('SELECT * FROM '+t):
                    if t=='lf_runs' and row[2]=='Поиск':
                        raise ValueError('Wait until all local searches finish')
                    fields=','.join('?' for _ in row)
                    count+=sql(f'INSERT INTO {t} VALUES ({fields}) ON CONFLICT DO NOTHING',row).rowcount
                counts[t]=count
            file=root/'data'/'contacts.json'
            if file.exists():
                for x in json.loads(file.read_text('utf8')):
                    counts['contacts']=counts.get('contacts',0)+sql(
                        'INSERT INTO lf_calls VALUES (?,?) ON CONFLICT DO NOTHING',
                        (x['links'][0],json.dumps(x,ensure_ascii=False))).rowcount
            file=root/'data'/'review.json'
            if file.exists():
                content=file.read_text('utf8')
                json.loads(content)
                counts['review']=sql("INSERT INTO lf_documents VALUES ('review',?) ON CONFLICT DO NOTHING",(content,)).rowcount
    finally:
        local.close()
    return counts

if __name__=='__main__':
    url=getpass('Вставьте URI Session pooler Supabase (ввод скрыт) и нажмите Enter: ').strip()
    if not url.startswith(('postgresql://','postgres://')):
        raise SystemExit('Ожидается URI PostgreSQL')
    try:
        print('Добавлено записей',migrate(url))
    except Exception as exc:
        raise SystemExit('Перенос не завершён. Проверьте адрес, пароль, доступ к БД и завершение поисков. '+type(exc).__name__) from None
