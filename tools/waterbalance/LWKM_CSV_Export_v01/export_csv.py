"""Read-only export of the eight audited LWKM Frank 118-column tables.
No hydrology, no recalculation of table fields, no changed donor decisions.
Python 3.8+ with NumPy (existing Deltaforge environment).
"""
import argparse
import csv
import datetime as dt
import hashlib
import json
import math
import os
import shutil
import sqlite3
import sys
import traceback
import zipfile
from collections import Counter
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent
BASE = Path(r'G:\Projecten\2025\Release_LHM433\modelruns\runs_LWKM')
ID = 'SVAT/ HRU'
AREA = 'Opp_svat/ hru'
OLD = ['SVAT/ HRU', 'N aantal SVAT’s', 'Opp_svat/ hru', 'Landuse LHM (22)', 'Landuse ANIMO (4 tekst)', 'LU4', 'LU2', 'Bodem370', 'Bodem79', 'Pawn21', 'Grondsoort4', 'Grondsoort 2', 'Gtnr', 'GLG m-mv', 'GHG m-mv', 'GG ((GHG+GLG)/2)', 'Dynamiek (GLG-GHG)', '5% percentiel grondwaterstand op decadebasis voor reeks 30 jaar', '95% percentiel grondwaterstand op decadebasis voor reeks 30 jaar', 'Kwelklasse4', 'Neerslag (mm/j)', 'Beregening', 'Evapotranspiratie', 'Verdamping gewas', 'verdamping interceptie', 'Verdamping bodem', 'Oppervlakkige afstroming', 'Ontwatering', 'Fldrou1', 'Fldrou2', 'Fldrou3', 'Fldrou4', 'Fldrou5', 'Infiltratie', 'Fldrin1', 'Fldrin2', 'Fldrin345', 'Netto kwel/wegzijging (wegzijging (neg) + kwel (pos))', 'Laterale stroming (netto)', 'Onttrekkingen (uit laag 1)', 'General head boundary', 'Wegzijging', 'Kwel', 'QModF', 'Bergingsverandering (MetaSWAP)', 'Waterbalansfout MetaSWAP', 'Waterbalansfout overall', 'Indicator gecorrigeerde (Flevoland) of vervangen (herschikking) Svats', 'Gebiednummer']
CORE = ['bdgdecstot','bdgpm','bdgpsgw','bdgpssw','bdgetact','bdgqrun','bdgqmodf']
HIST = CORE + ['qdr_available','qmodf_before_drainage_available','eight_term_available_residual']
CS = '_1991_2020_mixed_support_mm_year'
RS = '_2010_2019_mm_year'
VS = '_2010_2019_m3_year_cell'
NATIVE = ['bdgqdr','msw_qdrrdi','bdgqspgw','msw_vcr','msw_reconstructed_vcr','msw_residual_including_vcr','msw_qsim','msw_qsimcorrmf','msw_Ebs','msw_Eic','msw_Epd','msw_Esp','msw_Tact','msw_Qinf','msw_Tpot']
SC1 = 'msw_sc1_decade_sample_2010_2019_mean'
MF = ['bdgfff_new','bdgfrf_new','qlat_new_minus_old','bdgflf','bdgqlat_old','qlat_new_candidate','bdgwel_new','bdgghb_old','bdgghb_new','mf_available_old_ghb','mf_available_new_ghb','bdgdrn_sys1','bdgdrn_sys2','bdgdrn_sys3','bdgriv_sys1','bdgriv_sys2','bdgriv_sys3','bdgriv_sys4']
QA = ['historical_max_abs_annual_residual_mm','historical_max_abs_decade_residual_mm','historical_mean_abs_annual_residual_mm','historical_fraction_years_over_100mm','reference_max_abs_error_mm_decade','reference_abs_error_mm_year','reference_net_error_mm_year','reference_fraction_decades_over_1mm']
EXTRA = [k+CS for k in HIST] + [k+RS for k in NATIVE] + ['reference_'+k+RS for k in CORE] + [SC1] + ['mf_'+k+'_cell_m3'+VS for k in MF] + [k+'_m3'+VS for k in ('coupled_available_old','coupled_available_new')] + [a+k for a in ('profile_','target_') for k in QA]
REF_MAIN = [k+RS for k in NATIVE[:8]] + [SC1]
COMPACT = OLD + [k+CS for k in HIST[7:]] + REF_MAIN + [a+k for a in ('profile_','target_') for k in (QA[0],QA[5])]
ANALYSIS = OLD[:3] + OLD[5:7] + OLD[20:47] + [k+CS for k in HIST] + REF_MAIN + ['reference_'+k+RS for k in CORE] + ['mf_'+k+'_cell_m3'+VS for k in ('mf_available_old_ghb','mf_available_new_ghb')] + [k+'_m3'+VS for k in ('coupled_available_old','coupled_available_new')] + ['target_'+k for k in QA]
CATEGORICAL = set(OLD[3:13] + [OLD[19], OLD[47], OLD[48]])
NUMERIC = set(OLD[1:3] + OLD[13:19] + OLD[20:47] + EXTRA)
VARIANTS = {'A':'', 'B':'_FLEVOLAND', 'C':'_VERDACHT_VERVANGEN', 'D':'_FLEVOLAND_VERDACHT_VERVANGEN'}
MAX_ARCHIVE = 80 * 1024**2
CHUNK_BYTES = 24 * 1024**2
CHUNK_ROWS = 100000


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for b in iter(lambda: f.read(4*1024*1024), b''):
            h.update(b)
    return h.hexdigest()


