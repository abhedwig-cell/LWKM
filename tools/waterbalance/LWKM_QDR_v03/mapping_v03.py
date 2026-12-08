"""Qdr v03: source-bound geometry and exchange mapping; re-use validated v02p02 snapshot."""
from pathlib import Path
from types import SimpleNamespace
import argparse, csv, datetime as dt, json, os, re, sys, traceback, zipfile
import numpy as np
import qdr as q
import previous as p
HERE=Path(__file__).resolve().parent
LABELS=('same_cell','shifted_cached','shifted_raw','no_layer1','invalid')

def geometry_from_preflight(rows, mask):
    # The union of the eight tiles for every sampled role/date must match.
    groups={}
    for row in rows:
        p.require('error' not in row,'Prior partition preflight failed')
        groups.setdefault((row['date'],row['role']),[]).append(row)
    geometries=set()
    for key,rs in groups.items():
        p.require(sorted(r['rank'] for r in rs)==list(range(8)),'Incomplete geometry group '+str(key))
        gg=[r['geometry'] for r in rs]
        p.require(all(g[4:]==[250.,250.] for g in gg),'Unexpected tile resolution')
        xmin=min(g[2] for g in gg);xmax=max(g[2]+250*g[0] for g in gg)
        ymin=min(g[3]-250*g[1] for g in gg);ymax=max(g[3] for g in gg)
        geometries.add((int(round((xmax-xmin)/250)),int(round((ymax-ymin)/250)),xmin,ymax,250.,250.))
    p.require(len(geometries)==1,'Original partition unions disagree: '+str(geometries))
    nx,ny,x0,y1,dx,dy=next(iter(geometries));ox=(x0-mask.x0)/250;oy=(mask.y1-y1)/250
    p.require(abs(ox-round(ox))<1e-8 and abs(oy-round(oy))<1e-8 and ox>=0 and oy>=0 and ox+nx<=mask.nx and oy+ny<=mask.ny,'Original model grid not aligned with IBOUND')
    return SimpleNamespace(nx=nx,ny=ny,x0=x0,y1=y1,dx=dx,dy=dy,geo=(nx,ny,x0,y1,dx,dy),ox=int(round(ox)),oy=int(round(oy)))

def parameter_policy(path):
    # par.for: leading * comments, ** inline comments, name=value; defaults in readpar.for.
    wanted={'qdr_fix':0.0,'subirrigation_mdl':0.0};output_names=('idf_ncol','idf_nrow','idf_dx','idf_dy','idf_xmin','idf_ymin','idf_sx','idf_sy','idf_per');found={}
    for line in path.read_text(encoding='latin1').splitlines():
        if line.startswith('*'):continue
        line=line.split('**',1)[0].strip()
        if not line or '=' not in line:continue
        k,v=line.split('=',1);k=k.strip().lower()
        if k not in wanted and k not in output_names:continue
        p.require(k not in found,'Duplicate parameter '+k+' in '+str(path))
        found[k]=float(v.strip().replace('D','E').replace('d','e'))
    vals={**wanted,**found}
    p.require(np.isfinite(list(vals.values())).all(),'Invalid parameter')
    return {'path':str(path),'sha256':p.sha(path),'qdr_fix':vals['qdr_fix'],'subirrigation_mdl':vals['subirrigation_mdl'],'explicit':sorted(found),'zero_without_layer1_supported':vals['qdr_fix']==0.0 and vals['subirrigation_mdl'] in (0.,1.),'output_grid':{k:found[k] for k in output_names if k in found}}

