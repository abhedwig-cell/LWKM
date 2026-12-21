"""One entry point for planning, checking and preparing an LWKM release."""
import argparse
import json
import tempfile
from pathlib import Path
from bindings import build
from pathbound import SCRIPTS, binding as path_binding, make_variant
from preflight import inspect
from series_inventory import inventory
from workflow import make_plan, prepare, require, verify_packages


def compile_release(registry, profile, targets, kit, scan=False, series_registry=None, path_bound=False):
    plan = make_plan(registry, targets)
    plan['requested_release'] = profile['release']
    plan['profile'] = profile
    plan['same_release_label'] = profile['release'] == registry['baseline']
    plan['archive_count'] = len(verify_packages(kit, plan['stages']))
    plan['bindings'] = {s['id']: build(profile, s['id']) for s in plan['stages']
                        if s['id'] in ('msw','mf','dra','integrated','qdr02','qdr03')}
    if path_bound:
        plan['bindings'].update({s['id']:path_binding(s['id'],profile) for s in plan['stages'] if s['id'] in SCRIPTS})
    plan['path_bound_variants'] = path_bound
    plan['source_check'] = inspect(Path(profile['runs_root']), profile) if scan else 'NOT_RUN'
    plan['source_series_check'] = (inventory(Path(profile['runs_root']) / profile['results_subdir'], series_registry)[0]
                                   if series_registry is not None else 'NOT_RUN')
    included = {s['id'] for s in plan['stages']}
    gaps = {
        'qdr04':'production_v04.py uses fixed Integrated, QDR v02p02 and QDR v03 directories, not the profile output directories.',
        'final':'Final producer uses fixed Integrated and QDR v04 directories.',
        'audit':'Audit producer uses its original fixed paths.',
        'export':'Export producer uses its original fixed paths.',
        'assemblage':'Bind BBC, DRA, SWP and MET outputs to the assembly configuration explicitly.'
    }
    if path_bound:
        for stage in SCRIPTS:
            gaps[stage]='Explicit path binding available; original frozen reference evidence still required. New identity requires qualification, not automatic rebinding.'
    plan['handoff_issues'] = {k:v for k,v in gaps.items() if k in included}
    plan['status'] = 'RELEASE_PLAN_ONLY'
    return plan


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',type=Path,required=True)
    parser.add_argument('--target',action='append',required=True)
    parser.add_argument('--kit',type=Path,default=Path(__file__).resolve().parents[1])
    parser.add_argument('--out',type=Path)
    parser.add_argument('--scan-sources',action='store_true')
    parser.add_argument('--series-registry',type=Path)
    parser.add_argument('--path-bound',action='store_true',help='prepare separate candidate path-only variants, preserve frozen gates')
    args=parser.parse_args()
    registry=json.loads(Path(__file__).with_name('keten.json').read_text('utf-8'))
    profile=json.loads(args.config.read_text('utf-8'))
    plan=compile_release(registry,profile,args.target,args.kit,args.scan_sources,
                         json.loads(args.series_registry.read_text('utf-8')) if args.series_registry else None,args.path_bound)
    if args.out:
        require(not args.out.exists(),'output already exists')
        args.out.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=args.out.parent) as tmp:
            work=Path(tmp)/'prepared'
            prepare(args.kit,registry,args.target,work)
            if args.path_bound:
                plan['variant_manifest']=[make_variant(args.kit,registry,s['id'],work/'path_bound'/s['id'])
                                          for s in plan['stages'] if s['id'] in SCRIPTS]
            with (work/'release_plan.json').open('x',encoding='utf-8') as f:
                json.dump(plan,f,ensure_ascii=False,indent=2)
                f.write('\n')
            require(not args.out.exists(),'output already exists')
            work.rename(args.out)
        plan['prepared_at']=str(args.out)
    print(json.dumps(plan,ensure_ascii=False,indent=2))
    if args.scan_sources and not plan['source_check']['declared_checks_passed']:
        raise SystemExit(2)
    if args.series_registry and not plan['source_series_check']['complete']:
        raise SystemExit(2)


if __name__ == '__main__':
    main()
