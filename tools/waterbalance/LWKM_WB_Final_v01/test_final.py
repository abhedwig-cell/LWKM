import unittest,tempfile,csv,json
from pathlib import Path
import numpy as np
import final as f
import previous as p

class Test(unittest.TestCase):
    def setUp(self):self.ref={'group':np.array([0,0,1]),'area':np.array([100.,300.,200.])}
    def test_area(self):np.testing.assert_allclose(f.hru_agg(np.array([1.,3.,5.]),self.ref),[2.5,5])
    def test_missing(self):self.assertTrue(np.isnan(f.hru_agg(np.array([1.,np.nan,5.]),self.ref)[0]));self.assertTrue(np.isnan(f.hru_sum(np.array([1.,np.nan,5.]),self.ref)[0]))
    def test_max(self):np.testing.assert_equal(f.hru_max(np.array([1.,3.,5.]),self.ref),[3,5])
    def test_physical(self):
        d=f.physical_hru({'q_m':np.array([1.,3.,5.]),'q2_mm_year':np.array([1000.,3000.,5000.]),'mf_q_m3':np.array([1.,3.,5.]),'mf_bdgfff_m3':np.array([1.,3.,5.])},self.ref)
        np.testing.assert_allclose(d['q_volume_m3_complete'],[1000,1000]);np.testing.assert_allclose(d['q2_volume_m3_year_complete'],[1000,1000]);np.testing.assert_allclose(d['mf_q_m3_sum_complete'],[4,5]);self.assertNotIn('mf_bdgfff_m3_sum_complete',d)
    def test_formula(self):
        a={k:np.array([1.,-2.]) for k in f.CORE};a['qdr_available']=np.array([-2.,1.]);a['qmodf_before_drainage_available']=a['bdgqmodf']+a['qdr_available'];a['eight_term_available_residual']=sum(a[k] for k in f.CORE)+a['qdr_available'];f.verify_formula(a);a['eight_term_available_residual'][0]+=1
        with self.assertRaises(Exception):f.verify_formula(a)
    def test_cache(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'DEC.npz';p.save_npz(path,{'a':np.array([1.,2.])});p.emit_json(path.with_suffix('.json'),{'sha256':p.sha(path),'support':'TEST'});v,_=f.checked_npz(path,['a'],2);np.testing.assert_equal(v['a'],[1,2]);
            with self.assertRaises(Exception):f.checked_npz(path,['a'],3)
            with path.open('ab') as h:h.write(b'x')
            with self.assertRaises(Exception):f.checked_npz(path,['a'],2)
    def test_calendar(self):
        rows=list(p.read_rows(f.HERE/'qdr_historical_support.csv'));dates=list(p.decades(1970,2022));self.assertEqual(len(rows),1908);self.assertEqual([r['date'] for r in rows],[s for s,_ in dates]);self.assertEqual([int(r['days']) for r in rows],[len(ds) for _,ds in dates]);self.assertEqual(sum(r['qdr_support']=='NATIVE_QDR' for r in rows),360)
    def test_frank_eight(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/'root';wb=Path(d)/'wb';out=Path(d)/'out';(out/'reports').mkdir(parents=True);src=wb/'frank_1991_2020_WEL_v02';src.mkdir(parents=True);local=Path(d)/'local';local.mkdir();orig_here=f.HERE
            ref=dict(self.ref,sid=np.array([1,2,3]),hru=np.array([10,10,20]),pos={1:0,2:1,3:2},don=np.array([1,1,2]));hdr=[p.ID,p.AREA,p.WEL,p.R0]+['field'+str(i) for i in range(45)];manifest={'files':{},'sources':{}}
            for k,folder,s,h in p.VARIANTS:
                for name,ids,areas in [(s,[1,2,3],[100,300,200]),(h,[10,20],[400,200])]:
                    old=root/'frank_export_eindtabel'/folder/name;old.parent.mkdir(parents=True,exist_ok=True)
                    for path,wel,r0 in [(old,0,2),(src/name,1,3)]:
                        with path.open('w',newline='',encoding='utf8') as file:
                            w=csv.writer(file);w.writerow(hdr);w.writerows([[i,a,wel,r0]+['same']*45 for i,a in zip(ids,areas)])
                    manifest['files'][name]=p.sha(src/name);manifest['sources'][name]=p.sha(old)
            p.emit_json(src/'manifest.json',manifest);(local/'wb_frank_manifest.json').write_bytes((src/'manifest.json').read_bytes())
            try:
                f.HERE=local;f.write_frank(out,root,wb,ref,{'q':np.array([1.,3.,5.])},{'vcr':np.array([.1,.2,.3])},{'max_abs_error':np.array([10.,20.,30.])})
                self.assertEqual(len(list((out/'frank_extended').glob('*.csv'))),8)
                rr=list(p.read_rows(out/'frank_extended'/p.VARIANTS[2][2]));self.assertEqual(float(rr[0]['q']),3);self.assertEqual(float(rr[0]['target_max_abs_error']),10);self.assertEqual(float(rr[0]['profile_max_abs_error']),20)
                rr=list(p.read_rows(out/'frank_extended'/p.VARIANTS[0][3]));self.assertEqual(float(rr[0]['q']),2.5);self.assertEqual(float(rr[0]['target_max_abs_error']),20)
            finally:f.HERE=orig_here
if __name__=='__main__':unittest.main(verbosity=2)
