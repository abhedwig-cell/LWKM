"""Qdr candidate: native comparison, gated historical production, diagnostic extensions."""
import previous as p
from partition_idf import PartitionRaster
import numpy as np
import argparse, csv, datetime as dt, json, os, re, sys, traceback, zipfile
from pathlib import Path
HERE=Path(__file__).resolve().parent
CORE=tuple(k.lower() for k in p.MSW_TERMS[:7])
RUNS=[(1970,1979),(1980,1989),(1990,1999),(2000,2009),(2010,2019),(2020,2022)]
DEFAULT=('bdgriv_sys1','bdgriv_sys2','bdgriv_sys3','bdgdrn_sys1','bdgdrn_sys3')
def config(path):
    text=path.read_text(encoding='latin1'); lines=[l for l in text.splitlines() if re.search(r'\bTRANSOL\b',l,re.I) and not l.lstrip().startswith(('#','!'))]
    result=[]
    for key,kind in [('priv','riv'),('sriv','riv'),('triv','riv'),('bdrn','drn'),('odrn','drn')]:
        vals=re.findall(r'-'+key+r'[^\s,;=]*?sys\s*[=, ]\s*(\d+)', ' '.join(lines),re.I)
        p.require(len(vals)==1 and int(vals[0])>0,'Missing/ambiguous '+key+' in '+str(path));result.append('bdg'+kind+'_sys'+vals[0])
    return tuple(result)
def denom(area):return np.where(area>625,area,62500.)
def compare(q,native,area):
    ok=np.isfinite(q)&np.isfinite(native);delta=q-native
    s=p.stats(delta,area);s['native_abs_volume_common']=float(np.dot(np.abs(native[ok]),area[ok]));s['native_valid']=int(np.isfinite(native).sum());s['candidate_valid']=int(np.isfinite(q).sum());s['over_1mm']=int(np.sum(ok&(np.abs(delta)>0.001)));return s

def read_dxc(b):
    # The first two integers delimit the MODFLOW exchange block. MOZART follows.
    d={}
    with b.open(encoding='latin1') as f:
        n=int(next(f));n2=int(next(f));p.require(n==n2 and n>0,'DXC count mismatch')
        for j in range(n):
            l=next(f).split();p.require(len(l)==4,'Invalid DXC record '+str(j+3))
            k,r,c,i=map(int,l);p.require(min(k,r,c,i)>0 and i not in d,'Invalid/duplicate DXC id');d[i]=(k,r,c)
        tail=[l.strip() for l in f if l.strip()]
    if tail:
        p.require(tail[0].lower()=='mozart' and len(tail)==3 and int(tail[1])>=0,'Unexpected DXC trailing section')
    return d,tail

def mapping(run,ids,x,y,mask):
    a=run/'metaswap'/'mod2svat.inp';b=run/'modflow'/'dxc'/'nhi.dxc'
    d,tail=read_dxc(b);look={int(v):i for i,v in enumerate(ids)}
    rr=np.full(len(ids),-1,dtype=np.int32);cc=rr.copy();mfid=np.full(len(ids),-1,dtype=np.int64)
    seen=set();badlayer=unknown=duplicates=other=0
    with a.open(encoding='latin1') as f:
        for line,l in enumerate(f,1):
            if not l.strip():continue
            try:mf,sv,k=int(l[:10]),int(l[12:22]),int(l[22:27])
            except ValueError:raise ValueError('Invalid mod2svat fixed-width record '+str(line)+': '+repr(l[:80]))
            if k!=1:continue
            if sv not in look:other+=1;continue
            i=look[sv]
            if sv in seen:duplicates+=1;continue
            seen.add(sv);mfid[i]=mf
            if mf not in d:unknown+=1;continue
            ly,r,c=d[mf]
            if ly!=1:badlayer+=1;continue
            if not(1<=r<=mask.ny and 1<=c<=mask.nx):unknown+=1;continue
            rr[i]=r-1;cc[i]=c-1
    valid=(rr>=0)&(cc>=0);mx=np.where(valid,mask.x0+(cc+.5)*250,x);my=np.where(valid,mask.y1-(rr+.5)*250,y)
    shifted=valid&((np.abs(mx-x)>1e-4)|(np.abs(my-y)>1e-4))
    report={'mapped':int(valid.sum()),'expected':len(ids),'wrong_xy_or_layer':int(shifted.sum())+badlayer,'shifted_xy':int(shifted.sum()),'wrong_layer':badlayer,'unknown_dxc':unknown,'duplicates':duplicates,'outside_output_population':other,'dxc_records':len(d),'mozart_section':tail,'sha_mod2svat':p.sha(a),'sha_dxc':p.sha(b)}
    return report,rr,cc,mfid,mx,my

