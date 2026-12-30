import unittest
from unittest.mock import patch
from sources import BATH, build_query, bath_evidence, osm


class BathSearch(unittest.TestCase):
    def test_description(self):
        self.assertEqual(bath_evidence({'name':'Подрядчик','description':'Мы строим бани'}), 'строим бани')
        self.assertTrue(bath_evidence({'name':'Сауны под ключ'}))

    def test_exclude(self):
        for name in ['Трансстройбанк','Сила Бани','Финская сауна','Клуб любителей бани']:
            self.assertFalse(bath_evidence({'name':name}))
        self.assertFalse(bath_evidence({'name':'Бани под ключ','leisure':'sauna'}))

    def test_query(self):
        q = build_query(BATH,'Санкт-Петербург',10)
        self.assertIn('description', q)
        self.assertIn('nwr',q)
        self.assertEqual(q,build_query(BATH,'Санкт-Петербург',60))

    @patch('sources.overpass')
    def test_filter(self, fetch):
        fetch.return_value = [
            dict(type='node',id=1,tags={'name':'Баня'}),
            dict(type='way',id=2,tags={'name':'Строительство бань'}),
            dict(type='relation',id=3,tags={'name':'Строительство бань','addr:city':'Москва'}),
        ]
        rows, scanned = osm(BATH,'Санкт-Петербург',10)
        self.assertEqual((scanned,len(rows)),(3,1))
        self.assertTrue(rows[0]['url'].endswith('/way/2'))
