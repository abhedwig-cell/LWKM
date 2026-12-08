import csv, json, hashlib, gzip, zipfile, argparse, datetime, traceback, sys, calendar
from pathlib import Path
import numpy as np
H=Path(__file__).resolve().parent
BASE=Path(r'G:\Projecten\2025\Release_LHM433\modelruns\runs_LWKM')
ID='SVAT/ HRU'; AREA='Opp_svat/ hru'
CORE=['bdgdecstot','bdgpm','bdgpsgw','bdgpssw','bdgetact','bdgqrun','bdgqmodf']
SUF='_1991_2020_mixed_support_mm_year'
SCHEMA_HASH='5c60897eb66873a0ce9903e967189e4a749e6d70795831412613f9fffadec15d'
MEM_HASH='e31dbfc767463180c36752d966b1991059b25221506b3c5a1402517f593287d9'
DON_HASH='193d53b856a0ff8b3f081a097edf9b94a0998de80eb220104d7bf005f4cd108e'
def sha(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(2**20),b''): h.update(b)
 return h.hexdigest()
def readj(p): return json.loads(p.read_text(encoding='utf-8-sig'))
def rows(p):
 with (gzip.open(p,'rt',encoding='utf-8-sig',newline='') if p.suffix=='.gz' else p.open(encoding='utf-8-sig',newline='')) as f: yield from csv.DictReader(f)
def require(v,msg):
 if not v: raise ValueError(msg)
def number(s): return float(s) if s.strip() else np.nan
def compare(a,b): return np.isclose(a,b,rtol=2e-9,atol=2e-5,equal_nan=True)
def aggregate(v,g,w,mode='mean'):
 n=int(g.max())+1; cnt=np.bincount(g,minlength=n); valid=np.isfinite(v); good=np.bincount(g,weights=valid,minlength=n)==cnt
 if mode=='max':
  out=np.full(n,-np.inf);np.maximum.at(out,g,np.where(valid,v,-np.inf))
 else: out=np.bincount(g,weights=np.where(valid,v,0)*w,minlength=n)/np.bincount(g,weights=w,minlength=n)
 return np.where(good,out,np.nan)
def find_asset(base,name,expected,out):
 for folder in (base/'LWKM_rebuilds',base/'LWKM_tools'):
  for p in folder.rglob(name):
   if sha(p)==expected:return p
 for p in (base/'LWKM_tools').rglob('LWKM_Frank_Verdachte_SVATs_v08.zip'):
  with zipfile.ZipFile(p) as z:
   for k in z.namelist():
    if Path(k).name==name:
     b=z.read(k)
     if hashlib.sha256(b).hexdigest()==expected:
      dest=out/name;dest.write_bytes(b);return dest
 raise FileNotFoundError(name+' with frozen SHA256 not found')
