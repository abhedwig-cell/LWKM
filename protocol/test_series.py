import tempfile
import unittest
from pathlib import Path
from series_inventory import date_labels, inventory


class SeriesTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.rec={'series':[dict(id='ref',frequency='decade',start='2020-02-01',end='2020-03-01',
                                  patterns=['a/ref_{date}.idf','a/ref_{date}000000.idf'])]}
        (self.root/'a').mkdir()
        for d in ['20200210','20200220','20200229']:
            (self.root/'a'/('ref_'+d+'.idf')).write_bytes(b'data')

    def test_calendar(self):
        self.assertEqual(list(date_labels('2020-02-01','2020-03-01','decade')),['20200210','20200220','20200229'])
        self.assertEqual(list(date_labels('2020-02-01','2020-03-01','14_28')),['20200214','20200228'])
        self.assertEqual(len(list(date_labels('2020-02-28','2020-03-01','daily'))),3)

    def test_complete(self):
        r,rows=inventory(self.root,self.rec)
        self.assertTrue(r['complete']);self.assertEqual(len(rows),3);self.assertFalse(r['production_approved'])

    def test_duplicate(self):
        (self.root/'a/ref_20200210000000.idf').write_bytes(b'x')
        r,_=inventory(self.root,self.rec)
        self.assertEqual(r['series'][0]['duplicate'],['20200210']);self.assertFalse(r['complete'])

    def test_missing_empty(self):
        (self.root/'a/ref_20200210.idf').unlink()
        (self.root/'a/ref_20200220.idf').write_bytes(b'')
        r,_=inventory(self.root,self.rec)
        self.assertEqual(r['series'][0]['missing'],['20200210']);self.assertEqual(r['series'][0]['empty'],['20200220'])

    def test_invalid_pattern(self):
        self.rec['series'][0]['patterns']=['../x_{date}.idf']
        with self.assertRaises(ValueError):inventory(self.root,self.rec)
