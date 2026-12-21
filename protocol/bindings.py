"""Generate explicit producer arguments from a single run profile.

This binds only documented arguments. Producer-internal fixed periods, masks
and manifest gates still apply. It does not execute or approve commands.
"""
import argparse
import datetime
import json
from pathlib import Path


def build(profile, stage):
    root = Path(profile['runs_root'])
    results = root / profile['results_subdir']
    output = Path(profile['output_root'])
    python = profile['python']
    start, end = [datetime.date.fromisoformat(profile[k]) for k in ('start','end')]
    first, last = profile['climate_years']
    if not start.year <= first <= last <= end.year:
        raise ValueError('climate years outside run')
    if not (start <= datetime.date(first,1,1) <= datetime.date(last,12,31) <= end):
        raise ValueError('climate years incomplete')
    area = root / profile['area_relative']
    target = output / stage
    if stage == 'msw':
        args = [python,'build_svat_base.py','--root',str(results / 'metaswap'),
                '--area',str(area),'--lhm-workspace',str(root),
                '--out',str(target),'--from-year',str(first),'--to-year',str(last)]
        return dict(check=args+['--check-only'], command=args,
                    expected_output=str(target),
                    caveat='Internal RIV support in this producer is bound to 1991-2020; verify for new periods.')
    if stage == 'dra':
        args = [python,'-u','-m','tools.server.produce_dra_from_nhi','--output',str(target),
                '--start',start.isoformat(),'--end',end.isoformat(),
                '--expected-hrus',str(profile['expected_hrus'])]
        return dict(command=args, expected_output=str(target),
                    caveat='Sources and HRU/boden catalogues remain package-bound; output also must match assembly.')
    if stage == 'integrated':
        args = [python,'-u','run.py','--base',str(root),'--out',str(target),
                '--area',str(area),'--mask',profile['ibound_path'],'--data',profile['membership_dir']]
        return dict(command=args, expected_output=str(target),
                    caveat='Fixed calendar, WEL manifest, predecessor hashes and package-bound source identity remain.')
    raise ValueError('No verified argument adapter: '+stage)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',type=Path,required=True)
    parser.add_argument('--stage',choices=['msw','dra','integrated'],required=True)
    args = parser.parse_args()
    print(json.dumps(build(json.loads(args.config.read_text('utf-8')), args.stage),
                     ensure_ascii=False,indent=2))


if __name__ == '__main__':
    main()