def verify_spatial_index(mask,idx,ids,area,x,y):
    # The previously successful integrated calculation and the unchanged
    # IBOUND header define the grid. Never substitute a guessed extent.
    p.require(tuple(idx['mf_geometry'])==mask.geo,'Prior grid differs: cached='+str(tuple(idx['mf_geometry']))+'; actual='+str(mask.geo))
    p.require(np.array_equal(ids,idx['svat']) and np.array_equal(area,idx['area_m2']) and np.array_equal(x,idx['x']) and np.array_equal(y,idx['y']),'Prior spatial index differs')
    active=mask.valid()&(mask.data>0)
    rc=np.argwhere(active);p.require(len(rc)>0 and np.array_equal(rc,idx['mf_active_row_col']),'Prior active mask indices differ')
    cf=(x-mask.x0)/mask.dx-.5;rf=(mask.y1-y)/mask.dy-.5
    cc=np.rint(cf).astype(np.int64);rr=np.rint(rf).astype(np.int64)
    p.require(np.all(np.abs(cc-cf)<1e-6) and np.all(np.abs(rr-rf)<1e-6),'SVAT not aligned with IBOUND')
    inside=(rr>=0)&(cc>=0)&(rr<mask.ny)&(cc<mask.nx)
    rr=np.where(inside,rr,-1);cc=np.where(inside,cc,-1)
    mfi=mapped_index(rr,cc,mask,rc)
    p.require(np.array_equal(mfi,idx['svat_to_mf_active_index']),'Prior SVAT to active MODFLOW index differs')
    return mfi,rc

def mapped_index(rr,cc,mask,active_rc):
    grid=np.full((mask.ny,mask.nx),-1,dtype=np.int32);grid[active_rc[:,0],active_rc[:,1]]=np.arange(len(active_rc),dtype=np.int32)
    ix=np.full(len(rr),-1,dtype=np.int32);ok=(rr>=0)&(cc>=0);ix[ok]=grid[rr[ok],cc[ok]];return ix

def component(z,cat,k,ds,ix,sampler):
    key='mf_'+k.rsplit('_l',1)[0];inside=ix>=0
    if k.endswith('_l1') and key in z and inside.all():return z[key][ix]
    v=np.zeros(len(ix))
    for d in ds:v+=sample_package(sampler,cat[k][d])
    return v

def diagnose_components(parts,area,native):
    q=sum(parts.values());return {'mapped':q/denom(area),'full_cell':q/62500.,'actual_area':q/area}

def sample_package(sampler,path):
    v,inside=sampler.sample(p.Raster(path));return np.where(inside,np.nan_to_num(v,nan=0.),np.nan)
def selected_roles(cat,systems):
    roles=[]
    for s in systems:
        rr=sorted(k for k in cat if k.startswith(s+'_l'));p.require(rr,'Missing system '+s);roles+=rr
    return roles

def calc_q(cat,roles,ds,sampler,area):
    a=np.zeros(len(area))
    for d in ds:
        for k in roles:a+=sample_package(sampler,cat[k][d])
    return a/denom(area)

def cached_q(z,roles,mfi,area):
    a=np.zeros(len(area));inside=mfi>=0
    for k in roles:
        key='mf_'+k.rsplit('_l',1)[0]
        if not k.endswith('_l1') or key not in z:return None
        v=np.full(len(area),np.nan);v[inside]=z[key][mfi[inside]];a+=v
    return a/denom(area)

def write_tables(out,tag,fields,ids,area,ref):
    keys=list(fields);fmt=lambda v:format(float(v),'.12g') if np.isfinite(v) else ''
    for variant,don in [('A_basis',False),('B_flevoland',False),('C_donor',True),('D_flevoland_donor',True)]:
        # Native hydrology not modified by Flevoland bookkeeping. Donor profiles are separate diagnostics.
        ix=ref['ix'][ref['don']] if don else ref['ix'];g=ref['group'];weights=ref['area'];n=int(g.max())+1;total=np.bincount(g,weights=weights,minlength=n)
        values={k:v[ix] for k,v in fields.items()};h={}
        for k,v in values.items():
            good=np.isfinite(v);cov=np.bincount(g,weights=weights*good,minlength=n);s=np.bincount(g,weights=np.where(good,v,0)*weights,minlength=n);h[k]=np.where(np.isclose(cov,total,rtol=1e-12,atol=1e-4),s/total,np.nan)
        p.write_rows(out/f'{tag}_SVAT_{variant}.csv',['SVAT','HRU','Opp_target_m2','profile_source_SVAT']+keys,((int(s),int(ref['hru'][i]),weights[i],int(ids[ix[i]]),*(fmt(values[k][i]) for k in keys)) for i,s in enumerate(ref['sid'])))
        p.hru_csv(out/f'{tag}_HRU_{variant}.csv',h,ref)

# Partitions are sampled only at the actual exchange cells. All 8 parts must exist.
PART_ROLES=tuple(sorted([s+'_l1' for s in DEFAULT]+[s+'_l2' for s in DEFAULT if 'riv' in s]))
L1=tuple(s+'_l1' for s in DEFAULT)
L2=tuple(s+'_l2' for s in DEFAULT if 'riv' in s)

