"""Final available-support products; no native closure claim, no raw IDF reread."""
import argparse, csv, datetime as dt, json, os, sys, traceback, zipfile
from itertools import zip_longest
from pathlib import Path
import numpy as np
import previous as p
HERE=Path(__file__).resolve().parent
CORE=tuple(k.lower() for k in p.MSW_TERMS[:7]); HIST=CORE+('qdr_available','qmodf_before_drainage_available','eight_term_available_residual')
NATIVE=('bdgqdr','msw_qdrrdi','bdgqspgw','msw_vcr','msw_reconstructed_vcr','msw_residual_including_vcr','msw_qsim','msw_qsimcorrmf','msw_sc1')+p.ET_PARTS+('msw_Qinf','msw_Tpot')
MF=('bdgfff_new','bdgfrf_new','qlat_new_minus_old','bdgflf','bdgqlat_old','qlat_new_candidate','bdgwel_new','bdgghb_old','bdgghb_new','mf_available_old_ghb','mf_available_new_ghb')+p.MF_PACK

def require(v,msg): p.require(v,msg)
def fmt(v):return format(float(v),'.15g') if np.isfinite(v) else ''
def bound(path, local):require(p.sha(path)==p.sha(HERE/local),'Source report changed: '+str(path))
def checked_npz(path,keys,n):
    r=p.read_json(path.with_suffix('.json'));require(p.sha(path)==r['sha256'],'Cache hash mismatch '+str(path))
    with np.load(path,allow_pickle=False) as z:
        a={k:z[k].astype(np.float64,copy=False) for k in keys}
    require(all(v.shape==(n,) for v in a.values()),'Cache shape mismatch '+str(path));return a,r

def hru_agg(v,ref):
    g=ref['group'];w=ref['area'];n=int(g.max())+1;good=np.isfinite(v)
    total=np.bincount(g,weights=w,minlength=n);cov=np.bincount(g,weights=w*good,minlength=n)
    sm=np.bincount(g,weights=np.where(good,v,0)*w,minlength=n)
    return np.where(np.bincount(g,weights=good,minlength=n)==np.bincount(g,minlength=n),sm/total,np.nan)
def hru_sum(v,ref):
    g=ref['group'];n=int(g.max())+1;good=np.isfinite(v);cnt=np.bincount(g,weights=good,minlength=n);expected=np.bincount(g,minlength=n);sm=np.bincount(g,weights=np.where(good,v,0),minlength=n);return np.where(cnt==expected,sm,np.nan)
def hru_max(v,ref):
    g=ref['group'];a=np.full(int(g.max())+1,-np.inf);np.maximum.at(a,g,np.where(np.isfinite(v),v,-np.inf));return np.where(np.bincount(g,weights=np.isfinite(v),minlength=len(a))==np.bincount(g,minlength=len(a)),a,np.nan)
def physical_hru(fields,ref):
    result={}
    for k,v in fields.items():
        result[k+('_area_weighted_cell_mean' if k.endswith('_m3') else '')]=hru_agg(v,ref)
        if k.endswith('_m3') and not any(t in k for t in ('bdgfff','bdgfrf')):
            # Individual full-cell totals; selection has one SVAT per cell.
            result[k+'_sum_complete']=hru_sum(v,ref)
        elif k.endswith('_m'):
            result[k[:-2]+'_volume_m3_complete']=hru_sum(v*ref['area'],ref)
        elif k.endswith('_mm_year'):
            result[k[:-8]+'_volume_m3_year_complete']=hru_sum(v*ref['area']/1000,ref)
    return result
def add(dst,src):
    for k,v in src.items():dst[k]=dst.get(k,0)+v

def verify_formula(a):
    for k,b in [('qmodf_before_drainage_available',a['bdgqmodf']+a['qdr_available']),('eight_term_available_residual',sum(a[k] for k in CORE)+a['qdr_available'])]:
        require(np.allclose(a[k],b,rtol=1e-9,atol=1e-10,equal_nan=True),'Formula mismatch '+k)

