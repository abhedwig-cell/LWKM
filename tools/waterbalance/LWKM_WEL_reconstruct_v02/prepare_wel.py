import zipfile, re, csv, io, pathlib, posixpath, collections, json, hashlib, datetime as dt, math, shlex, struct
base=pathlib.Path('/mnt/data'); out=base/'LWKM_WEL_reconstruct_v02'; z5=zipfile.ZipFile(base/'sources_005.zip'); names={n.lower():n for n in z5.namelist()}; epoch=dt.datetime(1970,1,1)
def lines(n):return all_members[n][0].read(all_members[n][1]).decode('latin1').splitlines()
def split(s):return [x.strip().strip('"').strip("'") for x in next(csv.reader([s],skipinitialspace=True))] if ',' in s else shlex.split(s,posix=False)
def num(s):return float(s.strip().replace('D','E').replace('d','e'))
def date(s):
 s=s.strip(); s=s.zfill(8); assert len(s) in (8,10,12,14),s
 return int((dt.datetime.strptime(s.ljust(14,'0'),'%Y%m%d%H%M%S')-epoch).total_seconds())
configs={}; geometry={}; run_details={}; source_hashes={}
zs=[zipfile.ZipFile(base/f'sources_{i:03}.zip') for i in range(1,5)]
member={n:z for z in zs for n in z.namelist()}
all_members={n.lower():(z,n) for z in zs+[z5] for n in z.namelist()}
names=all_members
for i in range(1,5):
 z=zipfile.ZipFile(base/f'sources_{i:03}.zip');
 for n in z.namelist():
  if not n.endswith('nhi.wel'):continue
  run=n.split('/')[0].removeprefix('run_run_'); raw=z.read(n); txt=raw.decode('latin1'); a=txt.splitlines(); cfg=[]
  idx=2; blocks=0
  while idx<len(a):
   if not a[idx].strip():idx+=1;continue
   assert a[idx].strip()=='1' and a[idx+1].lower().startswith('gcd '),(run,idx,a[idx:idx+3]); nsrc=int(a[idx+2]); b=[]; idx+=3
   for j in range(nsrc):
    l,k=map(int,a[idx].split()); m=re.fullmatch(r"open/close '([^']+)' fct=([^ ]+) \(free\) -1 scaling -1 -1",a[idx+1],re.I);assert m,(run,a[idx+1]); path=m[1].lower().replace('\\','/').split('/modflow/wel/')[1];b.append((l,k,num(m[2]),'wel_input/'+path));idx+=2
   if not cfg:cfg=b
   assert cfg==b,(run,blocks);blocks+=1
  configs[run]=tuple(cfg); source_hashes[n]=hashlib.sha256(raw).hexdigest(); d=n.rsplit('/',1)[0];
  packs={};
  for ext in ['dis','bas6','bcf6']:
   nn=d+'/nhi.'+ext; content=member[nn].read(nn).decode('latin1'); source_hashes[nn]=hashlib.sha256(member[nn].read(nn)).hexdigest(); packs[ext]=content
  geo=[]
  for ext,kind,pattern in [('dis','top',r'\\top\\'),('dis','bot',r'\\bot\\'),('bcf6','kd',r'\\kd\\'),('bas6','bnd',r'\\bnd\\')]:
   pp=[re.search("'([^']+)'",line)[1] for line in packs[ext].splitlines() if re.search(pattern,line,re.I)];assert len(pp)==8,(run,kind,pp)
   geo+= [(kind,j+1,p) for j,p in enumerate(pp)]
  geometry[run]=geo
  # Confirm model bounds, start and daily steps from run and DIS.
  rr=d.rsplit('/',1)[0]+'/nhi.run'; runlines=member[rr].read(rr).decode('latin1').splitlines(); assert runlines[5].split(',')[:5]==['0','300000','281000','625000','250'],(run,runlines[:6]); dis=packs['dis'].splitlines(); assert dis[1].split()[:3]==['8','1300','1124']; assert 'tbcheck' in dis[1].lower(); assert dis[2].split()==['1']*7+['0']; assert 'minkd' not in packs['bcf6'].splitlines()[0].lower(); assert packs['bcf6'].splitlines()[1].split()==['0']*8
  run_details[run]={'days':blocks,'start':runlines[1].split(',')[3],'cfg':len(cfg)}
