"""Read-only qualification dossier for a later LHM release.

Distinguishes frozen design bytes, selected spatial support and source-role
declarations. Never admits production, modifies references or runs a model.
"""
import argparse
import collections
import csv
import datetime as dt
import gzip
import hashlib
import io
import json
import math
import re
import zipfile
from pathlib import Path, PureWindowsPath
from preflight import digest, require
from series_inventory import inventory, date_labels

FILES={'membership':'SVAT_HRU.csv.gz','donor':'SVAT_DONOR_QUALIFICATION.csv.gz','schema':'HRU_SCHEMA.csv.gz'}
HASHES={'membership':'e31dbfc767463180c36752d966b1991059b25221506b3c5a1402517f593287d9',
        'donor':'193d53b856a0ff8b3f081a097edf9b94a0998de80eb220104d7bf005f4cd108e',
        'schema':'5c60897eb66873a0ce9903e967189e4a749e6d70795831412613f9fffadec15d'}
ARCHIVE='03_Frank/LWKM_Frank_Verdachte_SVATs_v08.zip'
ANALYSIS='06_Controle/LWKM_Workflow_v03.zip'
INTEGRATED='04_Balans/WB_integrated_report_20261202_200439_454581.zip'
EXPECTED=(427656,10242,20934)
ARCHIVE_HASHES={ARCHIVE:'faf2f3e36079b7c7a32b598a8175705562af691c7c794df83791b553dbe170b7',
                ANALYSIS:'26485e51b1c4d0d45bf816b341843cfe68898de15c8e72d28ed20980d0646ea5',
                INTEGRATED:'239887f1de0ca2506815126e6509cafd146af366bcd13ac4c03ab6b4a821126a'}
WEL_ARCHIVE='04_Balans/LWKM_WB_Integrated_v01.zip'
WEL_ARCHIVE_SHA='5353ed7a1ce87ad14f83368f3364d7880f33ccc5078b088cc9f884720056e586'

def read_json(path):return json.loads(path.read_text(encoding='utf-8-sig'))
def sha(b):return hashlib.sha256(b).hexdigest()
def get(z,name):
    matches=[p for p in z.namelist() if p==name or p.endswith('/'+name)]
    require(len(matches)==1,'ambiguous or missing member: '+name)
    return z.read(matches[0])
def table(b):
    with io.TextIOWrapper(gzip.GzipFile(fileobj=io.BytesIO(b)),encoding='utf-8-sig',newline='') as f:
        r=csv.DictReader(f);header=r.fieldnames
        require(header and len(set(header))==len(header),'invalid CSV header')
        rows=list(r);require(all(None not in x and None not in x.values() for x in rows),'malformed CSV')
        return header,rows
def keyed(b,key):
    header,rows=table(b);require(key in header,'missing key '+key)
    result={int(r[key]):r for r in rows}
    require(len(rows)==len(result) and all(k>0 for k in result),'duplicate/nonpositive IDs')
    return header,result

def design(payload,expected=EXPECTED):
    _,m=keyed(payload['membership'],'svat');_,d=keyed(payload['donor'],'svat');_,s=keyed(payload['schema'],'HRU')
    require(set(m)==set(d),'donor/target population mismatch')
    member={k:int(r['HRU']) for k,r in m.items()};counts=collections.Counter(member.values())
    require(set(s)==set(counts),'HRU schema population mismatch')
    suspect=0;points=set()
    for k,r in m.items():
        x,y,a=map(float,(r['x'],r['y'],r['svat_area_m2']))
        require(all(math.isfinite(v) for v in (x,y,a)) and a>0,'invalid space support')
        require((x,y) not in points,'duplicate selected coordinates')
        points.add((x,y))
        rr=d[k];flag=int(rr['is_suspect'])
        require(flag in (0,1) and int(rr['HRU'])==member[k] and member.get(int(rr['hru_cluster_donor_svat']))==member[k],'invalid donor relationship')
        suspect+=flag
    for k,r in s.items():
        require(int(r['N'])==counts[k] and member.get(int(r['svat_repr']))==k,'invalid HRU count or representative')
        for field in [f for f in r if f.startswith('svat_donor_p')]:
            require(member.get(int(r[field]))==k,'invalid auxiliary representative donor')
    require((len(m),len(s),suspect)==expected,'unexpected frozen population')
    return m,d,s

