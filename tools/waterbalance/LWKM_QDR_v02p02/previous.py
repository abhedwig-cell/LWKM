"""LWKM: WEL source replacement 1991-2020 and extra-output diagnostics 2010-2019.
Uses the existing Deltaforge Python/NumPy on the LHM server. No source modification.
"""
from pathlib import Path
import argparse, calendar, csv, datetime as dt, gzip, hashlib, json, math, os, re, shutil, struct, sys, traceback, zipfile
import numpy as np

HERE=Path(__file__).resolve().parent
BASE=Path(r'G:\Projecten\2025\Release_LHM433\modelruns\runs_LWKM')
MASK=Path(r'E:\LHM_4.3.3\Data\2_Model_Input\modflow\bnd\ibound_l1.idf')
CELL=62500.0
N_SVAT=645582; N_SELECTED=427656; N_HRU=10242; N_SUSPECT=20934
MEMBER_SHA='e31dbfc767463180c36752d966b1991059b25221506b3c5a1402517f593287d9'
DONOR_SHA='193d53b856a0ff8b3f081a097edf9b94a0998de80eb220104d7bf005f4cd108e'
ID='SVAT/ HRU'; AREA='Opp_svat/ hru'; WEL='Onttrekkingen (uit laag 1)'; R0='Waterbalansfout overall'
MSW_TERMS=('bdgdecStot','bdgPm','bdgPsgw','bdgPssw','bdgETact','bdgQrun','bdgQmodf','bdgqdr','msw_qdrrdi','bdgqspgw')
ET_PARTS=('msw_Ebs','msw_Eic','msw_Epd','msw_Esp','msw_Tact')
MSW_SUM=MSW_TERMS+('msw_vcr','msw_Qinf','msw_qsim','msw_Tpot')+ET_PARTS
MSW_OTHER=('msw_sc1','msw_qsimcorrmf')
MSW_ROLES=MSW_SUM+MSW_OTHER
MF_PACK=('bdgdrn_sys1','bdgdrn_sys2','bdgdrn_sys3','bdgriv_sys1','bdgriv_sys2','bdgriv_sys3','bdgriv_sys4')
MF_ROLES=('bdgfff_new','bdgfrf_new','bdgghb_new','bdgwel_new','bdgghb_old','bdgbnd','bdgflf','bdgqlat_old')+MF_PACK
MF_SUM=tuple(k for k in MF_ROLES if k!='bdgbnd')+('qlat_new_candidate','qlat_new_minus_old','mf_available_old_ghb','mf_available_new_ghb')


def require(ok,message):
    if not ok: raise ValueError(message)

def sha(p):
    h=hashlib.sha256()
    with Path(p).open('rb') as f:
        for b in iter(lambda:f.read(4*1024*1024),b''): h.update(b)
    return h.hexdigest()

def read_json(p): return json.loads(Path(p).read_text(encoding='utf-8-sig'))

def emit_json(p,record):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True); t=p.with_name(p.name+'.partial')
    t.write_text(json.dumps(record,indent=2,ensure_ascii=False,allow_nan=False)+'\n',encoding='utf8');t.replace(p)

def read_rows(p):
    op=gzip.open if str(p).endswith('.gz') else open
    with op(p,'rt',encoding='utf-8-sig',newline='') as f:
        r=csv.DictReader(f)
        for row in r:
            require(None not in row and None not in row.values(),'Malformed CSV: '+str(p));yield row

def write_rows(p, fields, rows):
    p=Path(p); p.parent.mkdir(parents=True,exist_ok=True);tmp=p.with_name(p.name+'.partial')
    with tmp.open('w',encoding='utf8',newline='') as f:
        w=csv.writer(f);w.writerow(fields);w.writerows(rows)
    tmp.replace(p)

def save_npz(p, data):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True);tmp=p.with_name(p.name+'.partial')
    # Low compression level: faster than numpy.savez_compressed default.
    with zipfile.ZipFile(tmp,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=1,allowZip64=True) as z:
        for key,a in data.items():
            with z.open(key+'.npy','w',force_zip64=True) as f:
                np.lib.format.write_array(f,np.asarray(a),allow_pickle=False)
    tmp.replace(p)

def days(y0,y1):
    d=dt.date(y0,1,1);end=dt.date(y1,12,31)
    while d<=end:
        yield d.strftime('%Y%m%d');d+=dt.timedelta(days=1)

def decades(y0,y1):
    for y in range(y0,y1+1):
        for m in range(1,13):
            for lo,hi in ((1,10),(11,20),(21,calendar.monthrange(y,m)[1])):
                d=[f'{y}{m:02d}{i:02d}' for i in range(lo,hi+1)];yield d[-1],d

def catalog(p,root,roles,expected):
    out={k:{} for k in roles}
    for r in read_rows(p):
        k,d=r['series'],r['date'];require(k in out and d not in out[k],f'Unexpected/duplicate {k} {d}')
        out[k][d]=root / r['path']
    for k in roles:require(set(out[k])==set(expected),'Missing/extra dates '+k)
    return out