assert len(set(tuple(g) for g in geometry.values()))==1
unique=list(dict.fromkeys(configs.values()));print('configs',len(unique),run_details,flush=True)
with (out/'geometry.csv').open('w',newline='') as f:
 w=csv.writer(f);w.writerow(['type','layer','path']);w.writerows(next(iter(geometry.values())))
with (out/'runs.csv').open('w',newline='') as f:
 w=csv.writer(f);w.writerow(['run','start','days','group']);w.writerows((k,run_details[k]['start'],run_details[k]['days'],unique.index(v)) for k,v in configs.items() if 'MS_daily' not in k)
# process only layer 0/1; other layer records cannot contribute to layer1. Preserve all source paths and factors in manifest.
with (out/'sources.csv').open('w',newline='') as f:
 w=csv.writer(f);w.writerow(['group','layer','system','factor','path']);w.writerows((g,*r) for g,c in enumerate(unique) for r in c)
ts_ids={}; ts_rows=[]; records=[]; skips=collections.Counter(); bad=[]; paths=[]
for g,c in enumerate(unique):
 for l,k,fct,n in c:
  if l not in (0,1):continue
  a=lines(n); nr=int(a[0]);nc=int(a[1]); iext,ext=split(a[nc+2]);iext=int(iext);ext=ext.lower();
  for j,line in enumerate(a[nc+3:nc+3+nr],1):
   v=split(line)
   try:
    x,y=map(num,v[:2]);zt,zb=(num(v[3]),num(v[4])) if l==0 else (0.,0.); q=0.; tid=-1
    if not (0-0.001<x<281000+0.001 and 300000-0.001<y<625000+0.001):skips['outside']+=1;continue
    if iext:
     p=posixpath.normpath(posixpath.join(posixpath.dirname(n),v[iext-1].replace('\\','/')+'.'+ext)).lower();assert p in names,p
     if p not in ts_ids:
      b=lines(p); nrow=int(b[0]);ncol=int(split(b[1])[0]); nodata=num(split(b[3])[1]); ev=[]
      for bl in b[2+ncol:2+ncol+nrow]:
       v2=split(bl); s=date(v2[0]); val=num(v2[1]); val=0. if val==nodata else val
       if not math.isfinite(val):raise ValueError('nonfinite q '+str(v2))
       ev.append((s,val))
      assert len(ev)==nrow,(p,len(ev),nrow)
      assert all(a[0]<=b[0] for a,b in zip(ev,ev[1:])),p
      ts_ids[p]=len(ts_rows);ts_rows.append(ev)
     tid=ts_ids[p]
    else:q=num(v[2])
    assert all(map(math.isfinite,[x,y,zt,zb,q,fct]))
    records.append((g,l,k,fct,x,y,zt,zb,q,tid,j))
   except Exception as e:bad.append((n,j,line,str(e)))
print('records',len(records),'series',len(ts_rows),'events',sum(map(len,ts_rows)),'skips',skips,'bad',len(bad),bad[:8],flush=True)
with (out/'parse_errors.csv').open('w',newline='') as f:
 w=csv.writer(f);w.writerow(['source','record','line','error']);w.writerows(bad)
if bad: raise SystemExit(2)
with (out/'records.csv').open('w',newline='') as f:
 w=csv.writer(f);w.writerow(['group','layer','system','factor','x','y','ztop','zbot','qstatic','series','record']);w.writerows(records)
with (out/'timeseries.bin').open('wb') as f:
 f.write(struct.pack('<i',len(ts_rows)))
 for ev in ts_rows:
  f.write(struct.pack('<i',len(ev)))
  for s,q in ev:f.write(struct.pack('<qf',s,q))
with (out/'timeseries_paths.csv').open('w',newline='') as f:
 w=csv.writer(f);w.writerow(['series','source']);w.writerows((i,p) for p,i in ts_ids.items())
(out/'preparation.json').write_text(json.dumps({'source_sha256':'9f50b09908a91cf2459899c128390dbff9bd4aa6f4cf84872a5537488ebb2ad9','package_sha256':source_hashes,'runs':run_details,'records':len(records),'series':len(ts_rows),'events':sum(map(len,ts_rows)),'outside_records':skips['outside']},indent=2))
