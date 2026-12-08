import csv, json, shutil, tempfile, unittest, zipfile
from pathlib import Path
from unittest.mock import patch
import numpy as np
import export_csv as e

class ExportTests(unittest.TestCase):
 def test_schema(self):
  self.assertEqual(len(e.OLD+e.EXTRA),118); self.assertEqual(len(e.COMPACT),65);self.assertEqual(len(e.ANALYSIS),70)
  e.validate_header(e.OLD+e.EXTRA); self.assertEqual(set(e.meanings()),set(e.OLD+e.EXTRA))
  self.assertEqual(len(set(e.COMPACT)),65);self.assertEqual(len(set(e.ANALYSIS)),70)
  with self.assertRaises(ValueError):e.validate_header(e.OLD+e.EXTRA[:-1]+['not_a_field'])
 def test_statistics(self):
  a=np.array([1.,np.nan,3.]);w=np.array([1.,9.,3.]);v=e.stats_vector(a,w)
  self.assertEqual(v[:3],[2,1,'4']);self.assertEqual(v[-2:],['2.5','2.5']);self.assertEqual(len(e.stats_vector(np.array([np.nan]),np.array([1.]))),16)
 def test_chunks(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)
   with e.Chunks(p,'x',['a','b'],row_limit=2) as c:
    for i in range(5):c.write([i,''])
   self.assertEqual(len(c.files),3);self.assertEqual(sum(len(f.read_text(encoding='utf8').splitlines())-1 for f in c.files),5)
   ix=[];e.pack_parts(p,'parts',c.files,'fixture',ix,1024)
   self.assertTrue(all(x[2]<=1024 for x in ix))
 def test_end_to_end(self):
  with tempfile.TemporaryDirectory() as d:
   base=Path(d); fixture=base/'fixture';fixture.mkdir(); final=base/'LWKM_rebuilds'/'WB_Final_v01_20261208';src=final/'frank_extended';src.mkdir(parents=True);out=base/'out';out.mkdir()
   for name in ('BRONDEFINITIES.txt','frank_balance_comparison.csv','annual_population.csv','all_annual_residuals_over_100mm.csv','LEESMIJ_ANALYSE.txt','LEESMIJ_COMPACT.txt'):
    shutil.copyfile(e.HERE/name,fixture/name)
   e.writej(fixture/'audit_status.json',{'status':'PASS_TABLE_AND_IDENTITY_AUDIT'});e.writej(fixture/'identity.json',{'fixture':True});shutil.copyfile(fixture/'identity.json',final/'identity.json')
   (fixture/'impact_42.csv').write_text('SVAT,HRU\n11,1\n',encoding='utf8')
   np.savez(final/'spatial_index.npz',svat=[11,12,13],hru=[1,1,2],area_m2=[10.,20.,30.],x=[125,375,625],y=[125,125,125],profile_source_svat=[11,11,13])
   header=e.OLD+e.EXTRA;hashes={};checks=[]
   for v in e.VARIANTS:
    for level,pairs in [('SVAT',[(11,10),(12,20),(13,30)]),('HRU',[(1,30),(2,30)])]:
     name=e.filename(level,v);p=src/name
     with p.open('w',encoding='utf8',newline='') as f:
      w=csv.writer(f);w.writerow(header)
      for key,area in (pairs if v=='A' else list(reversed(pairs))):
       row={k:'1' for k in header};row[e.ID]=str(key);row[e.AREA]=str(area);row[e.OLD[48]]='A, B';row[e.OLD[12]]='2|3';row[e.EXTRA[0]]='' if key in (11,1) else '2.5'
       if v=='B' and key in (11,1):row[e.EXTRA[0]]='0';row[e.OLD[47]]='0'
       if v=='C' and key in (12,2):row[e.EXTRA[1]]='8.123456789012345'
       w.writerow([row[k] for k in header])
     hashes[name]=e.sha(p)
    checks.append({'svat':e.filename('SVAT',v),'hru':e.filename('HRU',v),'rows':3,'hrus':2,'appended_fields':69,'status':'PASS'})
   e.writej(fixture/'table_checks.json',checks);e.writej(fixture/'frank_manifest.json',{'status':'COMPLETE_EXTENDED_CANDIDATE','full_closure':False,'files':hashes});shutil.copyfile(fixture/'frank_manifest.json',src/'manifest.json')
   with patch.object(e,'HERE',fixture):result=e.run(base,out,nsv=3,nh=2,n_affected=1)
   self.assertEqual(result['compact_csvs'],8);self.assertEqual(result['compact_columns'],65);self.assertEqual(result['basis_analysis_columns'],70)
   self.assertEqual({n:e.sha(src/n) for n in hashes},hashes)
   with zipfile.ZipFile(out/'Analyse_Waterbalans.zip') as z:
    self.assertIsNone(z.testzip());self.assertEqual(len([x for x in z.namelist() if x.startswith('FRANK_HRU_')]),4)
    vals=list(csv.DictReader(z.read('probleemlocaties_42_alle_varianten.csv').decode().splitlines()));self.assertEqual(len(vals),4);self.assertEqual({r['variant'] for r in vals},set(e.VARIANTS))
    stats=list(csv.DictReader(z.read('statistieken_alle_118_kolommen.csv').decode().splitlines()));self.assertEqual(len(stats),8*118);self.assertEqual(len(list(csv.reader(z.read('kolomdocumentatie_118.csv').decode().splitlines()))),119)
   with zipfile.ZipFile(out/'Frank_CSV_Compact.zip') as z:
    for name in hashes:
     with (src/name).open(encoding='utf8',newline='') as f:original={int(r[0]):r for r in list(csv.reader(f))[1:]}
     compact=list(csv.reader(z.read(name.replace('.csv','_compact.csv')).decode().splitlines()));self.assertEqual(compact[0],e.COMPACT)
     for r in compact[1:]:self.assertEqual(r,[original[int(r[0])][header.index(k)] for k in e.COMPACT])
   files=list(out.glob('Analyse_Waterbalans_Verschillen_SVAT_B_*.zip'));self.assertTrue(files)
   with zipfile.ZipFile(files[0]) as z:
    rows=list(csv.DictReader(z.read(z.namelist()[0]).decode().splitlines()));self.assertEqual(len(rows),2);self.assertTrue(any(r['basis_waarde']=='' and r['variant_waarde']=='0' for r in rows))
   self.assertTrue(all(p.stat().st_size<=e.MAX_ARCHIVE for p in out.glob('Analyse*.zip')))
   # Byte corruption is rejected before creating export data.
   with (src/e.filename('SVAT','A')).open('a') as f:f.write('\n')
   fail=base/'fail';fail.mkdir()
   with patch.object(e,'HERE',fixture),self.assertRaisesRegex(ValueError,'checksum mismatch'):e.run(base,fail,nsv=3,nh=2,n_affected=1)

if __name__=='__main__':unittest.main()