def load_wel():
    v=read_json(HERE/'wel_validation.json')
    require(v['status']=='PASS_CANDIDATE' and v['reference_days']==7304 and all(v[k]==0 for k in ('exceeds_tolerance','uncovered_nonzero','mask_differences','invalid_input_records')),'WEL validation does not qualify as candidate')
    out={}
    for r in read_rows(HERE/'wel_manifest.csv'):
        d=r['date'];require(d not in out,'Duplicate WEL date '+d);out[d]=(r['source_type'],Path(r['path']))
    require(set(out)==set(days(1970,2025)),'WEL historical calendar not complete')
    return out

class Raster:
    def __init__(self,path):
        self.path=Path(path)
        with self.path.open('rb') as f:
            raw=f.read(4);require(len(raw)==4,'Short IDF '+str(path));magic=struct.unpack('<i',raw)[0]
            require(magic in (1271,2295,2296),'Unrecognized IDF '+str(path));double=magic!=1271
            if double: f.read(4)
            self.nx,self.ny=struct.unpack('<2q' if double else '<2i',f.read(16 if double else 8))
            self.x0,self.x1,self.y0,self.y1,_,_,self.nodata=struct.unpack('<7d' if double else '<7f',f.read(56 if double else 28))
            neq,tb=f.read(2);f.read(6 if double else 2)
            require(neq==0,'Non-equidistant IDF '+str(path));self.dx,self.dy=struct.unpack('<2d' if double else '<2f',f.read(16 if double else 8))
            if tb:f.read(16 if double else 8)
            off=f.tell()
            require(0<self.nx<=10000 and 0<self.ny<=10000 and abs(self.dx-250)<1e-6 and abs(self.dy-250)<1e-6 and abs(self.x1-self.x0-self.nx*self.dx)<.01 and abs(self.y1-self.y0-self.ny*self.dy)<.01,'Unexpected geometry '+str(path))
            count=self.nx*self.ny;typ='<f8' if double else '<f4';self.data=np.fromfile(f,dtype=typ,count=count).reshape((self.ny,self.nx))
            require(self.path.stat().st_size==off+count*self.data.dtype.itemsize,'Unexpected IDF payload '+str(path))
        missing=(self.data==self.nodata)|(np.isnan(self.data)&np.isnan(self.nodata))
        require(not np.any((~missing)&((~np.isfinite(self.data))|(np.abs(self.data)>=1e35))),'Invalid non-NoData values '+str(path))
        self.geo=(self.nx,self.ny,self.x0,self.y1,self.dx,self.dy)
    def valid(self):return np.isfinite(self.data)&(self.data!=self.nodata)&(np.abs(self.data)<1e35)

class Sampler:
    def __init__(self,x,y): self.x=x;self.y=y;self.cache={}
    def sample(self,r):
        if r.geo not in self.cache:
            cf=(self.x-r.x0)/r.dx-.5;rf=(r.y1-self.y)/r.dy-.5
            c=np.rint(cf).astype(np.int64);rr=np.rint(rf).astype(np.int64)
            require(np.all(np.abs(c-cf)<1e-6)&np.all(np.abs(rr-rf)<1e-6),'Off-grid target '+str(r.path))
            inside=(c>=0)&(c<r.nx)&(rr>=0)&(rr<r.ny);self.cache[r.geo]=(rr[inside],c[inside],inside)
        rr,c,inside=self.cache[r.geo];a=np.full(len(self.x),np.nan);vals=r.data[rr,c].astype(np.float64);valid=np.isfinite(vals)&(vals!=r.nodata)&(np.abs(vals)<1e35);a[inside]=np.where(valid,vals,np.nan)
        return a,inside

def area_data(path):
    ids=[];area=[];x=[];y=[]
    with path.open('r',encoding='utf-8-sig',errors='replace') as f:
        for i,line in enumerate(f,1):
            a=line.strip().replace(',','.').split()
            if not a or not re.fullmatch(r'\d+',a[0]):continue
            require(len(a)==14,'area_svat column count at '+str(i));ids.append(int(a[0]));area.append(float(a[1]));x.append(float(a[9]));y.append(float(a[10]))
    ids=np.asarray(ids,dtype=np.int64);area=np.asarray(area,dtype=np.float64);x=np.asarray(x);y=np.asarray(y)
    require(len(ids)==N_SVAT and len(np.unique(ids))==N_SVAT and len(set(zip(x,y)))==N_SVAT and np.all(np.isfinite(area)) and np.all(area>0),'Unexpected SVAT population/area')
    return ids,area,x,y

def find_data(base,explicit,out):
    if explicit: candidates=[explicit/'SVAT_HRU.csv.gz']
    else:
        # Only the tools tree, not the model data or output trees.
        candidates=list((base/'LWKM_tools').rglob('SVAT_HRU.csv.gz'))
    for p in candidates:
        d=p.parent/'SVAT_DONOR_QUALIFICATION.csv.gz'
        if p.is_file() and d.is_file() and sha(p)==MEMBER_SHA and sha(d)==DONOR_SHA:return p.parent
    if not explicit:
        for p in (base/'LWKM_tools').rglob('LWKM_Frank_Verdachte_SVATs_v08.zip'):
            with zipfile.ZipFile(p) as z:
                names={Path(n).name:n for n in z.namelist() if Path(n).name in ('SVAT_HRU.csv.gz','SVAT_DONOR_QUALIFICATION.csv.gz')}
                if len(names)!=2:continue
                payload={k:z.read(v) for k,v in names.items()}
                if hashlib.sha256(payload['SVAT_HRU.csv.gz']).hexdigest()!=MEMBER_SHA or hashlib.sha256(payload['SVAT_DONOR_QUALIFICATION.csv.gz']).hexdigest()!=DONOR_SHA:continue
                target=out/'frozen_v08_data';target.mkdir(exist_ok=True)
                for k,v in payload.items():(target/k).write_bytes(v)
                return target
    raise FileNotFoundError('Frozen v08 data files not found. Use --data with the original v08 data directory. No substitute membership accepted.')