def readj(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def writej(path, obj):
    Path(path).write_text(json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False)+'\n', encoding='utf8')


def filename(level, variant):
    return 'FRANK_'+level+'_LWKM'+VARIANTS[variant]+'_1991_2020.csv'


def validate_header(header):
    require(header is not None and len(header)==118 and len(set(header))==118, 'Expected 118 unique headers')
    require(header[:49]==OLD, 'Original 49-column schema differs')
    require(set(header[49:])==set(EXTRA), 'Unexpected additional columns: missing '+str(set(EXTRA)-set(header))+'; other '+str(set(header)-set(OLD)-set(EXTRA)))


def csv_out(path, header):
    f = Path(path).open('w', encoding='utf8', newline='')
    w = csv.writer(f)
    w.writerow(header)
    return f, w


class Chunks:
    """Independent, header-bearing CSVs. A chunk is closed before packing."""
    def __init__(self, folder, prefix, header, byte_limit=CHUNK_BYTES, row_limit=CHUNK_ROWS):
        self.folder, self.prefix, self.header = Path(folder), prefix, header
        self.byte_limit, self.row_limit = byte_limit, row_limit
        self.files=[]; self.f=None; self.w=None; self.n=0; self.total=0
    def write(self, row):
        if self.f is None or self.n>=self.row_limit or (self.n%1000==0 and self.f.tell()>=self.byte_limit):
            self.close()
            path=self.folder/(self.prefix+'_%03d.csv'%(len(self.files)+1))
            self.files.append(path); self.f,self.w=csv_out(path,self.header); self.n=0
        self.w.writerow(row); self.n+=1; self.total+=1
    def close(self):
        if self.f is not None:
            self.f.close(); self.f=None; self.w=None
    def __enter__(self): return self
    def __exit__(self, *exc): self.close()


def num(s, name):
    if not s.strip(): return np.nan
    try: v=float(s)
    except ValueError: raise ValueError('Non-numeric value in '+name+': '+repr(s))
    require(math.isfinite(v), 'Non-finite source value in '+name)
    return v


def fmt(v):
    return format(float(v), '.15g') if math.isfinite(float(v)) else ''


def stats_vector(values, areas):
    valid=np.isfinite(values); a=values[valid]; w=areas[valid]
    if not len(a): return [0, len(values), 0.0]+['']*13
    p=np.percentile(a,[1,5,25,50,75,95,99])
    return [int(len(a)),int(len(values)-len(a)),fmt(w.sum()),fmt(a.min()),fmt(a.max()),fmt(a.mean()),fmt(a.std()),*[fmt(x) for x in p],fmt(np.average(a,weights=w)),fmt(np.average(abs(a),weights=w))]


def source_rows(path, expected_header):
    with path.open(encoding='utf-8-sig', newline='') as f:
        r=csv.reader(f); header=next(r)
        require(header==expected_header, 'Header/order differs: '+path.name)
        for line,row in enumerate(r,2):
            require(len(row)==len(header), 'Malformed row '+str(line)+' in '+path.name)
            yield row


def zip_checked(target, files, limit=None):
    with zipfile.ZipFile(target,'w',zipfile.ZIP_DEFLATED,compresslevel=5,allowZip64=True) as z:
        for f in files: z.write(f,Path(f).name)
    with zipfile.ZipFile(target) as z:
        require(z.testzip() is None,'ZIP CRC error '+target.name)
        require(len(z.namelist())==len(set(z.namelist()))==len(files),'ZIP member mismatch')
    if limit is not None and target.stat().st_size>limit:
        target.unlink(); return False
    return True


