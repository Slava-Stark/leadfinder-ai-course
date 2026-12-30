import json
import os
import tempfile
import unittest
from unittest.mock import patch,Mock
from pathlib import Path
import calls
import storage
from parsers import maps_html, catalog, records, index, pipeline, analysis, yandex, rusprofile

@patch('parsers.maps_html.time.sleep',new=lambda _:None)
class Adapters(unittest.TestCase):
    def business(self):
        return dict(type='business',id='45',title='Тест',address='СПб',categories=[dict(name='Корпусная мебель')],
                    phones=[dict(number=self.data['phone'])],ratingData=dict(reviewCount=7),photos=dict(count=12))

    def test_html_cards(self):
        import httpx
        page=dict(stack=[dict(results=dict(items=[self.business(),dict(type='toponym')]))])
        body='<script type="application/json" class="state-view">'+json.dumps(page)+'</script>'
        with httpx.Client(transport=httpx.MockTransport(lambda req:httpx.Response(200,text=body))) as c:
            items=maps_html.fetch(c,'Мебель СПб')
        self.assertEqual(len(items),1)
        row=maps_html.parse(items[0],self.query,['мебель'])
        self.assertEqual((row['reviews'],row['photos'],row['phone']),(7,12,self.data['phone']))
        self.assertIsNone(maps_html.parse(dict(items[0],address='Москва'),self.query,['мебель']))
        with self.assertRaises(index.Unavailable):
            maps_html.items('<title>Вы не робот?</title>')

    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db=lambda:storage.connection('')
        previous=os.getcwd()
        os.chdir(tmp.name)
        self.addCleanup(os.chdir,previous)
        with self.db() as sql:
            storage.init(sql,False)
        self.query=dict(niche='Мебель',city='Санкт-Петербург',page=0,limit=20,notes=[],source=yandex.NAME,site='all',ai=False)
        self.data=dict(name='Компания Тест',city='СПб',niche='Корпусная мебель',link='https://yandex.ru/maps/org/demo/45/?foo=1',
                       phone='+79990000001',photos=35,reviews=43,checked='да',description='Примеры работ, запись на замер')
        self.card=records.record(self.data,yandex)

    def test_empty_photo_skips_model(self):
        import io,base64
        from fastapi import HTTPException
        from PIL import Image
        out=io.BytesIO()
        Image.new('RGB',(90,90),'white').save(out,'PNG')
        chat=Mock()
        with self.assertRaises(HTTPException):
            analysis.photo('data:image/png;base64,'+base64.b64encode(out.getvalue()).decode(),self.db,chat)
        chat.assert_not_called()

    def test_import(self):
        self.assertEqual(self.card['links'],['https://yandex.ru/maps/org/45/'])
        self.assertEqual(self.card['reviews'],43)
        self.assertIsNone(records.record(dict(self.data,status='Ликвидировано'),yandex))
        self.assertIsNone(records.record(self.data,rusprofile))
        self.assertIsNone(records.record(dict(self.data,link='https://yandex.ru.example.org/maps/org/45/'),yandex))
        self.assertEqual(records.read('Название;Телефон\nТест;123')[0]['Телефон'],'123')
        html='<script type="application/ld+json">'+json.dumps(self.data)+'</script>'
        self.assertEqual(records.record(records.read(html)[0],yandex),self.card)

    def test_company(self):
        d=dict(self.data,link='https://www.rusprofile.ru/id/123',inn='7800000000',okved='31.02',status='Действующая')
        x=records.record(d,rusprofile)
        self.assertEqual(x['okved'],'31.02')
        self.assertEqual(len(calls.merge([x,dict(x,phone='',links=['https://www.rusprofile.ru/id/987'])])),1)
        self.assertEqual(len(calls.merge([x,dict(x,inn='7700000000',links=['https://www.rusprofile.ru/id/987'])])),2)
        self.assertIsNone(records.record(dict(d,name='ИП Тест'),rusprofile))
        self.assertEqual(pipeline.prepare(dict(x,signals=['Действующее юрлицо','ОКВЭД 31.02']),rusprofile.NAME)['group'],'Сверить')

    def test_variants(self):
        self.assertTrue(catalog.match(catalog.variants('МЕБЕЛЬ НА ЗАКАЗ'),'Изготовление корпусной мебели'))
        self.assertTrue(catalog.match(catalog.variants('Логистика'),'Фулфилмент'))
        self.assertTrue(catalog.location('СПб','Санкт-Петербург'))
        self.assertFalse(catalog.location('Москва','Московская область'))

    @patch.dict(os.environ,SERPAPI_KEY='')
    @patch('parsers.maps_html.fetch')
    def test_offline(self,fetch):
        fetch.return_value=[self.business()]
        rows=[calls.decorate(self.card)]
        p=self.query
        pipeline.run(p,lambda:None,self.db,None,lambda:rows,None)
        self.assertEqual(p['trace']['repeated'],1)
        self.assertFalse(p['extra'])
        with self.db() as sql:
            sql('INSERT INTO lf_done VALUES (?)',(self.card['phone'],))
        q=dict(p,notes=[])
        q.pop('trace')
        pipeline.run(q,lambda:None,self.db,None,lambda:rows,None)
        self.assertFalse(q['extra'])

    @patch.dict(os.environ,SERPAPI_KEY='test')
    def test_backoff(self):
        c=Mock()
        c.get.return_value.status_code=429
        c.get.return_value.headers={'Retry-After':'3600'}
        with self.assertRaises(index.Unavailable) as e:
            index.discover(self.query,lambda:None,c)
        self.assertEqual(e.exception.seconds,3600)
        self.assertEqual(c.get.call_count,1)
        c.get.return_value.status_code=200
        c.get.return_value.json.return_value=dict(plan_name='Paid',plan_monthly_price=1)
        with self.assertRaises(index.Unavailable):
            index.discover(self.query,lambda:None,c)
        self.assertEqual(c.get.call_count,2)

    @patch.dict(os.environ,SERPAPI_KEY='test')
    def test_index(self):
        c=Mock()
        c.get.return_value.status_code=200
        hit={'title':'Тест, корпусная мебель, Санкт-Петербург','link':self.data['link'],'snippet':'Фото, запись +7 999 000 00 01'}
        results=[dict(organic_results=[hit])]*5+[dict(organic_results=[dict(hit,title='Тест — контакты',link='https://example.org')])]
        c.get.return_value.json.side_effect=[dict(plan_name='Free',plan_monthly_price=0,plan_searches_left=6)]+results
        rows=index.discover(self.query,lambda:None,c)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['site'],'https://example.org')
        self.assertEqual(c.get.call_count,7)

    @patch.dict(os.environ,ZAI_API_KEY='test')
    def test_batch(self):
        chat=Mock(return_value={'text':'[3]','model':'glm-4.7-flash'})
        self.card['site']='https://example.org'
        analysis.assess([self.card],self.db,chat)
        analysis.assess([self.card],self.db,chat)
        self.assertEqual(chat.call_count,1)
        self.assertNotIn(self.card['phone'],chat.call_args.args[0].messages[0].content)
        self.assertEqual(self.card['ai_bonus'],3)

    @patch.dict(os.environ,SERPAPI_KEY='')
    @patch('parsers.maps_html.fetch',return_value=[])
    def test_trace_empty(self,fetch):
        chat=Mock()
        p=dict(self.query,ai=True,niche='Строительство бань и саун')
        stages=[]
        pipeline.run(p,lambda:stages.append(p['stage']),self.db,chat,lambda:[calls.decorate(self.card)],None)
        t=p['trace']
        self.assertEqual((t['pages'],t['scanned'],t['shown']),(3,0,0))
        self.assertIn('нет совпадений',t['reason'])
        self.assertGreaterEqual(len(stages),3)
        chat.assert_not_called()

    @patch.dict(os.environ,SERPAPI_KEY='')
    @patch('parsers.maps_html.fetch')
    def test_trace_site_filter(self,fetch):
        fetch.return_value=[self.business()]
        p=dict(self.query,site='yes')
        pipeline.run(p,lambda:None,self.db,None,lambda:[],None)
        t=p['trace']
        self.assertEqual((t['criteria'],t['sites'],t['matched']),(1,0,0))
        self.assertIn('Любой',t['reason'])