def read_map(run,ids,x,y,grid,mask):
    a=run/'metaswap'/'mod2svat.inp';b=run/'modflow'/'dxc'/'nhi.dxc'
    d,tail=q.read_dxc(b)
    p.require(all(1<=k<=8 and 1<=r<=grid.ny and 1<=c<=grid.nx for k,r,c in d.values()),'DXC record outside DIS')
    look={int(v):i for i,v in enumerate(ids)};n=len(ids)
    mf=np.full(n,-1,np.int64);rr=np.full(n,-1,np.int32);cc=rr.copy();counts=np.zeros(n,np.int32);invalid=np.zeros(n,bool);layer_other=np.zeros(n,np.int32)
    nrec=outside=0
    with a.open(encoding='latin1') as f:
        for lineno,line in enumerate(f,1):
            if not line.strip():continue
            try:m,s,k=int(line[:10]),int(line[12:22]),int(line[22:27])
            except ValueError as exc:raise ValueError('Invalid mod2svat line '+str(lineno)+': '+repr(line[:80])) from exc
            p.require(s>0,'Invalid mod2svat SVAT ID '+str(lineno));nrec+=1
            if s not in look:outside+=1;continue
            i=look[s]
            if k!=1:layer_other[i]+=1;continue
            counts[i]+=1
            if counts[i]>1:invalid[i]=True;continue
            mf[i]=m
            if m<=0 or m not in d or d[m][0]!=1:invalid[i]=True;continue
            _,r,c=d[m];rr[i]=r-1+grid.oy;cc[i]=c-1+grid.ox
    mapped=(counts==1)&(~invalid)&(rr>=0)&(cc>=0)
    absent=counts==0
    mx=x.copy();my=y.copy();mx[mapped]=mask.x0+(cc[mapped]+.5)*250;my[mapped]=mask.y1-(rr[mapped]+.5)*250
    same=mapped&(mx==x)&(my==y);shift=mapped&~same
    # Cache values are stored at the geographic coordinates of every SVAT, not at arbitrary MF cells.
    gx=np.rint((x-mask.x0)/250-.5).astype(np.int64);gy=np.rint((mask.y1-y)/250-.5).astype(np.int64)
    p.require(np.all((gx>=0)&(gx<mask.nx)&(gy>=0)&(gy<mask.ny)),'SVAT outside IBOUND extent')
    lookup=np.full(mask.nx*mask.ny,-1,np.int32);lookup[gy*mask.nx+gx]=np.arange(n,dtype=np.int32)
    ix=np.full(n,-1,np.int32);ix[mapped]=lookup[rr[mapped].astype(np.int64)*mask.nx+cc[mapped]]
    code=np.full(n,4,np.int8);code[same]=0;code[shift&(ix>=0)]=1;code[shift&(ix<0)]=2;code[absent]=3
    active=mask.valid()&(mask.data>0);active_map=np.zeros(n,bool);active_map[mapped]=active[rr[mapped],cc[mapped]]
    report={'mapping_counts':{k:int(np.sum(code==j)) for j,k in enumerate(LABELS)},'n_svat':n,'n_mod2svat_records':nrec,'records_outside_output_population':outside,'dxc_records':len(d),'dxc_tail':tail,'duplicate_layer1_svats':int((counts>1).sum()),'layer_other_only_svats':int((absent&(layer_other>0)).sum()),'mapped_not_positive_ibound':int((mapped&~active_map).sum()),'mod2svat_sha256':p.sha(a),'dxc_sha256':p.sha(b)}
    return dict(code=code,mf=mf,rr=rr,cc=cc,mx=mx,my=my,ix=ix,counts=counts,layer_other=layer_other,active=active_map,report=report)

def apply_mapping(values,m,raw=None,zero_supported=False):
    a=np.full(len(m['code']),np.nan);sel=m['code']<=1;a[sel]=values[m['ix'][sel]]
    novel=m['code']==2
    if raw is not None:a[novel]=raw
    if zero_supported:a[m['code']==3]=0.
    return a

def native_cache(path,receipt):
    r=p.read_json(receipt);p.require(path.is_file() and p.sha(path)==r['sha256'],'Prior checkpoint missing or corrupt '+str(path));return r

def group_stats(a,b,area,sel):
    return q.compare(a[sel],b[sel],area[sel])

def summarize(rows,n):
    absvol=sum(r['weighted_abs_sum'] for r in rows);refvol=sum(r['native_abs_volume_common'] for r in rows)
    return {'relative_abs_error':absvol/refvol if refvol else None,'abs_error_m3':absvol,'net_error_m3':sum(r['weighted_sum'] for r in rows),'reference_abs_m3':refvol,'max_abs_m':max((r['max_abs'] or 0.) for r in rows),'over_1mm':sum(r['over_1mm'] for r in rows),'complete_decades':sum(r['valid']==n for r in rows)}

def gate(s,n_decades,mapping_ok,conflicts):
    return bool(mapping_ok and n_decades==360 and s['complete_decades']==360 and s['over_1mm']==0 and s['relative_abs_error'] is not None and s['relative_abs_error']<=.001 and conflicts==0)