def pack_parts(folder, prefix, files, purpose, index, limit=MAX_ARCHIVE):
    # Conservative grouping by uncompressed sizes, plus actual compressed check.
    groups=[]; group=[]; size=0
    for p in files:
        if group and size+p.stat().st_size>limit*0.85:
            groups.append(group); group=[]; size=0
        group.append(p); size+=p.stat().st_size
    if group: groups.append(group)
    n=0
    while groups:
        group=groups.pop(0); target=folder/(prefix+'_%03d.zip'%(n+1))
        if not zip_checked(target, group, limit):
            require(len(group)>1, 'Single CSV exceeds archive size limit: '+group[0].name)
            m=len(group)//2; groups[0:0]=[group[:m],group[m:]];continue
        n+=1
        index.append([target.name,purpose,target.stat().st_size,sha(target),'|'.join(p.name for p in group)])


def meanings():
    """Explicit, source-bound column dictionary; order bound to observed header."""
    D={}
    def add(key, desc, unit, period, support, source, hru):
        D[key]=(desc,unit,period,support,source,hru)
    static=['SVAT-ID of HRU-ID','Aantal oorspronkelijke targetleden','Werkelijk targetoppervlak','LHM-landgebruikscode (22)','ANIMO-landgebruik (tekst)','LU4','LU2','Bodem370','Bodem79','Pawn21','Grondsoort4','Grondsoort2','Grondwatertrap']
    for i,desc in enumerate(static):
        add(OLD[i],desc,'m2' if i==2 else ('aantal' if i==1 else 'code'),'statische selectie','target / bestaande HRU-indeling','bevroren Frank v07/v08; WEL-v02','som targetoppervlak' if i==2 else ('aantal targetleden' if i==1 else ('unieke actuele ledenklassen (|)' if i==12 else 'ID of bestaande categorie')))
    add(OLD[12],'Grondwatertrap van toegepast hydrologisch profiel','code','1991-2020','SVAT-profiel','Frank hydrologie','unieke actuele ledenklassen (|)')
    for i,desc in enumerate(['Gemiddeld laagste grondwaterstand','Gemiddeld hoogste grondwaterstand','(GHG+GLG)/2','GLG-GHG','P5 van decadische grondwaterstand','P95 van decadische grondwaterstand'],13):
        add(OLD[i],desc,'m' if i==16 else 'm-mv','1991-2020','SVAT-profiel (donor indien toegepast)','oorspronkelijke Frank hydrologie','gewogen gemiddelde van SVAT-statistieken; geen nieuwe HRU-tijdreeksstatistiek')
    add(OLD[19],'Kwelklasse4','code','1991-2020','SVAT-profiel','Frank netto FLF-klassering','unieke actuele ledenklassen (|)')
    msw=['Neerslag','Beregening grond- en oppervlaktewater','Totale actuele verdamping','Gewasverdamping','Interceptieverdamping','Bodem- en plasverdamping','Oppervlakkige afstroming']
    for i,desc in enumerate(msw,20):
        add(OLD[i],desc+'; positief gerapporteerde grootte','mm/jaar','1991-2020','SVAT-actief oppervlak','Frank MetaSWAP-uitvoer','targetoppervlaktegewogen gemiddelde')
    mf=['Totale ontwatering','RIV1+RIV4 ontwatering','RIV2 ontwatering','RIV3 ontwatering','DRN1 ontwatering','DRN2+DRN3 ontwatering','Totale infiltratie','RIV1+RIV4 infiltratie','RIV2 infiltratie','RIV3 infiltratie (Frank veld Fldrin345)','Netto FLF: kwel positief, wegzijging negatief','Netto laterale toevoer','Getekende netto WEL laag 1; niet uitsluitend onttrekking','Getekende GHB','Positieve grootte wegzijging','Positieve grootte kwel']
    for i,desc in enumerate(mf,27):
        src='Frank MODFLOW; WEL-v02 bronmanifest' if i==39 else 'Frank MODFLOW; Flevolandvariant is boekhoudkundige weergave waar toepasselijk'
        add(OLD[i],desc,'mm/jaar','1991-2020','volledige MODFLOW-cel 62.500 m2 equivalent',src,'targetoppervlaktegewogen equivalent; geen fysisch HRU-volumetotaal')
    add(OLD[43],'QModF na afzonderlijke drainageboeking; getekend','mm/jaar','1991-2020','SVAT-oppervlak','Frank MetaSWAP','targetoppervlaktegewogen gemiddelde')
    add(OLD[44],'decStot = -delta totale berging; positief is bergingsafname','mm/jaar','1991-2020','SVAT-oppervlak','Frank MetaSWAP','targetoppervlaktegewogen gemiddelde')
    add(OLD[45],'Oude zeven-termendiagnostiek zonder Qdr; geen native numerieke fout','mm/jaar','1991-2020','SVAT-oppervlak','Frank MSW7','targetoppervlaktegewogen gemiddelde')
    add(OLD[46],'Beschikbare overall-termen (R0); zonder MODFLOW-berging, geen fysische balanssluiting','mm/jaar','1991-2020','volledige MODFLOW-cel equivalent; SVAT-termen eerst naar volume','Frank R0 met verbeterde WEL','targetoppervlaktegewogen equivalent; geen fysisch HRU-volumetotaal')
    add(OLD[47],'Indicator bestaande Flevolandcorrectie of donorvervanging','0/1','variant','target','Frank v07/v08','1 bij ten minste een gemarkeerd lid')
    add(OLD[48],'Gebiednummer','code','statische selectie','target','Frank v07/v08','unieke ledenwaarden (|)')
    histdesc=['decStot = -delta totale berging','Neerslag (Pm)','Grondwaterberegening (Psgw)','Oppervlaktewaterberegening (Pssw)','Totale actuele verdamping, negatief','Oppervlakkige afstroming (Qrun), getekend','Qmodf na drainageboeking, getekend','Qdr: getekende ontvangen drainage/infiltratie; native 2010-2019, reconstructie anders','Qmodf + Qdr; interne koppeling voor drainageboeking, geen extra externe flux','Som acht historische termen; geen native VCR, Qdrrdi/Qspgw/VCR ontbreken historisch']
    for k,desc in zip(HIST,histdesc):
        add(k+CS,desc,'mm/jaar','1991-2020','SVAT-profiel; gemengde run- en laagdekking','QDR v04 + historische MetaSWAP; 19 jaar laag 1, 10 native Qdr, 1 kandidaat laag 1+2','targetoppervlaktegewogen gemiddelde')
    for k,desc in zip(CORE,histdesc[:7]):
        add('reference_'+k+RS,desc,'mm/jaar','2010-2019','SVAT-profiel; gemengde runs mogelijk','historische MetaSWAP-termen in referentiecontrole','targetoppervlaktegewogen gemiddelde')
    native_desc=['Rechtstreeks weggeschreven Qdr; getekend','Qdrrdi: bijdrage subirrigatie, brongetekend','Qspgw: grondwateronttrekking betreffende koppeling, brongetekend','Rechtstreeks weggeschreven native VCR, brongetekend','Min som tien beschikbare MetaSWAP-termen; gereconstrueerde VCR','Native VCR minus gereconstrueerde VCR; gemengde-run diagnostiek','Diagnostische Qsim, niet zonder meer werkelijk doorgegeven recharge','Cumulatieve correctie verschil opslagrepresentaties (cuwbmfct)','Bodemverdampingscomponent Ebs','Interceptieverdamping Eic','Plasverdamping Epd','Verdampingscomponent Esp (bronbenaming)','Actuele transpiratie Tact','Infiltratie Qinf (brongetekend)','Potentiele transpiratie Tpot (brongetekend)']
    for k,desc in zip(NATIVE,native_desc):
        add(k+RS,desc+'; bronwaarden geannualiseerd','mm/jaar','2010-2019','SVAT-profiel; gemengde runs mogelijk','aanvullende Deltares MetaSWAP-uitvoer / geïntegreerde diagnostiek','targetoppervlaktegewogen gemiddelde')
    add(SC1,'SC1 freatische bergingscoefficient; ongewogen gemiddelde van 360 decadesamples','m3/m2/m','2010-2019','SVAT-profiel','aanvullende Deltares MetaSWAP-uitvoer','targetoppervlaktegewogen gemiddelde; geen flux of tijdgewogen gemiddelde')
    mfdesc=['Nieuwe FFF face-component, geen zelfstandige netto celflux','Nieuwe FRF face-component, geen zelfstandige netto celflux','Nieuwe QLAT-kandidaat minus oude QLAT','FLF verticale laag-1-budgetterm','Oude gereconstrueerde QLAT','Nieuwe face-gebaseerde QLAT-kandidaat','Native nieuwe WEL laag 1','Oude GHB','Nieuwe GHB, beperktere dekking','Beschikbare MODFLOW-termen met oude GHB/QLAT; zonder opslag en koppeling','Beschikbare MODFLOW-termen met nieuwe GHB/QLAT; zonder opslag en koppeling']+['Getekende MODFLOW '+k+' budgetterm' for k in MF[11:]]
    for k,desc in zip(MF,mfdesc):
        add('mf_'+k+'_cell_m3'+VS,desc,'m3/jaar per volledige cel','2010-2019','volledige MODFLOW-cel; SVAT-profiel','geintegreerde referentiediagnostiek (brongetekend)','targetoppervlaktegewogen gemiddelde celvolumes; GEEN HRU-volumetotaal')
    for k,version in [('coupled_available_old','oude QLAT/GHB'),('coupled_available_new','nieuwe QLAT/GHB')]:
        add(k+'_m3'+VS,'Zes MetaSWAP-termen naar volume plus beschikbare MODFLOW-termen ('+version+'); geen volledige fysische balans','m3/jaar per gekoppelde cel','2010-2019','SVAT-volume + volledige MODFLOW-cel; SVAT-profiel','geintegreerde diagnostiek; opslag ontbreekt','targetoppervlaktegewogen gemiddelde; GEEN HRU-volumetotaal')
    qdesc=['Maximum absolute jaarlijkse acht-termenrest','Maximum absolute decadische acht-termenrest','Gemiddelde absolute jaarlijkse acht-termenrest','Fractie jaren met absolute jaarrest >100 mm','Maximum absolute Qdr-reconstructieafwijking per decade','Som absolute Qdr-decadeafwijkingen per oppervlak, geannualiseerd','Netto Qdr-reconstructieafwijking (kandidaat minus native), geannualiseerd','Fractie decaden met absolute Qdr-afwijking >1 mm']
    units=['mm/jaar','mm/decade','mm/jaar','fractie 0-1','mm/decade','mm/jaar','mm/jaar','fractie 0-1']
    for prefix in ('profile_','target_'):
        for i,k in enumerate(QA):
            add(prefix+k,qdesc[i]+'; '+('toegepast hydrologisch profiel' if prefix=='profile_' else 'oorspronkelijke target-SVAT')+'; geen onzekerheidsinterval',units[i],'1970-2022' if i<4 else '2010-2019','SVAT '+('profiel' if prefix=='profile_' else 'target'),'WB Final / QDR v04 kwaliteitsdiagnostiek','maximum over leden' if 'max_abs' in k else 'targetoppervlaktegewogen gemiddelde')
    require(set(D)==set(OLD+EXTRA),'Dictionary schema incomplete')
    return D