def write_frank(out,root,wb,ref,climate,reference,quality):
    manifest=p.read_json(HERE/'wb_frank_manifest.json');src=wb/'frank_1991_2020_WEL_v02';bound(src/'manifest.json','wb_frank_manifest.json')
    hashes={};effects=[];metrics=[];hru_areas=np.bincount(ref['group'],weights=ref['area']);hpos={int(k):i for i,k in enumerate(np.unique(ref['hru']))};dest=out/'frank_extended';dest.mkdir(exist_ok=True)
    for variant,folder,s,h in p.VARIANTS:
        ix=ref['don'] if variant in ('C','D') else np.arange(len(ref['sid']))
        # profile quantities follow donor, whereas target QA is kept separately.
        cols={**{k:v[ix] for k,v in climate.items()},**{k:v[ix] for k,v in reference.items()},**{'profile_'+k:v[ix] for k,v in quality.items()},**{'target_'+k:v for k,v in quality.items()}}
        hc={k:(hru_max(v,ref) if 'max_abs' in k else hru_agg(v,ref)) for k,v in cols.items()}
        for name,pos,extra,expected in [(s,ref['pos'],cols,len(ref['sid'])),(h,hpos,hc,len(hpos))]:
            new=src/name;old=root/'frank_export_eindtabel'/folder/name
            require(p.sha(new)==manifest['files'][name] and p.sha(old)==manifest['sources'][name],'Frank source hash mismatch '+name)
            seen=set();changed=0;maxdelta=0.;temp=dest/(name+'.partial'); compare={k:[] for k in ('old_R0','new_R0','old_MSW7','new_MSW8','area')}
            with new.open(encoding='utf-8-sig',newline='') as f,old.open(encoding='utf-8-sig',newline='') as fo,temp.open('w',encoding='utf8',newline='') as g:
                r=csv.DictReader(f);o=csv.DictReader(fo);hdr=r.fieldnames;require(len(hdr)==49 and hdr==o.fieldnames and not set(hdr)&set(extra),'Frank schema mismatch');w=csv.DictWriter(g,hdr+list(extra));w.writeheader()
                for row,orig in zip_longest(r,o):
                    require(row is not None and orig is not None,'Different Frank row count '+name)
                    key=int(row[p.ID]);require(key==int(orig[p.ID]) and key not in seen and key in pos,'Frank key/order mismatch');seen.add(key);i=pos[key]
                    require(all(row[k]==orig[k] for k in hdr if k not in (p.WEL,p.R0)),'Unexpected historical Frank column change '+str(key))
                    delta=float(row[p.WEL])-float(orig[p.WEL]);require(abs(float(row[p.R0])-float(orig[p.R0])-delta)<2e-5,'R0 delta mismatch');changed+=abs(delta)>1e-6;maxdelta=max(maxdelta,abs(delta))
                    if name==s:require(abs(float(row[p.AREA])-ref['area'][i])<.001,'SVAT area mismatch')
                    else:require(np.isclose(float(row[p.AREA]),hru_areas[i],rtol=2e-10,atol=.001),'HRU area mismatch')
                    compare['old_R0'].append(float(orig[p.R0]));compare['new_R0'].append(float(row[p.R0]));compare['old_MSW7'].append(float(row['Waterbalansfout MetaSWAP']) if row.get('Waterbalansfout MetaSWAP','').strip() else np.nan);compare['new_MSW8'].append(extra['eight_term_available_residual_1991_2020_mixed_support_mm_year'][i] if 'eight_term_available_residual_1991_2020_mixed_support_mm_year' in extra else np.nan);compare['area'].append(float(row[p.AREA]))
                    row.update({k:fmt(v[i]) for k,v in extra.items()});w.writerow(row)
                require(len(seen)==expected,'Incomplete Frank table')
            wgt=np.asarray(compare.pop('area'));
            for k,values in compare.items():
                vals=np.asarray(values);good=np.isfinite(vals);ok=bool(good.any());metrics.append((variant,name,k,int(good.sum()),float(wgt[good].sum()),float(np.average(vals[good],weights=wgt[good])) if ok else '',float(np.average(abs(vals[good]),weights=wgt[good])) if ok else '',float(np.max(abs(vals[good]))) if ok else '',int((abs(vals[good])>100).sum())))
            temp.replace(dest/name);hashes[name]=p.sha(dest/name);effects.append((variant,name,expected,changed,maxdelta));print('Frank',name,flush=True)
    p.write_rows(out/'reports/frank_comparison.csv',['variant','file','rows','wel_changed','max_abs_wel_delta_mm_year'],effects)
    p.write_rows(out/'reports/frank_balance_comparison.csv',['variant','file','diagnostic','valid_rows','covered_area_m2','weighted_net_mm_year','weighted_abs_mm_year','max_abs_mm_year','over_100mm_year'],metrics)
    p.emit_json(dest/'manifest.json',{'status':'COMPLETE_EXTENDED_CANDIDATE','files':hashes,'original_49_columns':'WEL-v02 field values preserved; appended diagnostics only','climate_period':'1991-2020 mixed support','reference_period':'2010-2019','HRU_quality_max':'maximum member; other fields target-area weighted (m3/year_cell columns are area-weighted means of member full-cell values, not HRU total)','full_closure':False})

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--base',type=Path,default=p.BASE);ap.add_argument('--out',type=Path);ap.add_argument('--data',type=Path);a=ap.parse_args();base=a.base;reb=base/'LWKM_rebuilds';wb=reb/'WB_Integrated_v01_20261202';q=reb/'QDR_v04_20261204';hist=q/'historical_available';out=a.out or reb/'WB_Final_v01_20261208';out.mkdir(parents=True,exist_ok=True);reports=out/'reports';reports.mkdir(exist_ok=True)
    lock=out/'RUNNING.lock';fd=os.open(str(lock),os.O_CREAT|os.O_EXCL|os.O_WRONLY);os.close(fd);status={'status':'FAILED'}
    try:
        p.emit_json(reports/'status.json',{'status':'IN_PROGRESS','full_closure':False,'strict_qdr_gate':'FAIL_UNCHANGED'})
        for row in p.read_rows(HERE/'sha256.csv'):require(p.sha(HERE/row['file'])==row['sha256'],'Package changed '+row['file'])
        for k in ('status.json','historical_support.csv','affected_svats.csv','validation_by_population.json','historical_years.json'):bound(q/'reports'/k,'qdr_'+k)
        qidentity=p.read_json(q/'identity.json');require(all(qidentity.get(k)==v for k,v in p.read_json(HERE/'qdr_expected_identity.json').items()),'QDR v04 source identity mismatch')
        bound(wb/'identity.json','wb_identity.json');bound(wb/'reports/status.json','wb_status.json');identity=p.read_json(wb/'identity.json');require(identity['code_sha256']==p.sha(HERE/'previous.py'),'Integrated reader identity mismatch');af=Path(identity['area_path']);require(p.sha(af)==identity['area_sha256'] and p.sha(Path(identity['mask_path']))==identity['mask_sha256'],'Spatial source changed')
        ids,area,x,y=p.area_data(af);data=p.find_data(base,a.data or (wb/'frozen_v08_data' if (wb/'frozen_v08_data'/'SVAT_HRU.csv.gz').is_file() else None),out);ref=p.membership(data,ids,area,x,y);n=len(ids);ix=ref['ix'];sel=np.zeros(n,bool);sel[ix]=True
        with np.load(wb/'diagnostic_2010_2019/spatial_index.npz') as z:
            require(np.array_equal(z['svat'],ids) and np.array_equal(z['area_m2'],area) and np.array_equal(z['x'],x) and np.array_equal(z['y'],y),'Spatial index mismatch');mf_ix=z['svat_to_mf_active_index'].copy();mf_n=len(z['mf_active_row_col']); require(len(np.unique(mf_ix[ix][mf_ix[ix]>=0]))==int((mf_ix[ix]>=0).sum()),'Selected MF cell duplicated')
        support={r['date']:r for r in p.read_rows(HERE/'qdr_historical_support.csv')};dates=list(p.decades(1970,2022));require(len(support)==len(dates)==1908 and set(support)=={s for s,_ in dates},'Historical support incomplete')
        root=base/'LWKM_run_resultaten_totaal';fw=wb/'frank_1991_2020_WEL_v02';bound(fw/'manifest.json','wb_frank_manifest.json');fm=p.read_json(HERE/'wb_frank_manifest.json')
        # Verify all 16 Frank tables and paths before long processing.
        for variant,folder,sname,hname in p.VARIANTS:
            for name in (sname,hname):
                require(p.sha(fw/name)==fm['files'][name] and p.sha(root/'frank_export_eindtabel'/folder/name)==fm['sources'][name],'Frank preflight hash mismatch '+name)
        for stamp,ds in dates:
            fp=hist/f'DEC_{stamp}.npz';require(fp.is_file() and fp.with_suffix('.json').is_file(),'Missing historical checkpoint '+stamp)
            if '20100101'<=stamp<='20191231':
                fp=wb/'diagnostic_2010_2019'/f'DEC_{stamp}.npz';require(fp.is_file() and fp.with_suffix('.json').is_file(),'Missing integrated checkpoint '+stamp)
        for yr in range(1970,2023):require((hist/f'YEAR_{yr}.npz').is_file(),'Missing historical year '+str(yr))
        require((hist/'REFERENCE_QUALITY_2010_2019_SVAT_A_basis.csv').is_file(),'Missing v04 quality table')
        # Fail fast on unexpected actual cache schema before the 53-year pass.
        for stamp in ('19700110','20091231','20100110','20191231','20200110','20221231'):
            fp=hist/f'DEC_{stamp}.npz';vals,r=checked_npz(fp,HIST,n);verify_formula(vals);require(r['support']==support[stamp]['qdr_support'],'Historical preflight support mismatch '+stamp)
        for stamp in ('20100110','20191231'):
            fp=wb/'diagnostic_2010_2019'/f'DEC_{stamp}.npz';r=p.read_json(fp.with_suffix('.json'));require(p.sha(fp)==r['sha256'],'Reference preflight cache hash mismatch '+stamp)
            with np.load(fp,allow_pickle=False) as z:
                expected={'msw_'+k for k in NATIVE}|{'mf_'+k for k in MF}|{'msw_coupled_available_old_m3','msw_coupled_available_new_m3'};require(expected.issubset(z.files),'Reference preflight missing fields '+str(sorted(expected-set(z.files))))
        print('PREFLIGHT OK: bound reports, spatial inputs, 16 Frank tables, dates, sampled cache schemas',flush=True)
        p.identity(out,{'code':p.sha(HERE/'final.py'),'qdr_support':p.sha(HERE/'qdr_historical_support.csv'),'qdr_identity':p.sha(q/'identity.json'),'frank_manifest':p.sha(HERE/'wb_frank_manifest.json'),'wb_identity':p.sha(HERE/'wb_identity.json'),'member':p.MEMBER_SHA,'donor':p.DONOR_SHA})
        yearly=out/'annual';yearly.mkdir(exist_ok=True);hdec=out/'hru_decades';hdec.mkdir(exist_ok=True);p.save_npz(out/'spatial_index.npz',{'svat':ref['sid'],'hru':ref['hru'],'area_m2':ref['area'],'x':x[ix],'y':y[ix],'profile_source_svat':ref['sid'][ref['don']]})
        climate={};recent={};annual={};rannual={};ext=[];summary=[];annual_max=np.zeros(n);dec_max=np.zeros(n);annual_abs=np.zeros(n);annual_over=np.zeros(n,np.int16);ext_all=[];refcount=0; historical_reports={int(r['year']):r for r in p.read_json(HERE/'qdr_historical_years.json')}; require(set(historical_reports)==set(range(1970,2023)),'Historical report year count')
        for stamp,ds in dates:
            yr=int(stamp[:4]);mode=support[stamp]['qdr_support'];require(int(support[stamp]['days'])==len(ds),'Wrong day count')
            v,receipt=checked_npz(hist/f'DEC_{stamp}.npz',HIST,n);require(receipt['support']==mode,'Support mismatch');verify_formula(v);require(all(np.isfinite(vv).all() for vv in v.values()),'Historical NoData differs from complete received report '+stamp);add(annual,v)
            if 1991<=yr<=2020:add(climate,v)
            res=v['eight_term_available_residual'];dec_max=np.maximum(dec_max,np.abs(res)); hv={k+'_m':vv[ix] for k,vv in v.items()}
            if 2010<=yr<=2019:
                path=wb/'diagnostic_2010_2019'/f'DEC_{stamp}.npz';r=p.read_json(path.with_suffix('.json'));require(p.sha(path)==r['sha256'],'Integrated cache hash mismatch '+stamp)
                with np.load(path,allow_pickle=False) as z:
                    rr={k:z['msw_'+k].astype(float) for k in NATIVE};require(all(vv.shape==(n,) for vv in rr.values()),'MetaSWAP shape mismatch');require(np.allclose(rr['bdgqdr'],v['qdr_available'],atol=1e-10,rtol=1e-10,equal_nan=True),'Native Qdr mismatch');require(np.allclose(rr['msw_reconstructed_vcr'],-(sum(v[k] for k in CORE)+v['qdr_available']+rr['msw_qdrrdi']+rr['bdgqspgw']),atol=1e-10,rtol=1e-9,equal_nan=True),'Reconstructed VCR formula mismatch');require(np.allclose(rr['msw_residual_including_vcr'],rr['msw_vcr']-rr['msw_reconstructed_vcr'],atol=1e-10,equal_nan=True),'Native residual mismatch')
                    extra={k+'_m':vv for k,vv in rr.items() if k!='msw_sc1'};extra.update({'reference_'+k+'_m':v[k] for k in CORE});extra['msw_sc1_decade_sample']=rr['msw_sc1']
                    for k in MF:
                        vv=z['mf_'+k];require(vv.shape==(mf_n,),'MF shape mismatch');mapped=np.full(n,np.nan);inside=mf_ix>=0;mapped[inside]=vv[mf_ix[inside]];extra['mf_'+k+'_cell_m3']=mapped
                    for k in ('coupled_available_old_m3','coupled_available_new_m3'):extra[k]=z['msw_'+k]
                add(recent,extra);add(rannual,extra);refcount+=1
                for k,vv in extra.items():hv[k]=vv[ix]
            # HRU MF cell-volume fields are mean per member cell, not sum; label explicitly.
            p.save_npz(hdec/f'DEC_{stamp}.npz',{'HRU':np.unique(ref['hru']),**physical_hru(hv,ref)})
            if stamp.endswith('1231'):
                with np.load(hist/f'YEAR_{yr}.npz') as z:
                    for k,vv in annual.items():require(np.allclose(z[k],vv,atol=1e-9,rtol=1e-10,equal_nan=True),'Annual source mismatch '+str(yr)+' '+k)
                for k,vv in annual.items():
                    reported=historical_reports[yr]['fields'][k];actual=p.stats(vv,area);require(actual['valid']==reported['valid'] and all(np.isclose(actual[j],reported[j],rtol=1e-10,atol=1e-5) for j in ('weighted_sum','weighted_abs_sum','max_abs')),'Historical annual report mismatch '+str(yr)+' '+k)
                b=annual['eight_term_available_residual'];annual_max=np.maximum(annual_max,np.abs(b));annual_abs+=np.abs(b);annual_over+=np.abs(b)>.1;fields={k+'_mm_year':vv*1000 for k,vv in annual.items()};fields.update({('msw_sc1_mean_of_36_decade_samples' if k=='msw_sc1_decade_sample' else k):vv/36 if k=='msw_sc1_decade_sample' else vv for k,vv in rannual.items()});p.save_npz(yearly/f'SVAT_{yr}.npz',{k:vv[ix] for k,vv in fields.items()});p.hru_csv(yearly/f'HRU_{yr}.csv',physical_hru({k:vv[ix] for k,vv in fields.items()},ref),ref)
                for label,s in [('LWKM',sel),('outside_LWKM',~sel)]:
                    inds=np.flatnonzero(s&np.isfinite(b));top=inds[np.argsort(abs(b[inds]))[-20:][::-1]];summary.append((yr,label,mode,len(inds),float(np.dot(b[inds],area[inds])/area[inds].sum()*1000),float(np.dot(abs(b[inds]),area[inds])/area[inds].sum()*1000),float(abs(b[top[0]])*1000),int((abs(b[inds])>.1).sum())))
                    for i in top:ext.append((yr,label,int(ids[i]),x[i],y[i],area[i],b[i]*1000,b[i]*area[i],annual['qdr_available'][i]*1000,annual['bdgqmodf'][i]*1000))
                    for i in inds[np.abs(b[inds])>.1]:ext_all.append((yr,label,mode,int(ids[i]),int(ref['hru'][ref['pos'][int(ids[i])]]) if sel[i] else '',x[i],y[i],area[i],b[i]*area[i],*(annual[k][i]*1000 for k in HIST)))
                annual={};rannual={};print('Year',yr,'verified',flush=True)
        require(refcount==360,'Native reference incomplete');p.write_rows(reports/'annual_population.csv',['year','population','support','valid','net_mm_year','abs_mm_year','max_abs_mm_year','over_100mm'],summary);p.write_rows(reports/'extreme_annual.csv',['year','population','svat','x','y','area_m2','residual_mm_year','residual_m3_year','qdr_mm_year','qmodf_mm_year'],ext)
        p.write_rows(reports/'all_annual_residuals_over_100mm.csv',['year','population','qdr_support','SVAT','HRU','x','y','area_m2','residual_m3_year']+[k+'_mm_year' for k in HIST],ext_all)
        quality={'historical_max_abs_annual_residual_mm':annual_max[ix]*1000,'historical_max_abs_decade_residual_mm':dec_max[ix]*1000,'historical_mean_abs_annual_residual_mm':annual_abs[ix]*1000/53,'historical_fraction_years_over_100mm':annual_over[ix]/53};# reference QA all cells from cached v04 full quality table
        f=hist/'REFERENCE_QUALITY_2010_2019_SVAT_A_basis.csv';names=['reference_max_abs_error_mm_decade','reference_abs_error_mm_year','reference_net_error_mm_year','reference_fraction_decades_over_1mm'];qa={k:np.full(len(ix),np.nan) for k in names};seen=set()
        for r in p.read_rows(f):
            key=int(r['SVAT']);i=ref['pos'][key];require(key not in seen,'Duplicate quality SVAT');seen.add(key)
            for k in names:qa[k][i]=float(r[k])
        require(len(seen)==len(ix) and all(np.isfinite(v).all() for v in qa.values()),'Reference QA incomplete')
        affected=set()
        for r in p.read_rows(HERE/'qdr_affected_svats.csv'):
            if r['in_LWKM']=='1':
                i=ref['pos'][int(r['svat'])];affected.add(i);expect=[float(r['max_error_m'])*1000,float(r['abs_error_m3'])/ref['area'][i]*100,float(r['net_error_m3'])/ref['area'][i]*100,int(r['over_1mm'])/360];require(all(np.isclose(qa[k][i],v,rtol=1e-8,atol=1e-7) for k,v in zip(names,expect)),'QA report mismatch')
        require(affected==set(np.flatnonzero(qa[names[3]]>0)), 'Affected QA population mismatch')
        qa_report=p.read_json(HERE/'qdr_validation_by_population.json')['LWKM'];require(np.isclose(np.dot(qa[names[1]],ref['area'])/100,qa_report['abs_error_m3'],rtol=1e-9) and np.isclose(np.dot(qa[names[2]],ref['area'])/100,qa_report['net_error_m3'],rtol=1e-9) and int(round(float(qa[names[3]].sum())*360))==qa_report['over_1mm'],'QA total mismatch')
        quality.update(qa);clim={k+'_1991_2020_mixed_support_mm_year':v[ix]*1000/30 for k,v in climate.items()};rr={}
        for k,v in recent.items():
            if k=='msw_sc1_decade_sample':rr[k+'_2010_2019_mean']=v[ix]/360
            elif k.endswith('_m'):rr[k[:-2]+'_2010_2019_mm_year']=v[ix]*100
            else:rr[k+'_2010_2019_m3_year_cell']=v[ix]/10
        write_frank(out,base/'LWKM_run_resultaten_totaal',wb,ref,clim,rr,quality)
        # Period and support manifest for every existing SVAT decade and new HRU decade.
        p.write_rows(out/'decade_source_index.csv',['date','days','qdr_support','source_svat_npz_full_population','source_receipt','integrated_reference_npz','integrated_reference_receipt','hru_npz','hru_sha256'],((stamp,len(ds),support[stamp]['qdr_support'],str(hist/f'DEC_{stamp}.npz'),str(hist/f'DEC_{stamp}.json'),str(wb/'diagnostic_2010_2019'/f'DEC_{stamp}.npz') if '20100101'<=stamp<='20191231' else '',str(wb/'diagnostic_2010_2019'/f'DEC_{stamp}.json') if '20100101'<=stamp<='20191231' else '',str(hdec/f'DEC_{stamp}.npz'),p.sha(hdec/f'DEC_{stamp}.npz')) for stamp,ds in dates))
        p.write_rows(out/'reports/annual_output_hashes.csv',['file','sha256'],((f.name,p.sha(f)) for f in sorted(yearly.iterdir()) if f.is_file()))
        # Preserve BND as raw reference diagnostic, not as flux. These exact reports were received from the integrated run.
        for name in ('bnd_daily.csv','bnd_nonzero_examples.csv','frank_wel_effect.csv'):(reports/('prior_'+name)).write_bytes((HERE/('wb_'+name)).read_bytes())
        status={'status':'COMPLETE_AVAILABLE_SUPPORT_CANDIDATE','historical_decades':1908,'reference_decades':360,'frank_tables':8,'full_closure':False,'native_vcr_period':'2010-2019 only','strict_qdr_gate':'FAIL_UNCHANGED'}
    except Exception as e:status.update(error=str(e),traceback=traceback.format_exc());print(traceback.format_exc(),flush=True)
    finally:
        p.emit_json(reports/'status.json',status);dest=HERE/('WB_Final_report_'+dt.datetime.now().strftime('%Y%m%d_%H%M%S')+'.zip')
        with zipfile.ZipFile(dest,'w',zipfile.ZIP_DEFLATED) as z:
            for f in reports.glob('*'):z.write(f,'reports/'+f.name)
            if status['status'].startswith('COMPLETE'):z.write(out/'frank_extended/manifest.json','frank_manifest.json');z.write(out/'decade_source_index.csv','decade_source_index.csv');z.write(out/'identity.json','identity.json')
        lock.unlink();print('Report:',dest,flush=True)
    return 0 if status['status'].startswith('COMPLETE') else 2
if __name__=='__main__':sys.exit(main())
