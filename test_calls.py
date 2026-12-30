import io, os, unittest
from unittest.mock import patch, Mock
from openpyxl import load_workbook
from fastapi import HTTPException
import calls

class CallTests(unittest.TestCase):
    def setUp(self):
        self.q=calls.Search(city='Санкт-Петербург',niche='Детейлинг',source='ВКонтакте')
        self.hit=dict(link='https://vk.com/example',title='Тест — студия детейлинга СПб',
                      snippet='Наши работы, запись +7 (999) 000-00-01')
        self.x=calls.parse(self.hit,self.q)

    def test_only_business(self):
        for changed in [dict(link='https://vk.com.example.org/test'),dict(link='https://vk.com/id12345'),
                        dict(snippet='Закрыто навсегда'),dict(snippet='Permanently closed'),
                        dict(title='Тест — студия детейлинга Москва')]:
            self.assertIsNone(calls.parse(dict(self.hit,**changed),self.q))
        self.assertEqual(calls.phone('ИНН 0000000000 ОГРН 0000000000000'),'')
        self.assertEqual(calls.phone('+79990000001 +79990000002'),'')
        self.assertEqual(calls.group(self.x),'Сверить')

    def test_group(self):
        x=dict(self.x,checked=True)
        self.assertEqual(calls.group(x),'К звонку')
        self.assertEqual(calls.group(dict(x,possible='https://example.org')),'Сверить')
        self.assertEqual(calls.group(dict(x,signals=['Фото'])),'Сверить')
        self.assertEqual(calls.group(dict(x,site='https://example.org')),'С сайтом')
        merged=calls.merge([x,dict(x,links=['https://t.me/example'])])
        self.assertEqual(len(merged),1)
        self.assertEqual(len(merged[0]['links']),2)

    @patch.dict(os.environ,{'SERPAPI_KEY':'test'})
    def test_quota(self):
        for price,left in [(1,10),(0,1)]:
            client=Mock()
            client.get.return_value.status_code=200
            client.get.return_value.json.return_value=dict(plan_name='Free',plan_monthly_price=price,plan_searches_left=left)
            with self.assertRaises(HTTPException):
                calls.discover(self.q,client,[])
            self.assertEqual(client.get.call_count,1)

    @patch.dict(os.environ,{'SERPAPI_KEY':'test'})
    def test_site_lookup(self):
        client=Mock()
        client.get.return_value.status_code=200
        client.get.return_value.json.side_effect=[
            dict(plan_name='Free',plan_monthly_price=0,plan_searches_left=2),
            dict(organic_results=[self.hit]),
            dict(organic_results=[dict(self.hit,link='https://example.org',title='Тест — Контакты')])]
        rows=calls.discover(self.q,client,[])
        self.assertEqual(rows[0]['site'],'https://example.org')
        self.assertEqual(client.get.call_count,3)

    def test_downloads(self):
        rows=[calls.decorate(dict(self.x,name='=1+1'))]
        book=load_workbook(io.BytesIO(calls.export(rows,'xlsx').body))
        self.assertEqual(book.active['A2'].data_type,'s')
        self.assertEqual(book.active['B2'].hyperlink.target,'tel:+79990000001')
        self.assertIn(b"'=1+1",calls.export(rows,'csv').body)
        self.assertIn(b'tel:+79990000001',calls.export(rows,'pdf').body)

    def test_combined_contacts(self):
        saved=calls.decorate(dict(self.x,checked=True))
        self.assertEqual(calls.saved_matches([saved],'мебель','Санкт-Петербург',''),[])
        self.assertEqual(calls.saved_matches([saved],'детейлинг','Санкт-Петербург','ВКонтакте'),[saved])
        osm=dict(name='Тест',city=self.q.city,phone=self.x['phone'],links=['https://www.openstreetmap.org/node/1'],site='')
        run=dict(niche=self.q.niche,site='all',date='2026-12-26',limit=10,rows=[osm],extra=[saved])
        rows=calls.combine(run)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['sources'],['ВКонтакте','OpenStreetMap'])
        self.assertEqual(calls.combine(dict(run,site='yes')),[])
        self.assertEqual(calls.combine(dict(run,limit=1,extra=[]))[0]['phone'],osm['phone'])
        sheet=load_workbook(io.BytesIO(calls.export(rows,'xlsx').body)).active
        self.assertIn(osm['links'][0],[cell.value for cell in sheet[2]])