def dictionary(path, header):
    D=meanings()
    f,w=csv_out(path,['kolomnummer','kolom','betekenis','eenheid','periode','ruimtelijke_basis','bron','HRU_aggregatie','in_compact','in_SVAT_basis_analyse'])
    with f:
        for i,k in enumerate(header,1): w.writerow([i,k,*D[k],int(k in COMPACT),int(k in ANALYSIS)])


def spatial(final, summary, nsv, nh):
    path=final/'spatial_index.npz'; digest=sha(path)
    with np.load(path,allow_pickle=False) as z:
        a={k:z[k].copy() for k in ('svat','hru','area_m2','x','y','profile_source_svat')}
    require(all(v.shape==(nsv,) for v in a.values()),'Spatial index shape')
    require(len(set(map(int,a['svat'])))==nsv and len(set(map(int,a['hru'])))==nh,'Spatial population differs')
    require(np.isfinite(a['area_m2']).all() and (a['area_m2']>0).all() and np.isfinite(a['x']).all() and np.isfinite(a['y']).all(),'Invalid spatial support')
    pos={int(k):i for i,k in enumerate(a['svat'])}
    donor=np.array([pos[int(k)] for k in a['profile_source_svat']],dtype=int)
    require(np.all(a['hru']==a['hru'][donor]) and np.all(donor[donor]==donor),'Spatial donor invalid')
    hu,g=np.unique(a['hru'],return_inverse=True); harea=dict(zip(map(int,hu),np.bincount(g,weights=a['area_m2'])))
    with Chunks(summary,'SVAT_HRU_koppeling',['SVAT','HRU','Opp_svat_m2','X_RD','Y_RD','profielbron_SVAT_C_D']) as out:
        for i in range(nsv): out.write([int(a['svat'][i]),int(a['hru'][i]),fmt(a['area_m2'][i]),fmt(a['x'][i]),fmt(a['y'][i]),int(a['profile_source_svat'][i])])
        files=list(out.files)
    require(sha(path)==digest,'Spatial index changed')
    return {int(k):float(v) for k,v in zip(a['svat'],a['area_m2'])},harea,files,digest