def check_dis(path,mask,y0=None,y1=None):
    with path.open(encoding='latin1') as f:
        lines=[s.strip() for s in f if s.strip() and not s.lstrip().startswith(('#','!'))]
    nlay,nr,nc,nper=map(int,lines[0].split()[:4]);dx,dy=(l.lower().split()[:2] for l in lines[2:4])
    p.require((nr,nc)==(mask.ny,mask.nx) and nlay==8 and dx[0]==dy[0]=='constant' and float(dx[1])==float(dy[1])==250.,'DIS grid differs: '+str(path))
    stress=[]
    for line in lines[4:]:
        dates=re.findall(r'\[(\d{8})(?:\d{6})?\]',line)
        if dates:
            vals=line.split();p.require(len(dates)==3 and float(vals[0])==1. and int(vals[1])==1 and dates[0]==dates[1] and dt.datetime.strptime(dates[2],'%Y%m%d')-dt.datetime.strptime(dates[0],'%Y%m%d')==dt.timedelta(days=1),'Unexpected stress period '+line);stress.append(dates[0])
    p.require(len(stress)==nper and len(set(stress))==nper,'DIS stressperiod count mismatch')
    if y0 is not None:p.require(stress==list(p.days(y0,y1)),'DIS calendar differs '+str(path))
    return {'layers':nlay,'rows':nr,'columns':nc,'cell_m':250,'daily_stress_periods':nper,'sha256':p.sha(path)}

class TileSampler:
    def __init__(self,rr,cc,mask):
        self.rr=rr;self.cc=cc;self.mask=mask;self.cache={};self.valid_map=(rr>=0)&(cc>=0)
    def indices(self,r):
        if r.geo not in self.cache:
            ox=(r.x0-self.mask.x0)/250;oy=(self.mask.y1-r.y1)/250;c=int(round(ox));rr=int(round(oy))
            p.require(abs(ox-c)<1e-6 and abs(oy-rr)<1e-6 and c>=0 and rr>=0 and c+r.nx<=self.mask.nx and rr+r.ny<=self.mask.ny,'Partition off original DIS grid: '+str(r.path))
            ix=np.flatnonzero(self.valid_map&(self.rr>=rr)&(self.rr<rr+r.ny)&(self.cc>=c)&(self.cc<c+r.nx));self.cache[r.geo]=(ix,self.rr[ix]-rr,self.cc[ix]-c)
        return self.cache[r.geo]
    def mosaic(self,paths):
        p.require(len(paths)==8,'Missing partition')
        n=len(self.rr);v=np.zeros(n);assigned=np.zeros(n,bool);inside=np.zeros(n,bool);conflict=np.zeros(n,bool);overlap=shadow=0
        for path in paths:
            r=PartitionRaster(path);ix,rr,cc=self.indices(r);inside[ix]=True
            raw=r.data[rr,cc];good=np.isfinite(raw)&(raw!=r.nodata)&(np.abs(raw)<1e35)
            shadow+=int(np.sum(assigned[ix[~good]]));ix=ix[good];a=raw[good].astype(np.float64);prev=assigned[ix];overlap+=int(prev.sum());bad=prev&(v[ix]!=a);conflict[ix[bad]]=True
            fresh=~prev;v[ix[fresh]]=a[fresh];assigned[ix]=True
        # All eight files present. No valid package contribution within their combined footprint is zero stress.
        v[~inside|conflict|~self.valid_map]=np.nan
        return v,{'overlap_valid':overlap,'conflicting_cells':int(conflict.sum()),'shadowed_by_later_nodata':shadow,'outside_footprint':int((self.valid_map&~inside).sum()),'valid_package_cells':int(assigned.sum())}

def partition_index(root):
    out={};expected=set(p.days(2010,2022))
    for r in p.read_rows(HERE/'partitions.csv'):
        role,date,rank=r['role'],r['date'],int(r['rank']);p.require(role in PART_ROLES and date in expected and 0<=rank<8,'Unexpected partition catalog row')
        rankmap=out.setdefault((role,date),{});p.require(rank not in rankmap,'Duplicate partition source');rankmap[rank]=root/r['path']
    p.require(len(out)==len(PART_ROLES)*len(expected),'Incomplete partition catalog')
    for key,v in out.items():p.require(set(v)==set(range(8)),'Incomplete ranks '+str(key))
    return {k:[v[i] for i in range(8)] for k,v in out.items()}

def partition_decade(part,ds,tile):
    parts={};qa={}
    for k in PART_ROLES:
        a=np.zeros(len(tile.rr));counts={}
        for d in ds:
            v,diag=tile.mosaic(part[k,d]);a+=v
            for key,val in diag.items():counts[key]=counts.get(key,0)+val
        parts[k]=a;qa[k]=counts
    return parts,qa