def membership(data,ids,area,x,y):
    lookup={int(k):i for i,k in enumerate(ids)}; rows=list(read_rows(data/'SVAT_HRU.csv.gz'));rows.sort(key=lambda r:int(r['svat']))
    sid=np.array([int(r['svat']) for r in rows],dtype=np.int64);hru=np.array([int(r['HRU']) for r in rows],dtype=np.int64);ix=np.array([lookup[int(k)] for k in sid],dtype=np.int64)
    require(len(sid)==N_SELECTED and len(np.unique(sid))==N_SELECTED and len(np.unique(hru))==N_HRU,'Unexpected frozen membership')
    require(np.all(x[ix]==[float(r['x']) for r in rows]) and np.all(y[ix]==[float(r['y']) for r in rows]),'Membership coordinates differ from run-local area_svat')
    pos={int(k):i for i,k in enumerate(sid)};don=np.arange(len(sid));seen=set();sus=0
    for r in read_rows(data/'SVAT_DONOR_QUALIFICATION.csv.gz'):
        k=int(r['svat']);i=pos[k];j=pos[int(r['hru_cluster_donor_svat'])];require(k not in seen and hru[i]==hru[j]==int(r['HRU']),'Invalid donor binding');seen.add(k)
        require(r['is_suspect'] in ('0','1'),'Invalid suspect flag')
        if r['is_suspect']=='1': don[i]=j;sus+=1
    require(len(seen)==N_SELECTED and sus==N_SUSPECT and np.all(don[don]==don),'Incomplete or recursive donor binding')
    _,group=np.unique(hru,return_inverse=True)
    return dict(sid=sid,hru=hru,ix=ix,don=don,pos=pos,group=group,area=area[ix])

def source_sig(paths):
    h=hashlib.sha256()
    for p in paths:
        s=p.stat();h.update(f'{p}|{s.st_size}|{s.st_mtime_ns}\n'.encode('utf8'))
    return h.hexdigest()

def identity(out,record):
    p=out/'identity.json'
    if p.exists():require(read_json(p)==record,'Output identity differs. Choose a new --out directory.')
    else:emit_json(p,record)

def cache_read(p,receipt,sig):
    if not receipt.exists(): return None # partial files may be safely regenerated
    r=read_json(receipt);require(p.is_file() and r['signature']==sig and r['sha256']==sha(p),'Checkpoint identity/hash changed '+str(p));return r

def climate_wel(out,wel,ref,svat_sampler):
    folder=out/'wel_climate';folder.mkdir(exist_ok=True);total=np.zeros(len(ref['sid']),dtype=np.float64)
    stats=[]
    for y in range(1991,2021):
        dates=list(days(y,y));paths=[wel[d][1] for d in dates];sig=source_sig(paths);p=folder/f'{y}.npz';receipt=p.with_suffix('.json')
        r=cache_read(p,receipt,sig)
        if r is not None:
            with np.load(p) as z:a=z['wel_m3'];require(np.array_equal(z['svat'],ref['sid']),'WEL checkpoint SVAT order differs')
        else:
            a=np.zeros(len(ref['sid']),dtype=np.float64)
            for path in paths:
                v,_=svat_sampler.sample(Raster(path));require(np.isfinite(v).all(),'WEL NoData at selected SVAT '+str(path));a+=v
            require(sig==source_sig(paths),'WEL sources changed during read '+str(y));save_npz(p,{'svat':ref['sid'],'wel_m3':a});r={'signature':sig,'sha256':sha(p),'days':len(dates),'sum_selected_m3':float(a.sum())};emit_json(receipt,r)
        total+=a;stats.append((y,len(dates),float(a.sum()),r['signature']));print('WEL climate',y,'complete',flush=True)
    write_rows(out/'reports'/'wel_climate_years.csv',['year','days','selected_cell_net_m3','metadata_signature'],stats)
    return total*1000/(30*CELL)

VARIANTS=[('A','svat_lwkm_hru_v07','FRANK_SVAT_LWKM_1991_2020.csv','FRANK_HRU_LWKM_1991_2020.csv'),('B','svat_lwkm_hru_v07','FRANK_SVAT_LWKM_FLEVOLAND_1991_2020.csv','FRANK_HRU_LWKM_FLEVOLAND_1991_2020.csv'),('C','svat_lwkm_hru_verdacht_v08','FRANK_SVAT_LWKM_VERDACHT_VERVANGEN_1991_2020.csv','FRANK_HRU_LWKM_VERDACHT_VERVANGEN_1991_2020.csv'),('D','svat_lwkm_hru_verdacht_v08','FRANK_SVAT_LWKM_FLEVOLAND_VERDACHT_VERVANGEN_1991_2020.csv','FRANK_HRU_LWKM_FLEVOLAND_VERDACHT_VERVANGEN_1991_2020.csv')]

def number(t):
    v=float(t);require(math.isfinite(v),'Nonfinite numeric field');return v