STAT_HEADER=['niveau','variant','kolom','geldig','leeg','gedekt_oppervlak_m2','minimum','maximum','gemiddelde_ongewogen','standaardafwijking_populatie','p01','p05','p25','p50','p75','p95','p99','gemiddelde_oppervlaktegewogen','gemiddelde_abs_oppervlaktegewogen']


def process_table(src, name, level, variant, header, expected, areas, affected, stage, compact_dir, db, statw, catw, diffw, problemw, manifest):
    path=src/name; idx={k:i for i,k in enumerate(header)}; n=len(areas)
    ci=[idx[k] for k in COMPACT]; ai=[idx[k] for k in ANALYSIS]; ni=[i for i,k in enumerate(header) if k in NUMERIC]; cats=[i for i,k in enumerate(header) if k in CATEGORICAL]
    matrix=np.full((len(ni),n),np.nan,dtype=np.float64); aw=np.empty(n); cat_counts={i:Counter() for i in cats};cat_areas={i:Counter() for i in cats};changed=Counter();changed_rows=0;delta_count=0;seen=set();aff_seen=set(); pending=[]
    compact_path=compact_dir/name.replace('.csv','_compact.csv')
    with compact_path.open('w',encoding='utf8',newline='') as cf, Chunks(stage,'SVAT_basis',ANALYSIS) as basis, Chunks(stage,'Verschillen_'+level+'_'+variant,['id','kolom','basis_waarde','variant_waarde']) as delta:
        cw=csv.writer(cf);cw.writerow(COMPACT)
        for i,row in enumerate(source_rows(path,header)):
            require(i<n,'Too many rows '+name); key=int(row[0]);require(key in areas and key not in seen,'Unknown/duplicate ID '+str(key)+' '+name);seen.add(key)
            weight=num(row[idx[AREA]],AREA);require(weight>0 and math.isclose(weight,areas[key],rel_tol=2e-10,abs_tol=.001),'Area differs '+str(key)+' '+name);aw[i]=weight
            matrix[:,i]=[num(row[j],header[j]) for j in ni]
            for j in cats:
                val=row[j];cat_counts[j][val]+=1;cat_areas[j][val]+=weight
            cw.writerow([row[j] for j in ci])
            if level=='SVAT' and key in affected:
                problemw.writerow([variant]+row);aff_seen.add(key)
            if variant=='A':
                pending.append((key,json.dumps(row,ensure_ascii=False,separators=(',',':'))))
                if len(pending)>=2000:
                    db.executemany('insert into basis values (?,?)',pending);pending=[]
                if level=='SVAT': basis.write([row[j] for j in ai])
            else:
                b=db.execute('select row from basis where id=?',(key,)).fetchone();require(b is not None,'Missing base ID '+str(key));old=json.loads(b[0]);diffs=0
                for j,(u,v) in enumerate(zip(old,row)):
                    if u!=v:
                        delta.write([key,header[j],u,v]);changed[header[j]]+=1;diffs+=1
                changed_rows+=int(diffs>0);delta_count+=diffs
            if (i+1)%50000==0: print(name,i+1,'/',n,flush=True)
        require(len(seen)==n,'Incomplete table '+name)
        if level=='SVAT':require(aff_seen==affected,'Missing affected SVATs '+name)
        if pending: db.executemany('insert into basis values (?,?)',pending)
        db.commit()
        base_files=list(basis.files);delta_files=list(delta.files)
    require(sha(path)==expected,'Source changed '+name)
    for j,k in enumerate(ni):statw.writerow([level,variant,header[k],*stats_vector(matrix[j],aw)])
    # ID: validated uniqueness; no meaningless numeric percentiles of identifiers.
    statw.writerow([level,variant,ID,n,0,fmt(aw.sum())]+['']*13)
    for j in cats:
        counts=cat_counts[j];blank=sum(c for v,c in counts.items() if not v.strip());coverage=sum(v for k,v in cat_areas[j].items() if k.strip())
        statw.writerow([level,variant,header[j],n-blank,blank,fmt(coverage)]+['']*13)
        for value,c in sorted(counts.items()):catw.writerow([level,variant,header[j],value,c,fmt(cat_areas[j][value])])
    if variant!='A':
        require(sum(changed.values())==delta_count,'Delta count mismatch')
        for k in header:diffw.writerow([level,variant,k,changed[k],n,fmt(changed[k]/n)])
    manifest.append({'source':name,'sha256':expected,'rows':n,'columns':len(header),'compact_file':compact_path.name,'compact_sha256':sha(compact_path),'compact_columns':len(COMPACT),'changed_rows_vs_A':changed_rows if variant!='A' else None,'changed_fields_vs_A':delta_count if variant!='A' else None})
    print('GEREED',name,'rows',n,'changed fields vs A',delta_count,flush=True)
    return base_files,delta_files


