import unittest
from unittest.mock import patch
import httpx
from parsers import rusprofile_html as rp, index, catalog

def block(oid,city='Санкт-Петербург',status=''):
    return f'''<div class="list-element"><a href="/id/{oid}" class="list-element__title">ООО &quot;Тест&quot;</a>
    {status}<span class="list-element__text">Производство кухонной мебели</span>
    <div class="list-element__address">{city}</div>
    <div class="list-element__row-info"><span>ИНН: {oid:010}</span></div></div>'''

class Directory(unittest.TestCase):
    def setUp(self):
        self.p=dict(niche='Кухни',city='СПб',page=0,limit=1,trace=dict(queries=[],pages=0))

    def test_codes(self):
        for sector,niches in catalog.TREE.items():
            for n in (sector,*niches):
                self.assertRegex(rp.path(rp.CODES[n],0),r'^/codes/\d{6}$')
        self.assertEqual(rp.path('31.09.2',2),'/codes/310920/3')
        with self.assertRaises(index.Unavailable):
            rp.path('../',0)

    def test_city_status(self):
        rows,s=rp.directory(block(1)+block(2,'Москва')+block(3,status='attention-text'),self.p,'31.02')
        self.assertEqual((len(rows),s['total'],s['city'],s['excluded']),(1,3,2,1))
        self.assertEqual(rows[0]['links'],['https://www.rusprofile.ru/id/1'])
        self.assertNotIn('Действующее юрлицо',rows[0]['signals'])
        self.p['niche']='Строительство бань и саун'
        self.assertFalse(rp.directory(block(1),self.p,'41.2')[0])

    def test_mask(self):
        row=rp.directory(block(1),self.p,'31.02')[0][0]
        rp.enrich(row,'0000000001 <div id="contacts-row"><div class="company-info__contact site iconer"><span data-quemask="true">***</span></div></div>')
        self.assertTrue(row['site_hidden'])
        self.assertFalse(row['site'])
        self.assertFalse(row['checked'])

    @patch('parsers.rusprofile_html.time.sleep',new=lambda _:None)
    def test_pages(self):
        html='0000000002 <div id="contacts-row"><div class="company-info__contact site iconer"><a href="https://example.org/">сайт</a></div></div>'
        with patch.object(rp,'fetch',side_effect=[block(1)+'<a href="/codes/310200/2">2</a>',block(2),html]) as fetch:
            rows=rp.discover(self.p,lambda:None,None,lambda x:x['inn']=='0000000001')
            self.assertEqual([x.args[1] for x in fetch.call_args_list],['/codes/310200','/codes/310200/2','/id/2'])
            self.assertEqual(rows[1]['site'],'https://example.org/')
            self.assertEqual(self.p['trace']['nextPage'],2)
            self.assertFalse(self.p['trace']['more'])

    def test_stop(self):
        with httpx.Client(transport=httpx.MockTransport(lambda req:httpx.Response(429))) as client:
            with self.assertRaises(index.Unavailable) as exc:
                rp.fetch(client,'/codes/310200')
            self.assertGreaterEqual(exc.exception.seconds,900)
