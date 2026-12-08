import unittest,tempfile,struct
from pathlib import Path
from types import SimpleNamespace
import numpy as np
import qdr

def idf(path,values,x0=0,y1=250):
    values=np.asarray(values,dtype='<f4');nr,nc=values.shape;missing=np.float32(-9999.);valid=values[values!=missing];mn=float(valid.min()) if valid.size else 0.;mx=float(valid.max()) if valid.size else 0.
    head=struct.pack('<3i7f4B2f',1271,nc,nr,x0,x0+nc*250,y1-nr*250,y1,mn,mx,float(missing),0,0,0,0,250.,250.)
    path.write_bytes(head+values.tobytes());return path

class Test(unittest.TestCase):
 def test_area(self):np.testing.assert_equal(qdr.denom(np.array([1.,625.,626.,62500.])),[62500.,62500.,626.,62500.])
 def test_comparison(self):
  r=qdr.compare(np.array([.002,np.nan,.004]),np.array([0.,.002,.004]),np.array([10.,20.,30.]));self.assertEqual(r['valid'],2);self.assertEqual(r['over_1mm'],1);self.assertAlmostEqual(r['weighted_abs_sum'],.02)
 def test_config(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'components.inp';p.write_text('TRANSOL -privsys 1 -srivsys 2 -trivsys 3 -bdrnsys 1 -odrnsys 3');self.assertEqual(qdr.config(p),qdr.DEFAULT)
 def test_layers(self):self.assertEqual(qdr.selected_roles({'bdgriv_sys1_l1':{},'bdgriv_sys1_l2':{}},['bdgriv_sys1']),['bdgriv_sys1_l1','bdgriv_sys1_l2'])
 def test_cache(self):
  r=qdr.cached_q({'mf_bdgdrn_sys1':np.array([-625.,-1250.])},['bdgdrn_sys1_l1'],np.array([0,1,-1]),np.array([625.,1250.,1000.]));np.testing.assert_allclose(r,[-.01,-1.,np.nan],equal_nan=True)
 def test_dxc_mozart_and_actual_map(self):
  with tempfile.TemporaryDirectory() as d:
   run=Path(d);(run/'metaswap').mkdir();(run/'modflow/dxc').mkdir(parents=True);b=run/'modflow/dxc/nhi.dxc';b.write_text('3\n3\n1 1 1 100\n1 1 2 200\n2 1 2 300\nmozart\n99\npath.csv\n')
   a=run/'metaswap/mod2svat.inp';a.write_text(''.join(f'{mf:10d}  {sv:10d}{k:5d}\n' for mf,sv,k in [(200,1,1),(100,2,1),(300,1,2)]));m=SimpleNamespace(nx=2,ny=1,x0=0.,y1=250.)
   r,rr,cc,mfid,mx,my=qdr.mapping(run,np.array([1,2]),np.array([125.,375.]),np.array([125.,125.]),m)
   self.assertEqual(r['mapped'],2);self.assertEqual(r['shifted_xy'],2);self.assertEqual(r['mozart_section'][0],'mozart');np.testing.assert_equal(cc,[1,0]);np.testing.assert_equal(mx,[375.,125.])
 def test_dxc_truncation_or_extra_record(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'a';p.write_text('1\n1\n1 1 1 1\n1 1 2 2\n')
   with self.assertRaises(ValueError):qdr.read_dxc(p)
 def test_mosaic_no_double_count_and_conflict(self):
  with tempfile.TemporaryDirectory() as d:
   d=Path(d);m=SimpleNamespace(nx=4,ny=1,x0=0.,y1=250.);t=qdr.TileSampler(np.array([0,0,0,0,-1]),np.array([0,1,2,3,-1]),m)
   paths=[idf(d/f'p{i}.idf',[[1.,-9999.,0.]]) if i==0 else idf(d/f'p{i}.idf',[[1.,2.,-9999.]]) if i==1 else idf(d/f'p{i}.idf',[[-9999.,-9999.,-9999.]]) for i in range(8)]
   a,r=t.mosaic(paths);np.testing.assert_allclose(a,[1.,2.,0.,np.nan,np.nan],equal_nan=True);self.assertEqual(r['overlap_valid'],1);self.assertEqual(r['conflicting_cells'],0);self.assertEqual(r['outside_footprint'],1)
   idf(paths[1],[[9.,2.,-9999.]]);a,r=t.mosaic(paths);self.assertTrue(np.isnan(a[0]));self.assertEqual(r['conflicting_cells'],1)
 def test_mosaic_requires_all_parts(self):
  m=SimpleNamespace(nx=1,ny=1,x0=0.,y1=250.);t=qdr.TileSampler(np.array([0]),np.array([0]),m)
  with self.assertRaises(ValueError):t.mosaic([])
 def test_reference_deeper_flux_and_source_rule(self):
  area=np.array([1000.,625.]);n=np.array([-.006,-.006]);z={'msw_'+k:np.zeros(2) for k in qdr.p.MSW_TERMS};z['msw_bdgqdr']=n;z['msw_bdgPm']=-n;z['msw_msw_vcr']=np.zeros(2);z['msw_msw_qsim']=np.zeros(2);z['msw_msw_qsimcorrmf']=np.zeros(2)
  parts={k:np.zeros(2) for k in qdr.PART_ROLES};parts[qdr.L1[0]]=np.array([-4.,-250.]);parts[qdr.L2[0]]=np.array([-2.,-125.])
  for k in qdr.L1:z['mf_'+k.rsplit('_l',1)[0]]=parts[k]
  f=qdr.reference_fields(z,np.array([0,1]),np.array([0,1]),area,parts);np.testing.assert_allclose(f['qdr_partition_l1_l2'],n);np.testing.assert_allclose(f['qdr_partition_l1'],[-.004,-.004]);np.testing.assert_allclose(f['candidate_balance_plus_vcr'],[0.,0.]);np.testing.assert_allclose(f['qdr_balance_implied_reference'],n)
  row={'comparisons':qdr.compare_modes(f,area),'partition_qa':{'r':{'conflicting_cells':0}}};gate,stats,_=qdr.gate_reference([row]*360,2,[]);self.assertTrue(gate);self.assertFalse(qdr.gate_reference([row]*359,2,[])[0]);self.assertFalse(qdr.gate_reference([row]*360,2,['bad mapping'])[0]);self.assertGreater(stats['qdr_partition_l1']['over_1mm'],0)
 def test_catalog(self):
  idx=qdr.partition_index(Path('dummy'));self.assertEqual(len(idx),8*4748);self.assertEqual(len(idx['bdgriv_sys1_l2','20100101']),8);self.assertEqual(len(idx['bdgdrn_sys3_l1','20221231']),8)
 def test_actual_grid_not_hardcoded(self):
  with tempfile.TemporaryDirectory() as d:
   m=qdr.p.Raster(idf(Path(d)/'mask.idf',[[1.,0.,1.],[1.,-9999.,1.]],x0=13500,y1=619250))
   ids=np.array([1,2,3]);area=np.array([1000.,2000.,3000.]);x=np.array([13625.,14125.,13875.]);y=np.array([619125.,618875.,619125.]);rc=np.array([[0,0],[0,2],[1,0],[1,2]])
   idx={'mf_geometry':np.array(m.geo),'svat':ids,'area_m2':area,'x':x,'y':y,'mf_active_row_col':rc,'svat_to_mf_active_index':np.array([0,3,-1])}
   got,rows=qdr.verify_spatial_index(m,idx,ids,area,x,y);np.testing.assert_equal(got,[0,3,-1]);np.testing.assert_equal(rows,rc)
   bad=dict(idx,mf_geometry=np.array([3,2,0.,625000.,250.,250.]));self.assertRaises(ValueError,qdr.verify_spatial_index,m,bad,ids,area,x,y)
   bad=dict(idx,svat_to_mf_active_index=np.array([1,3,-1]));self.assertRaises(ValueError,qdr.verify_spatial_index,m,bad,ids,area,x,y)
   bad=dict(idx,mf_active_row_col=rc[::-1]);self.assertRaises(ValueError,qdr.verify_spatial_index,m,bad,ids,area,x,y)
   badx=x+1.;bad=dict(idx,x=badx);self.assertRaises(ValueError,qdr.verify_spatial_index,m,bad,ids,area,badx,y)
 def test_native_comment_footer(self):
  from partition_idf import PartitionRaster
  with tempfile.TemporaryDirectory() as d:
   f=idf(Path(d)/'p.idf',[[1.,-9999.,-3.]])
   orig=f.read_bytes();comment=b'test comment'
   f.write_bytes(orig+struct.pack('<2i',1,len(comment)//4)+comment)
   r=PartitionRaster(f);np.testing.assert_equal(r.data,[[1.,-9999.,-3.]]);self.assertEqual(r.footer_bytes,20);self.assertEqual(r.comment_words,3)
   for tail in (b'junk',struct.pack('<2i',2,3)+comment,struct.pack('<2i',1,4)+comment):
    f.write_bytes(orig+tail);self.assertRaises(ValueError,PartitionRaster,f)
   f.write_bytes(orig[:-4]);self.assertRaises(ValueError,PartitionRaster,f)
 def test_double_comment_footer(self):
  from partition_idf import PartitionRaster
  with tempfile.TemporaryDirectory() as d:
   f=Path(d)/'double.idf';head=struct.pack('<2i2q7d8B2d',2295,0,2,1,0.,500.,0.,250.,-3.,1.,-9999.,0,0,0,0,0,0,0,0,250.,250.)
   f.write_bytes(head+struct.pack('<2d',1.,-3.)+struct.pack('<4i',1,0,1,0)+b'test')
   r=PartitionRaster(f);np.testing.assert_equal(r.data,[[1.,-3.]]);self.assertEqual(r.footer_bytes,20)
if __name__=='__main__':unittest.main(verbosity=2)
