import tempfile
import unittest
from pathlib import Path
from preflight import inspect


class Checks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.cfg = dict(start='2020-02-28', end='2020-03-01', release='test',
                        periods=['a','b'], static=['area'], daily={'head':'{date}'},
                        review_required=['sign'])
        for name in ['a/metaswap/area','b/metaswap/area','20200228','20200229','20200301']:
            p = self.root / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b'1')

    def test_leap(self):
        out = inspect(self.root, self.cfg)
        self.assertTrue(out['declared_checks_passed'])
        self.assertFalse(out['production_approved'])
        self.assertEqual(out['daily']['head']['expected'], 3)

    def test_gap(self):
        (self.root/'20200229').unlink()
        self.assertFalse(inspect(self.root, self.cfg)['declared_checks_passed'])

    def test_empty(self):
        (self.root/'20200229').write_bytes(b'')
        self.assertFalse(inspect(self.root, self.cfg)['declared_checks_passed'])

    def test_difference(self):
        (self.root/'a/metaswap/area').write_bytes(b'2')
        self.assertFalse(inspect(self.root, self.cfg)['declared_checks_passed'])

    def test_period(self):
        self.cfg['start'] = '2021-01-01'
        with self.assertRaises(ValueError):
            inspect(self.root, self.cfg)