def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--base',type=Path,default=p.BASE);ap.add_argument('--prior',type=Path);ap.add_argument('--previous-qdr',type=Path);ap.add_argument('--out',type=Path);ap.add_argument('--data',type=Path);ap.add_argument('--reference-only',action='store_true');a=ap.parse_args()
    base=a.base;prior=a.prior or base/'LWKM_rebuilds'/'WB_Integrated_v01_20261202';old=a.previous_qdr or base/'LWKM_rebuilds'/'QDR_v02p02_20261204';out=a.out or base/'LWKM_rebuilds'/'QDR_v03_20261204';reports=out/'reports';reports.mkdir(parents=True,exist_ok=True);status={'status':'FAILED','output':str(out)}
    lock=out/'RUNNING.lock';fd=os.open(str(lock),os.O_CREAT|os.O_EXCL|os.O_WRONLY);os.close(fd)
    try:
        for row in p.read_rows(HERE/'sha256.csv'):p.require(p.sha(HERE/row['file'])==row['sha256'],'Package changed '+row['file'])
        prev=p.read_json(prior/'identity.json');p.require(prev['code_sha256']==p.sha(HERE/'previous.py'),'Prior integrated code differs');p.require(p.read_json(prior/'reports/status.json')['status']=='COMPLETE_CANDIDATE','Prior integrated run incomplete')
        verify_prior_report(old,p.read_json(HERE/'prior_report_sha256.json'))
        os0=p.read_json(old/'reports/status.json');p.require(os0['status']=='REFERENCE_COMPLETE_PRODUCTION_BLOCKED' and os0['spatial_index_verified'],'Prior QDR snapshot not complete')
        oi=p.read_json(old/'identity.json');p.require(oi['prior']==prev and oi['catalog_sha']==p.sha(HERE/'catalog.csv') and oi['partition_catalog_sha']==p.sha(HERE/'partitions.csv') and oi['code_sha']==p.sha(HERE/'qdr.py') and oi['partition_reader_sha']==p.sha(HERE/'partition_idf.py'),'Prior QDR code/source catalog mismatch')
        p.require('2010' not in oi['mapping'],'Prior cache not known geographic fallback')
        af=Path(prev['area_path']);maskfile=Path(prev['mask_path']);p.require(p.sha(af)==prev['area_sha256'] and p.sha(maskfile)==prev['mask_sha256'],'Prior spatial source changed')
        ids,area,x,y=p.area_data(af);mask=p.Raster(maskfile)
        with np.load(prior/'diagnostic_2010_2019/spatial_index.npz') as idx:mfi,active_rc=q.verify_spatial_index(mask,idx,ids,area,x,y)
        preflight=p.read_json(old/'reports/partition_preflight.json');grid=geometry_from_preflight(preflight,mask)
        # Re-read a real set of 8 partition headers from the actual source for independent geometry confirmation.
        first=[r for r in preflight if r['date']=='20100101' and r['role']=='bdgdrn_sys1_l1'];p.require(len(first)==8,'Missing independent geometry set')
        for r in first:p.require(tuple(q.PartitionRaster(Path(r['path'])).geo)==tuple(r['geometry']),'Partition header changed '+r['path'])
        p.emit_json(reports/'grid_geometry.json',{'ibound':list(mask.geo),'dis_grid':list(grid.geo),'offset_in_ibound':[grid.oy,grid.ox],'basis':'All prior tile unions and eight actual source files; DIS dimensions checked separately per run'})
        maps={};map_reports={};errors=[];source_register=p.read_json(HERE/'run_source_register.json')
        for y0,y1 in q.RUNS:
            key=str(y0);run=base/f'run_{y0}_{y1}'
            try:
                source_check=check_run_register(run,source_register[run.name])
                if source_check['mismatches']:errors.append({'run':key,'error':'Run source register mismatch: '+str(source_check['mismatches'])})
                dis=q.check_dis(run/'modflow/modflow2005/mf2005_tmp/nhi.dis',grid,y0,y1)
                systems=q.config(run/'components.inp');p.require(systems==q.DEFAULT,'System selection changed')
                params=parameter_policy(run/'metaswap/para_sim.inp')
                ar=run/'metaswap/area_svat.inp';h=p.sha(ar);eq=h==prev['area_sha256']
                if not eq:
                    i2,a2,x2,y2=p.area_data(ar);eq=np.array_equal(ids,i2) and np.array_equal(area,a2) and np.array_equal(x,x2) and np.array_equal(y,y2)
                p.require(eq,'Run-specific area_svat differs')
                m=read_map(run,ids,x,y,grid,mask);m['params']=params;maps[key]=m
                try:outputcheck=check_output_mapping(run/'metaswap/idf_svat.inp',params,ids,x,y)
                except Exception as exc:outputcheck={'status':'FAILED','error':str(exc)}
                if outputcheck['status']!='PASS':errors.append({'run':key,'error':'MetaSWAP output mapping not verified: '+str(outputcheck)})
                r={**m['report'],'dis':dis,'parameters':params,'output_mapping':outputcheck,'source_register_check':source_check,'area_sha256':h,'systems':list(systems),'components_sha256':p.sha(run/'components.inp')};map_reports[key]=r
                if r['mapping_counts']['invalid'] or (r['mapping_counts']['no_layer1'] and not params['zero_without_layer1_supported']):errors.append({'run':key,'error':'Invalid mapping or unqualified fixed drainage for unlinked SVATs'})
                sel=np.flatnonzero(m['code']!=0)
                p.write_rows(reports/f'mapping_exceptions_{key}.csv',['svat','x','y','area','mapping','mf_id','mf_x','mf_y','other_layer_records','active_ibound'],((int(ids[i]),x[i],y[i],area[i],LABELS[int(m['code'][i])],int(m['mf'][i]),m['mx'][i],m['my'][i],int(m['layer_other'][i]),int(m['active'][i])) for i in sel[:10000]))
                print('Mapping',key,r['mapping_counts'],flush=True)
            except Exception as exc:errors.append({'run':key,'error':str(exc)});print('Mapping error',key,exc,flush=True)
        p.emit_json(reports/'mapping.json',{'runs':map_reports,'errors':errors});p.require('2010' in maps,'Reference mapping unavailable; no geographic fallback')
        p.identity(out,{'prior_qdr_identity_sha256':p.sha(old/'identity.json'),'prior_qdr_status_sha256':p.sha(old/'reports/status.json'),'code_sha256':p.sha(HERE/'mapping_v03.py'),'mapping':map_reports,'errors':errors,'geometry':list(grid.geo)})
        m=maps['2010'];code=m['code'];novel=code==2;zero=m['params']['zero_without_layer1_supported'];part=q.partition_index(base) if novel.any() else None
        owners=read_area_ownership(base/'run_2010_2019/metaswap',x,y,area,reports)
        tile=q.TileSampler(m['rr'][novel],m['cc'][novel],mask) if novel.any() else None
        refdir=out/'reference';refdir.mkdir(exist_ok=True);rows=[];bygroup=[];maxerr=np.zeros(len(ids));abserr=np.zeros(len(ids));olderr=np.zeros(len(ids));oldmax=np.zeros(len(ids));neterr=np.zeros(len(ids));over=np.zeros(len(ids),np.int32);zero_native=np.ones(len(ids),bool);zero_modf=np.ones(len(ids),bool);nonnull_old=np.zeros(len(ids),bool);layer2abs={k:0. for k in q.L2};native_zero_err=0.;native_zero_old_err=0.;conflicts=0;total={};annual={};year_rows=[]
        for stamp,ds in p.decades(2010,2019):
            f=old/'reference'/f'DEC_{stamp}.npz';r=native_cache(f,f.with_suffix('.json'));conflicts+=sum(v['conflicting_cells'] for v in r['partition_qa'].values())
            # Cached source is the successfully produced snapshot, not an assertion that the raw IDFs were reread today.
            with np.load(f) as z:
                native=z['qdr_native'];before=z['qdr_partition_l1_l2'];qmodf=z['qmodf'];balance=z['native_balance_plus_vcr'];vcr=z['vcr_native'];implied=z['qdr_balance_implied_reference'];parts={k:z['package_m3_'+k] for k in q.PART_ROLES}
                p.require(all(v.shape==ids.shape for v in [native,before,qmodf,balance,vcr,*parts.values()]),'Cached SVAT shape mismatch')
                raw=None
                if novel.any():
                    # Only when a real mapping refers to a cell not sampled previously, reread the original partitions.
                    if part is None:raise AssertionError('Missing raw catalog')
                    oldf=prior/'diagnostic_2010_2019'/f'DEC_{stamp}.npz';source_paths=[oldf,oldf.with_suffix('.json')]+[g for k in q.PART_ROLES for day in ds for g in part[k,day]]
                    p.require(p.source_sig(source_paths)==r['signature'],'Raw source metadata changed since snapshot '+stamp)
                    raw,qa=q.partition_decade(part,ds,tile);conflicts+=sum(v['conflicting_cells'] for v in qa.values());p.require(p.source_sig(source_paths)==r['signature'],'Raw sources changed while reading')
                corrected={k:apply_mapping(v,m,None if raw is None else raw[k],zero) for k,v in parts.items()};candidate=sum(corrected.values())/q.denom(area)
                for k in q.L2:layer2abs[k]+=p.finite_sum(np.abs(corrected[k]))
                fields={'qdr_native':native,'qdr_geographic_partition':before,'qdr_mapped_candidate':candidate,'qdr_candidate_minus_native':candidate-native,'native_balance_plus_vcr':balance,'candidate_balance_plus_vcr':balance+candidate-native,'qdr_balance_implied_reference':implied,'vcr_native':vcr,'qmodf':qmodf,'qmodf_before_drainage_native':qmodf+native,'qmodf_before_drainage_candidate':qmodf+candidate,'qsim':z['qsim'],'qsimcorrmf':z['qsimcorrmf'],'qspgw':z['qspgw'],'qdrrdi':z['qdrrdi']}
                for k,v in corrected.items():fields['package_m3_'+k]=v
            delta=candidate-native;ad=np.abs(delta);ok=np.isfinite(delta);oldad=np.abs(before-native);oldok=np.isfinite(oldad);olderr+=np.where(oldok,oldad*area,0);oldmax=np.maximum(oldmax,np.where(oldok,oldad,0));maxerr=np.maximum(maxerr,np.where(ok,ad,0));abserr+=np.where(ok,ad*area,0);neterr+=np.where(ok,delta*area,0);over+=ok&(ad>.001)
            zero_native&=native==0;zero_modf&=qmodf==0;nonnull_old|=np.isfinite(before)&(np.abs(before)>.001);native_zero_err+=float(np.sum(np.where(ok&(native==0),ad*area,0)));native_zero_old_err+=float(np.sum(np.where(np.isfinite(before)&(native==0),np.abs(before)*area,0)))
            stats={k:q.compare(v,native,area) for k,v in [('geographic',before),('mapped',candidate),('balance_implied',implied)]};rows.append({'date':stamp,'comparisons':stats,'native_balance':p.stats(balance,area),'candidate_balance':p.stats(fields['candidate_balance_plus_vcr'],area)})
            for i,label in enumerate(LABELS):
                sel=code==i;g=group_stats(candidate,native,area,sel);b=group_stats(before,native,area,sel);bygroup.append([stamp,label,int(sel.sum()),g['valid'],g['over_1mm'],g['weighted_abs_sum'],g['weighted_sum'],g['max_abs'],b['weighted_abs_sum'],int(np.sum(sel&(native==0)&(np.abs(before)>.001)))])
            # Keep corrected decade arrays on server with explicit source checkpoint SHA.
            dest=refdir/f'DEC_{stamp}.npz';receipt=dest.with_suffix('.json');existing=receipt.exists()
            if existing:
                rr=p.read_json(receipt);p.require(rr['input_sha256']==r['sha256'] and rr['sha256']==p.sha(dest),'Existing v03 checkpoint changed')
            else:p.save_npz(dest,{k:fields[k] for k in ('qdr_mapped_candidate','qdr_candidate_minus_native','candidate_balance_plus_vcr')});p.emit_json(receipt,{'input_sha256':r['sha256'],'sha256':p.sha(dest),'source_signature':r['signature']})
            for k,v in fields.items():
                if not k.startswith('package_m3_'):total[k]=total.get(k,0)+v;annual[k]=annual.get(k,0)+v
            if stamp.endswith('1231'):
                year_rows.append({'year':int(stamp[:4]),'fields':{k:p.stats(v,area) for k,v in annual.items()}});p.save_npz(refdir/f'YEAR_{stamp[:4]}.npz',annual);annual={};p.emit_json(reports/'validation_decades.json',rows);p.emit_json(reports/'years.json',year_rows)
            print('Reference',stamp,'mapped max',stats['mapped']['max_abs'],'old max',stats['geographic']['max_abs'],flush=True)
        p.write_rows(reports/'mapping_group_diagnostics.csv',['date','mapping','population','valid','over_1mm','abs_error_m3','net_error_m3','max_abs_m','old_abs_error_m3','native_zero_old_nonzero'],bygroup)
        summ={k:summarize([r['comparisons'][k] for r in rows],len(ids)) for k in ('geographic','mapped','balance_implied')}
        old_validation=p.read_json(old/'reports/validation.json')['comparisons']['qdr_partition_l1_l2']
        for k in ('relative_abs_error','abs_error_m3','net_error_m3','max_abs_m','over_1mm','complete_decades'):
            p.require(np.isclose(summ['geographic'][k],old_validation[k],rtol=1e-10,atol=1e-7),'Geographic cache aggregate disagrees with prior validated report: '+k)
        eligible=not any(e['run']=='2010' for e in errors)
        passed=gate(summ['mapped'],len(rows),eligible,conflicts)
        old_problem_ids={int(r['svat']) for r in p.read_rows(old/'reports/top_by_decade.csv') if r['ranked_by']=='qdr_candidate_minus_native' and float(r['native_m'])==0.}
        old_problem=np.isin(ids,list(old_problem_ids));top=np.unique(np.r_[np.argsort(abserr)[-2000:],np.argsort(maxerr)[-2000:],np.flatnonzero(zero_native&nonnull_old),np.flatnonzero(old_problem)])
        owner_rows=[]
        for rank in range(-1,8):
            sel=owners['rank']==rank;owner_rows.append((rank,int(sel.sum()),int((sel&old_problem).sum()),int((sel&zero_native&nonnull_old).sum()),float(olderr[sel].sum()),float(abserr[sel].sum())))
        p.write_rows(reports/'error_by_msw_owner.csv',['msw_owner_rank','svats','prior_top_native_zero_svats','persistent_native_zero_old_nonzero_svats','old_abs_error_m3','new_abs_error_m3'],owner_rows)
        p.write_rows(reports/'problem_cells.csv',['svat','x','y','area','mapping','mf_id','mf_x','mf_y','active_ibound','msw_area_owner_count','msw_area_owner_rank','msw_output_area_sum_m2','native_qdr_zero_all_decades','native_qmodf_zero_all_decades','old_nonzero','prior_top_native_zero_case','old_max_error_m','old_abs_error_m3','max_error_m','abs_error_m3','net_error_m3','over_1mm'],((int(ids[i]),x[i],y[i],area[i],LABELS[int(code[i])],int(m['mf'][i]),m['mx'][i],m['my'][i],int(m['active'][i]),int(owners['count'][i]),int(owners['rank'][i]),float(owners['area'][i]),int(zero_native[i]),int(zero_modf[i]),int(nonnull_old[i]),int(old_problem[i]),oldmax[i],olderr[i],maxerr[i],abserr[i],neterr[i],int(over[i])) for i in top))
        result={'status':'PASS_REFERENCE_CANDIDATE' if passed else 'FAIL_PRODUCTION_GATE','comparisons':summ,'conflicts':conflicts,'historical_mapping_errors':errors,'native_qdr_zero_all_decades':int(zero_native.sum()),'native_qdr_zero_all_decades_and_old_nonzero':int((zero_native&nonnull_old).sum()),'native_qdr_and_qmodf_zero_all_decades_and_old_nonzero':int((zero_native&zero_modf&nonnull_old).sum()),'native_zero_absolute_error_m3':native_zero_err,'native_zero_old_absolute_error_m3':native_zero_old_err,'layer2_absolute_cached_volume_sums':layer2abs,'output_ownership_diagnostics':owners['report'],'raw_resampling_required':bool(novel.any()),'prior_top_native_zero_svats':int(old_problem.sum()),'prior_top_native_zero_old_abs_error_m3':float(olderr[old_problem].sum()),'prior_top_native_zero_new_abs_error_m3':float(abserr[old_problem].sum()),'prior_top_native_zero_remaining_over_1mm_svats':int((old_problem&(over>0)).sum()),'tolerances':'360 decades; complete SVAT coverage; <=1 mm/decade each; <=0.1% weighted absolute relative error; no conflicts or reference mapping error','native_zero_is_not_used_to_select_candidate':True}
        p.emit_json(reports/'validation.json',result)
        data=None
        if a.data is None:
            for previous_data in (old/'frozen_v08_data',prior/'frozen_v08_data'):
                try:data=p.find_data(base,previous_data,out);break
                except FileNotFoundError:pass
        if data is None:data=p.find_data(base,a.data,out)
        ref=p.membership(data,ids,area,x,y);q.write_tables(refdir,'2010_2019',{k+'_mm_year':v*100 for k,v in total.items()},ids,area,ref)
        status['status']='REFERENCE_PASS_HISTORICAL_IN_PROGRESS' if passed and not errors and not a.reference_only else ('REFERENCE_PASS_HISTORICAL_NOT_RUN' if passed else 'REFERENCE_COMPLETE_PRODUCTION_BLOCKED')
        p.emit_json(reports/'status.json',status)
        if passed and not errors and not a.reference_only:
            hist_count=history(out,base,refdir,maps,ids,area,x,y,ref,mask,old,prior)
            status.update(status='COMPLETE_HISTORICAL_PARTIAL_SUPPORT_CANDIDATE',decades=hist_count,full_historical_qdr_admitted=False)
    except Exception as exc:status.update(status='FAILED',error=str(exc),traceback=traceback.format_exc());print(traceback.format_exc(),flush=True)
    finally:
        p.emit_json(reports/'status.json',status);dest=HERE/('QDR_v03_report_'+dt.datetime.now().strftime('%Y%m%d_%H%M%S')+'.zip')
        with zipfile.ZipFile(dest,'w',zipfile.ZIP_DEFLATED) as z:
            for f in reports.rglob('*'):
                if f.is_file():z.write(f,'reports/'+str(f.relative_to(reports)).replace('\\','/'))
        lock.unlink();print('Report:',dest,flush=True)
    return 0 if status['status'] in ('COMPLETE_HISTORICAL_PARTIAL_SUPPORT_CANDIDATE','REFERENCE_PASS_HISTORICAL_NOT_RUN') else 2

