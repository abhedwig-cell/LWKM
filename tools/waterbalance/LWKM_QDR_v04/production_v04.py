"""Historical available-support candidate and independent local exception audit."""
import argparse, datetime as dt, json, os, sys, traceback, zipfile
from pathlib import Path
from types import SimpleNamespace
import numpy as np
import mapping_v03 as m
import qdr as q
import previous as p
HERE=Path(__file__).resolve().parent

def candidate_gate(v):
    s=v['comparisons']['mapped']
    return (s['complete_decades']==360 and s['relative_abs_error'] is not None and s['relative_abs_error']<=.001 and v['conflicts']==0 and not v['historical_mapping_errors'])

def group_report(d,native,area):
    return q.compare(d+native,native,area)

def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--base',type=Path,default=p.BASE);ap.add_argument('--out',type=Path);ap.add_argument('--data',type=Path);a=ap.parse_args()
    base=a.base;reb=base/'LWKM_rebuilds';prior=reb/'WB_Integrated_v01_20261202';old=reb/'QDR_v02p02_20261204';v3=reb/'QDR_v03_20261204';out=a.out or reb/'QDR_v04_20261204';reports=out/'reports';reports.mkdir(parents=True,exist_ok=True)
    lock=out/'RUNNING.lock';fd=os.open(str(lock),os.O_CREAT|os.O_EXCL|os.O_WRONLY);os.close(fd);status={'status':'FAILED','historical':'NOT_STARTED','restonderzoek':'NOT_STARTED'}
    try:
        for r in p.read_rows(HERE/'sha256.csv'):p.require(p.sha(HERE/r['file'])==r['sha256'],'Package changed '+r['file'])
        m.verify_prior_report(v3,p.read_json(HERE/'v03_report_sha256.json'));m.verify_prior_report(old,p.read_json(HERE/'prior_report_sha256.json'))
        v=p.read_json(v3/'reports/validation.json');p.require(candidate_gate(v),'Candidate global gate failed');p.require(not m.gate(v['comparisons']['mapped'],360,True,v['conflicts']),'Unexpected strict gate state')
        prev=p.read_json(prior/'identity.json');p.require(prev['code_sha256']==p.sha(HERE/'previous.py'),'Integrated source code differs');p.require(p.read_json(prior/'reports/status.json')['status']=='COMPLETE_CANDIDATE','Integrated cache incomplete')
        af=Path(prev['area_path']);maskfile=Path(prev['mask_path']);p.require(p.sha(af)==prev['area_sha256'] and p.sha(maskfile)==prev['mask_sha256'],'Spatial inputs changed')
        ids,area,x,y=p.area_data(af);mask=p.Raster(maskfile)
        with np.load(prior/'diagnostic_2010_2019/spatial_index.npz') as z:q.verify_spatial_index(mask,z,ids,area,x,y)
        geo=p.read_json(v3/'reports/grid_geometry.json');g=geo['dis_grid'];grid=SimpleNamespace(nx=g[0],ny=g[1],ox=geo['offset_in_ibound'][1],oy=geo['offset_in_ibound'][0]);p.require(list(mask.geo)==geo['ibound'],'IBOUND geometry changed')
        mapreport=p.read_json(v3/'reports/mapping.json');p.require(not mapreport['errors'],'Prior mapping errors');maps={}
        for y0,y1 in q.RUNS:
            key=str(y0);run=base/f'run_{y0}_{y1}';r=mapreport['runs'][key]
            for name,digest in [('metaswap/mod2svat.inp',r['mod2svat_sha256']),('modflow/dxc/nhi.dxc',r['dxc_sha256']),('metaswap/area_svat.inp',r['area_sha256']),('components.inp',r['components_sha256']),('metaswap/para_sim.inp',r['parameters']['sha256']),('metaswap/idf_svat.inp',r['output_mapping']['sha256']),('modflow/modflow2005/mf2005_tmp/nhi.dis',r['dis']['sha256'])]:p.require(p.sha(run/name)==digest,'Mapping source changed: '+str(run/name))
            z=m.read_map(run,ids,x,y,grid,mask);z['params']=m.parameter_policy(run/'metaswap/para_sim.inp');p.require(z['report']['mapping_counts']==r['mapping_counts'] and not np.any((z['code']!=0)&(z['code']!=3)),'Unexpected mapping');maps[key]=z
        data=a.data
        if data is None:
            for path in (v3/'frozen_v08_data',old/'frozen_v08_data',prior/'frozen_v08_data'):
                try:data=p.find_data(base,path,out);break
                except FileNotFoundError:pass
        data=p.find_data(base,data,out);ref=p.membership(data,ids,area,x,y)
        p.identity(out,{'v03_report':p.sha(HERE/'v03_report_sha256.json'),'v03_identity':p.sha(v3/'identity.json'),'code':p.sha(HERE/'production_v04.py'),'catalog':p.sha(HERE/'catalog.csv'),'partitions':p.sha(HERE/'partitions.csv'),'member':p.MEMBER_SHA,'donor':p.DONOR_SHA,'policy':'AVAILABLE_SUPPORT_CANDIDATE_NOT_STRICT_PASS'})
        # Audit all reference cells from cached native + corrected fields; no raw reread.
        sel=np.zeros(len(ids),bool);sel[ref['ix']]=True;groups={'all':np.ones(len(ids),bool),'LWKM':sel,'outside_LWKM':~sel};rows={k:[] for k in groups};daily=[];maxerr=np.zeros(len(ids));abserr=np.zeros(len(ids));neterr=np.zeros(len(ids));counts=np.zeros(len(ids),np.int32)
        for stamp,ds in p.decades(2010,2019):
            f=v3/'reference'/f'DEC_{stamp}.npz';r=m.native_cache(f,f.with_suffix('.json'));o=old/'reference'/f'DEC_{stamp}.npz';ro=m.native_cache(o,o.with_suffix('.json'));p.require(r['input_sha256']==ro['sha256'],'Unbound reference cache '+stamp)
            with np.load(f) as z, np.load(o) as zz:
                d=z['qdr_candidate_minus_native'];native=zz['qdr_native'];p.require(np.isfinite(d).all() and np.isfinite(native).all(),'Incomplete reference '+stamp)
                maxerr=np.maximum(maxerr,abs(d));abserr+=abs(d)*area;neterr+=d*area;counts+=abs(d)>.001
                for k,s in groups.items():
                    st=group_report(d[s],native[s],area[s]);rows[k].append(st);daily.append((stamp,k,st['over_1mm'],st['weighted_abs_sum'],st['weighted_sum'],st['max_abs']))
        summ={k:m.summarize(r,int(groups[k].sum())) for k,r in rows.items()};p.require(np.isclose(summ['all']['abs_error_m3'],v['comparisons']['mapped']['abs_error_m3'],rtol=1e-10),'Reference aggregate differs')
        p.emit_json(reports/'validation_by_population.json',summ);p.write_rows(reports/'reference_by_population.csv',['date','population','over_1mm','abs_error_m3','net_error_m3','max_abs_m'],daily)
        affected=np.flatnonzero(counts);p.write_rows(reports/'affected_svats.csv',['svat','x','y','area','in_LWKM','HRU','over_1mm','max_error_m','abs_error_m3','net_error_m3'],((int(ids[i]),x[i],y[i],area[i],int(sel[i]),int(ref['hru'][ref['pos'][int(ids[i])]]) if sel[i] else '',int(counts[i]),maxerr[i],abserr[i],neterr[i]) for i in affected))
        status['reference_strict_gate']='FAIL_UNCHANGED';status['historical']='IN_PROGRESS_CANDIDATE';p.emit_json(reports/'status.json',status)
        # Separate diagnostic failures must not prevent historical candidate production.
        try:
            targeted(base,out,old,v3,maps['2010'],mask,ids,area,x,y,sel);status['restonderzoek']='COMPLETE_DAILY_PACKAGE_DIAGNOSTIC'
        except Exception as exc:status['restonderzoek']='FAILED';status['restonderzoek_error']=str(exc);p.emit_json(reports/'restonderzoek_error.json',{'error':str(exc),'traceback':traceback.format_exc()})
        p.emit_json(reports/'status.json',status)
        n=m.history(out,base,v3/'reference',maps,ids,area,x,y,ref,mask,old,prior)
        # Attach empirical historical-risk flags without masking any candidate value.
        q.write_tables(out/'historical_available','REFERENCE_QUALITY_2010_2019',{'reference_max_abs_error_mm_decade':maxerr*1000,'reference_abs_error_mm_year':abserr/area*100,'reference_net_error_mm_year':neterr/area*100,'reference_fraction_decades_over_1mm':counts/360.},ids,area,ref)
        status.update(status='COMPLETE_HISTORICAL_AVAILABLE_SUPPORT_CANDIDATE',historical='COMPLETE',decades=n,full_historical_qdr_admitted=False)
    except Exception as exc:status.update(error=str(exc),traceback=traceback.format_exc());print(traceback.format_exc(),flush=True)
    finally:
        p.emit_json(reports/'status.json',status);dest=HERE/('QDR_v04_report_'+dt.datetime.now().strftime('%Y%m%d_%H%M%S')+'.zip')
        with zipfile.ZipFile(dest,'w',zipfile.ZIP_DEFLATED) as z:
            for f in reports.rglob('*'):
                if f.is_file():z.write(f,'reports/'+str(f.relative_to(reports)).replace('\\','/'))
        lock.unlink();print('Report:',dest,flush=True)
    return 0 if status['historical']=='COMPLETE' else 2