def cached_old(z,roles,idx):
    parts={};inside=idx>=0
    for k in roles:
        a=np.full(len(idx),np.nan);key='mf_'+k.rsplit('_l',1)[0];p.require(key in z,'Prior role missing '+key);a[inside]=z[key][idx[inside]];parts[k]=a
    return parts

def compare_modes(fields,area):
    native=fields['qdr_native'];names=('qdr_old_geographic_l1','qdr_old_mapped_l1','qdr_partition_l1','qdr_partition_l1_l2','qdr_partition_full_cell_denom','qdr_partition_actual_area_denom','qdr_balance_implied_reference')
    return {k:compare(fields[k],native,area) for k in names}

def reference_fields(z,mfi,mapped,area,parts):
    native=z['msw_bdgqdr'];old=cached_old(z,L1,mfi);oldmap=cached_old(z,L1,mapped);l1=sum(parts[k] for k in L1);l2=sum(parts[k] for k in L2);vol=l1+l2
    terms={k:z['msw_'+k] for k in p.MSW_TERMS};vcr=z['msw_msw_vcr'];rest=sum(terms.values())+vcr;q=vol/denom(area)
    result={'qdr_native':native,'qdr_old_geographic_l1':sum(old.values())/denom(area),'qdr_old_mapped_l1':sum(oldmap.values())/denom(area),'qdr_partition_l1':l1/denom(area),'qdr_partition_l2':l2/denom(area),'qdr_partition_l1_l2':q,'qdr_partition_full_cell_denom':vol/62500.,'qdr_partition_actual_area_denom':vol/area,'qdr_candidate_minus_native':q-native,'qdr_balance_implied_reference':native-rest,'vcr_native':vcr,'vcr_reconstructed':-sum(terms.values()),'native_balance_plus_vcr':rest,'candidate_balance_plus_vcr':rest+q-native,'qmodf_before_drainage':terms['bdgQmodf']+native,'qmodf':terms['bdgQmodf'],'qsim':z['msw_msw_qsim'],'qsimcorrmf':z['msw_msw_qsimcorrmf'],'qspgw':terms['bdgqspgw'],'qdrrdi':terms['msw_qdrrdi']}
    result['qsim_minus_qmodf_before_drainage']=result['qsim']-result['qmodf_before_drainage']
    for k,v in parts.items():result['package_m3_'+k]=v
    for k,v in oldmap.items():result['old_package_m3_'+k]=v
    return result

def gate_reference(rows,n,errors):
    totals={};names=rows[0]['comparisons'] if rows else []
    for k in names:
        vals=[r['comparisons'][k] for r in rows];absvol=sum(v['weighted_abs_sum'] for v in vals);refvol=sum(v['native_abs_volume_common'] for v in vals);totals[k]={'relative_abs_error':absvol/refvol if refvol else None,'net_error_m3':sum(v['weighted_sum'] for v in vals),'abs_error_m3':absvol,'reference_abs_m3_common':refvol,'max_abs_m':max((v['max_abs'] or 0.) for v in vals),'over_1mm':sum(v['over_1mm'] for v in vals),'complete_decades':sum(v['valid']==n for v in vals)}
    a=totals.get('qdr_partition_l1_l2',{});conflicts=sum(d['conflicting_cells'] for row in rows for d in row.get('partition_qa',{}).values());gate=bool(not errors and len(rows)==360 and a.get('complete_decades')==360 and a.get('over_1mm')==0 and a.get('relative_abs_error') is not None and a['relative_abs_error']<=.001 and conflicts==0)
    return gate,totals,conflicts

def map_is_valid(m):return m['mapped']==m['expected'] and not (m['wrong_layer'] or m['unknown_dxc'] or m['duplicates']) and m.get('area_equivalent',False)