def run(base,out):
 final=base/'LWKM_rebuilds/WB_Final_v01_20261208'; wb=base/'LWKM_rebuilds/WB_Integrated_v01_20261202/frank_1991_2020_WEL_v02'; dest=final/'frank_extended'; report=[]
 require(readj(final/'identity.json')==readj(H/'identity.json'),'Identity differs')
 manifest=readj(H/'frank_manifest.json'); require(readj(dest/'manifest.json')==manifest,'Frank manifest differs')
 with np.load(final/'spatial_index.npz',allow_pickle=False) as z: sid,hru,w,don=[z[k].copy() for k in ('svat','hru','area_m2','profile_source_svat')]
 require(len(sid)==len(set(sid))==427656 and np.all(w>0) and np.isfinite(w).all(),'Invalid SVAT population'); hu,g=np.unique(hru,return_inverse=True);require(len(hu)==10242,'HRU count')
 pos={int(k):i for i,k in enumerate(sid)}; hp={int(k):i for i,k in enumerate(hu)}; di=np.array([pos[int(k)] for k in don]); require(np.all(hru==hru[di]) and np.all(di[di]==di),'Invalid profile donors')
 member=find_asset(base,'SVAT_HRU.csv.gz',MEM_HASH,out); binding=find_asset(base,'SVAT_DONOR_QUALIFICATION.csv.gz',DON_HASH,out); schema=find_asset(base,'HRU_SCHEMA.csv.gz',SCHEMA_HASH,out)
 seen=set()
 for r in rows(member):
  k=int(r['svat']);require(k not in seen and hru[pos[k]]==int(r['HRU']),'Membership mismatch');seen.add(k)
 require(len(seen)==len(sid),'Missing members'); seen=set(); rawdon={};sus=set()
 for r in rows(binding):
  k=int(r['svat']);d=int(r['hru_cluster_donor_svat']);require(k not in seen and hru[pos[k]]==int(r['HRU'])==hru[pos[d]],'Donor mismatch');seen.add(k);rawdon[k]=d
  require(r['is_suspect'] in ('0','1'),'Invalid suspect flag')
  if r['is_suspect']=='1':sus.add(k)
  require(don[pos[k]]==(d if k in sus else k),'Profile donor differs')
 require(len(seen)==len(sid) and len(sus)==20934,'Donor population')
 reps={int(r['HRU']):int(r['svat_repr']) for r in rows(schema)};require(set(reps)==set(hu) and all(hru[pos[v]]==k for k,v in reps.items()),'Representative mismatch')
 affected={}
 for r in rows(H/'all_annual_residuals_over_100mm.csv'):
  if r['population']=='LWKM':affected.setdefault(int(r['SVAT']),[]).append(r)
 require(len(affected)==42,'Unexpected affected population')
 active={k:0 for k in affected};potential=active.copy()
 for k,d in rawdon.items():
  if d in affected and k!=d:potential[d]+=1;active[d]+=int(k in sus)
 with (out/'impact_42.csv').open('w',newline='',encoding='utf8') as f:
  cw=csv.writer(f);cw.writerow(['SVAT','HRU','is_representative','is_suspect','other_operational_targets','actual_replaced_targets','years_over_100mm','max_abs_mm_year'])
  for k,rr in sorted(affected.items()):
   h=int(hru[pos[k]]);cw.writerow([k,h,int(reps[h]==k),int(k in sus),potential[k],active[k],len(rr),max(abs(float(r['eight_term_available_residual_mm_year'])) for r in rr)])
 # Independently recompute climate values from annual arrays; verify all annual bytes and HRU decade hashes.
 annual_hash={r['file']:r['sha256'] for r in rows(H/'annual_output_hashes.csv')};require(len(annual_hash)==106,'Annual inventory')
 for name,digest in annual_hash.items():require(sha(final/'annual'/name)==digest,'Annual hash '+name)
 stamps=set()
 for r in rows(H/'decade_source_index.csv'):
  date=r['date'];require(date not in stamps,'Duplicate decade');stamps.add(date);require(sha(final/'hru_decades'/('DEC_'+date+'.npz'))==r['hru_sha256'],'HRU decade hash '+date)
 require(stamps=={f'{y}{m:02d}{d:02d}' for y in range(1970,2023) for m in range(1,13) for d in (10,20,calendar.monthrange(y,m)[1])},'Calendar coverage')
 climate={}
 for y in range(1991,2021):
  with np.load(final/'annual'/f'SVAT_{y}.npz',allow_pickle=False) as z:
   for k in CORE+['qdr_available','qmodf_before_drainage_available','eight_term_available_residual']:
    v=z[k+'_mm_year'];require(v.shape==sid.shape,'Annual array shape');climate[k]=climate.get(k,0)+v/30
 require(compare(climate['eight_term_available_residual'],sum(climate[k] for k in CORE)+climate['qdr_available']).all(),'Independent climate balance')
 source=readj(H/'wb_frank_manifest.json')['files']; base_extra=None
 for name,digest in manifest['files'].items():require(sha(dest/name)==digest and sha(wb/name)==source[name],'Frank hash '+name)
 for name in manifest['files']:
  if '_SVAT_' not in name:continue
  hn=name.replace('_SVAT_','_HRU_'); use=di if 'VERDACHT_VERVANGEN' in name else np.arange(len(sid)); seen=set()
  with (dest/name).open(encoding='utf-8-sig',newline='') as f,(wb/name).open(encoding='utf-8-sig',newline='') as b:
   r=csv.DictReader(f); old=csv.DictReader(b); hdr=r.fieldnames; require(hdr[:49]==old.fieldnames and len(hdr)==len(set(hdr)),'Schema '+name);extra=hdr[49:];vals={k:np.full(len(sid),np.nan) for k in extra}
   from itertools import zip_longest
   for row,o in zip_longest(r,old):
    require(row is not None and o is not None and all(row[k]==o[k] for k in hdr[:49]),'Original fields changed '+name);key=int(row[ID]);i=pos[key];require(key not in seen and abs(float(row[AREA])-w[i])<.001,'SVAT support');seen.add(key)
    for k in extra:vals[k][i]=number(row[k])
  require(len(seen)==len(sid),'Incomplete SVAT table')
  for k,v in climate.items():require(compare(vals[k+SUF],v[use]).all(),'Climate field '+name+' '+k)
  if base_extra is None:base_extra=vals
  else:
   for k,v in vals.items():require(compare(v,base_extra[k] if k.startswith('target_') else base_extra[k][use]).all(),'Profile field '+name+' '+k)
  ha=np.bincount(g,weights=w); expect={k:aggregate(v,g,w,'max' if 'max_abs' in k else 'mean') for k,v in vals.items()}; seen=set()
  with (dest/hn).open(encoding='utf-8-sig',newline='') as f,(wb/hn).open(encoding='utf-8-sig',newline='') as b:
   r=csv.DictReader(f);old=csv.DictReader(b);require(r.fieldnames==hdr and old.fieldnames==hdr[:49],'HRU schema');
   for row,o in zip_longest(r,old):
    require(row is not None and o is not None and all(row[k]==o[k] for k in hdr[:49]),'Original HRU fields changed');key=int(row[ID]);i=hp[key];require(key not in seen,'Duplicate HRU');seen.add(key)
    require(abs(float(row[AREA])-ha[i])<.001,'HRU area')
    for k in extra:require(bool(compare(number(row[k]),expect[k][i])),'HRU aggregate '+hn+' '+k+' '+str(key))
  require(len(seen)==len(hu),'Incomplete HRU table');report.append({'svat':name,'hru':hn,'rows':len(sid),'hrus':len(hu),'appended_fields':len(extra),'status':'PASS'});print('PASS',name,flush=True)
 (out/'table_checks.json').write_text(json.dumps(report,indent=2));return {'status':'PASS_TABLE_AND_IDENTITY_AUDIT','affected_svats':len(affected),'affected_representatives':sum(reps[int(hru[pos[k]])]==k for k in affected),'actual_replaced_targets':sum(active.values()),'full_closure':False,'strict_qdr_gate':'FAIL_UNCHANGED'}
def main():
 ap=argparse.ArgumentParser();ap.add_argument('--base',type=Path,default=BASE);a=ap.parse_args();stamp=datetime.datetime.now().strftime('%Y%m%d_%H%M%S');out=H/('audit_'+stamp);out.mkdir();status={}
 try: status=run(a.base,out)
 except Exception as e: status={'status':'FAIL','error':str(e),'traceback':traceback.format_exc()};print(status['traceback'])
 (out/'status.json').write_text(json.dumps(status,indent=2));target=H/('WB_Eindcontrole_report_'+stamp+'.zip')
 with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED) as z:
  for p in out.glob('*'):
   if p.suffix in ('.csv','.json'):z.write(p,p.name)
 print(target);return 0 if status['status'].startswith('PASS') else 2
if __name__=='__main__':sys.exit(main())