def run(base, out, nsv=427656, nh=10242, n_affected=42, limit=MAX_ARCHIVE):
    final=base/'LWKM_rebuilds'/'WB_Final_v01_20261208';src=final/'frank_extended';m=readj(HERE/'frank_manifest.json')
    require(readj(HERE/'audit_status.json')['status']=='PASS_TABLE_AND_IDENTITY_AUDIT','No successful audit')
    require(readj(final/'identity.json')==readj(HERE/'identity.json'),'Final product identity changed')
    require(readj(src/'manifest.json')==m,'Final Frank manifest changed')
    require(m['status']=='COMPLETE_EXTENDED_CANDIDATE' and m['full_closure'] is False,'Unexpected product status')
    expected={filename(level,v) for level in ('SVAT','HRU') for v in VARIANTS}
    require(set(m['files'])==expected,'Unexpected file population')
    checks=readj(HERE/'table_checks.json');require(len(checks)==4 and all(x['status']=='PASS' and x['rows']==nsv and x['hrus']==nh and x['appended_fields']==69 for x in checks),'Audit table status/count mismatch')
    require({x[k] for x in checks for k in ('svat','hru')}==expected,'Audit table identity mismatch')
    for name,digest in m['files'].items():
        require(sha(src/name)==digest,'Preflight checksum mismatch '+name)
        print('BRON OK',name,flush=True)
    stage=out/'analysis_csv';stage.mkdir();compact_dir=out/'frank_compact';compact_dir.mkdir();summary=out/'overview';summary.mkdir()
    with (src/filename('SVAT','A')).open(encoding='utf-8-sig',newline='') as f:header=next(csv.reader(f))
    validate_header(header);dictionary(summary/'kolomdocumentatie_118.csv',header)
    for name in ('BRONDEFINITIES.txt','audit_status.json','table_checks.json','impact_42.csv','frank_manifest.json','identity.json','frank_balance_comparison.csv','annual_population.csv','all_annual_residuals_over_100mm.csv','LEESMIJ_ANALYSE.txt'):
        shutil.copyfile(HERE/name,summary/name)
    with (HERE/'impact_42.csv').open(encoding='utf-8-sig',newline='') as f:affected={int(r['SVAT']) for r in csv.DictReader(f)}
    require(len(affected)==n_affected,'Unexpected affected population')
    sa,ha,spatial_files,spatial_sha=spatial(final,stage,nsv,nh)
    require(affected.issubset(sa),'Affected SVAT outside membership')
    # Full HRU source CSVs: byte-for-byte copies, not reconstructed tables.
    hru_files=[]
    for v in VARIANTS:
        name=filename('HRU',v);dest=stage/name;shutil.copyfile(src/name,dest);require(sha(dest)==m['files'][name],'HRU copy mismatch');hru_files.append(dest)
    manifest=[];base_files=[];delta_groups=[]
    with (summary/'statistieken_alle_118_kolommen.csv').open('w',encoding='utf8',newline='') as sf, (summary/'categorie_frequenties.csv').open('w',encoding='utf8',newline='') as cf, (summary/'verschillen_per_kolom.csv').open('w',encoding='utf8',newline='') as df, (summary/'probleemlocaties_42_alle_varianten.csv').open('w',encoding='utf8',newline='') as pf:
        sw,cw,dw,pw=map(csv.writer,(sf,cf,df,pf));sw.writerow(STAT_HEADER);cw.writerow(['niveau','variant','kolom','waarde','aantal','oppervlak_m2']);dw.writerow(['niveau','variant_vs_A','kolom','gewijzigde_waarden','rijen','fractie']);pw.writerow(['variant']+header)
        for level,areas in [('HRU',ha),('SVAT',sa)]:
            dbpath=out/('base_'+level+'.sqlite')
            db=sqlite3.connect(str(dbpath));db.execute('pragma journal_mode=OFF');db.execute('pragma synchronous=OFF');db.execute('pragma cache_size=-32768');db.execute('create table basis (id integer primary key, row text not null)')
            try:
                for variant in VARIANTS:
                    b,d=process_table(src,filename(level,variant),level,variant,header,m['files'][filename(level,variant)],areas,affected,stage,compact_dir,db,sw,cw,dw,pw,manifest)
                    base_files.extend(b)
                    if d:delta_groups.append((level,variant,d))
            finally:db.close()
            dbpath.unlink()
    require(len(manifest)==8 and len(base_files)>0,'Incomplete export')
    require(sum(1 for _ in source_rows(summary/'probleemlocaties_42_alle_varianten.csv',['variant']+header))==n_affected*4,'Problem rows missing')
    for name,digest in m['files'].items():require(sha(src/name)==digest,'Source changed before publication '+name)
    require(sha(final/'spatial_index.npz')==spatial_sha,'Spatial index changed before publication')
    writej(summary/'export_manifest.json',{'status':'COMPLETE_READ_ONLY_EXPORT','source_status':m['status'],'strict_qdr_gate':'FAIL_UNCHANGED','full_closure':False,'source_directory':str(src),'spatial_index_sha256':spatial_sha,'spatial_index_check':'Population, donor support, source areas; earlier audit checked frozen membership. No prior spatial-index SHA in report.','compact_columns':COMPACT,'analysis_basis_columns':ANALYSIS,'tables':manifest,'delta_semantics':'Exact cell-string differences versus A, matched by ID. Blanks retained; formatting differences may occur. Basis projection is not a full lossless copy of all SVAT fields.','statistics':'Unweighted population percentiles, area-weighted mean and mean absolute value; missing excluded from statistics and reported; categorical counts separately; no numeric ID percentiles.'})
    shutil.copyfile(summary/'kolomdocumentatie_118.csv',compact_dir/'kolomdocumentatie_118.csv');shutil.copyfile(summary/'export_manifest.json',compact_dir/'export_manifest.json');shutil.copyfile(summary/'BRONDEFINITIES.txt',compact_dir/'BRONDEFINITIES.txt');shutil.copyfile(HERE/'LEESMIJ_COMPACT.txt',compact_dir/'LEESMIJ_COMPACT.txt')
    zip_checked(out/'Frank_CSV_Compact.zip',sorted(compact_dir.iterdir()))
    index=[]
    pack_parts(out,'Analyse_Waterbalans_SVAT_basis',base_files,'Basis SVAT, geselecteerde waterbalansvelden',index,limit)
    pack_parts(out,'Analyse_Waterbalans_Koppeling',spatial_files,'SVAT-HRU, profielbron en RD-coordinaten',index,limit)
    for level,v,files in delta_groups:pack_parts(out,'Analyse_Waterbalans_Verschillen_'+level+'_'+v,files,'Gewijzigde bronvelden versus A',index,limit)
    # Primary package includes the full four HRU tables if it fits. Otherwise
    # separate bounded HRU archives are generated before the final index.
    overview_files=sorted(summary.iterdir());overview=out/'Analyse_Waterbalans.zip'
    if not zip_checked(overview,overview_files+hru_files,limit):
        pack_parts(out,'Analyse_Waterbalans_HRU',hru_files,'Volledige HRU-tabellen',index,limit)
        overview_files=sorted(summary.iterdir())
    else:
        overview_files+=hru_files
        overview.unlink()
    f,w=csv_out(summary/'upload_index.csv',['zip','inhoud','bytes','sha256','csv_bestanden']);
    with f:w.writerows(index)
    if not zip_checked(overview,overview_files+[summary/'upload_index.csv'],limit):
        # Handles the small edge case in which the index itself tips the archive over the limit.
        require(any(p in hru_files for p in overview_files),'Overview exceeds upload limit without HRU tables')
        pack_parts(out,'Analyse_Waterbalans_HRU',hru_files,'Volledige HRU-tabellen',index,limit)
        f,w=csv_out(summary/'upload_index.csv',['zip','inhoud','bytes','sha256','csv_bestanden']);
        with f:w.writerows(index)
        require(zip_checked(overview,sorted(summary.iterdir()),limit),'Overview exceeds upload limit')
    index.insert(0,[overview.name,'Eerst uploaden: overzicht, statistieken, probleemlocaties, kolomdocumentatie; HRU indien passend',overview.stat().st_size,sha(overview),''])
    f,w=csv_out(out/'UPLOAD_INDEX.csv',['zip','inhoud','bytes','sha256','csv_bestanden']);
    with f:w.writerows(index)
    result={'status':'COMPLETE_READ_ONLY_EXPORT','compact_csvs':8,'compact_columns':len(COMPACT),'basis_analysis_columns':len(ANALYSIS),'analysis_archives':len(index),'max_analysis_zip_bytes':max(r[2] for r in index),'compact_zip_bytes':(out/'Frank_CSV_Compact.zip').stat().st_size,'compact_zip_sha256':sha(out/'Frank_CSV_Compact.zip'),'source_status':m['status'],'full_closure':False,'strict_qdr_gate':'FAIL_UNCHANGED','sources':manifest}
    # Temporary working files can be removed only after all archives are verified.
    shutil.rmtree(stage);shutil.rmtree(summary)
    return result


