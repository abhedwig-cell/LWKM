import csv, json, math, struct, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
import run as r


def idf(path, data, xmin=0., ymax=500., nodata=-9999., double=False):
    a=np.asarray(data,dtype='<f8' if double else '<f4');ny,nx=a.shape
    with path.open('wb') as f:
        f.write(struct.pack('<i',2295 if double else 1271))
        if double:f.write(b'\0'*4)
        f.write(struct.pack('<2q' if double else '<2i',nx,ny))
        f.write(struct.pack('<7d' if double else '<7f',xmin,xmin+nx*250,ymax-ny*250,ymax,float(a.min()),float(a.max()),nodata))
        f.write(b'\0'*(8 if double else 4));f.write(struct.pack('<2d' if double else '<2f',250.,250.));f.write(a.tobytes())
    return path

class Tests(unittest.TestCase):
    def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.p=Path(self.tmp.name)
    def tearDown(self):self.tmp.cleanup()
    def test_calendar_and_manifests(self):
        self.assertEqual(len(list(r.days(1991,2020))),10958);self.assertEqual(len(list(r.days(1970,2025))),20454)
        self.assertEqual(len(list(r.decades(2010,2019))),360);self.assertEqual(sum(len(d) for _,d in r.decades(2010,2019)),3652)
        self.assertEqual(len(r.load_wel()),20454)
        self.assertEqual(len(r.catalog(r.HERE/'meta.csv',self.p,r.MSW_ROLES,[s for s,_ in r.decades(2010,2019)])),21)
        self.assertEqual(len(r.catalog(r.HERE/'mf.csv',self.p,r.MF_ROLES,list(r.days(2010,2019)))),15)
    def test_reader_alignment(self):
        for dbl in (False,True):
            a=r.Raster(idf(self.p/'a.idf',[[1.,-9999.],[3.,4.]],xmin=250,double=dbl));m=r.Raster(idf(self.p/'m.idf',[[1,1,1],[1,1,1]]));g,inside=r.full_grid(a,m)
            self.assertTrue(np.allclose(g,[[np.nan,1,np.nan],[np.nan,3,4]],equal_nan=True));self.assertEqual(inside.sum(),4)
            s=r.Sampler(np.array([125.,375.,625.]),np.array([375.,375.,125.]));v,i=s.sample(a);self.assertTrue(np.allclose(v,[np.nan,1,4],equal_nan=True))
            with self.assertRaises(ValueError):r.Sampler(np.array([126.]),np.array([375.])).sample(a)
    def test_checkpoint(self):
        p=self.p/'a.npz';r.save_npz(p,{'x':np.arange(10000,dtype=np.float64)})
        with np.load(p) as z:np.testing.assert_array_equal(z['x'],np.arange(10000))
        j=p.with_suffix('.json');r.emit_json(j,{'signature':'s','sha256':r.sha(p)});self.assertIsNotNone(r.cache_read(p,j,'s'))
        with self.assertRaises(ValueError):r.cache_read(p,j,'changed')
    def test_faces_and_package_support(self):
        active=np.array([[True,True,False],[True,True,True]])
        frf=np.array([[2.,0,np.nan],[3.,4.,0.]]);fff=np.array([[1.,-1.,np.nan],[0.,0.,0.]])
        q=r.face_candidate(frf,fff,active);np.testing.assert_allclose(q,[[3,-3,np.nan],[2,2,-4]],equal_nan=True);self.assertAlmostEqual(np.nansum(q),0)
        a=r.package(np.array([[np.nan,np.nan,8.],[2,3,4.]]),np.array([[True,False,True],[True,True,True]]),active)
        np.testing.assert_allclose(a,[[0,np.nan,np.nan],[2,3,4]],equal_nan=True)
    def test_complete_hru_coverage(self):
        ref={'ix':np.array([0,1,2]),'group':np.array([0,0,1]),'area':np.array([1.,3.,5.])}
        m,c,s=r.weighted_hru(np.array([2.,6.,8.]),ref);np.testing.assert_allclose(m,[5,8]);np.testing.assert_allclose(s,[20,40])
        m,c,s=r.weighted_hru(np.array([2.,np.nan,8.]),ref);self.assertTrue(np.isnan(m[0]) and np.isnan(s[0]));np.testing.assert_allclose(c,[1,5])
    def test_decade(self):
        active=np.ones((2,2),dtype=bool);mask=r.Raster(idf(self.p/'mask.idf',active));x=np.array([125,375,125,375]);y=np.array([375,375,125,125]);ids=np.arange(1,5);area=np.array([100.,200.,300.,400.]);ref={'ix':np.array([0,1,2,3]),'area':area,'group':np.array([0,0,1,1]),'hru':np.array([1,1,2,2])}
        d='20100110';ds=['20100101','20100102'];meta={};mf={}
        values={k:0 for k in r.MSW_ROLES};values.update(bdgPm=.25,bdgETact=-.125,bdgqdr=-.0625,msw_vcr=-.0625,msw_Ebs=.125,msw_sc1=.5)
        for k,v in values.items():meta[k]={d:idf(self.p/(k+'.idf'),np.full((2,2),v))}
        for k in r.MF_ROLES:
            vals=np.zeros((2,2));
            if k=='bdgwel_new':vals[:]=-2
            if k=='bdgfrf_new':vals[:,0]=3
            if k=='bdgqlat_old':vals=np.array([[3.,-3.],[3.,-3.]])
            if k=='bdgbnd':vals[0,1]=1e-40
            mf[k]={day:idf(self.p/(k+'_'+day+'.idf'),vals) for day in ds}
        m,a,cnt,rawcnt,h,report,daily,bnd,examples=r.process_decade(d,ds,meta,mf,mask,active,ids,area,x,y,ref,r.Sampler(x,y),np.arange(4))
        np.testing.assert_allclose(m['msw_residual_including_vcr'],0);np.testing.assert_allclose(m['et_reconcile_if_components_positive'],0)
        np.testing.assert_allclose(a['qlat_new_minus_old'],0);np.testing.assert_allclose(a['bdgwel_new'],-4);np.testing.assert_allclose(h['bdgwel_new_m3_complete'],[-8,-8]);self.assertEqual(len(examples),2);self.assertEqual(report['bnd']['nonzero_cells_max'],1)
        r.emit_json(self.p/'diagnosis.json',report)
    def test_eight_frank_tables(self):
        out=self.p/'output';(out/'reports').mkdir(parents=True);root=self.p/'results';base=root/'frank_export_eindtabel'
        ids=np.array([1,2,3,4]);area=np.array([100.,300.,200.,400.]);ref={'sid':ids,'pos':{i:i-1 for i in ids},'hru':np.array([11,11,12,12]),'ix':np.arange(4),'area':area,'group':np.array([0,0,1,1]),'don':np.array([0,0,2,3])}
        hdr=[r.ID,r.AREA,r.WEL,r.R0]+['F'+str(i) for i in range(45)];w=np.array([-2.,-3.,-4.,-5.]);res=np.array([1.,2.,3.,4.]);manifest={}
        for k,folder,s,h in r.VARIANTS:
            p=base/folder;p.mkdir(parents=True,exist_ok=True);ww=w if k in ('A','B') else w[ref['don']];rr=res if k in ('A','B') else res[ref['don']]
            r.write_rows(p/s,hdr,[[i,a,b,c]+['same']*45 for i,a,b,c in zip(ids,area,ww,rr)])
            r.write_rows(p/h,hdr,[[i,a,b,c]+['same']*45 for i,a,b,c in zip([11,12],[400,600],r.aggregate(ww,ref,area),r.aggregate(rr,ref,area))])
            manifest.setdefault(folder,{}).update({s:{'sha256':r.sha(p/s)},h:{'sha256':r.sha(p/h)}})
        r.emit_json(base/'svat_lwkm_hru_v07'/'MANIFEST_FRANK_LWKM_HRU_V07.json',{'status':'COMPLETE_BOOKKEEPING_COMPARISON_NOT_NEW_MODEL_RUN','tables':{'outputs':manifest['svat_lwkm_hru_v07']}})
        r.emit_json(base/'svat_lwkm_hru_verdacht_v08'/'MANIFEST_FRANK_VERDACHT_V08.json',{'status':'COMPLETE_DERIVED_DONOR_COMPARISON','files':manifest['svat_lwkm_hru_verdacht_v08']})
        new=np.array([-12.,-13.,-14.,-15.])
        with patch.object(r,'N_SELECTED',4),patch.object(r,'N_HRU',2):r.rewrite_frank(out,root,ref,new);r.rewrite_frank(out,root,ref,new)
        final=out/'frank_1991_2020_WEL_v02';self.assertEqual(len(list(final.glob('*.csv'))),8)
        for k,folder,s,h in r.VARIANTS:
            rows=list(r.read_rows(final/s));exp=new if k in ('A','B') else new[ref['don']];np.testing.assert_allclose([float(x[r.WEL]) for x in rows],exp);self.assertTrue(all(x['F1']=='same' for x in rows))
            np.testing.assert_allclose([float(x[r.R0]) for x in rows],(res if k in ('A','B') else res[ref['don']])-10)
        self.assertTrue((out/'reports'/'frank_wel_effect.csv').is_file())

if __name__=='__main__':unittest.main(verbosity=2)
