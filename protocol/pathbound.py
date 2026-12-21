"""Generate separately identified path-only variants from original, verified archives.

No evidence hashes are updated. The two self-checking producers get new package
manifests for their changed source only. Their product identities are consequently
new and cannot satisfy downstream frozen product identities automatically.
"""
import argparse
import csv
import hashlib
import io
import json
import shutil
import tempfile
from pathlib import Path, PureWindowsPath
from workflow import require, verify_packages, extract_checked

SCRIPTS = {'qdr04':'production_v04.py','final':'final.py','audit':'audit.py','export':'export_csv.py'}
PATCHES = {
'qdr04': [
 ("ap.add_argument('--data',type=Path);a=ap.parse_args()",
  "ap.add_argument('--data',type=Path);ap.add_argument('--prior',type=Path);ap.add_argument('--previous-qdr',type=Path);ap.add_argument('--mapping',type=Path);a=ap.parse_args()"),
 ("prior=reb/'WB_Integrated_v01_20261202';old=reb/'QDR_v02p02_20261204';v3=reb/'QDR_v03_20261204'",
  "prior=a.prior or reb/'WB_Integrated_v01_20261202';old=a.previous_qdr or reb/'QDR_v02p02_20261204';v3=a.mapping or reb/'QDR_v03_20261204'"),
 ],
'final': [
 ("ap.add_argument('--data',type=Path);a=ap.parse_args()",
  "ap.add_argument('--data',type=Path);ap.add_argument('--prior',type=Path);ap.add_argument('--qdr',type=Path);a=ap.parse_args()"),
 ("wb=reb/'WB_Integrated_v01_20261202';q=reb/'QDR_v04_20261204'",
  "wb=a.prior or reb/'WB_Integrated_v01_20261202';q=a.qdr or reb/'QDR_v04_20261204'"),
 ],
'audit': [
 ("def find_asset(base,name,expected,out):", """def find_asset(base,name,expected,out,data=None):
 if data is not None:
  candidate=data/name
  require(candidate.is_file() and sha(candidate)==expected,'Explicit asset missing or changed: '+str(candidate))
  return candidate"""),
 ("def run(base,out):\n final=base/'LWKM_rebuilds/WB_Final_v01_20261208'; wb=base/'LWKM_rebuilds/WB_Integrated_v01_20261202/frank_1991_2020_WEL_v02';",
  "def run(base,out,final=None,prior=None,data=None):\n final=final or base/'LWKM_rebuilds/WB_Final_v01_20261208'; wb=(prior or base/'LWKM_rebuilds/WB_Integrated_v01_20261202')/'frank_1991_2020_WEL_v02';"),
 ("MEM_HASH,out); binding=find_asset(base,'SVAT_DONOR_QUALIFICATION.csv.gz',DON_HASH,out); schema=find_asset(base,'HRU_SCHEMA.csv.gz',SCHEMA_HASH,out)",
  "MEM_HASH,out,data); binding=find_asset(base,'SVAT_DONOR_QUALIFICATION.csv.gz',DON_HASH,out,data); schema=find_asset(base,'HRU_SCHEMA.csv.gz',SCHEMA_HASH,out,data)"),
 ("ap.add_argument('--base',type=Path,default=BASE);a=ap.parse_args();stamp=datetime.datetime.now().strftime('%Y%m%d_%H%M%S');out=H/('audit_'+stamp);out.mkdir();status={}",
  "ap.add_argument('--base',type=Path,default=BASE);ap.add_argument('--final',type=Path);ap.add_argument('--prior',type=Path);ap.add_argument('--data',type=Path);ap.add_argument('--out',type=Path);a=ap.parse_args();stamp=datetime.datetime.now().strftime('%Y%m%d_%H%M%S');out=a.out or H/('audit_'+stamp);out.mkdir(parents=True,exist_ok=False);status={}"),
 ("status=run(a.base,out)","status=run(a.base,out,a.final,a.prior,a.data)"),
 ],
'export': [
 ("def run(base, out, nsv=427656, nh=10242, n_affected=42, limit=MAX_ARCHIVE):\n    final=base/'LWKM_rebuilds'/'WB_Final_v01_20261208';",
  "def run(base, out, nsv=427656, nh=10242, n_affected=42, limit=MAX_ARCHIVE, final=None, audit_dir=None):\n    final=final or base/'LWKM_rebuilds'/'WB_Final_v01_20261208';"),
 ("    require(readj(HERE/'audit_status.json')['status']=='PASS_TABLE_AND_IDENTITY_AUDIT','No successful audit')",
  """    require(readj(HERE/'audit_status.json')['status']=='PASS_TABLE_AND_IDENTITY_AUDIT','No successful audit')
    if audit_dir is not None:
        require(readj(audit_dir/'status.json')==readj(HERE/'audit_status.json'),'Live audit status differs from frozen audit')
        require(readj(audit_dir/'table_checks.json')==readj(HERE/'table_checks.json'),'Live audit table checks differ')
        with (audit_dir/'impact_42.csv').open(encoding='utf-8-sig',newline='') as a, (HERE/'impact_42.csv').open(encoding='utf-8-sig',newline='') as b:
            require(list(csv.DictReader(a))==list(csv.DictReader(b)),'Live audit impact evidence differs')"""),
 ("ap.add_argument('--base',type=Path,default=BASE);a=ap.parse_args()",
  "ap.add_argument('--base',type=Path,default=BASE);ap.add_argument('--final',type=Path);ap.add_argument('--audit-dir',type=Path);ap.add_argument('--out',type=Path);a=ap.parse_args()"),
 ("out=a.base/'LWKM_rebuilds'/('CSV_Export_v01_'+stamp);out.mkdir(parents=True,exist_ok=False)",
  "out=a.out or a.base/'LWKM_rebuilds'/('CSV_Export_v01_'+stamp);out.mkdir(parents=True,exist_ok=False)"),
 ("result=run(a.base,out);","result=run(a.base,out,final=a.final,audit_dir=a.audit_dir);"),
 ],
}

