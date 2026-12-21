"""One entry point for planning, checking and preparing an LWKM release."""
import argparse
import json
from pathlib import Path
from bindings import build
from preflight import inspect
from workflow import make_plan, prepare, require, verify_packages


def compile_release(registry, profile, targets, kit, scan=False):
    plan = make_plan(registry, targets)
    plan['requested_release'] = profile['release']
    plan['profile'] = profile
    plan['same_release_label'] = profile['release'] == registry['baseline']
    plan['archive_count'] = len(verify_packages(kit, plan['stages']))
    plan['bindings'] = {s['id']: build(profile, s['id']) for s in plan['stages']
                        if s['id'] in ('msw','dra','integrated')}
    plan['source_check'] = inspect(Path(profile['runs_root']), profile) if scan else 'NOT_RUN'
    plan['status'] = 'RELEASE_PLAN_ONLY'
    return plan


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',type=Path,required=True)
    parser.add_argument('--target',action='append',required=True)
    parser.add_argument('--kit',type=Path,default=Path(__file__).resolve().parents[1])
    parser.add_argument('--out',type=Path)
    parser.add_argument('--scan-sources',action='store_true')
    args=parser.parse_args()
    registry=json.loads(Path(__file__).with_name('keten.json').read_text('utf-8'))
    profile=json.loads(args.config.read_text('utf-8'))
    plan=compile_release(registry,profile,args.target,args.kit,args.scan_sources)
    if args.out:
        prepare(args.kit,registry,args.target,args.out)
        with (args.out/'release_plan.json').open('x',encoding='utf-8') as f:
            json.dump(plan,f,ensure_ascii=False,indent=2)
            f.write('\n')
        plan['prepared_at']=str(args.out)
    print(json.dumps(plan,ensure_ascii=False,indent=2))
    if args.scan_sources and not plan['source_check']['declared_checks_passed']:
        raise SystemExit(2)


if __name__ == '__main__':
    main()