def baseline(kit):
    require(all(digest(kit/p)==h for p,h in ARCHIVE_HASHES.items()),'frozen reference archive changed')
    require(digest(kit/WEL_ARCHIVE)==WEL_ARCHIVE_SHA,'Integrated archive changed')
    with zipfile.ZipFile(kit/ARCHIVE) as z:payload={k:get(z,v) for k,v in FILES.items()}
    require({k:sha(b) for k,b in payload.items()}==HASHES,'frozen design bytes changed')
    m,d,s=design(payload)
    with zipfile.ZipFile(kit/ANALYSIS) as z:
        a_bytes=get(z,'data/A.csv.gz');_,actual=keyed(a_bytes,'id')
        h_bytes=get(z,'data/H.csv.gz');_,hru_actual=keyed(h_bytes,'id')
        # Confirm both copies of the original spatial design.
        for k in ('membership','donor'):require(sha(get(z,'data/'+FILES[k]))==HASHES[k],'analysis design differs')
    require(set(actual)==set(m),'analysis population mismatch')
    areas={k:float(v['a']) for k,v in actual.items()}
    require(all(math.isfinite(v) and v>0 for v in areas.values()),'invalid analysis area')
    grouped=collections.defaultdict(list)
    for k,v in areas.items():grouped[int(m[k]['HRU'])].append(v)
    require(set(grouped)==set(hru_actual),'HRU area table population mismatch')
    hru_delta={k:math.fsum(v)-float(hru_actual[k]['a']) for k,v in grouped.items()}
    require(all(math.isfinite(v) for v in hru_delta.values()),'invalid HRU areas')
    with zipfile.ZipFile(kit/INTEGRATED) as z:
        identity=json.loads(get(z,'identity.json').decode('utf-8-sig'))
    require(identity['membership_sha256']==HASHES['membership'] and identity['donor_sha256']==HASHES['donor'],'integrated design identity differs')
    with zipfile.ZipFile(kit/WEL_ARCHIVE) as z:wel=get(z,'wel_manifest.csv')
    require(sha(wel)==identity['wel_manifest_sha256'],'WEL manifest differs from Integrated identity')
    wel_records=list(csv.DictReader(io.StringIO(wel.decode('utf-8-sig'))))
    wel_dates={r['date'] for r in wel_records}
    require(len(wel_dates)==len(wel_records) and wel_dates==set(date_labels('1970-01-01','2025-12-31','daily')),'frozen WEL calendar mismatch')
    wel_selected=collections.Counter(r['source_type'] for r in wel_records if r['date']<='20221231')
    full_wel=collections.Counter(r['source_type'] for r in wel_records)
    delta=[dict(svat=k,hru=int(m[k]['HRU']),historic_m2=float(m[k]['svat_area_m2']),actual_m2=v,
                delta_m2=v-float(m[k]['svat_area_m2'])) for k,v in areas.items() if v!=float(m[k]['svat_area_m2'])]
    summary=dict(status='FROZEN_REFERENCE_VERIFIED',production_approved=False,svats=len(m),hrus=len(s),
                 suspects=sum(int(r['is_suspect']) for r in d.values()),files=HASHES,
                 archives={**ARCHIVE_HASHES,WEL_ARCHIVE:WEL_ARCHIVE_SHA},wel_manifest_sha256=sha(wel),wel_source_types_1970_2022=dict(wel_selected),wel_source_types_1970_2025=dict(full_wel),actual_area_table_sha256=sha(a_bytes),
                 hru_area_table_sha256=sha(h_bytes),hru_area_exact_match_count=sum(v==0 for v in hru_delta.values()),
                 hru_area_max_abs_delta_m2=max(map(abs,hru_delta.values())),hru_area_mismatch_examples=[dict(hru=k,delta_m2=v) for k,v in hru_delta.items() if v!=0][:20],
                 historical_area_m2=math.fsum(float(r['svat_area_m2']) for r in m.values()),
                 actual_area_m2=math.fsum(areas.values()),area_differences=sorted(delta,key=lambda r:r['svat']),
                 original_area_file_sha256=identity['area_sha256'],original_mask_sha256=identity['mask_sha256'],
                 scope='Actual area from A-table; full national original AREA raster input is not locally present.')
    return summary,payload,m,areas