def verify_prior_report(old,hashes):
    for name,digest in hashes.items():p.require(p.sha(old/name)==digest,'Prior server report differs from received snapshot: '+name)

def check_run_register(run,register):
    observed={};mismatches=[]
    for name,r in register.items():
        f=run/name;size=f.stat().st_size;rec={'bytes':size,'expected_bytes':r['bytes'],'historical_sha256':r['sha256']}
        if size!=r['bytes']:mismatches.append(name+': size differs')
        if r['sha256']:
            rec['sha256']=p.sha(f)
            if rec['sha256']!=r['sha256']:mismatches.append(name+': SHA256 differs')
        observed[name]=rec
    return {'files':observed,'mismatches':mismatches,'unhashed_inventory_inputs_size_only':True}

def check_output_mapping(path,params,ids,x,y):
    g=params['output_grid'];required=('idf_ncol','idf_nrow','idf_dx','idf_dy','idf_xmin','idf_ymin')
    p.require(all(k in g for k in required),'Missing scalar IDF output geometry in para_sim')
    p.require(g['idf_dx']==g['idf_dy']==250 and g.get('idf_sx',0)!=1 and g.get('idf_sy',0)!=1,'Unsupported MetaSWAP output raster geometry')
    nx,ny=int(g['idf_ncol']),int(g['idf_nrow']);p.require(nx==g['idf_ncol'] and ny==g['idf_nrow'] and nx>0 and ny>0,'Invalid IDF output shape')
    lookup={int(s):i for i,s in enumerate(ids)};rr=np.full(len(ids),-1,np.int32);cc=rr.copy();counts=np.zeros(len(ids),np.int32);other=0
    with path.open(encoding='latin1') as f:
        for lineno,line in enumerate(f,1):
            if not line.strip():continue
            try:s,r,c=int(line[:10]),int(line[10:20]),int(line[20:30])
            except ValueError as exc:raise ValueError('Invalid idf_svat record '+str(lineno)+': '+repr(line[:80])) from exc
            if s not in lookup:other+=1;continue
            i=lookup[s];counts[i]+=1;rr[i]=r;cc[i]=c
    good=(counts==1)&(rr>=1)&(rr<=ny)&(cc>=1)&(cc<=nx)
    mx=g['idf_xmin']+(cc-.5)*250;my=g['idf_ymin']+ny*250-(rr-.5)*250
    same=good&(mx==x)&(my==y)
    return {'status':'PASS' if same.all() else 'MISMATCH','sha256':p.sha(path),'valid':int(good.sum()),'same_xy':int(same.sum()),'shifted_xy':int((good&~same).sum()),'missing_or_invalid':int((~good).sum()),'outside_population_records':other,'grid':[nx,ny,g['idf_xmin'],g['idf_ymin']+ny*250,250,250]}

