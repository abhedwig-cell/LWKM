import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from workflow import ordered, extract_checked, make_plan, prepare
from bindings import build


def stage(name,*deps):
    return {'id':name,'depends_on':list(deps),'packages':[],'commands':[]}


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.registry={'baseline':'fixture','stages':[stage('a'),stage('b','a'),stage('c','a'),stage('d','b','c')]}

    def test_graph(self):
        self.assertEqual([x['id'] for x in ordered(self.registry,['d','c'])],list('abcd'))
        self.assertFalse(make_plan(self.registry,['d'])['production_approved'])

    def test_missing(self):
        with self.assertRaises(ValueError):
            ordered(self.registry,['unknown'])

    def test_cycle(self):
        self.registry['stages'][0]['depends_on']=['d']
        with self.assertRaises(ValueError):
            ordered(self.registry,['d'])

    def test_extract(self):
        f=self.root/'safe.zip'
        with zipfile.ZipFile(f,'w') as z:z.writestr('folder/a.txt','abc')
        extract_checked(f,self.root/'out')
        self.assertEqual((self.root/'out/folder/a.txt').read_text(),'abc')

    def test_escape(self):
        f=self.root/'unsafe.zip'
        with zipfile.ZipFile(f,'w') as z:z.writestr('../escaped','abc')
        with self.assertRaises(ValueError):extract_checked(f,self.root/'out')
        self.assertFalse((self.root/'escaped').exists())

    def test_repeat(self):
        (self.root/'out').mkdir()
        with self.assertRaises(ValueError):prepare(self.root,self.registry,['a'],self.root/'out')

    def test_binding(self):
        profile=json.loads(Path(__file__).with_name('run.json').read_text())
        profile['runs_root']=str(self.root/'new run')
        out=build(profile,'msw')
        self.assertIn(str(self.root/'new run'/profile['area_relative']),out['command'])
        self.assertIn(str(self.root/'new run'/profile['results_subdir']/'metaswap'),out['command'])
        self.assertEqual(out['check'][-1],'--check-only')
        self.assertNotIn('--check-only',out['command'])
        self.assertIn('10242',build(profile,'dra')['command'])
        self.assertIn(profile['ibound_path'],build(profile,'integrated')['command'])
        self.assertIn(str(Path(profile['output_root'])/'msw'/'FRANK_LHM_SVAT_BASE_1991_2020.csv'),build(profile,'mf')['command'])
        self.assertIn(str(Path(profile['output_root'])/'qdr02'),build(profile,'qdr03')['command'])
        profile['climate_years']=[1969,2020]
        with self.assertRaises(ValueError):build(profile,'msw')

    def test_release(self):
        from release import compile_release
        profile=json.loads(Path(__file__).with_name('run.json').read_text())
        profile['release']='LHM 4.4 test'
        out=compile_release(self.registry,profile,['d'],self.root)
        self.assertFalse(out['same_release_label'])
        self.assertFalse(out['production_approved'])
        self.assertEqual(out['source_check'],'NOT_RUN')
        self.assertEqual(out['source_series_check'],'NOT_RUN')
        self.assertEqual(out['handoff_issues'],{})