def compare_design(reference,candidate):
    out={}
    for role,original in reference.items():
        current=candidate.get(role)
        if current is None:out[role]={'status':'MISSING'};continue
        if sha(current)==sha(original):out[role]={'status':'BYTE_IDENTICAL','sha256':sha(current)};continue
        try:
            key='HRU' if role=='schema' else 'svat'
            hdr,r=keyed(original,key);ch,c=keyed(current,key)
            common=set(r)&set(c);changed=[k for k in common if r[k]!=c[k]]
            out[role]=dict(status='SERIALIZATION_CHANGED' if not changed and hdr==ch and set(r)==set(c) else 'DESIGN_CHANGED',
                           sha256=sha(current),same_header=hdr==ch,missing=len(set(r)-set(c)),extra=len(set(c)-set(r)),
                           changed_rows=len(changed),examples=sorted(changed)[:10])
        except (ValueError,TypeError,KeyError,OSError) as exc:out[role]={'status':'INVALID','error':str(exc)}
    return out

def area_check(path,members,areas):
    seen=set();points=set();found=set();moved=[];changed=[];total=0.
    with path.open(encoding='utf-8-sig',errors='strict') as f:
        for i,line in enumerate(f,1):
            a=line.strip().replace(',','.').split()
            if not a or not re.fullmatch(r'\d+',a[0]):continue
            require(len(a)==14,'AREA row width '+str(i))
            k=int(a[0]);v,x,y=map(float,(a[1],a[9],a[10]))
            require(k not in seen and all(math.isfinite(z) for z in (v,x,y)) and v>0,'invalid AREA ID/values '+str(i))
            require((x,y) not in points,'duplicate AREA coordinates '+str(i));points.add((x,y));seen.add(k)
            if k not in members:continue
            found.add(k);total+=v;r=members[k]
            if (x,y)!=(float(r['x']),float(r['y'])):moved.append(dict(svat=k,old_x=float(r['x']),old_y=float(r['y']),new_x=x,new_y=y))
            if v!=areas[k]:changed.append(dict(svat=k,hru=int(r['HRU']),reference_m2=areas[k],candidate_m2=v,delta_m2=v-areas[k]))
    require(seen,'empty AREA')
    missing=sorted(set(members)-found)
    state='BLOCKED_SPATIAL_SUPPORT' if missing or moved else 'AREA_CHANGED_REVIEW' if changed else 'SELECTED_SUPPORT_MATCH'
    return dict(status=state,total_svats=len(seen),selected_found=len(found),missing_selected_count=len(missing),
                missing_selected_examples=missing[:20],selected_moved_count=len(moved),selected_moved_examples=moved[:20],
                selected_area_changed_count=len(changed),selected_area_changed_examples=changed[:20],
                selected_area_m2=total,selected_area_delta_m2=math.fsum(r['delta_m2'] for r in changed),
                sha256=digest(path),scope='Selected support checked against actual A areas and frozen coordinates; outside-selection identity not established.')

def contract_delta(reference,candidate):
    def keyed_roles(reg):
        roles=reg['series'];require(len(roles)==len({r['id'] for r in roles}),'duplicate series')
        return {r['id']:r for r in roles}
    a,b=keyed_roles(reference),keyed_roles(candidate)
    out={}
    for role in sorted(set(a)|set(b)):
        if role not in b:out[role]={'status':'MISSING_ROLE'};continue
        if role not in a:out[role]={'status':'NEW_ROLE_REVIEW'};continue
        fields=[k for k in ('frequency','start','end','patterns') if a[role][k]!=b[role][k]]
        out[role]={'status':'CONFIG_CHANGED_REVIEW' if fields else 'CONFIG_MATCH','changed_fields':fields}
    return out

def role_declarations(reference_file, candidate_file, evidence_root, required_roles):
    fields=('quantity','unit','sign','time_support','space_support')
    def read_rows(path):
        with path.open(encoding='utf-8-sig',newline='') as f:
            rows=list(csv.DictReader(f));require(len(rows)==len({r['id'] for r in rows}),'duplicate semantic role')
            return {r['id']:r for r in rows}
    ref=read_rows(reference_file);cand=read_rows(candidate_file);out={}
    for role in sorted(set(required_roles)|set(cand)):
        v=cand.get(role)
        if not v or not all(v.get(k,'').strip() for k in (*fields,'evidence_path','evidence_sha256')):
            out[role]={'status':'MISSING_DECLARATION'};continue
        f=safe_relative(evidence_root,v['evidence_path'])
        if not f.is_file() or digest(f)!=v['evidence_sha256']:
            out[role]={'status':'EVIDENCE_MISSING_OR_CHANGED'};continue
        before=ref.get(role)
        changed=[k for k in fields if before is None or before[k]!=v[k]]
        unresolved=any('UNRESOLVED' in v[k].upper() for k in fields)
        out[role]={'status':'UNRESOLVED_REVIEW' if unresolved else 'DECLARED_CHANGE_REVIEW' if changed else 'DECLARED_MATCH_REVIEW',
                   'changed_fields':changed,'evidence_sha256':v['evidence_sha256'],
                   'note':'Evidence bytes checked; scientific meaning not automatically verified.'}
    return out

