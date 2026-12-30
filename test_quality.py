from unittest import TestCase
from unittest.mock import patch
from datetime import date
from sources import osm
from triage import audit, evaluate, profiles, closed
from webcheck import target
from import_contacts import canonical

class Quality(TestCase):
    def test_links(self):
        self.assertEqual(profiles({'contact:vk':'abc','telegram':'@studio'}),['https://vk.com/abc','https://t.me/studio'])
        self.assertFalse(audit('<a href="https://metrika.yandex.ru/stat/">x</a>')['profiles'])
        self.assertEqual(canonical('https://yandex.ru/maps/org/x/1/?ll=1'), 'https://yandex.ru/maps/org/x/1/')

    def test_inactive(self):
        self.assertTrue(closed({'disused':'yes'}))
        self.assertEqual(evaluate({'site':'','exclude':True})['rank'],0)
        self.assertEqual(evaluate({'site':''})['rank'],1)

    def test_activity(self):
        x={'site':'','last_post':date.today().isoformat(),'signals':['Фото работ','Услуги']}
        self.assertEqual(evaluate(x)['rank'],5)
        x['last_post']='2018-05-01'
        self.assertNotEqual(evaluate(x)['rank'],5)

    def test_html(self):
        self.assertIn('Заглушка или реконструкция',audit('Сайт находится на реконструкции')['issues'])
        self.assertFalse(audit('<meta name="viewport"><h1>Портфолио</h1>')['issues'])
        self.assertTrue(audit('<frameset></frameset>')['issues'])
        self.assertFalse(audit('<title>Captcha</title>')['issues'])

    def test_address(self):
        for url in ('http://127.0.0.1/','http://10.0.0.1','http://localhost','http://169.254.169.254','file:///etc/hosts','https://vk.com/example'):
            with self.assertRaises(ValueError):
                target(url)

    @patch('sources.overpass')
    def test_exclude_noise(self,mock):
        mock.return_value=[dict(type='node',id=i,tags=dict(name=name)) for i,name in enumerate([
            'Полиграфмашевский проезд','Ремонт мобильных телефонов Полиграфические услуги','Типография'])]
        rows,total=osm('Типографии и полиграфия','Москва',5)
        self.assertEqual((len(rows),total),(1,3))