def sha(data):
    return hashlib.sha256(data).hexdigest()

def replace_exact(source, changes):
    for old,new in changes:
        require(source.count(old)==1, 'source pattern missing or ambiguous: '+old[:100])
        source=source.replace(old,new,1)
    return source

def binding(stage, profile):
    def server_path(value):
        # Windows paths must also be compared case-insensitively on Linux.
        win=PureWindowsPath(value)
        p=win if win.is_absolute() else Path(value)
        require(p.is_absolute() and '..' not in p.parts,'absolute normalized path required: '+str(value))
        return p
    root=server_path(profile['runs_root'])
    out=server_path(profile['output_root'])
    target=out/stage
    overrides=profile.get('handoff_inputs',{})
    require(set(overrides)<= {'integrated','qdr02','qdr03','qdr04','final','audit'},'unknown handoff input')
    def inp(key): return server_path(overrides.get(key,out/key))
    args=[profile['python'],SCRIPTS[stage],'--base',str(root),'--out',str(target)]
    roles={'qdr04':{'--prior':'integrated','--previous-qdr':'qdr02','--mapping':'qdr03'},
           'final':{'--prior':'integrated','--qdr':'qdr04'},
           'audit':{'--prior':'integrated','--final':'final'},
           'export':{'--final':'final','--audit-dir':'audit'}}[stage]
    bindings={key:str(inp(key)) for key in roles.values()}
    for option,key in roles.items():
        path=inp(key)
        require(not (target==path or target in path.parents or path in target.parents),'overlapping input/output: '+str(path))
        args += [option,str(path)]
    if stage!='export':
        data=server_path(profile['membership_dir'])
        require(not (target==data or target in data.parents or data in target.parents),'membership/output overlap')
        args+=['--data',str(data)]
    return {'command':args,'cwd':'path_bound/'+stage,'inputs':bindings,'expected_output':str(target),
            'mode':'PATH_BOUND_FROZEN_GATES','production_approved':False,
            'caveat':'Explicit paths; frozen reference identities still enforced. Newly generated predecessor identity is not automatically admitted.'}

