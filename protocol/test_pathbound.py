import json
import tempfile
import unittest
from pathlib import Path
from pathbound import replace_exact, binding, make_variant, SCRIPTS
from handoff import inspect
from assembly_binding import compile_config

class BindingTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.profile=json.loads(Path(__file__).with_name('run.json').read_text())
        self.profile.update(runs_root=str(self.root/'raw'),output_root=str(self.root/'new'),
                            membership_dir=str(self.root/'members'))
    def test_exact(self):
        self.assertEqual(replace_exact('abc',[('b','B')]),'aBc')
        for s in ('ac','abbc'):
            with self.assertRaises(ValueError):replace_exact(s,[('b','B')])
    def test_override(self):
        self.profile['handoff_inputs']={'qdr04':str(self.root/'qualified')}
        plan=binding('final',self.profile)
        self.assertEqual(plan['inputs']['qdr04'],str(self.root/'qualified'))
        self.assertIn(str(self.root/'qualified'),plan['command'])
        self.assertFalse(plan['production_approved'])
    def test_overlap(self):
        self.profile['handoff_inputs']={'qdr04':str(self.root/'new/final')}
        with self.assertRaises(ValueError):binding('final',self.profile)
        self.profile.update(output_root='G:/out',runs_root='G:/raw',membership_dir='G:/members',
                            handoff_inputs={'qdr04':'g:/OUT/FINAL/sub'})
        with self.assertRaises(ValueError):binding('final',self.profile)
    def test_explicit_export(self):
        plan=binding('export',self.profile)
        self.assertIn('--audit-dir',plan['command'])
        self.assertIn(str(self.root/'new/audit'),plan['command'])
    def test_frozen_export_handoff(self):
        package=self.root/'package';package.mkdir()
        final=self.root/'final';src=final/'frank_extended';src.mkdir(parents=True)
        audit=self.root/'audit';audit.mkdir()
        def pair(a,b,value):
            for f in (a,b):f.write_text(json.dumps(value))
        pair(package/'identity.json',final/'identity.json',{'code':'original'})
        pair(package/'frank_manifest.json',src/'manifest.json',{'files':{'A.csv':'hash'}})
        pair(package/'audit_status.json',audit/'status.json',{'status':'PASS_TABLE_AND_IDENTITY_AUDIT'})
        pair(package/'table_checks.json',audit/'table_checks.json',[{'status':'PASS'}])
        for f in (package/'impact_42.csv',audit/'impact_42.csv'):f.write_text('SVAT,HRU\n1,2\n')
        (src/'A.csv').write_text('data');(final/'spatial_index.npz').write_bytes(b'fixture')
        plan={'inputs':{'final':str(final),'audit':str(audit)}}
        a=inspect('export',plan,package)
        self.assertEqual(a['status'],'FROZEN_HANDOFF_PREFLIGHT_MATCH');self.assertFalse(a['production_approved'])
        (final/'identity.json').write_text('{"code":"new"}')
        a=inspect('export',plan,package)
        self.assertEqual(a['status'],'BLOCKED');self.assertEqual(a['counts']['MISMATCH'],1)
        (src/'A.csv').unlink()
        self.assertEqual(inspect('export',plan,package)['counts']['MISSING'],1)
    def test_assembly_config(self):
        spec={'source_directories':{k:'G:/source/'+k for k in ('swp','bbc','dra','met')},
              'receipts':{k:{'file':'G:/receipt/'+k+'.zip','sha256':'a'*64} for k in ('swp09','swp_old_bbc','met07')},
              'output_directory':'G:/target/run','report_directory':'G:/target/report'}
        template={'expected_hrus':10242,'receipts':{'swp09':{},'swp_old_bbc':{'sha256':'a'*64},'met07':{'sha256':'a'*64}}}
        cfg=compile_config(template,spec)
        self.assertEqual(cfg['expected_hrus'],10242)
        self.assertEqual(cfg['source_directories'],spec['source_directories'])
        spec['receipts']['met07']['sha256']='b'*64
        with self.assertRaises(ValueError):compile_config(template,spec)
        spec['receipts']['met07']['sha256']='a'*64
        spec['output_directory']='g:/SOURCE/SWP/x'
        with self.assertRaises(ValueError):compile_config(template,spec)

if __name__=='__main__':unittest.main()