def close(a,b,tol=2e-5):return np.allclose(a,b,rtol=2e-10,atol=tol,equal_nan=False)

def verified_table(root,folder,name):
    p=root/'frank_export_eindtabel'/folder/name
    if folder.endswith('v07'):
        m=read_json(p.parent/'MANIFEST_FRANK_LWKM_HRU_V07.json');require(m.get('status')=='COMPLETE_BOOKKEEPING_COMPARISON_NOT_NEW_MODEL_RUN','v07 not complete');rec=m['tables']['outputs'][name]
    else:
        m=read_json(p.parent/'MANIFEST_FRANK_VERDACHT_V08.json');require(m.get('status')=='COMPLETE_DERIVED_DONOR_COMPARISON','v08 not complete');rec=m['files'][name]
    h=sha(p);require(h==rec['sha256'],'Source Frank hash mismatch '+str(p));return p,h

def load_frank(p,ref):
    oldw=np.full(N_SELECTED,np.nan);oldr=np.full(N_SELECTED,np.nan);oldarea=np.full(N_SELECTED,np.nan);seen=set()
    with p.open('r',encoding='utf-8-sig',newline='') as f:
        r=csv.DictReader(f);hdr=r.fieldnames;require(len(hdr)==49 and all(k in hdr for k in (ID,AREA,WEL,R0)),'Unexpected Frank schema '+str(p))
        for row in r:
            k=int(row[ID]);i=ref['pos'][k];require(k not in seen,'Duplicate SVAT '+str(k));seen.add(k);oldw[i]=number(row[WEL]);oldr[i]=number(row[R0]);oldarea[i]=number(row[AREA])
    require(len(seen)==N_SELECTED and np.all(oldarea>0) and close(oldarea,ref['area'],tol=.001),'Actual Frank target area differs from run-local area_svat')
    return hdr,oldw,oldr,oldarea

def aggregate(vals,ref,area):
    g=ref['group'];n=int(g.max())+1;return np.bincount(g,weights=vals*area,minlength=n)/np.bincount(g,weights=area,minlength=n)

def rewrite_frank(out,root,ref,new):
    final=out/'frank_1991_2020_WEL_v02';temp=out/'frank_1991_2020_WEL_v02.partial'
    inputs={}
    for k,folder,s,h in VARIANTS:
        for name in (s,h):p,dig=verified_table(root,folder,name);inputs[name]=(p,dig)
    if final.exists():
        m=read_json(final/'manifest.json');require(m['sources']=={k:v[1] for k,v in inputs.items()},'Existing Frank source hash changed');require(all(sha(final/k)==v for k,v in m['files'].items()),'Existing Frank output hash changed');return
    if temp.exists():shutil.rmtree(temp) # only our own unpublished, generated output; protected by RUNNING.lock
    temp.mkdir()
    originals={};results={};files={};details=[];hru_ids=np.unique(ref['hru']);hru_pos={int(k):i for i,k in enumerate(hru_ids)}
    for k,folder,s,h in VARIANTS:
        sp,ssha=inputs[s];hp,hsha=inputs[h];hdr,oldw,oldr,area=load_frank(sp,ref);originals[k]=(oldw,oldr)
        if k=='B':require(close(oldw,originals['A'][0]),'Flevoland WEL should be unchanged')
        if k in ('C','D'):
            parent='A' if k=='C' else 'B';ow,orr=originals[parent];require(close(oldw,ow[ref['don']]) and close(oldr,orr[ref['don']]),'Existing donor WEL/R0 does not match frozen donor profile '+k)
        nw=new if k in ('A','B') else new[ref['don']];delta=nw-oldw;nr=oldr+delta
        with sp.open('r',encoding='utf-8-sig',newline='') as fi,(temp/s).open('w',encoding='utf8',newline='') as fo:
            reader=csv.DictReader(fi);w=csv.DictWriter(fo,hdr);w.writeheader()
            for row in reader:
                i=ref['pos'][int(row[ID])];row[WEL]=format(nw[i],'.15g');row[R0]=format(nr[i],'.15g');w.writerow(row)
        oldwh,oldrh=aggregate(oldw,ref,area),aggregate(oldr,ref,area);newwh,newrh=aggregate(nw,ref,area),aggregate(nr,ref,area)
        with hp.open('r',encoding='utf-8-sig',newline='') as fi,(temp/h).open('w',encoding='utf8',newline='') as fo:
            reader=csv.DictReader(fi);require(reader.fieldnames==hdr,'HRU schema differs');w=csv.DictWriter(fo,hdr);w.writeheader();seen=set()
            for row in reader:
                key=int(row[ID]);i=hru_pos[key];require(key not in seen,'Duplicate HRU');seen.add(key)
                require(close(number(row[WEL]),oldwh[i]) and close(number(row[R0]),oldrh[i]),'Original HRU WEL/R0 does not reproduce original SVAT weighting '+k+' '+str(key))
                row[WEL]=format(newwh[i],'.15g');row[R0]=format(newrh[i],'.15g');w.writerow(row)
            require(len(seen)==N_HRU,'Missing HRUs')
        files[s]=sha(temp/s);files[h]=sha(temp/h);results[k]=(nw,nr)
        details.append((k,int(np.count_nonzero(np.abs(delta)>1e-6)),float(np.max(np.abs(delta))),float(np.average(delta,weights=area)),float(np.sum(delta)*CELL/1000) if k in ('A','B') else '',float(np.average(np.abs(oldr),weights=area)),float(np.average(np.abs(nr),weights=area))))
        print('Frank WEL variant',k,'complete',flush=True)
    require(all(sha(p)==h for p,h in inputs.values()),'Original Frank sources changed')
    emit_json(temp/'manifest.json',{'status':'COMPLETE_WEL_ONLY_RECOMPUTATION_NOT_FULL_BALANCE','period':'1991-2020','sources':{k:v[1] for k,v in inputs.items()},'files':files,'wel_manifest_sha256':sha(HERE/'wel_manifest.csv'),'method':'Replace signed full-cell WEL from daily source manifest. R0_new=R0_old+WEL_new-WEL_old. Preserve all other columns; for C/D use original frozen donor WEL. HRU uses actual target SVAT area. No new closure claim.'})
    temp.rename(final)
    write_rows(out/'reports'/'frank_wel_effect.csv',['variant','changed_svats','max_abs_delta_mm_y','target_area_weighted_delta_mm_y','unique_cell_delta_m3_y_before_donor','old_area_weighted_abs_R0_mm_y','new_area_weighted_abs_R0_mm_y'],details)
    delta=new-originals['A'][0];ix=np.argsort(np.abs(delta))[-1000:][::-1]
    write_rows(out/'reports'/'frank_top1000_wel_changes.csv',['svat','hru','old_wel_mm_y','new_wel_mm_y','delta_mm_y','old_R0_mm_y','new_R0_mm_y'],((int(ref['sid'][i]),int(ref['hru'][i]),originals['A'][0][i],new[i],delta[i],originals['A'][1][i],results['A'][1][i]) for i in ix))


