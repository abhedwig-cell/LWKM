import csv
import gzip
import json
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from preflight import digest
from qualify_release import candidate, FILES, safe_relative, compare_design, design, area_check, contract_delta, role_declarations, wel_calendar

def gz(s,mtime=0):return gzip.compress(s.encode(),mtime=mtime)
def fixture():
    return {'membership':gz('svat,HRU,x,y,svat_area_m2\n1,7,125,125,10\n2,7,375,125,20\n'),
            'donor':gz('svat,HRU,hru_cluster_donor_svat,is_suspect,qualification_reason_ids,label\n1,7,1,0,,x\n2,7,1,1,gt8_sel,y\n'),
            'schema':gz('HRU,N,svat_repr,svat_donor_p0.1_p0.1\n7,2,1,2\n')}

class QualificationTests(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.root=Path(t.name)
        self.ref=fixture()

    def test_design(self):
        m,d,s=design(self.ref,(2,1,1));self.assertEqual(len(m),2);self.assertEqual(len(s),1)

    def test_invalid_donor(self):
        c=dict(self.ref);c['donor']=gz('svat,HRU,hru_cluster_donor_svat,is_suspect\n1,7,1,0\n2,7,3,1\n')
        with self.assertRaises(ValueError):design(c,(2,1,1))

    def test_serialize_not_admitted(self):
        c=dict(self.ref);c['membership']=gzip.compress(gzip.decompress(c['membership']),mtime=123)
        r=compare_design(self.ref,c)
        self.assertEqual(r['membership']['status'],'SERIALIZATION_CHANGED')
        self.assertEqual(r['donor']['status'],'BYTE_IDENTICAL')

    def test_design_delta(self):
        c=dict(self.ref);c['membership']=gz('svat,HRU,x,y,svat_area_m2\n1,8,125,125,10\n2,7,375,125,20\n')
        r=compare_design(self.ref,c);self.assertEqual(r['membership']['changed_rows'],1)
        self.assertEqual(r['membership']['status'],'DESIGN_CHANGED')

    def test_missing_and_invalid(self):
        self.assertEqual(compare_design(self.ref,{})['membership']['status'],'MISSING')
        self.assertEqual(compare_design(self.ref,{'membership':b'invalid'})['membership']['status'],'INVALID')

    def area(self,*rows):
        p=self.root/'area_svat.inp'
        p.write_text('\n'.join(' '.join(map(str,[k,v,0,0,0,0,0,0,0,x,y,0,0,0])) for k,v,x,y in rows)+'\n')
        m,_,_=design(self.ref,(2,1,1))
        return area_check(p,m,{1:100.,2:20.}) # actual A differs from frozen historical area of SVAT 1

    def test_actual_area_authority(self):
        r=self.area((1,100,125,125),(2,20,375,125),(3,50,625,125))
        self.assertEqual(r['status'],'SELECTED_SUPPORT_MATCH');self.assertEqual(r['selected_area_m2'],120)
        self.assertEqual(r['total_svats'],3)

    def test_area_changed(self):
        r=self.area((1,110,125,125),(2,20,375,125))
        self.assertEqual(r['status'],'AREA_CHANGED_REVIEW');self.assertEqual(r['selected_area_changed_count'],1)

    def test_coordinate_changed(self):
        r=self.area((1,100,125,375),(2,20,375,125))
        self.assertEqual(r['status'],'BLOCKED_SPATIAL_SUPPORT');self.assertEqual(r['selected_moved_count'],1)

    def test_selection_missing(self):
        r=self.area((1,100,125,125),(3,20,375,125))
        self.assertEqual(r['missing_selected_count'],1);self.assertEqual(r['status'],'BLOCKED_SPATIAL_SUPPORT')

    def test_duplicate_coord(self):
        with self.assertRaises(ValueError):self.area((1,100,125,125),(2,20,125,125))

    def test_series_change(self):
        a={'series':[dict(id='x',frequency='daily',start='2000-01-01',end='2000-01-02',patterns=['x{date}'])]}
        b=json.loads(json.dumps(a));b['series'][0]['patterns']=['new{date}']
        self.assertEqual(contract_delta(a,b)['x']['changed_fields'],['patterns'])
        self.assertEqual(contract_delta(a,{'series':[]})['x']['status'],'MISSING_ROLE')

    def test_role_evidence(self):
        fields=['id','quantity','unit','sign','time_support','space_support']
        v=dict(zip(fields,['x','flux','m3','positive','day','cell']))
        ref=self.root/'ref.csv';cand=self.root/'cand.csv';e=self.root/'evidence.txt';e.write_text('fixture')
        def write(p,fields,r):
            with p.open('w',newline='') as f:w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerow(r)
        write(ref,fields,v)
        vf={**v,'evidence_path':e.name,'evidence_sha256':digest(e)}
        write(cand,fields+['evidence_path','evidence_sha256'],vf)
        self.assertEqual(role_declarations(ref,cand,self.root,['x'])['x']['status'],'DECLARED_MATCH_REVIEW')
        vf['unit']='mm';write(cand,fields+['evidence_path','evidence_sha256'],vf)
        self.assertEqual(role_declarations(ref,cand,self.root,['x'])['x']['changed_fields'],['unit'])
        e.write_text('changed')
        self.assertEqual(role_declarations(ref,cand,self.root,['x'])['x']['status'],'EVIDENCE_MISSING_OR_CHANGED')

    def test_wel(self):
        p=self.root/'wel.csv';(self.root/'a').write_bytes(b'x')
        p.write_text('date,source_type,path\n20000228,NATIVE,a\n20000229,RECONSTRUCTED_CANDIDATE,a\n')
        r=wel_calendar(p,'2000-02-28','2000-03-01',self.root)
        self.assertEqual(r['missing_dates'],['20000301']);self.assertEqual(r['reconstructed_candidate'],1)
        with p.open('a') as f:f.write('20000228,NATIVE,a\n')
        with self.assertRaises(ValueError):wel_calendar(p,'2000-02-28','2000-03-01',self.root)

    def test_unsafe_path(self):
        for name in ('../outside','C:/outside','C:outside',r'..\outside',r'\\server\file'):
            with self.assertRaises(ValueError):safe_relative(self.root,name)

    def test_candidate_workflow(self):
        folder=self.root/'design';folder.mkdir()
        for k,n in FILES.items():(folder/n).write_bytes(self.ref[k])
        run=self.root/'run'/'metaswap';run.mkdir(parents=True)
        a=run/'area_svat.inp'
        a.write_text('1 100 0 0 0 0 0 0 0 125 125 0 0 0\n2 20 0 0 0 0 0 0 0 375 125 0 0 0\n')
        (run/'mod2svat.inp').write_bytes(b'fixture')
        mask=self.root/'mask';mask.write_bytes(b'fixture')
        cfg=dict(release='fixture',membership_dir=str(folder),runs_root=str(self.root),periods=['run'],ibound_path=str(mask),results_subdir='results',start='2000-01-01',end='2000-12-31',climate_years=[2000,2000],expected_hrus=10242,area_relative='run/metaswap/area_svat.inp')
        reg={'series':[dict(id='x',frequency='daily',start='2000-01-01',end='2000-01-01',patterns=['x{date}'])]}
        m,_,_=design(self.ref,(2,1,1))
        ref={'original_mask_sha256':digest(mask),'original_area_file_sha256':digest(a)}
        with patch('qualify_release.baseline',return_value=(ref,self.ref,m,{1:100.,2:20.})):
            r=candidate(self.root,cfg,reg,reg)
            self.assertEqual(r['status'],'INCOMPLETE_REVIEW_REQUIRED')
            self.assertFalse(r['production_approved'])
            self.assertTrue(r['area_runs']['run']['reference_full_area_bytes_match'])
            a.unlink()
            r=candidate(self.root,cfg,reg,reg)
            self.assertEqual(r['status'],'BLOCKED')
            self.assertIn('AREA:run',r['blockers'])

if __name__=='__main__':unittest.main()