def read_area_ownership(msw,x,y,area,reports):
    n=len(x);sampler=p.Sampler(x,y);result={};qdr_count=np.full(n,-1,np.int16);qdr_rank=np.full(n,-1,np.int16);qdr_area=np.full(n,np.nan)
    for role in ('bdgqdr','bdgqmodf','msw_qsim','msw_vcr'):
        try:
            folders={v.name.lower():v for v in msw.iterdir() if v.is_dir()};folder=folders[role];files={}
            for f in folder.iterdir():
                mt=re.fullmatch(r'area_l1_p(\d{3})\.idf',f.name,re.I)
                if mt:
                    rank=int(mt[1]);p.require(rank not in files,'Duplicate partition area raster');files[rank]=f
            p.require(set(files)==set(range(8)),'Eight area masks not found for '+role)
            count=np.zeros(n,np.int16);rank_array=np.full(n,-1,np.int16);summed=np.zeros(n);rank_stats=[]
            for rank,f in sorted(files.items()):
                r=q.PartitionRaster(f);v,inside=sampler.sample(r);pos=np.isfinite(v)&(v>0);count+=pos;summed+=np.where(pos,v,0);rank_array[pos]=rank
                rank_stats.append({'rank':rank,'positive_cells':int(pos.sum()),'positive_area_m2':float(np.sum(v[pos])),'geometry':list(r.geo),'sha256':p.sha(f)})
            rank_array[count!=1]=-1
            result[role]={'status':'COMPLETE','zero_owner':int((count==0).sum()),'one_owner':int((count==1).sum()),'multiple_owners':int((count>1).sum()),'area_match_0_01m2':int((np.abs(summed-area)<=.01).sum()),'area_sum_m2':float(summed.sum()),'ranks':rank_stats}
            if role=='bdgqdr':qdr_count,qdr_rank,qdr_area=count,rank_array,summed
        except Exception as exc:result[role]={'status':'UNAVAILABLE','error':str(exc)}
    p.emit_json(reports/'output_area_ownership.json',result)
    return {'count':qdr_count,'rank':qdr_rank,'area':qdr_area,'report':result}

