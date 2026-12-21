"""Herbereken de kruisanalyse uit de ontvangen rapporten en bestaande tabeluitsneden."""
import argparse, hashlib, json, zipfile
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

def require(test, message):
    if not test: raise ValueError(message)

def analyse(kit, out):
    out.mkdir(parents=True, exist_ok=True)
    names = {
        'final':kit/'04_Balans/WB_Final_report_20261208_112800.zip',
        'qdr':kit/'04_Balans/QDR_v04_report_20261204_220353.zip',
        'tables':kit/'06_Controle/LWKM_Workflow_v03.zip'}
    hashes={k:hashlib.sha256(p.read_bytes()).hexdigest() for k,p in names.items()}
    with zipfile.ZipFile(names['final']) as z, zipfile.ZipFile(names['qdr']) as q, zipfile.ZipFile(names['tables']) as w:
        def report(z,f):return pd.read_csv(z.open('reports/'+f+'.csv'))
        def read(n):return pd.read_csv(w.open('data/'+n+'.csv.gz'),compression='gzip')
        a=report(z,'annual_population')
        b=report(z,'all_annual_residuals_over_100mm')
        c=report(q,'affected_svats')
        dd=report(q,'reference_by_population')
        qa=json.loads(q.read('reports/validation_by_population.json'))
        x=read('A').set_index('id',verify_integrity=True).join(read('SVAT_HRU').set_index('svat',verify_integrity=True),validate='1:1')
        cv=read('C').set_index('id',verify_integrity=True)
        require(cv.index.equals(x.index),'C order')
        x['Q_C']=cv.Q
        donors=read('SVAT_DONOR_QUALIFICATION').set_index('svat',verify_integrity=True)
        require(donors.HRU.reindex(x.index).equals(x.HRU),'donor HRU')
        x=x.join(donors.drop(columns='HRU'),validate='1:1')
    require(len(x)==427656 and x.HRU.nunique()==10242 and not x[['a','HRU','x','y','is_suspect','Q','Q_C']].isna().any().any(),'population')
    require(not a.duplicated(['year','population']).any() and len(a)==106,'annual series')
    require(set(a.year)==set(range(1970,2023)),'annual calendar')
    require(not b.duplicated(['year','SVAT']).any() and (b.eight_term_available_residual_mm_year.abs()>100).all(),'annual records')
    counts=b.groupby(['year','population']).size().reindex(a.set_index(['year','population']).index,fill_value=0)
    require(np.array_equal(counts.to_numpy(),a.over_100mm.to_numpy()),'annual counts')
    require(not c.svat.duplicated().any() and (c.over_1mm>0).all(),'qdr affected')
    require(not dd.duplicated(['date','population']).any(),'decade duplicates')
    from pandas import date_range
    dates={int(f'{p.year}{p.month:02}{d:02}') for p in pd.period_range('2010-01','2019-12',freq='M') for d in (10,20,p.days_in_month)}
    require(set(dd.date)==dates and len(dd)==1080,'qdr calendar')
    l=b[b.population=='LWKM'].copy()
    f=c[c.in_LWKM==1].copy()
    for data, key, area in [(l,'SVAT','area_m2'),(f,'svat','area')]:
        j=data.join(x[['a','HRU','x','y']],on=key,rsuffix='_membership',validate='m:1')
        require((j[area]==j.a).all() and (j.HRU==j.HRU_membership).all() and (j.x==j.x_membership).all() and (j.y==j.y_membership).all(),'support mismatch: '+key)
    for pop,group in [('LWKM',c[c.in_LWKM==1]),('outside_LWKM',c[c.in_LWKM==0])]:
        total=int(group.over_1mm.sum())
        require(total==qa[pop]['over_1mm']==int(dd.loc[dd.population==pop,'over_1mm'].sum()),'qdr counts')
    require(np.allclose(l.residual_m3_year,l.eight_term_available_residual_mm_year*l.area_m2/1000),'residual volume')
    summary=a.groupby(['population','support']).agg(years=('year','size'),annual_pairs_over100=('over_100mm','sum'),mean_annual_abs_mm=('abs_mm_year','mean'),maximum_abs_mm=('max_abs_mm_year','max'),mean_annual_net_mm=('net_mm_year','mean')).reset_index()
    res='eight_term_available_residual_mm_year'
    sites=l.groupby('SVAT').agg(n_years_over100=('year','nunique'),peak_reported_abs_mm=(res,lambda s:s.abs().max()),abs_volume_reported_m3=('residual_m3_year',lambda s:s.abs().sum()),first_year=('year','min'),last_year=('year','max')).join(x,validate='1:1').join(f.set_index('svat')[['over_1mm','max_error_m','abs_error_m3','net_error_m3']],validate='1:1')
    sites['qdr_affected']=sites.over_1mm.notna()
    recipients=x[(x.is_suspect==1)&x.hru_cluster_donor_svat.isin(sites.index)].copy()
    recipients=recipients.join(sites[['n_years_over100','peak_reported_abs_mm','qdr_affected']],on='hru_cluster_donor_svat',validate='m:1')
    high=x.Q>1000
    qdr=f.set_index('svat')
    qdr=qdr.join(x[['is_suspect','Q','Q_C','hru_cluster_donor_svat']],validate='1:1')
    qdr['annual_signal']=qdr.index.isin(sites.index)
    qtime=dd[dd.population=='LWKM'].sort_values('date')
    result={'hashes':hashes,'selected_svats':len(x),'selected_hrus':int(x.HRU.nunique()),
            'annual_pairs':int(len(l)),'annual_sites':len(sites),'annual_hrus':int(sites.HRU.nunique()),
            'positive_annual_pairs':int((l[res]>0).sum()),'negative_annual_pairs':int((l[res]<0).sum()),
            'persistent_43':int((sites.n_years_over100==43).sum()),
            'annual_sites_with_qdr_signal':int(sites.qdr_affected.sum()),'annual_sites_marked_suspect':int(sites.is_suspect.sum()),
            'annual_sites_Q_A_over1000':int((sites.Q>1000).sum()),'annual_sites_Q_C_over1000':int((sites.Q_C>1000).sum()),
            'recipient_count':len(recipients),'qdr_sites':len(qdr),'qdr_hrus':int(qdr.HRU.nunique()),
            'qdr_pairs':int(qdr.over_1mm.sum()),'qdr_suspect_sites':int(qdr.is_suspect.sum()),
            'qdr_top10_decade_pairs':int(qtime.nlargest(10,'over_1mm').over_1mm.sum()),
            'qdr_peak_date':int(qtime.loc[qtime.over_1mm.idxmax(),'date']),'qdr_peak_count':int(qtime.over_1mm.max()),
            'qdr_relative_abs_error_LWKM':qa['LWKM']['relative_abs_error'],
            'qdr_reference_abs_m3_LWKM':qa['LWKM']['reference_abs_m3'],
            'qdr_abs_error_m3_LWKM':qa['LWKM']['abs_error_m3'],
            'high_q_A_with_qdr_signal':int(high.reindex(qdr.index).sum())}
    summary.to_csv(out/'periodekwaliteit.csv',index=False)
    sites.sort_values(['n_years_over100','peak_reported_abs_mm'],ascending=False).to_csv(out/'jaarlocaties.csv')
    recipients.to_csv(out/'donorontvangers.csv')
    qdr.to_csv(out/'qdr_locaties.csv')
    qtime.to_csv(out/'qdr_decaden.csv',index=False)
    (out/'samenvatting.json').write_text(json.dumps(result,indent=2)+'\n')
    plt.rcParams.update({'font.size':10,'axes.spines.top':False,'axes.spines.right':False})
    colors={'L1_ONLY_MISSING_L2':'#a66c23','NATIVE_QDR':'#16796f','PARTITION_L1_L2_CANDIDATE':'#476a9f'}
    fig,ax=plt.subplots(figsize=(8,3.8))
    for support,g in a[a.population=='LWKM'].groupby('support',sort=False):
        ax.bar(g.year,g.over_100mm,color=colors[support],label={'L1_ONLY_MISSING_L2':'Alleen laag 1','NATIVE_QDR':'Native Qdr','PARTITION_L1_L2_CANDIDATE':'Kandidaat laag 1+2'}[support])
    ax.set(xlabel='Jaar',ylabel='Aantal SVAT’s met |rest| > 100 mm/jaar')
    ax.axvspan(2009.5,2019.5,color='#16796f',alpha=.14)
    ax.legend(loc='lower center',bbox_to_anchor=(0.5,1.01),frameon=False,ncol=3,fontsize=9)
    fig.tight_layout();fig.savefig(out/'jaartelling.png',dpi=180);plt.close(fig)
    fig,ax=plt.subplots(figsize=(5.4,6))
    xx=x.iloc[::20]
    ax.scatter(xx.x/1000,xx.y/1000,s=.4,color='#aeb8bf',alpha=.55,label='LWKM (elke 20e SVAT)')
    ax.scatter(qdr.x/1000,qdr.y/1000,s=1.6,color='#477e9c',alpha=.45,label='Qdr-afwijking > 1 mm')
    ax.scatter(sites.x/1000,sites.y/1000,s=16+sites.n_years_over100*.7,marker='o',facecolors='none',edgecolors='#a74a25',linewidths=1.2,label='Jaarrest > 100 mm')
    ax.set(xlabel='RD x (km)',ylabel='RD y (km)',aspect='equal');ax.legend(frameon=False,loc='lower left',fontsize=8)
    fig.tight_layout();fig.savefig(out/'ruimtelijke_signalen.png',dpi=180);plt.close(fig)
    print(json.dumps(result,indent=2))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--kit',type=Path,default=Path(__file__).resolve().parents[2])
    p.add_argument('--out',type=Path,required=True)
    a=p.parse_args();analyse(a.kit,a.out)