def finite_sum(a):return float(np.sum(a[np.isfinite(a)],dtype=np.float64))
def stats(a,area=None):
    good=np.isfinite(a);v=a[good];r={'valid':int(good.sum()),'missing':int((~good).sum()),'sum':finite_sum(v),'abs_sum':finite_sum(np.abs(v)),'max_abs':float(np.max(np.abs(v))) if len(v) else None}
    if area is not None:r.update(valid_area_m2=float(area[good].sum()),weighted_sum=float(np.dot(v,area[good])),weighted_abs_sum=float(np.dot(np.abs(v),area[good])))
    return r

def full_grid(r,mask):
    # align to mask using coordinates; unknown outside raster extent, never resample
    ox=(r.x0-mask.x0)/mask.dx;oy=(mask.y1-r.y1)/mask.dy;x=int(round(ox));y=int(round(oy));require(abs(x-ox)<1e-6 and abs(y-oy)<1e-6,'Unaligned MF raster '+str(r.path))
    dest=np.full((mask.ny,mask.nx),np.nan);inside=np.zeros(dest.shape,dtype=bool)
    x0=max(x,0);y0=max(y,0);x1=min(x+r.nx,mask.nx);y1=min(y+r.ny,mask.ny)
    if x0<x1 and y0<y1:
        val=r.data[y0-y:y1-y,x0-x:x1-x];good=np.isfinite(val)&(val!=r.nodata)&(np.abs(val)<1e35);dest[y0:y1,x0:x1]=np.where(good,val,np.nan);inside[y0:y1,x0:x1]=True
    return dest,inside

def face_candidate(frf,fff,active):
    # BBC09 current-minus-previous; new Deltares faces are compared to historical QLAT.
    # Missing active cell or active predecessor stays unknown, inactive predecessor=0.
    def diff(a,axis):
        cur=a.copy();prev=np.zeros(a.shape);pa=np.zeros(a.shape,dtype=bool)
        if axis==1:prev[:,1:]=a[:,:-1];pa[:,1:]=active[:,:-1]
        else:prev[1:,:]=a[:-1,:];pa[1:,:]=active[:-1,:]
        prev=np.where(pa,prev,0.0);return np.where(active,cur-prev,np.nan)
    return diff(frf,1)+diff(fff,0)

def package(a,inside,active):
    # Prior Frank contract: missing values within package footprint = no stress.
    # Outside file extent is unknown, not zero. Preserve coverage separately.
    return np.where(active&inside,np.where(np.isfinite(a),a,0.0),np.nan)

def weighted_hru(vals,ref,area=None):
    if area is None:area=ref['area']
    v=vals[ref['ix']];g=ref['group'];n=int(g.max())+1;valid=np.isfinite(v);weight=np.bincount(g,weights=area,minlength=n);coverage=np.bincount(g,weights=area*valid,minlength=n);s=np.bincount(g,weights=np.where(valid,v,0)*area,minlength=n)
    complete=np.isclose(coverage,weight,rtol=1e-12,atol=1e-4)
    return np.where(complete,s/weight,np.nan),coverage,np.where(complete,s,np.nan)

def hru_csv(path,fields,ref):
    hids=np.unique(ref['hru']);keys=list(fields);write_rows(path,['HRU']+keys,((int(h),*(format(float(fields[k][i]),'.15g') if np.isfinite(fields[k][i]) else '' for k in keys)) for i,h in enumerate(hids)))

