"""Reproduce the path-binding validation against actual archived source bytes."""
import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from pathbound import SCRIPTS, make_variant, replace_exact
from workflow import require

def run(cwd,*args):
    p=subprocess.run([sys.executable,'-B',*args],cwd=cwd,text=True,capture_output=True,check=True)
    return p.stdout+p.stderr

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--kit',type=Path,default=Path(__file__).resolve().parents[1])
    parser.add_argument('--out',type=Path,required=True)
    a=parser.parse_args()
    registry=json.loads(Path(__file__).with_name('keten.json').read_text('utf-8'))
    log=[]
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        for stage,script in SCRIPTS.items():
            dest=root/stage
            record=make_variant(a.kit,registry,stage,dest)
            original=next(s for s in registry['stages'] if s['id']==stage)['packages'][0]['path']
            with zipfile.ZipFile(a.kit/original) as z:
                changed={r['file'] for r in record['changes']}
                for name in z.namelist():
                    if name.endswith('/'):continue
                    local=dest/Path(name).relative_to(Path(name).parts[0])
                    if local.name not in changed:require(local.read_bytes()==z.read(name),'unexpected byte change '+name)
            log.append(stage+' exact original member comparison PASS')
            log.append(run(dest,script,'--help'))
            refused=subprocess.run([sys.executable,'-B',script],cwd=dest,text=True,capture_output=True)
            require(refused.returncode==2 and 'required' in refused.stderr,'bare legacy starter not refused')
            log.append(stage+' implicit legacy arguments refused PASS')
            if stage!='audit':log.append(run(dest,'-m','unittest','discover','-s','.','-p','test_*.py'))
        # Exercise the original export end-to-end fixture using a relocated
        # product and explicit live audit. Keep the archived test unchanged.
        dest=root/'export'
        source=(dest/'test_export_csv.py').read_text('utf-8')
        source=replace_exact(source,[
            ("final=base/'LWKM_rebuilds'/'WB_Final_v01_20261208'","final=base/'relocated product'"),
            ("with patch.object(e,'HERE',fixture):result=e.run(base,out,nsv=3,nh=2,n_affected=1)",
             """audit=base/'live audit';audit.mkdir()
   for original,new in [('audit_status.json','status.json'),('table_checks.json','table_checks.json'),('impact_42.csv','impact_42.csv')]:
    shutil.copyfile(fixture/original,audit/new)
   with patch.object(e,'HERE',fixture):result=e.run(base,out,nsv=3,nh=2,n_affected=1,final=final,audit_dir=audit)
   e.writej(audit/'status.json',{'status':'FAIL'})
   blocked=base/'blocked';blocked.mkdir()
   with patch.object(e,'HERE',fixture),self.assertRaisesRegex(ValueError,'Live audit status differs'):
    e.run(base,blocked,nsv=3,nh=2,n_affected=1,final=final,audit_dir=audit)
   self.assertEqual(list(blocked.iterdir()),[])"""),
            ("e.run(base,fail,nsv=3,nh=2,n_affected=1)","e.run(base,fail,nsv=3,nh=2,n_affected=1,final=final)")
        ])
        (dest/'relocated_test.py').write_text(source,encoding='utf-8')
        log.append('Relocated export fixture with live audit and negative test')
        log.append(run(dest,'relocated_test.py'))
        log.append(run(root/'audit','-c',"""import audit,tempfile
from pathlib import Path
with tempfile.TemporaryDirectory() as d:
 p=Path(d);f=p/'asset';f.write_bytes(b'data')
 assert audit.find_asset(p,'asset',audit.sha(f),p,p)==f
 try:audit.find_asset(p,'asset','0'*64,p,p)
 except ValueError:pass
 else:raise AssertionError('changed asset admitted')
print('Explicit audit asset path and hash rejection PASS')
"""))
    with a.out.open('x',encoding='utf-8') as f:f.write('\n'.join(log))
    print('All four variants verified; original numerical fixtures and relocated export passed.')

if __name__=='__main__':main()
