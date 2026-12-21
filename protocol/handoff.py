"""Read-only preflight of the *frozen* product handoffs.

Checks report bytes, identity fields and presence of required product files.
Large arrays/tables are not rehashed here; the original consumers verify them.
A passing result is not process execution or production admission.
"""
import argparse
import csv
import json
from pathlib import Path
from preflight import digest
from pathbound import binding, SCRIPTS
from series_inventory import date_labels

def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))

def inspect(stage, plan, package):
    checks=[]
    roots={k:Path(v) for k,v in plan['inputs'].items()}
    def test(name,path,check):
        try:
            valid=bool(check(path))
            status='MATCH' if valid else 'MISMATCH'
            detail=''
        except (OSError,ValueError,KeyError,TypeError) as e:
            status='MISSING' if not path.exists() else 'ERROR'
            detail=str(e)
        checks.append(dict(check=name,path=str(path),status=status,detail=detail))
    def exact(name,path,expected):
        test(name,path,lambda x:digest(x)==expected)
    def byte_ref(path,ref):
        try: expected=digest(package/ref)
        except OSError as e:raise ValueError('missing frozen evidence '+ref) from e
        exact('frozen_report',path,expected)
    def json_ref(path,ref):
        expected=read(package/ref)
        test('frozen_identity_or_report',path,lambda x:read(x)==expected)
    def present(path):test('nonempty_product_file',path,lambda x:x.stat().st_size>0 and x.is_file())
    def checkpoints(root,first,last,suffixes=('npz','json')):
        for stamp in date_labels(first,last,'decade'):
            for ext in suffixes:present(root/f'DEC_{stamp}.{ext}')
    def manifest_files(root,ref):
        for name in read(package/ref)['files']:present(root/name)
    if stage=='qdr04':
        for k,r in [('qdr02','prior_report_sha256.json'),('qdr03','v03_report_sha256.json')]:
            for rel,expected in read(package/r).items():exact('prior_report_sha256',roots[k]/rel,expected)
            checkpoints(roots[k]/'reference','2010-01-01','2019-12-31')
        wb=roots['integrated']
        test('integrated_code',wb/'identity.json',lambda x:read(x)['code_sha256']==digest(package/'previous.py'))
        test('integrated_status',wb/'reports/status.json',lambda x:read(x)['status']=='COMPLETE_CANDIDATE')
        present(wb/'diagnostic_2010_2019/spatial_index.npz')
        present(roots['qdr03']/'identity.json')
    elif stage=='final':
        wb=roots['integrated'];q=roots['qdr04'];hist=q/'historical_available'
        for k in ('status.json','historical_support.csv','affected_svats.csv','validation_by_population.json','historical_years.json'):
            byte_ref(q/'reports'/k,'qdr_'+k)
        expected=read(package/'qdr_expected_identity.json')
        test('qdr_identity_frozen_fields',q/'identity.json',lambda x:all(read(x).get(k)==v for k,v in expected.items()))
        byte_ref(wb/'identity.json','wb_identity.json');byte_ref(wb/'reports/status.json','wb_status.json')
        byte_ref(wb/'frank_1991_2020_WEL_v02/manifest.json','wb_frank_manifest.json')
        manifest_files(wb/'frank_1991_2020_WEL_v02','wb_frank_manifest.json')
        present(wb/'diagnostic_2010_2019/spatial_index.npz')
        checkpoints(hist,'1970-01-01','2022-12-31')
        checkpoints(wb/'diagnostic_2010_2019','2010-01-01','2019-12-31')
        for yr in range(1970,2023):present(hist/f'YEAR_{yr}.npz')
        present(hist/'REFERENCE_QUALITY_2010_2019_SVAT_A_basis.csv')
    elif stage in ('audit','export'):
        final=roots['final'];src=final/'frank_extended'
        json_ref(final/'identity.json','identity.json')
        json_ref(src/'manifest.json','frank_manifest.json')
        manifest_files(src,'frank_manifest.json')
        present(final/'spatial_index.npz')
        if stage=='audit':
            wb=roots['integrated']/'frank_1991_2020_WEL_v02'
            manifest_files(wb,'wb_frank_manifest.json')
            with (package/'annual_output_hashes.csv').open(encoding='utf-8-sig',newline='') as f:
                for r in csv.DictReader(f):present(final/'annual'/r['file'])
            checkpoints(final/'hru_decades','1970-01-01','2022-12-31',('npz',))
        else:
            audit=roots['audit']
            json_ref(audit/'status.json','audit_status.json')
            json_ref(audit/'table_checks.json','table_checks.json')
            def rows(path):
                with path.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
            expected=rows(package/'impact_42.csv')
            test('frozen_audit_impact',audit/'impact_42.csv',lambda x:rows(x)==expected)
    else:raise ValueError(stage)
    counts={s:sum(r['status']==s for r in checks) for s in ('MATCH','MISMATCH','MISSING','ERROR')}
    return {'stage':stage,'status':'FROZEN_HANDOFF_PREFLIGHT_MATCH' if counts['MATCH']==len(checks) else 'BLOCKED',
            'counts':counts,'checks':checks,'production_approved':False,
            'scope':'Report identity and nonempty cache/table presence only. Consumer retains full validation.'}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--config',type=Path,required=True)
    p.add_argument('--stage',choices=list(SCRIPTS),required=True)
    p.add_argument('--variants',type=Path,required=True)
    a=p.parse_args()
    result=inspect(a.stage,binding(a.stage,read(a.config)),a.variants/a.stage)
    print(json.dumps(result,indent=2))
    if result['status']=='BLOCKED':raise SystemExit(2)

if __name__=='__main__':main()