def targeted(base,out,old,v3,mp,mask,ids,area,x,y,selected):
    # Native Qdr only decadisch: daily package contributions are evidence, not daily native residuals.
    part=q.partition_index(base);cat={}
    for r in p.read_rows(HERE/'catalog.csv'):cat.setdefault(r['role'],{})[r['date']]=base/'LWKM_run_resultaten_totaal'/r['path']
    dates={'20100410','20100420','20100430','20110331','20120331','20180731'};report=[];sums=[]
    for stamp,ds in p.decades(2010,2019):
        if stamp not in dates:continue
        with np.load(v3/'reference'/f'DEC_{stamp}.npz') as z, np.load(old/'reference'/f'DEC_{stamp}.npz') as zz:
            d=z['qdr_candidate_minus_native'];native=zz['qdr_native'];ix=np.flatnonzero((abs(d)>.001)&(mp['code']==0));
            # Include worst reference cells plus previously identified extreme SVAT, and representative non-error controls.
            if len(ix)>200:ix=ix[np.argsort(abs(d[ix])*area[ix])[-200:]]
            ix=np.unique(np.r_[ix,np.flatnonzero(ids==534809),np.flatnonzero((mp['code']==0)&(abs(d)<=.001)&(abs(native)>.01))[:20]])
            tile=q.TileSampler(mp['rr'][ix],mp['cc'][ix],mask);sampler=p.Sampler(x[ix],y[ix]);acc=np.zeros(len(ix));
            for day in ds:
                vals={};oldvals={}
                for role in q.PART_ROLES:
                    val,qa=tile.mosaic(part[role,day]);p.require(qa['conflicting_cells']==0 and np.isfinite(val).all(),'Daily partition conflict '+day);vals[role]=val
                    if role in q.L1:oldvals[role]=q.sample_package(sampler,cat[role][day])
                total=sum(vals.values());acc+=total
                for j,i in enumerate(ix):report.append((stamp,day,int(ids[i]),int(selected[i]),area[i],native[i],d[i],total[j],*(vals[k][j] for k in q.PART_ROLES),*(oldvals[k][j] for k in q.L1)))
            expected=(native[ix]+d[ix])*q.denom(area[ix]);p.require(np.allclose(acc,expected,rtol=1e-9,atol=.0001),'Daily sums differ from cached candidate '+stamp)
            sums.append({'date':stamp,'days':len(ds),'cells':len(ix),'max_daily_sum_reconciliation_m3':float(np.max(abs(acc-expected)))})
    p.write_rows(out/'reports/daily_package_diagnostic.csv',['decade','day','svat','in_LWKM','area_m2','native_qdr_decade_m','candidate_error_decade_m','daily_selected_volume_m3']+list(q.PART_ROLES)+['central_'+k for k in q.L1],report);p.emit_json(out/'reports/daily_package_reconciliation.json',sums)

if __name__=='__main__':sys.exit(main())