def history(out,base,refdir,maps,ids,area,x,y,ref,mask,old,prior):
    """Produce explicit partial-layer historical diagnostics only after the reference gate passes."""
    root=base/'LWKM_run_resultaten_totaal';cat={}
    for r in p.read_rows(HERE/'catalog.csv'):
        k=r['role'];c=cat.setdefault(k,{});p.require(r['date'] not in c,'Duplicate catalog');c[r['date']]=root/r['path']
    dates=set(p.days(1970,2022));decades=set(s for s,_ in p.decades(1970,2022))
    for k in q.CORE:p.require(set(cat[k])==decades,'Incomplete '+k)
    for k in q.L1:p.require(set(cat[k])==dates,'Incomplete '+k)
    part=q.partition_index(base);hist=out/'historical_available';hist.mkdir(exist_ok=True)
    climate={};recent={};annual={};year_rows=[];support=[];sampler=p.Sampler(x,y)
    for stamp,ds in p.decades(1970,2022):
        year=int(stamp[:4]);key=str(next(a for a,b in q.RUNS if a<=year<=b));m=maps[key];mapped=m['code']<=2;no_l1=m['code']==3
        mode='L1_ONLY_MISSING_L2' if year<2010 else 'NATIVE_QDR' if year<2020 else 'PARTITION_L1_L2_CANDIDATE'
        file=hist/f'DEC_{stamp}.npz';receipt=file.with_suffix('.json')
        if year<2010:paths=[cat[k][stamp] for k in q.CORE]+[cat[k][d] for d in ds for k in q.L1]
        elif year<2020:paths=[prior/'diagnostic_2010_2019'/f'DEC_{stamp}.npz',old/'reference'/f'DEC_{stamp}.npz']
        else:paths=[cat[k][stamp] for k in q.CORE]+[f for k in q.PART_ROLES for d in ds for f in part[k,d]]
        sig=p.source_sig(paths);cached=p.cache_read(file,receipt,sig)
        if cached:
            with np.load(file) as z:fields={k:z[k] for k in z.files}
        else:
            if 2010<=year<2020:
                with np.load(paths[0]) as z:terms={k:z['msw_'+orig] for k,orig in zip(q.CORE,p.MSW_TERMS[:7])}
                with np.load(paths[1]) as z:qdr=z['qdr_native']
                native_cache(paths[0],paths[0].with_suffix('.json'));native_cache(paths[1],paths[1].with_suffix('.json'))
            else:
                terms={k:sampler.sample(p.Raster(cat[k][stamp]))[0] for k in q.CORE}
                qdr=np.full(len(ids),np.nan)
                if year<2010:
                    ms=p.Sampler(m['mx'][mapped],m['my'][mapped]);vol=np.zeros(int(mapped.sum()))
                    for d in ds:
                        for k in q.L1:vol+=q.sample_package(ms,cat[k][d])
                else:
                    tt=q.TileSampler(m['rr'][mapped],m['cc'][mapped],mask);components,qa=q.partition_decade(part,ds,tt);p.require(not any(v['conflicting_cells'] for v in qa.values()),'Partition conflict '+stamp);vol=sum(components.values())
                qdr[mapped]=vol/q.denom(area[mapped]);p.require(not no_l1.any() or m['params']['zero_without_layer1_supported'],'Unqualified unlinked SVAT')
                qdr[no_l1]=0.
            p.require(np.isfinite(qdr).all(),'Incomplete Qdr available support '+stamp)
            fields={**terms,'qdr_available':qdr,'qmodf_before_drainage_available':terms['bdgqmodf']+qdr,'eight_term_available_residual':sum(terms.values())+qdr}
            p.require(p.source_sig(paths)==sig,'Historical sources changed '+stamp);p.save_npz(file,fields);p.emit_json(receipt,{'signature':sig,'sha256':p.sha(file),'support':mode})
        support.append((stamp,len(ds),mode))
        for k,v in fields.items():
            annual[k]=annual.get(k,0)+v
            if 1991<=year<=2020:climate[k]=climate.get(k,0)+v
            if 2010<=year<=2020:recent[k]=recent.get(k,0)+v
        if stamp.endswith('1231'):
            p.save_npz(hist/f'YEAR_{year}.npz',annual);year_rows.append({'year':year,'support':mode,'fields':{k:p.stats(v,area) for k,v in annual.items()}});annual={};p.emit_json(out/'reports/historical_years.json',year_rows);p.write_rows(out/'reports/historical_support.csv',['date','days','qdr_support'],support)
        print('Historical partial support',stamp,mode,flush=True)
    fields={k+'_mixed_support_mm_year':v*1000/30 for k,v in climate.items()}
    fields.update({k+'_2010_2020_native_or_partition_candidate_mm_year':v*1000/11 for k,v in recent.items()})
    q.write_tables(hist,'1991_2020_PARTIAL_SUPPORT',fields,ids,area,ref)
    return len(support)

if __name__=='__main__':sys.exit(main())