def wel_calendar(path,start,end,root,check_files=True):
    expected=set(date_labels(start,end,'daily'));seen={};missing_files=[];types=collections.Counter();other=0
    with path.open(encoding='utf-8-sig',newline='') as f:
        for r in csv.DictReader(f):
            date=r['date'];dt.datetime.strptime(date,'%Y%m%d')
            require(date not in seen,'duplicate WEL date '+date)
            kind=r['source_type'];require(kind in ('NATIVE','RECONSTRUCTED_CANDIDATE'),'unknown WEL source type '+kind)
            name=r['path'];require(name.strip(),'empty WEL path')
            seen[date]=kind
            if date not in expected:other+=1;continue
            types[kind]+=1
            q=Path(name);q=q if q.is_absolute() else root/q
            if check_files and (not q.is_file() or q.stat().st_size==0):missing_files.append(date)
    absent=sorted(expected-set(seen))
    return dict(status='WEL_COVERAGE_MATCH' if not absent and not missing_files else 'WEL_COVERAGE_INCOMPLETE',
                expected=len(expected),native=types['NATIVE'],reconstructed_candidate=types['RECONSTRUCTED_CANDIDATE'],
                missing_dates=absent,missing_files=missing_files,other_dates=other,files_checked=check_files,sha256=digest(path),
                scope='Date/source-type coverage; native priority and physical validity require source review.')

def safe_relative(base,name):
    path=Path(name);w=PureWindowsPath(name);require(not path.is_absolute() and not w.anchor and '..' not in path.parts and '..' not in w.parts and ':' not in name and '\\' not in name,'unsafe relative input name; use forward slashes')
    return base/path

