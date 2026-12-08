import tempfile,unittest,struct,json,os
from pathlib import Path
from types import SimpleNamespace
import numpy as np
import mapping_v03 as m
import qdr as q
from test_qdr import idf

class TestV03(unittest.TestCase):
 def test_geometry_distinct_width_and_offset(self):
  mask=SimpleNamespace(nx=12,ny=8,x0=0.,y1=2000.)
  # Eight tiles jointly cover an offset 8x4 grid within the IBOUND extent.
  rows=[{'date':'20100101','role':'test','rank':i,'geometry':[2,2,250.+(i%4)*500,1750.-(i//4)*500,250.,250.]} for i in range(8)]
  g=m.geometry_from_preflight(rows,mask);self.assertEqual(g.geo,(8,4,250.,1750.,250.,250.));self.assertEqual((g.ox,g.oy),(1,1))
  with self.assertRaises(ValueError):m.geometry_from_preflight(rows[:-1],mask)
 def test_dis_dimensions_independent(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'nhi.dis';p.write_text('8 2 3 1 4 2 tbcheck\n1 1 1 1 1 1 1 0\nconstant 250\nconstant 250\n1.0 1 1.0 TR [20100101] [20100101] [20100102]\n');g=SimpleNamespace(nx=3,ny=2)
   self.assertEqual(q.check_dis(p,g)['columns'],3)
   with self.assertRaises(ValueError):q.check_dis(p,SimpleNamespace(nx=5,ny=2))
 def test_map_same_shifted_cached_novel_absent_invalid(self):
  with tempfile.TemporaryDirectory() as d:
   run=Path(d);(run/'metaswap').mkdir();(run/'modflow/dxc').mkdir(parents=True)
   (run/'modflow/dxc/nhi.dxc').write_text('5\n5\n1 1 1 100\n1 1 2 200\n1 1 3 300\n1 2 1 400\n2 1 3 500\nmozart\n1\nf.csv\n')
   # Global IBOUND indices have an offset from the native DIS indices.
   mask=q.p.Raster(idf(run/'mask.idf',np.ones((3,5)),x0=0,y1=750));grid=SimpleNamespace(nx=3,ny=2,ox=1,oy=1)
   # SVAT1 maps to own position; SVAT2 to SVAT1; SVAT3 to a non-cached MF cell; SVAT4 layer 2 only; SVAT5 has invalid DXC.
   ids=np.array([1,2,3,4,5]);x=np.array([375.,625.,125.,875.,1125.]);y=np.array([375.,375.,375.,375.,375.])
   (run/'metaswap/mod2svat.inp').write_text(''.join(f'{mf:10d}  {sv:10d}{k:5d}\n' for mf,sv,k in [(100,1,1),(100,2,1),(400,3,1),(500,4,2),(999,5,1)]))
   z=m.read_map(run,ids,x,y,grid,mask);np.testing.assert_equal(z['code'],[0,1,2,3,4]);np.testing.assert_equal(z['ix'],[0,0,-1,-1,-1]);np.testing.assert_equal(z['mf'],[100,100,400,-1,999])
   np.testing.assert_allclose(m.apply_mapping(np.array([1.,2.,3.,4.,5.]),z,np.array([8.]),True),[1.,1.,8.,0.,np.nan],equal_nan=True)
   self.assertTrue(np.isnan(m.apply_mapping(np.ones(5),z,None,False)[2:]).all())
 def test_params_and_output(self):
  with tempfile.TemporaryDirectory() as d:
   d=Path(d);p=d/'para_sim.inp';p.write_text('* comment\nQDR_FIX=0.0D0 ** drainage\nsubirrigation_mdl=1\nIDF_NCOL=3\nIDF_NROW=2\nIDF_DX=250\nIDF_DY=250\nIDF_XMIN=1000\nIDF_YMIN=2000\n');a=m.parameter_policy(p);self.assertTrue(a['zero_without_layer1_supported'])
   f=d/'idf_svat.inp';f.write_text(f'{1:10d}{1:10d}{2:10d}    more\n{2:10d}{2:10d}{3:10d}\n');r=m.check_output_mapping(f,a,np.array([1,2]),np.array([1375.,1625.]),np.array([2375.,2125.]));self.assertEqual(r['status'],'PASS')
   r=m.check_output_mapping(f,a,np.array([1,2]),np.array([1375.,1375.]),np.array([2375.,2125.]));self.assertEqual(r['status'],'MISMATCH')
   p.write_text('qdr_fix=1e-3\n');self.assertFalse(m.parameter_policy(p)['zero_without_layer1_supported'])
 def test_area_ownership(self):
  with tempfile.TemporaryDirectory() as d:
   d=Path(d);p=d/'bdgqdr';p.mkdir();(d/'reports').mkdir()
   for i in range(8):idf(p/f'area_L1_p{i:03d}.IDF',[[100.,0.,-9999.]]) if i==0 else idf(p/f'area_L1_p{i:03d}.IDF',[[0.,200.,-9999.]]) if i==1 else idf(p/f'area_L1_p{i:03d}.IDF',[[0.,0.,-9999.]])
   z=m.read_area_ownership(d,np.array([125.,375.,625.]),np.array([125.,125.,125.]),np.array([100.,200.,1.]),d/'reports');np.testing.assert_equal(z['count'],[1,1,0]);np.testing.assert_equal(z['rank'],[0,1,-1]);self.assertEqual(z['report']['bdgqdr']['area_match_0_01m2'],2)
 def test_gate_and_cache(self):
  a=np.array([0.,-.1]);area=np.array([1000.,2000.]);row=q.compare(a,a,area);s=m.summarize([row]*360,2);self.assertTrue(m.gate(s,360,True,0));self.assertFalse(m.gate(s,360,False,0));self.assertFalse(m.gate(s,360,True,1));self.assertFalse(m.gate(s,359,True,0))
  with tempfile.TemporaryDirectory() as d:
   f=Path(d)/'x';f.write_bytes(b'yes');r=f.with_suffix('.json');r.write_text(json.dumps({'sha256':q.p.sha(f)}));m.native_cache(f,r);f.write_bytes(b'no');self.assertRaises(ValueError,m.native_cache,f,r)
if __name__=='__main__':unittest.main(verbosity=2)