def process_decade(stamp,ds,meta,mf,mask,active,ids,area,x,y,ref,svat_sampler,mf_ix):
    m={k:svat_sampler.sample(Raster(meta[k][stamp]))[0] for k in MSW_ROLES}
    m['msw7']=sum(m[k] for k in MSW_TERMS[:7]);m['msw_reconstructed_vcr']=-sum(m[k] for k in MSW_TERMS);m['msw_residual_including_vcr']=m['msw_vcr']-m['msw_reconstructed_vcr']
    # ET components exported as positive in standard Frank interpretation; save both sign hypotheses explicitly.
    m['et_component_sum']=sum(m[k] for k in ET_PARTS)
    m['et_reconcile_if_components_positive']=m['bdgETact']+m['et_component_sum'];m['et_reconcile_if_components_signed']=m['bdgETact']-m['et_component_sum']
    n=int(active.sum());acc={k:np.zeros(n,dtype=np.float64) for k in MF_SUM};counts={k:np.zeros(n,dtype=np.uint8) for k in MF_SUM};raw_counts={k:np.zeros(n,dtype=np.uint8) for k in MF_ROLES if k!='bdgbnd'}
    day_stats=[];bnd_stats=[];bnd_examples=[]
    for day in ds:
        f={}
        for k in MF_ROLES:
            rr=Raster(mf[k][day])
            if k=='bdgbnd':
                good=rr.valid();nz=good&(rr.data!=0);nonzero=rr.data[nz];bnd_stats.append((day,int(good.sum()),int(len(nonzero)),float(np.max(np.abs(nonzero))) if len(nonzero) else 0.0))
                for r,c in np.argwhere(nz)[:1000]:
                    value=rr.data[r,c];bits=value.tobytes().hex();bnd_examples.append((day,rr.x0+(int(c)+.5)*rr.dx,rr.y1-(int(r)+.5)*rr.dy,float(value),bits))
                continue
            a,inside=full_grid(rr,mask);raw_counts[k]+=np.isfinite(a[active]);f[k]=package(a,inside,active) if k in MF_PACK or k in ('bdgghb_old','bdgghb_new') else np.where(active,a,np.nan)
        require(np.isfinite(f['bdgwel_new'][active]).all(),'Native WEL missing active cell '+day)
        # QLAT candidate with explicit old reference, not automatic physical admission.
        f['qlat_new_candidate']=face_candidate(f['bdgfrf_new'],f['bdgfff_new'],active);f['qlat_new_minus_old']=f['qlat_new_candidate']-f['bdgqlat_old']
        # Available-term budget, excludes true MODFLOW storage, RCH/coupling and unqualified BND.
        old=f['bdgflf']+f['bdgqlat_old']+f['bdgwel_new']+f['bdgghb_old']+sum(f[k] for k in MF_PACK)
        new=f['bdgflf']+f['qlat_new_candidate']+f['bdgwel_new']+f['bdgghb_new']+sum(f[k] for k in MF_PACK)
        f['mf_available_old_ghb']=old;f['mf_available_new_ghb']=new
        for k in MF_SUM:
            a=f[k][active];valid=np.isfinite(a);acc[k]+=np.where(valid,a,0);counts[k]+=valid
        q=f['qlat_new_minus_old'][active];gh=(f['bdgghb_new']-f['bdgghb_old'])[active]
        day_stats.append((day,int(np.isfinite(q).sum()),finite_sum(q),finite_sum(np.abs(q)),stats(q)['max_abs'],int(np.isfinite(gh).sum()),finite_sum(gh),finite_sum(np.abs(gh)),finite_sum(f['bdgwel_new'][active])))
    for k in MF_SUM:acc[k][counts[k]!=len(ds)]=np.nan
    # Map full-cell budget to SVATs. NoData outside active MF support stays NaN.
    svmf={}
    for k,a in acc.items():
        v=np.full(len(ids),np.nan);inside=mf_ix>=0;v[inside]=a[mf_ix[inside]];svmf[k]=v
    s6=sum(m[k] for k in MSW_TERMS[:6])*area
    m['coupled_available_old_m3']=s6+svmf['mf_available_old_ghb']
    m['coupled_available_new_m3']=s6+svmf['mf_available_new_ghb']
    # HRU products: MetaSWAP depth over SVAT support, full-cell MF raw volumes and area-weighted cell-equivalent mm.
    h={};g=ref['group'];nhr=len(np.unique(ref['hru']))
    for k,a in m.items():
        if k.startswith('coupled_'):continue
        mean,cov,vol=weighted_hru(a,ref);h[k+'_raw_area_mean']=mean;h[k+'_covered_area_m2']=cov
        if k not in MSW_OTHER:h[k+'_area_integral']=vol
    for k,a in svmf.items():
        v=a[ref['ix']];ok=np.isfinite(v);count=np.bincount(g,weights=ok,minlength=nhr);total=np.bincount(g,weights=np.where(ok,v,0),minlength=nhr);ncell=np.bincount(g,minlength=nhr)
        h[k+'_m3_complete']=np.where(count==ncell,total,np.nan);h[k+'_valid_cells']=count
        mean,_,_=weighted_hru(a*1000/CELL,ref);h[k+'_area_weighted_cell_mm']=mean
    for k in ('coupled_available_old_m3','coupled_available_new_m3'):
        a=m[k];v=a[ref['ix']];ok=np.isfinite(v);count=np.bincount(g,weights=ok,minlength=nhr);total=np.bincount(g,weights=np.where(ok,v,0),minlength=nhr);h[k+'_sum_complete']=np.where(count==np.bincount(g,minlength=nhr),total,np.nan)
    report={'date_end':stamp,'days':len(ds),'msw':{k:stats(a,area if not k.startswith('coupled_') else None) for k,a in m.items()},'mf':{k:stats(a) for k,a in acc.items()},'mf_native_valid_cell_days':{k:int(a.sum(dtype=np.int64)) for k,a in raw_counts.items()},'mf_complete_cell_counts':{k:int((a==len(ds)).sum()) for k,a in counts.items()},'bnd':{'days':len(bnd_stats),'nonzero_cells_min':min(x[2] for x in bnd_stats),'nonzero_cells_max':max(x[2] for x in bnd_stats),'max_raw_abs':max(x[3] for x in bnd_stats)}}
    return m,acc,counts,raw_counts,h,report,day_stats,bnd_stats,bnd_examples