def candidate(kit,cfg,registry,ref_registry,wel=None,scan=False,roles=None,evidence_root=None):
    start,end=map(dt.date.fromisoformat,(cfg['start'],cfg['end']))
    require(start<=end,'invalid release calendar')
    years=cfg['climate_years'];require(len(years)==2 and years[0]<=years[1],'invalid climate years')
    require(start<=dt.date(years[0],1,1) and dt.date(years[1],12,31)<=end,'climate calendar not contained in release')
    ref,payload,m,areas=baseline(kit)
    folder=Path(cfg['membership_dir']);data={}
    for k,n in FILES.items():
        if (folder/n).is_file():data[k]=(folder/n).read_bytes()
    identity=compare_design(payload,data)
    result=dict(status='REVIEW_REQUIRED',production_approved=False,release=cfg['release'],reference_release='LHM 4.3.3',
                profile_sha256=sha(json.dumps(cfg,sort_keys=True).encode()),design=identity,area_runs={})
    root=Path(cfg['runs_root']);cache={}
    for period in cfg['periods']:
        p=safe_relative(root,period)/'metaswap'/'area_svat.inp'
        if not p.is_file():result['area_runs'][period]={'status':'MISSING'};continue
        h=digest(p)
        if h not in cache:
            try:cache[h]=area_check(p,m,areas)
            except (ValueError,OSError) as e:cache[h]={'status':'INVALID','error':str(e)}
        result['area_runs'][period]={**cache[h],'reference_full_area_bytes_match':h==ref.get('original_area_file_sha256')}
    result['static_mod2svat']={}
    for period in cfg['periods']:
        p=safe_relative(root,period)/'metaswap'/'mod2svat.inp'
        result['static_mod2svat'][period]=digest(p) if p.is_file() and p.stat().st_size else None
    mask=Path(cfg['ibound_path'])
    mh=digest(mask) if mask.is_file() and mask.stat().st_size else None
    result['mask']={'sha256':mh,'reference_sha256':ref['original_mask_sha256'],
                    'status':'MISSING' if mh is None else 'BYTE_IDENTICAL' if mh==ref['original_mask_sha256'] else 'GEOMETRY_REVIEW'}
    result['series_config']=contract_delta(ref_registry,registry)
    if scan:result['series_coverage']=inventory(safe_relative(root,cfg['results_subdir']),registry)[0]
    else:result['series_coverage']='NOT_RUN'
    result['role_declarations']=role_declarations(Path(__file__).with_name('source_roles_reference.csv'),roles,evidence_root,
                                                  [r['id'] for r in registry['series']]) if roles else 'NOT_RUN'
    result['wel']=wel_calendar(wel,cfg['start'],cfg['end'],root) if wel else 'NOT_RUN'
    # The profile checks are intentionally stricter than semantic equivalence:
    # old consumers require the exact compressed design bytes.
    blocked=[k for k,v in identity.items() if v['status']!='BYTE_IDENTICAL']
    blocked += ['AREA:'+k for k,v in result['area_runs'].items() if v['status'] not in ('SELECTED_SUPPORT_MATCH','AREA_CHANGED_REVIEW')]
    blocked += ['series:'+k for k,v in result['series_config'].items() if v['status']=='MISSING_ROLE']
    mod=list(result['static_mod2svat'].values())
    if not mod or None in mod:blocked+=['mod2svat']
    result['static_mod2svat_identical_across_runs']=bool(mod and None not in mod and len(set(mod))==1)
    result['area_identical_across_runs']=bool(cache and len(cache)==1 and len(result['area_runs'])==len(cfg['periods']) and all('sha256' in q for q in result['area_runs'].values()))
    if mh is None:blocked+=['IBOUND']
    if cfg.get('expected_hrus')!=EXPECTED[1]:blocked+=['expected_hrus']
    if not cfg['periods'] or len(set(cfg['periods']))!=len(cfg['periods']):blocked+=['periods']
    if cfg['area_relative'] not in [f'{p}/metaswap/area_svat.inp' for p in cfg['periods']]:blocked+=['area_relative']
    if scan and not result['series_coverage']['complete']:blocked+=['series_coverage']
    if wel and result['wel']['status']!='WEL_COVERAGE_MATCH':blocked+=['WEL']
    if roles:
        blocked += ['declaration:'+k for k,v in result['role_declarations'].items()
                    if v['status'] in ('MISSING_DECLARATION','EVIDENCE_MISSING_OR_CHANGED','UNRESOLVED_REVIEW')]
    result['blockers']=blocked
    result['status']='BLOCKED' if blocked else 'STRUCTURAL_CHECKS_COMPLETE_REVIEW_REQUIRED' if scan and wel and roles else 'INCOMPLETE_REVIEW_REQUIRED'
    result['review_required']=['Confirm full run identity and model build; verify source role definitions, units, signs and time support.',
      'Review spatial geometry, mask, mod2svat and any area change; retain frozen HRU and donor assignment.',
      'Check WEL source provenance and native priority; separately qualify any reconstructed dates.',
      'Review new producer identity, reference controls and new end-product evidence. Do not refresh frozen expected hashes automatically.']
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('action',choices=['baseline','candidate'])
    p.add_argument('--kit',type=Path,default=Path(__file__).resolve().parents[1]);p.add_argument('--config',type=Path)
    p.add_argument('--series',type=Path);p.add_argument('--wel',type=Path);p.add_argument('--scan-series',action='store_true')
    p.add_argument('--roles',type=Path);p.add_argument('--evidence-root',type=Path)
    p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    require(not a.out.exists(),'output exists')
    if a.action=='baseline':r=baseline(a.kit)[0]
    else:
        require(a.config is not None and a.series is not None,'candidate requires config and series')
        require(not a.roles or a.evidence_root is not None,'--roles requires --evidence-root')
        r=candidate(a.kit,read_json(a.config),read_json(a.series),read_json(Path(__file__).with_name('series_reference.json')),a.wel,a.scan_series,a.roles,a.evidence_root)
    with a.out.open('x',encoding='utf8') as f:json.dump(r,f,indent=2,ensure_ascii=False,allow_nan=False);f.write('\n')
    print(r['status'])
    if a.action=='candidate':raise SystemExit(2 if r['status']=='BLOCKED' else 3)

if __name__=='__main__':main()
