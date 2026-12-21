"""Generate an explicit, new SWAP assembly configuration.

Only path/receipt configuration is changed. The assembly's original receipt and
per-HRU asset validations remain authoritative; no run or assembly is executed.
"""
import argparse
import copy
import json
from pathlib import Path, PureWindowsPath
from preflight import digest
from workflow import require

ROLES={'swp','bbc','dra','met'}
RECEIPTS={'swp09','swp_old_bbc','met07'}

def norm(value):
    # Use Windows lexical semantics for the Windows server even on Linux.
    p=PureWindowsPath(value)
    require(p.is_absolute() and '..' not in p.parts,'absolute Windows path required: '+value)
    return p

def compile_config(template, spec):
    require(set(spec['source_directories'])==ROLES,'four source directories required')
    require(set(spec['receipts'])==RECEIPTS,'three original receipt roles required')
    config=copy.deepcopy(template)
    roots={k:norm(v) for k,v in spec['source_directories'].items()}
    output=norm(spec['output_directory']);report=norm(spec['report_directory'])
    for a in (output,report):
        for b in roots.values():require(a!=b and a not in b.parents and b not in a.parents,'source/output overlap')
    require(output!=report and output not in report.parents and report not in output.parents,'output/report overlap')
    config['source_directories']=spec['source_directories'].copy()
    for role,record in spec['receipts'].items():
        require(set(record)=={'file','sha256'},'receipt path and SHA256 required: '+role)
        norm(record['file'])
        h=record['sha256']
        require(len(h)==64 and all(c in '0123456789abcdef' for c in h),'invalid SHA256: '+role)
        frozen=template['receipts'][role].get('sha256')
        if frozen:require(h==frozen,'frozen receipt mismatch: '+role)
    config['receipts']=copy.deepcopy(spec['receipts'])
    config['output_directory']=spec['output_directory'];config['report_directory']=spec['report_directory']
    return config

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--template',type=Path,required=True)
    p.add_argument('--spec',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True)
    a=p.parse_args()
    def load(f):return json.loads(f.read_text('utf-8-sig'))
    cfg=compile_config(load(a.template),load(a.spec))
    with a.out.open('x',encoding='utf-8') as f:json.dump(cfg,f,indent=2);f.write('\n')
    print('CONFIGURATION_ONLY; no receipt or HRU file validation performed')

if __name__=='__main__':main()