def make_variant(kit, registry, stage, target):
    record=next(s for s in registry['stages'] if s['id']==stage)
    packages=verify_packages(kit,[record])
    require(len(packages)==1,'unexpected source archive count')
    archive=next(iter(packages.values()))
    require(not target.exists(),'variant destination exists')
    target.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        extract=Path(tmp)/'source'
        extract_checked(archive,extract)
        matches=list(extract.rglob(SCRIPTS[stage]))
        require(len(matches)==1,'script ambiguity')
        source=matches[0].parent
        script=source/SCRIPTS[stage]
        original=script.read_bytes()
        code=replace_exact(original.decode('utf-8'),PATCHES[stage])
        # These are new candidate entry points, not legacy starters. Refuse an
        # implicit historical output, and do not resume into an existing map.
        required={'qdr04':('base','out','data','prior','previous-qdr','mapping'),
                  'final':('base','out','data','prior','qdr'),
                  'audit':('base','out','data','prior','final'),
                  'export':('base','out','final','audit-dir')}[stage]
        for opt in required:
            token=f"ap.add_argument('--{opt}',type=Path"
            code=replace_exact(code,[(token,token+',required=True')])
        if stage in ('qdr04','final'):
            marker="reports=out/'reports';reports.mkdir(parents=True,exist_ok=True)" if stage=='qdr04' else 'out.mkdir(parents=True,exist_ok=True);reports='
            code=replace_exact(code,[(marker,"p.require(not out.exists(),'Explicit new output directory required');"+marker)])
        modified=code.encode('utf-8')
        compile(modified,str(script),'exec')
        manifest=source/'sha256.csv'
        records=[]
        if manifest.exists():
            old_manifest=manifest.read_bytes()
            rows=list(csv.DictReader(io.StringIO(old_manifest.decode('utf-8-sig'))))
            require(len({r['file'] for r in rows})==len(rows),'duplicate package manifest rows')
            for r in rows:require(sha((source/r['file']).read_bytes())==r['sha256'],'source manifest mismatch: '+r['file'])
            item=[r for r in rows if r['file']==script.name]
            require(len(item)==1,'script missing in original manifest')
            item[0]['sha256']=sha(modified)
            with manifest.open('w',encoding='utf-8',newline='') as f:
                w=csv.DictWriter(f,fieldnames=['file','sha256']);w.writeheader();w.writerows(rows)
            records.append({'file':manifest.name,'old_sha256':sha(old_manifest),'new_sha256':sha(manifest.read_bytes())})
        script.write_bytes(modified)
        records.append({'file':script.name,'old_sha256':sha(original),'new_sha256':sha(modified)})
        evidence={'stage':stage,'source_archive':archive.name,'source_archive_sha256':sha(archive.read_bytes()),
                  'changes':records,'preserved_frozen_evidence':True,'production_approved':False,
                  'note':'Path-binding-only variant. Do not refresh frozen source identities automatically.'}
        (source/'PATH_BINDING.json').write_text(json.dumps(evidence,indent=2)+'\n',encoding='utf-8')
        source.rename(target)
    return evidence

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kit',type=Path,default=Path(__file__).resolve().parents[1])
    parser.add_argument('--out',type=Path,required=True)
    args=parser.parse_args()
    require(not args.out.exists(),'destination exists')
    registry=json.loads(Path(__file__).with_name('keten.json').read_text('utf-8'))
    args.out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.out.parent) as tmp:
        path=Path(tmp)/'path_bound';path.mkdir()
        result=[make_variant(args.kit,registry,s,path/s) for s in SCRIPTS]
        (path/'variants.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
        path.rename(args.out)
    print(json.dumps(result,indent=2))

if __name__=='__main__':main()
