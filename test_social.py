from unittest import TestCase
from unittest.mock import patch,Mock
import httpx
import json
from parsers import social,telegram,vk,index,records

class SocialTest(TestCase):
    def test_channels(self):
        html='<div class="tgme_channel_info_description">Запись <a href="https://t.me/manager1">@manager1</a></div><div data-post="Studio1/1"><time datetime="2024-01-02T10:00"></time></div>'
        profile=telegram.read(html,'https://t.me/studio1')
        self.assertEqual(profile['contact'],'https://t.me/manager1')
        self.assertEqual(profile['last'],'2024-01-02')
        self.assertIsNone(telegram.read(html,'https://t.me/other'))
        row=dict(links=['https://t.me/studio1'],phone='',site='',signals=[])
        self.assertTrue(social.enrich(row,profile,telegram.NAME))
        self.assertTrue(row['checked'])

    def test_domain_without_scheme(self):
        row=dict(links=['https://vk.com/studio1'],phone='+79990000001',site='',signals=[])
        profile=dict(bio='',text='',links=['www.example.org'],contact='',signals=[],last='')
        social.enrich(row,profile,vk.NAME)
        self.assertEqual(row['site'],'https://www.example.org')

    def test_vk_only_related(self):
        obj=dict(id=20,screen_name='studio1',members_count=123,type='group',is_closed=0)
        self.assertIsNotNone(vk.read(json.dumps(obj,separators=(',',':')),'https://vk.com/club20'))
        self.assertIsNone(vk.read(json.dumps(obj),'https://vk.com/other'))
        self.assertIsNone(vk.read(json.dumps(dict(obj,is_closed=1)),'https://vk.com/studio1'))

    def test_urls(self):
        self.assertFalse(vk.canonical('https://vk.ru/id123'))
        self.assertEqual(vk.canonical('https://vk.ru/StUdio1/'),'https://vk.com/studio1')
        self.assertFalse(telegram.canonical('https://t.me.example.org/studio1'))

    def test_pause(self):
        with httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(429))) as client:
            with self.assertRaises(index.Unavailable):
                social.inspect(client,telegram,'https://t.me/studio1')

    @patch('parsers.social.time.sleep',return_value=None)
    def test_no_repeat(self,_sleep):
        p=dict(source='Telegram',niche='Столяр',city='Москва',trace=dict(queries=[],pages=0,scanned=0),page=0,limit=1,site='all')
        client=Mock()
        with patch.object(social.native,'search',return_value=[('https://t.me/studio1','Столяр','')]), patch('parsers.maps_html.fetch',side_effect=AssertionError):
            self.assertFalse(social.discover(p,lambda:None,client,lambda x:True))
        client.stream.assert_not_called()

    def test_image_origin(self):
        row=dict(_image='https://example.com/image.jpg')
        p=dict(trace=dict(audits=[]))
        chat=Mock()
        social.photos([row],p,lambda:None,None,chat)
        chat.assert_not_called()

    def test_native_network_isolation(self):
        for service,url in [(telegram,'https://t.me/studio1'),(vk,'https://vk.com/studio1')]:
            p=dict(source=service.NAME,niche='Столяр',city='Москва',trace=dict(queries=[],pages=0,scanned=0),page=0,limit=1,site='all')
            profile=dict(bio='Столяр Москва +79990000001',text='',signals=[],last='',links=[],contact='')
            with patch('parsers.maps_html.fetch',side_effect=AssertionError), patch.object(social.native,'search',return_value=[(url,'Столяр','Москва')]),patch.object(social,'inspect',return_value=profile):
                rows=social.discover(p,lambda:None,Mock(),lambda x:False)
            self.assertEqual(rows[0]['links'],[url])
            self.assertEqual(rows[0]['phone'],'+79990000001')

    def test_missing_telegram_credentials(self):
        with patch.object(social.native,'tg_config',return_value=('','')):
            with self.assertRaisesRegex(index.Unavailable,'ConnectTelegram'):
                social.native.search(telegram,'Москва')

    def test_post_phone_and_proof(self):
        html='<div data-post="studio1/12"><div class="tgme_widget_message_text js-message_text">Телефон +7 (999) 000–00–01</div></div>'
        profile=telegram.read(html,'https://t.me/studio1')
        self.assertEqual(profile['phone'],'+79990000001')
        self.assertEqual(profile['evidence'],'https://t.me/studio1/12')

    def test_repeated_contact(self):
        post='8 999 000 00 01'
        url='https://t.me/studio1'
        self.assertFalse(telegram.contacts('',[(post,'p1')],url))
        self.assertFalse(telegram.contacts('',[(post+' +79990000001','p1')],url))
        result=telegram.contacts('',[(post,'p1'),(post,'p2')],url)
        self.assertEqual(result['phone_post'],'p2')
        result=telegram.contacts('8 999 000 00 02, 8 999 000 00 03',[(post,'p1'),(post,'p2')],url)
        self.assertEqual(result['phone'],'+79990000002')

    def test_post_manager(self):
        result=telegram.contacts('',[('Пишите @manager1 или @studio1','p1')],'https://t.me/studio1')
        self.assertEqual(result['contact'],'https://t.me/manager1')
        self.assertEqual(result['contact_post'],'p1')

    def test_ignore_unrelated_contacts(self):
        html='<div data-post="studio1/1"><div class="tgme_widget_message_text">Реклама. Заказ @partner1</div></div><div data-post="studio1/2"><div class="tgme_widget_message_forwarded_from"></div><div class="tgme_widget_message_text">Пишите @partner2</div></div>'
        self.assertFalse(telegram.read(html,'https://t.me/studio1')['contact'])

    def test_queries(self):
        queries=telegram.queries('Мебель на заказ','Санкт-Петербург','СПб',['мебель на заказ','шкафы на заказ'])
        self.assertEqual(queries[0],'мебель спб')
        self.assertEqual(len(set(queries)),len(queries))
        self.assertIn('шкафы на заказ спб',queries)

    def test_telegram_full_selection(self):
        from parsers import pipeline
        from contextlib import contextmanager
        @contextmanager
        def db():
            yield lambda *args: []
        hits=[('https://t.me/studio'+str(i),'Мебель на заказ СПб','') for i in range(1,5)]
        html=['Для заказа +79990000001', 'Пишите @manager1', 'Телефон +79990000002']
        profiles=[telegram.read(f'<div data-post="studio{i}/1"><div class="tgme_widget_message_text">{body}</div></div>',hits[i-1][0]) for i,body in enumerate(html,1)]
        profiles[2]['links']=['https://example.org']
        for site,phone,count in [('no',True,1),('all',False,3),('yes',True,1)]:
            p=dict(source='Telegram',niche='Мебель на заказ',city='Санкт-Петербург',page=0,limit=20,site=site,only_phone=phone,notes=[],ai=True,visual_auto=True,audit=True)
            chat=Mock(side_effect=AssertionError)
            with patch('parsers.analysis.get',return_value=0), patch('parsers.social.time.sleep'), patch.object(social.native,'search',return_value=hits), patch.object(social,'inspect',side_effect=profiles) as inspect:
                pipeline.run(p,lambda:None,db,chat,lambda:[dict(links=[hits[3][0]])],lambda url:dict(_screen='test'))
            self.assertEqual(inspect.call_count,3)
            self.assertEqual(p['trace']['prior'],1)
            self.assertEqual(len(p['extra']),count)
            self.assertFalse(p['ai'] or p['visual_auto'])
            chat.assert_not_called()

    def test_deep_continues_and_keeps_link(self):
        for service,url in [(telegram,'https://t.me/studio'),(vk,'https://vk.com/studio')]:
            p=dict(source=service.NAME,niche='Мебель на заказ',city='Санкт-Петербург',
                   trace=dict(queries=[],pages=0,scanned=0),page=0,limit=1,site='no')
            def profile(bio):
                return dict(bio=bio,text='',signals=[],last='',links=[],contact='')
            results=[[],[],[],[(url+'1','Мебель на заказ СПб','')],[(url+'2','Мебель на заказ СПб','')]]
            profiles=[profile('Наши работы, замер и изготовление'),profile('Телефон +79990000001')]
            with patch('parsers.social.time.sleep'),patch.object(social.native,'search',side_effect=results),patch.object(social,'inspect',side_effect=profiles):
                rows=social.discover(p,lambda:None,Mock(),lambda x:False)
            self.assertTrue(rows[0]['link_only'])
            self.assertEqual(rows[1]['phone'],'+79990000001')
            self.assertEqual(p['trace']['nextCursor'],5)

    def test_public_discussions(self):
        from parsers import deep
        from datetime import date
        stamp=date.today().isoformat()
        p=dict(city='Москва',niche='Детейлинг')
        for src,url,link in [(telegram,'https://t.me/bizchat','https://t.me/bizchat/12'),
                             (vk,'https://vk.com/bizchat','https://vk.com/wall-1_12')]:
            messages=[(link,'У нас детейлинг, нужен сайт',stamp),(link,'Ищу работу детейлинг',stamp),
                      (link,'Нужен сайт для доставки',stamp),(link,'У нас детейлинг, нужен сайт','2020-01-01')]
            rows=list(deep.posts(src,url,'Бизнес чат Москва',messages,p,['детейлинг'],lambda x:False))
            self.assertEqual(len(rows),1)
            self.assertEqual(rows[0]['links'],[link])
            self.assertTrue(rows[0]['discussion'])

    def test_only_phone_discards_manual(self):
        from parsers import pipeline
        from contextlib import contextmanager
        @contextmanager
        def db():
            yield lambda *args: []
        p=dict(source=telegram.NAME,niche='Мебель',city='Москва',notes=[],page=0,limit=20,site='all',only_phone=True)
        profile=dict(bio='Мебель на заказ Москва',text='',signals=[],last='',links=[],contact='')
        with patch('parsers.analysis.get',return_value=0),patch('parsers.social.time.sleep'),patch.object(social.native,'search',return_value=[('https://t.me/studio1','Мебель','')]),patch.object(social,'inspect',return_value=profile):
            pipeline.run(p,lambda:None,db,Mock(),lambda:[],Mock())
        self.assertEqual(p['extra'],[])
        self.assertEqual(p['trace']['links_only'],1)

    def test_tg_retry_and_recover(self):
        import asyncio
        from parsers import native
        events=[]
        with patch.object(native,'tg_config',return_value=('123','mock')), patch.object(native,'SESSION') as session, patch.object(native,'_tg_once',side_effect=[ConnectionError(),TimeoutError(),['ok']]) as run, patch('asyncio.sleep'):
            session.exists.return_value=True
            self.assertEqual(asyncio.run(native.tg_search('test',on_retry=events.append)),['ok'])
            self.assertEqual(events,[2,3])
            self.assertEqual(run.await_count,3)

    def test_tg_failure_limits(self):
        import asyncio
        from parsers import native
        from telethon import errors
        for error,attempts,pause in [(ConnectionError(),3,0),(errors.FloodWaitError(None,capture=125),1,125),(errors.AuthKeyUnregisteredError(None),1,0)]:
            with patch.object(native,'tg_config',return_value=('123','mock')), patch.object(native,'SESSION') as session, patch.object(native,'_tg_once',side_effect=error) as run, patch('asyncio.sleep'):
                session.exists.return_value=True
                with self.assertRaises(index.Unavailable) as ctx:
                    asyncio.run(native.tg_search('test'))
                self.assertEqual(run.await_count,attempts)
                self.assertEqual(ctx.exception.seconds,pause)