def collect_configuration(base,out,ids,area,x,y,mask,area_sha):
    config_dir=out/'reports'/'run_inputs';config_dir.mkdir(exist_ok=True);configs={};checks={};maps={};errors=[]
    for y0,y1 in RUNS:
        key=str(y0);run=base/f'run_{y0}_{y1}';dest=config_dir/key;dest.mkdir(exist_ok=True)
        # Preserve small package configuration and original merge command for interpretation in this same report.
        files=[run/'components.inp',run/'modflow/modflow2005/mf2005_tmp/nhi.riv',run/'modflow/modflow2005/mf2005_tmp/nhi.drn',run/'pks_merge_idf_mf.bat']
        inputs={}
        for f in files:
            if f.is_file():
                b=f.read_bytes();(dest/f.name).write_bytes(b);inputs[f.name]={'path':str(f),'sha256':p.hashlib.sha256(b).hexdigest(),'bytes':len(b)}
        try:
            c=run/'components.inp';systems=config(c);configs[key]={'systems':list(systems),'sha256':p.sha(c),'inputs':inputs}
            p.require(systems==DEFAULT,'Different system selection for '+key+'; historical catalog is fixed to documented systems')
        except Exception as e:errors.append({'run':key,'stage':'systems','error':str(e)})
        try:
            ds=check_dis(run/'modflow/modflow2005/mf2005_tmp/nhi.dis',mask,y0,y1)
            result=mapping(run,ids,x,y,mask);report,rr,cc,mfid,mx,my=result
            ar=run/'metaswap/area_svat.inp';h=p.sha(ar);eq=h==area_sha
            if not eq:
                i2,a2,x2,y2=p.area_data(ar);eq=np.array_equal(ids,i2) and np.array_equal(area,a2) and np.array_equal(x,x2) and np.array_equal(y,y2)
            report.update(area_equivalent=bool(eq),area_sha256=h,dis=ds,distinct_mf_ids=int(len(np.unique(mfid[mfid>=0]))));checks[key]=report;maps[key]=(rr,cc,mfid,mx,my)
            bad=(rr<0)|(cc<0)|(mx!=x)|(my!=y)
            # Keep full exceptions on server; the ZIP contains counts and at most 2,000 examples/run.
            ii=np.flatnonzero(bad);p.write_rows(dest/'mapping_exceptions.csv',['svat','x','y','area','mf_id','mf_x','mf_y','mapped'],((int(ids[i]),x[i],y[i],area[i],int(mfid[i]),mx[i],my[i],int(rr[i]>=0)) for i in ii[:2000]))
            if not map_is_valid(report):errors.append({'run':key,'stage':'mapping','error':'Incomplete/ambiguous mapping or different area'})
        except Exception as e:errors.append({'run':key,'stage':'mapping','error':str(e)})
    return configs,checks,maps,errors

def history(out,base,cat,part,maps,ids,area,x,y,ref,mask):
    hist=out/'historical_available';hist.mkdir(exist_ok=True);climate={};annual={};summary=[];support=[];sampler=p.Sampler(x,y)
    for stamp,ds in list(p.decades(2010,2022))+list(p.decades(1970,2009)):
        year=int(stamp[:4]);key=str(next(a for a,b in RUNS if a<=year<=b));rr,cc,mfid,mx,my=maps[key];mapped_sampler=p.Sampler(mx,my);mode='L1_ONLY_MISSING_L2' if year<2010 else 'NATIVE_QDR' if year<2020 else 'PARTITION_L1_L2_CANDIDATE'
        paths=[cat[k][stamp] for k in CORE]
        if year<2010:paths += [cat[k][d] for d in ds for k in L1]
        elif year<2020:paths += [out/'reference'/f'DEC_{stamp}.npz']
        else:paths += [f for k in PART_ROLES for d in ds for f in part[k,d]]
        sig=p.source_sig(paths);file=hist/f'DEC_{stamp}.npz';receipt=file.with_suffix('.json');old=p.cache_read(file,receipt,sig)
        if old:
            with np.load(file) as z:fields={k:z[k] for k in z.files}
        else:
            terms={k:sampler.sample(p.Raster(cat[k][stamp]))[0] for k in CORE}
            if year<2010:q=calc_q(cat,L1,ds,mapped_sampler,area)
            elif year<2020:
                with np.load(out/'reference'/f'DEC_{stamp}.npz') as z:q=z['qdr_native']
            else:
                components,qa=partition_decade(part,ds,TileSampler(rr,cc,mask));p.require(not any(v['conflicting_cells'] for v in qa.values()),'Partition conflict '+stamp);q=sum(components.values())/denom(area)
            p.require(np.isfinite(q).all(),'Incomplete Qdr available support '+stamp);rest=sum(terms.values())+q
            fields={**terms,'qdr_available':q,'qmodf_before_drainage_available':terms['bdgqmodf']+q,'eight_term_available_residual':rest,'qdr_native_or_partition_candidate':q if year>=2010 else np.full(len(q),np.nan)}
            p.require(p.source_sig(paths)==sig,'Sources changed');p.save_npz(file,fields);p.emit_json(receipt,{'signature':sig,'sha256':p.sha(file),'support':mode})
        support.append((stamp,len(ds),mode))
        for k,v in fields.items():annual[k]=annual.get(k,0)+v
        if 1991<=year<=2020:
            for k,v in fields.items():
                if k=='qdr_native_or_partition_candidate':continue
                climate[k]=climate.get(k,0)+v
            # Separate full available-layer support years; never average missing deeper contributions as zeros.
            if year>=2010:climate['qdr_2010_2020_native_or_partition_candidate']=climate.get('qdr_2010_2020_native_or_partition_candidate',0)+fields['qdr_available']
        if stamp.endswith('1231'):
            p.save_npz(hist/f'YEAR_{year}.npz',annual);summary.append({'year':year,'support':mode,'fields':{k:p.stats(v,area) for k,v in annual.items()}});annual={};p.emit_json(out/'reports'/'historical_years.json',sorted(summary,key=lambda r:r['year']));p.write_rows(out/'reports'/'historical_support.csv',['date','days','qdr_support'],sorted(support))
        print('Historical available support',stamp,mode,flush=True)
    fields={k+'_mixed_support_mm_year':v*1000/30 for k,v in climate.items() if not k.startswith('qdr_2010_2020')}
    fields['qdr_2010_2020_native_or_partition_candidate_mm_year']=climate['qdr_2010_2020_native_or_partition_candidate']*1000/11
    write_tables(hist,'1991_2020_PARTIAL_SUPPORT',fields,ids,area,ref)
    return len(support)

