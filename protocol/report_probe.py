"""Check the frozen handoff against the received report-only archives.

No caches are invented; report members are staged only under their documented
producer layout. The purpose is to demonstrate the limits of local evidence.
"""
import argparse
import json
import shutil
import tempfile
from pathlib import Path
from handoff import inspect
from pathbound import make_variant
from workflow import extract_checked

def probe(kit):
    registry=json.loads(Path(__file__).with_name('keten.json').read_text('utf-8'))
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        reports={'integrated':'WB_integrated_report_20261202_200439_454581.zip',
                 'qdr04':'QDR_v04_report_20261204_220353.zip',
                 'final':'WB_Final_report_20261208_112800.zip'}
        for stage,name in reports.items():
            extract_checked(kit/'04_Balans'/name,root/stage)
        for stage,sub in [('integrated','frank_1991_2020_WEL_v02'),('final','frank_extended')]:
            (root/stage/sub).mkdir()
            shutil.copyfile(root/stage/'frank_manifest.json',root/stage/sub/'manifest.json')
        result=[]
        for stage,roles in [('final',('integrated','qdr04')),('audit',('integrated','final')),('export',('final','audit'))]:
            p=root/'variants'/stage
            make_variant(kit,registry,stage,p)
            r=inspect(stage,{'inputs':{k:str(root/k) for k in roles}},p)
            result.append({'stage':stage,'status':r['status'],'counts':r['counts'],
                           'matched_evidence':[str(Path(x['path']).relative_to(root)) for x in r['checks'] if x['status']=='MATCH'],
                           'mismatches':[str(Path(x['path']).relative_to(root)) for x in r['checks'] if x['status'] in ('MISMATCH','ERROR')],
                           'missing_examples':[str(Path(x['path']).relative_to(root)) for x in r['checks'] if x['status']=='MISSING'][:5]})
    return {'scope':'received report archives only, not server inventory','production_approved':False,'checks':result}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--kit',type=Path,default=Path(__file__).resolve().parents[1])
    p.add_argument('--out',type=Path,required=True)
    a=p.parse_args()
    with a.out.open('x',encoding='utf-8') as f:json.dump(probe(a.kit),f,indent=2);f.write('\n')

if __name__=='__main__':main()