def main():
    ap=argparse.ArgumentParser();ap.add_argument('--base',type=Path,default=BASE);a=ap.parse_args()
    stamp=dt.datetime.now().strftime('%Y%m%d_%H%M%S_%f');out=a.base/'LWKM_rebuilds'/('CSV_Export_v01_'+stamp);out.mkdir(parents=True,exist_ok=False)
    print('Uitvoer:',out,flush=True)
    try:
        result=run(a.base,out);writej(out/'EXPORT_STATUS.json',result)
        print('KLAAR. Upload eerst:',out/'Analyse_Waterbalans.zip',flush=True)
        print('Frank lokaal:',out/'Frank_CSV_Compact.zip',flush=True)
        print('Andere delen:',out/'UPLOAD_INDEX.csv',flush=True)
        return 0
    except Exception as e:
        traceback.print_exc();writej(out/'EXPORT_STATUS.json',{'status':'FAIL','error':str(e),'traceback':traceback.format_exc()})
        # Do not publish partial archives as complete.
        for p in out.glob('*.zip'):p.rename(p.with_suffix('.zip.INCOMPLETE'))
        print('STOP. Bronnen ongewijzigd. Zie',out/'EXPORT_STATUS.json',flush=True);return 2


if __name__=='__main__':sys.exit(main())
