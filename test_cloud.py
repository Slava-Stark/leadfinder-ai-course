"""Exercise the API in isolated processes, without reading local data or calling providers."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import textwrap
import unittest


class CloudTests(unittest.TestCase):
    def execute(self, folder, code, **changes):
        env=dict(os.environ, PYTHONPATH=str(Path(__file__).parent.resolve()), PYTHONUTF8='1',
                 DATABASE_URL='', RENDER='', LEADFINDER_CLOUD='', DEMO_CODE='',
                 ZAI_API_KEY='', SERPAPI_KEY='')
        env.update(changes)
        subprocess.run([sys.executable,'-c',textwrap.dedent(code)],env=env,cwd=folder,check=True,timeout=25)

    def test_cloud_fails_closed(self):
        with tempfile.TemporaryDirectory() as d:
            self.execute(d,"""
                try:
                    import app
                except RuntimeError as err:
                    assert 'DATABASE_URL' in str(err)
                else:
                    raise AssertionError('Cloud cannot fall back to SQLite')
            """,RENDER='true')

    def test_access(self):
        with tempfile.TemporaryDirectory() as d:
            self.execute(d,"""
                import app, httpx, asyncio
                async def check():
                    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app.app),base_url='http://testserver') as client:
                        assert (await client.get('/health')).status_code==200
                        for path in ('state','calls','export/pdf','progress/test'):
                            assert (await client.get('/api/'+path)).status_code==401
                        client.headers['X-Demo-Code']=app.CODE
                        assert (await client.get('/api/state')).headers['cache-control']=='no-store'
                        assert (await client.get('/api/state',headers={'sec-fetch-site':'cross-site'})).status_code==403
                        assert (await client.post('/api/done',json={'id':'item','done':True})).status_code==200
                        assert (await client.get('/api/calls')).json()['done']==['item']
                asyncio.run(check())
            """,DEMO_CODE='isolated-test')

    def test_restart_after_first_html(self):
        with tempfile.TemporaryDirectory() as d:
            self.execute(d,"""
                import app,os
                from unittest.mock import patch
                q=app.Search(niche='Мебель',city='Москва',limit=5,site='all',audit=True)
                i=app.search(q)['id']
                rows=[dict(name=str(n),city=q.city,address='',site='https://example.org/'+str(n),
                           source='OpenStreetMap',url='https://www.openstreetmap.org/node/'+str(n)) for n in (1,2)]
                def check(url):
                    if url.endswith('/2'):
                        os._exit(0)
                    return {'signals':['first']}
                with patch.object(app,'osm',return_value=(rows,2)),patch.object(app,'check',check):
                    app.worker(i,dict(q.model_dump(),rows=[]))
                raise AssertionError('Second site not reached')
            """)
            self.execute(d,"""
                import app,asyncio
                from unittest.mock import patch
                async def verify():
                    i=app.runs()[0]['id']
                    assert app.progress(i)['attempts']==1
                    with patch.object(app,'osm',side_effect=AssertionError),patch.object(app,'check',return_value={'signals':['second']}) as check:
                        async with app.lifespan(app.app):
                            for _ in range(100):
                                if app.progress(i)['status']!='Поиск':
                                    break
                                await asyncio.sleep(.05)
                        check.assert_called_once_with('https://example.org/2')
                    run=app.runs()[0]
                    assert run['status']=='Готово' and run['attempts']==2
                    assert len(run['contacts'])==2
                    assert 'first' in run['rows'][0]['signals']
                asyncio.run(verify())
            """)

    def test_stop_not_resumed(self):
        with tempfile.TemporaryDirectory() as d:
            self.execute(d,"""
                import app,asyncio
                i=app.search(app.Search(niche='Мебель',city='Москва',limit=5,site='all'))['id']
                app.stop(i)
                async def verify():
                    async with app.lifespan(app.app):
                        await asyncio.sleep(.15)
                    assert app.progress(i)['status']=='Остановлен'
                asyncio.run(verify())
            """)

class ResetTests(unittest.TestCase):
    def test_reset_isolated(self):
        with tempfile.TemporaryDirectory() as d:
            CloudTests().execute(d,"""
                import app, json, pathlib
                pathlib.Path('data').mkdir()
                pathlib.Path('data/contacts.json').write_text('[{}]')
                assert list(app.seen_rows())==[{}]
                with app.db() as sql:
                    sql("INSERT INTO lf_runs VALUES ('a','today','Поиск','{}')")
                    sql("INSERT INTO lf_done VALUES ('abc')")
                    sql("INSERT INTO lf_quota VALUES ('today',1)")
                    sql("INSERT INTO lf_documents VALUES ('maps-pause','123')")
                for word,code in [('no',422),('СБРОСИТЬ',409)]:
                    try:
                        app.reset_base(app.ResetRequest(confirmation=word))
                        assert False
                    except app.HTTPException as e:
                        assert e.status_code==code
                with app.db() as sql:
                    assert sql('SELECT count(*) FROM lf_done').fetchone()[0]==1
                    sql("UPDATE lf_runs SET status='Готово'")
                app.reset_base(app.ResetRequest(confirmation='СБРОСИТЬ'))
                assert not list(app.seen_rows()) and not app.runs() and not app.contacts()['done']
                assert pathlib.Path('data/contacts.json').exists()
                with app.db() as sql:
                    assert sql('SELECT used FROM lf_quota').fetchone()[0]==1
                    assert sql("SELECT payload FROM lf_documents WHERE id='maps-pause'").fetchone()[0]=='123'
            """)