def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--base',type=Path,default=p.BASE);ap.add_argument('--out',type=Path);ap.add_argument('--prior',type=Path);ap.add_argument('--data',type=Path);a=ap.parse_args();base=a.base;out=a.out or base/'LWKM_rebuilds'/'QDR_v02p02_20261204';prior=a.prior or base/'LWKM_rebuilds'/'WB_Integrated_v01_20261202';root=base/'LWKM_run_resultaten_totaal';out.mkdir(parents=True,exist_ok=True);reports=out/'reports';reports.mkdir(exist_ok=True);status={'status':'FAILED','output':str(out)};lock=out/'RUNNING.lock';fd=os.open(str(lock),os.O_CREAT|os.O_EXCL|os.O_WRONLY);os.close(fd)
    try:
        for r in p.read_rows(HERE/'sha256.csv'):p.require(p.sha(HERE/r['file'])==r['sha256'],'Package changed '+r['file'])
        prev=p.read_json(prior/'identity.json');p.require(prev['code_sha256']==p.sha(HERE/'previous.py'),'Prior code identity differs');p.require(p.read_json(prior/'reports'/'status.json')['status']=='COMPLETE_CANDIDATE','Prior not complete')
        af=Path(prev['area_path']);maskfile=Path(prev['mask_path']);p.require(p.sha(af)==prev['area_sha256'] and p.sha(maskfile)==prev['mask_sha256'],'Prior spatial source changed');ids,area,x,y=p.area_data(af);mask=p.Raster(maskfile);status['grid_geometry']=list(mask.geo);p.emit_json(reports/'grid_geometry.json',{'mask_path':str(maskfile),'mask_sha256':prev['mask_sha256'],'geometry':list(mask.geo),'bounds':[mask.x0,mask.x1,mask.y0,mask.y1],'authority':'unchanged IBOUND header and previously computed spatial index; DIS checked per run'});ref=p.membership(p.find_data(base,a.data,out),ids,area,x,y)
        folder=prior/'diagnostic_2010_2019'
        with np.load(folder/'spatial_index.npz') as idx:
            mfi,active_rc=verify_spatial_index(mask,idx,ids,area,x,y)
        status['spatial_index_verified']=True;print('Verified original IBOUND geometry:',mask.geo,flush=True)
        cat={}
        for r in p.read_rows(HERE/'catalog.csv'):
            k=r['role'];c=cat.setdefault(k,{});p.require(r['date'] not in c,'Duplicate catalog');c[r['date']]=root/r['path']
        for k in list(CORE)+list(L1):p.require(set(cat[k])==set([s for s,_ in p.decades(1970,2022)] if k in CORE else p.days(1970,2022)),'Incomplete '+k)
        part=partition_index(base);configs,checks,maps,errors=collect_configuration(base,out,ids,area,x,y,mask,prev['area_sha256']);p.emit_json(reports/'configuration.json',{'configs':configs,'mapping':checks,'errors':errors});p.identity(out,{'prior':prev,'catalog_sha':p.sha(HERE/'catalog.csv'),'partition_catalog_sha':p.sha(HERE/'partitions.csv'),'code_sha':p.sha(HERE/'qdr.py'),'partition_reader_sha':p.sha(HERE/'partition_idf.py'),'configuration':configs,'mapping':checks})
        # If mapping parsing fails, retain full geographic diagnostics but do not promote them.
        if '2010' in maps:rr,cc,mfid,mx,my=maps['2010']
        else:
            rr=np.rint((mask.y1-y)/250-.5).astype(np.int32);cc=np.rint((x-mask.x0)/250-.5).astype(np.int32);p.require(np.all((rr>=0)&(rr<mask.ny)&(cc>=0)&(cc<mask.nx)),'Geographic fallback outside model');mfid=np.full(len(ids),-1);mx=x;my=y
        mapped=mapped_index(rr,cc,mask,active_rc);tile=TileSampler(rr,cc,mask);diag=out/'reference';diag.mkdir(exist_ok=True);val=[];tot={};max_delta=np.zeros(len(ids));max_rest=np.zeros(len(ids));abs_cell=np.zeros(len(ids));bad_count=np.zeros(len(ids),np.int32);date_max=np.full(len(ids),'',dtype='U8');band_rows=[];top_rows=[];role_rows=[];ref_errors=[]
        # Verify the exact failing dates and representative ranks/roles before a long run.
        preflight=[]
        for day in ('20100101','20120921','20121001','20191231','20221231'):
            for role in PART_ROLES:
                for rank,path in enumerate(part[role,day]):
                    try:
                        r=PartitionRaster(path);tile.indices(r)
                        preflight.append(dict(date=day,role=role,rank=rank,path=str(path),geometry=list(r.geo),footer_bytes=r.footer_bytes,comment_words=r.comment_words))
                    except Exception as exc:
                        preflight.append(dict(date=day,role=role,rank=rank,path=str(path),error=str(exc)))
        p.emit_json(reports/'partition_preflight.json',preflight)
        p.require(not any('error' in row for row in preflight),'Partition preflight failed; see partition_preflight.json (no decade processing started)')
        print('Partition preflight OK:',len(preflight),'files; comment blocks:',sum(r['footer_bytes']>0 for r in preflight),flush=True)
        bands=[(0,625),(625,1000),(1000,2500),(2500,10000),(10000,50000),(50000,float('inf'))];band_masks=[(area>lo)&(area<=hi) for lo,hi in bands]
        for stamp,ds in p.decades(2010,2019):
            oldfile=folder/f'DEC_{stamp}.npz';oldreceipt=oldfile.with_suffix('.json');receipt=p.read_json(oldreceipt);p.require(p.sha(oldfile)==receipt['sha256'],'Prior checkpoint corrupt '+stamp)
            paths=[oldfile,oldreceipt]+[f for k in PART_ROLES for d in ds for f in part[k,d]];file=diag/f'DEC_{stamp}.npz';rec=file.with_suffix('.json');qa={}
            try:
                sig=p.source_sig(paths);cached=p.cache_read(file,rec,sig)
                if cached:
                    with np.load(file) as z:fields={k:z[k] for k in z.files}
                    qa=cached['partition_qa']
                else:
                    parts,qa=partition_decade(part,ds,tile)
                    with np.load(oldfile) as z:fields=reference_fields(z,mfi,mapped,area,parts)
                    p.require(p.source_sig(paths)==sig,'Reference sources changed '+stamp);p.save_npz(file,fields);p.emit_json(rec,{'signature':sig,'sha256':p.sha(file),'partition_qa':qa})
            except Exception as e:
                ref_errors.append({'date':stamp,'error':str(e)});print('PARTITION ERROR',stamp,e,flush=True)
                p.emit_json(reports/'reference_errors.json',ref_errors)
                raise RuntimeError('Partition processing stopped; no invalid decade published: '+stamp) from e
            stats=compare_modes(fields,area);r={'date':stamp,'comparisons':stats,'partition_qa':qa,'native_residual':p.stats(fields['native_balance_plus_vcr'],area),'candidate_residual':p.stats(fields['candidate_balance_plus_vcr'],area)};val.append(r)
            for label in ('qdr_old_geographic_l1','qdr_old_mapped_l1','qdr_partition_l1','qdr_partition_l1_l2','qdr_partition_full_cell_denom','qdr_partition_actual_area_denom'):
                for (lo,hi),sel in zip(bands,band_masks):
                    stat=compare(fields[label][sel],fields['qdr_native'][sel],area[sel]);band_rows.append((stamp,label,lo,hi,stat['valid'],stat['over_1mm'],stat['weighted_sum'],stat['weighted_abs_sum'],stat['native_abs_volume_common'],stat['max_abs']))
            for k in PART_ROLES:
                v=fields['package_m3_'+k];ov=fields.get('old_package_m3_'+k);d=v-ov if ov is not None else np.full(len(v),np.nan);role_rows.append((stamp,k,int(np.isfinite(v).sum()),p.finite_sum(v),p.finite_sum(np.abs(v)),p.finite_sum(d),p.finite_sum(np.abs(d)),int(np.isfinite(d).sum())))
            # Aggregate only depths; raw per-package cell volumes remain in the decade checkpoints.
            for k,v in fields.items():
                if not (k.startswith('package_m3_') or k.startswith('old_package_m3_')):tot[k]=tot.get(k,0)+v
            delta=fields['qdr_candidate_minus_native'];ad=np.abs(delta);ok=np.isfinite(delta);bad_count+=ok&(ad>.001);abs_cell+=np.where(ok,ad*area,0);newmax=ok&(ad>max_delta);date_max[newmax]=stamp;max_delta=np.maximum(max_delta,np.where(ok,ad,0));max_rest=np.maximum(max_rest,np.nan_to_num(np.abs(fields['native_balance_plus_vcr']),nan=0))
            for method in ('qdr_candidate_minus_native','native_balance_plus_vcr'):
                aabs=np.abs(fields[method]);ix=np.argsort(np.where(np.isfinite(aabs),aabs,-1))[-30:][::-1]
                for i in ix:
                    if not np.isfinite(aabs[i]):continue
                    top_rows.append((stamp,method,int(ids[i]),x[i],y[i],area[i],int(mfid[i]),mx[i],my[i],*(fields[k][i] for k in ('qdr_native','qdr_old_geographic_l1','qdr_old_mapped_l1','qdr_partition_l1','qdr_partition_l2','qdr_partition_l1_l2','qdr_candidate_minus_native','native_balance_plus_vcr','vcr_native','qmodf','qsim','qsimcorrmf')),*(fields['package_m3_'+k][i] for k in PART_ROLES)))
            print('Reference',stamp,'old',stats['qdr_old_geographic_l1']['max_abs'],'partition L1+L2',stats['qdr_partition_l1_l2']['max_abs'],flush=True)
            if stamp.endswith('1231'):p.emit_json(reports/'validation_decades.json',val);p.emit_json(reports/'reference_errors.json',ref_errors)
        p.write_rows(reports/'area_diagnostics.csv',['date','method','area_lower_exclusive','area_upper_inclusive','valid','over_1mm','net_error_m3','abs_error_m3','ref_abs_m3','max_abs_m'],band_rows)
        p.write_rows(reports/'package_totals.csv',['date','role','valid','new_signed_m3','new_abs_m3','delta_from_old_m3','abs_delta_from_old_m3','comparison_valid'],role_rows)
        p.write_rows(reports/'top_by_decade.csv',['date','ranked_by','svat','x','y','area','mf_id','mf_x','mf_y','native_m','old_geo_l1_m','old_mapped_l1_m','part_l1_m','part_l2_m','part_l1_l2_m','delta_m','native_residual_m','vcr_m','qmodf_m','qsim_m','qsimcorrmf_m']+list(PART_ROLES),top_rows)
        for name,metric in [('top_qdr_max',max_delta),('top_qdr_volume',abs_cell),('top_native_balance',max_rest)]:
            ix=np.argsort(metric)[-2000:][::-1];p.write_rows(reports/(name+'.csv'),['svat','x','y','area','max_error_m','date_max','decades_over_1mm','abs_error_m3','net_error_m3','max_native_balance_error_m'],((int(ids[i]),x[i],y[i],area[i],max_delta[i],date_max[i],int(bad_count[i]),abs_cell[i],tot['qdr_candidate_minus_native'][i]*area[i],max_rest[i]) for i in ix))
        write_tables(diag,'2010_2019',{k+'_mm_year':v*100 for k,v in tot.items()},ids,area,ref)
        ref_map_errors=[e for e in errors if e['run']=='2010'];gate,summary,conflicts=gate_reference(val,len(ids),ref_errors+ref_map_errors);mapgate=not errors and len(checks)==6 and all(map_is_valid(m) for m in checks.values()) and all(tuple(c['systems'])==DEFAULT for c in configs.values())
        p.emit_json(reports/'validation.json',{'status':'PASS_REFERENCE_CANDIDATE' if gate else 'FAIL_PRODUCTION_GATE','comparisons':summary,'partition_conflicts':conflicts,'reference_errors':ref_errors,'all_historical_mappings_valid':bool(mapgate),'thresholds':'360 complete decades; max 1mm/decade; area weighted absolute relative <=0.001; no conflicts or reference mapping errors','historical_full_support_available':False,'historical_missing_layers':'1970-2009 no selected RIV layer-2 partitions in received server inventory; absence is not zero','native_reference_preferred':'2010-2019','limitation':'all saved selected layer-1/2 parts, not proof other unsaved layers absent; dates of partition files do not establish same rerun'})
        status['status']='REFERENCE_COMPLETE_PRODUCTION_BLOCKED' if not (gate and mapgate) else 'REFERENCE_PASS_HISTORICAL_IN_PROGRESS'
        p.emit_json(reports/'status.json',status)
        if gate and mapgate:
            n=history(out,base,cat,part,maps,ids,area,x,y,ref,mask);status.update(status='COMPLETE_HISTORICAL_PARTIAL_SUPPORT_CANDIDATE',decades=n,full_historical_qdr_admitted=False)
    except Exception as e:status.update(error=str(e),traceback=traceback.format_exc());print(traceback.format_exc(),flush=True)
    finally:
        p.emit_json(reports/'status.json',status);zpath=HERE/('QDR_v02p02_report_'+dt.datetime.now().strftime('%Y%m%d_%H%M%S')+'.zip')
        with zipfile.ZipFile(zpath,'w',zipfile.ZIP_DEFLATED) as z:
            for f in reports.rglob('*'):
                if f.is_file():z.write(f,'reports/'+str(f.relative_to(reports)).replace('\\','/'))
        lock.unlink();print('Report:',zpath)
    return 0 if status['status']=='COMPLETE_HISTORICAL_PARTIAL_SUPPORT_CANDIDATE' else 2
if __name__=='__main__':sys.exit(main())