def diagnostics(out,meta,mf,mask,ids,area,x,y,ref):
    active=mask.valid()&(mask.data>0);require(active.any(),'Empty active mask');grid_index=np.full(active.shape,-1,dtype=np.int32);grid_index[active]=np.arange(int(active.sum()),dtype=np.int32)
    c=np.rint((x-mask.x0)/mask.dx-.5).astype(np.int64);r=np.rint((mask.y1-y)/mask.dy-.5).astype(np.int64);require(np.all(np.abs((x-mask.x0)/mask.dx-.5-c)<1e-6) and np.all(np.abs((mask.y1-y)/mask.dy-.5-r)<1e-6),'SVAT not aligned with IBOUND')
    inside=(c>=0)&(c<mask.nx)&(r>=0)&(r<mask.ny);mf_ix=np.full(len(ids),-1,dtype=np.int32);mf_ix[inside]=grid_index[r[inside],c[inside]]
    folder=out/'diagnostic_2010_2019';folder.mkdir(exist_ok=True);save_npz(folder/'spatial_index.npz',{'svat':ids,'area_m2':area,'x':x,'y':y,'mf_active_row_col':np.argwhere(active),'mf_geometry':mask.geo,'svat_to_mf_active_index':mf_ix,'selected_svat_index':ref['ix'],'selected_hru':ref['hru'],'hru_ids':np.unique(ref['hru'])})
    sampler=Sampler(x,y);year_ms={};year_mf={};year_h={};reports=[];annual_reports=[];all_daily=[];all_bnd=[];all_bnd_examples=[]
    for stamp,ds in decades(2010,2019):
        paths=[meta[k][stamp] for k in MSW_ROLES]+[mf[k][d] for d in ds for k in MF_ROLES];sig=source_sig(paths);p=folder/f'DEC_{stamp}.npz';receipt=p.with_suffix('.json');rr=cache_read(p,receipt,sig)
        if rr:
            with np.load(p) as z:
                m={k[4:]:z[k] for k in z.files if k.startswith('msw_')};a={k[3:]:z[k] for k in z.files if k.startswith('mf_') and not k.startswith('mf_count_') and not k.startswith('mf_raw_count_')};h={k[4:]:z[k] for k in z.files if k.startswith('hru_')}
            report=rr['report'];daily=rr['daily'];bnd=rr['bnd'];bnd_examples=rr['bnd_examples']
        else:
            m,a,cnt,rawcnt,h,report,daily,bnd,bnd_examples=process_decade(stamp,ds,meta,mf,mask,active,ids,area,x,y,ref,sampler,mf_ix)
            require(sig==source_sig(paths),'Sources changed during decade '+stamp)
            save_npz(p,{**{'msw_'+k:v for k,v in m.items()},**{'mf_'+k:v for k,v in a.items()},**{'mf_count_'+k:v for k,v in cnt.items()},**{'mf_raw_count_'+k:v for k,v in rawcnt.items()},**{'hru_'+k:v for k,v in h.items()}})
            emit_json(receipt,{'signature':sig,'sha256':sha(p),'report':report,'daily':daily,'bnd':bnd,'bnd_examples':bnd_examples})
        reports.append(report);all_daily.extend(daily);all_bnd.extend(bnd);all_bnd_examples.extend(bnd_examples)
        # Additive fluxes and residuals only. SC1 kept as end value, not summed;
        # Qsimcorrmf raw decade values kept, annual semantics intentionally not assumed.
        for k,v in m.items():
            if k in MSW_OTHER:continue
            if k not in year_ms:year_ms[k]=v.copy()
            else:year_ms[k]+=v
        for k,v in a.items():
            if k not in year_mf:year_mf[k]=v.copy()
            else:year_mf[k]+=v
        for k,v in h.items():
            if 'covered_area_m2' in k or 'valid_cells' in k or any(k.startswith(q+'_') for q in MSW_OTHER):continue
            if k not in year_h:year_h[k]=v.copy()
            else:year_h[k]+=v
        print('Waterbalance decade',stamp,'MSW complete',report['msw']['msw_residual_including_vcr']['valid'],'MF candidate QLAT complete',report['mf']['qlat_new_candidate']['valid'],flush=True)
        if stamp.endswith('1231'):
            yr=stamp[:4];year_ms['msw_sc1_end']=m['msw_sc1'];year_h['msw_sc1_end_raw_area_mean']=h['msw_sc1_raw_area_mean'];save_npz(folder/f'YEAR_{yr}.npz',{**{'msw_'+k:v for k,v in year_ms.items()},**{'mf_'+k:v for k,v in year_mf.items()}});hru_csv(folder/f'HRU_{yr}.csv',year_h,ref)
            annual_reports.append({'year':int(yr),'msw':{k:stats(v,area if not k.startswith('coupled_') else None) for k,v in year_ms.items()},'mf':{k:stats(v) for k,v in year_mf.items()}});year_ms={};year_mf={};year_h={}
            emit_json(out/'reports'/'annual_diagnostics.json',annual_reports)
    emit_json(out/'reports'/'decade_diagnostics.json',reports)
    write_rows(out/'reports'/'mf_daily_diagnostics.csv',['date','qlat_common_valid','qlat_delta_sum','qlat_delta_abs_sum','qlat_delta_max_abs','ghb_common_valid','ghb_delta_sum','ghb_delta_abs_sum','native_wel_net_m3_day'],all_daily)
    write_rows(out/'reports'/'bnd_daily.csv',['date','valid_cells','nonzero_cells','max_abs_raw'],all_bnd)
    write_rows(out/'reports'/'bnd_nonzero_examples.csv',['date','x','y','value','little_endian_hex'],all_bnd_examples)


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--base',type=Path,default=BASE);p.add_argument('--out',type=Path);p.add_argument('--data',type=Path);p.add_argument('--mask',type=Path,default=MASK);p.add_argument('--area',type=Path);p.add_argument('--phase',choices=['all','frank','diagnostics'],default='all');args=p.parse_args()
    base=args.base;root=base/'LWKM_run_resultaten_totaal';out=args.out or base/'LWKM_rebuilds'/'WB_Integrated_v01_20261202';out.mkdir(parents=True,exist_ok=True);(out/'reports').mkdir(exist_ok=True)
    lock=out/'RUNNING.lock';fd=os.open(str(lock),os.O_CREAT|os.O_EXCL|os.O_WRONLY);os.close(fd);status={'status':'IN_PROGRESS','phases':{},'output':str(out)}
    try:
        for row in read_rows(HERE/'package_sha256.csv'):
            require(sha(HERE/row['file'])==row['sha256'],'Package checksum mismatch '+row['file'])
        area_file=args.area or base/'run_1970_1979'/'metaswap'/'area_svat.inp';ids,area,x,y=area_data(area_file);data=find_data(base,args.data,out);ref=membership(data,ids,area,x,y);mask=Raster(args.mask);wel=load_wel()
        identity(out,{'code_sha256':sha(HERE/'run.py'),'wel_manifest_sha256':sha(HERE/'wel_manifest.csv'),'meta_sha256':sha(HERE/'meta.csv'),'mf_sha256':sha(HERE/'mf.csv'),'area_path':str(area_file),'area_sha256':sha(area_file),'mask_path':str(args.mask),'mask_sha256':sha(args.mask),'membership_sha256':MEMBER_SHA,'donor_sha256':DONOR_SHA,'base':str(base)})
        if args.phase in ('all','frank'):
            try:
                new=climate_wel(out,wel,ref,Sampler(x[ref['ix']],y[ref['ix']]));rewrite_frank(out,root,ref,new);status['phases']['frank']='COMPLETE_WEL_ONLY'
            except Exception as e:status['phases']['frank']={'error':str(e),'traceback':traceback.format_exc()};print(traceback.format_exc(),flush=True)
            emit_json(out/'reports'/'status.json',status)
        if args.phase in ('all','diagnostics'):
            try:
                meta=catalog(HERE/'meta.csv',root,MSW_ROLES,[s for s,_ in decades(2010,2019)]);mf=catalog(HERE/'mf.csv',root,MF_ROLES,list(days(2010,2019)))
                for d in days(2010,2019):require(os.path.normcase(str(mf['bdgwel_new'][d]))==os.path.normcase(str(wel[d][1])),'WEL native manifest and extra-source manifest disagree '+d)
                diagnostics(out,meta,mf,mask,ids,area,x,y,ref);status['phases']['diagnostics']='COMPLETE_AVAILABLE_TERM_DIAGNOSTICS'
            except Exception as e:status['phases']['diagnostics']={'error':str(e),'traceback':traceback.format_exc()};print(traceback.format_exc(),flush=True)
        status['status']='COMPLETE_CANDIDATE' if all(isinstance(v,str) for v in status['phases'].values()) else 'PARTIAL_OR_FAILED'
    except Exception as e:status['status']='FAILED';status['error']=str(e);status['traceback']=traceback.format_exc();print(status['traceback'],flush=True)
    finally:
        emit_json(out/'reports'/'status.json',status)
        zpath=HERE/('WB_integrated_report_'+dt.datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.zip')
        with zipfile.ZipFile(zpath,'w',zipfile.ZIP_DEFLATED,compresslevel=3) as z:
            for f in (out/'reports').glob('*'):
                if f.is_file():z.write(f,'reports/'+f.name)
            if (out/'identity.json').is_file():z.write(out/'identity.json','identity.json')
            ff=out/'frank_1991_2020_WEL_v02'/'manifest.json'
            if ff.is_file():z.write(ff,'frank_manifest.json')
        lock.unlink();print('Report:',zpath,flush=True)
    return 0 if status['status']=='COMPLETE_CANDIDATE' else 2

if __name__=='__main__':sys.exit(main())
