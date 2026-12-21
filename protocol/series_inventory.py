"""Inventory explicitly declared daily, decade-end or 14/28 series, read-only.

Records names, dates, locations and file sizes. No IDF payload/semantic validation.
"""
import argparse
import calendar
import csv
import datetime as dt
import json
import re
from collections import defaultdict
from pathlib import Path, PurePosixPath


def date_labels(start, end, frequency):
    a,b=dt.date.fromisoformat(start),dt.date.fromisoformat(end)
    if a>b or frequency not in ('daily','decade','14_28'):
        raise ValueError('invalid series calendar')
    for day in range((b-a).days+1):
        d=a+dt.timedelta(days=day)
        if (frequency=='daily' or
            frequency=='decade' and d.day in (10,20,calendar.monthrange(d.year,d.month)[1]) or
            frequency=='14_28' and d.day in (14,28)):
            yield d.strftime('%Y%m%d')


def inventory(root, registry):
    summaries, rows, directory_cache = [], [], {}
    series=registry['series']
    if not series or len({r['id'] for r in series})!=len(series):
        raise ValueError('missing or duplicate series IDs')
    for role in series:
        expected=set(date_labels(role['start'],role['end'],role['frequency']))
        if not expected:raise ValueError('empty calendar: '+role['id'])
        matches=defaultdict(set)
        if not role['patterns']:raise ValueError('missing pattern')
        for s in role['patterns']:
            p=PurePosixPath(s)
            if p.is_absolute() or '..' in p.parts or '\\' in s or ':' in s or '{date}' in str(p.parent) or p.name.count('{date}')!=1:
                raise ValueError('invalid relative pattern: '+s)
            regex=re.compile(re.escape(p.name).replace(re.escape('{date}'),r'(?P<date>[0-9]{8})'),re.I)
            folder=root/p.parent
            if folder not in directory_cache:
                directory_cache[folder]=sorted((a for a in folder.iterdir() if a.is_file()),key=lambda x:x.name) if folder.is_dir() else []
            for item in directory_cache[folder]:
                m=regex.fullmatch(item.name)
                if m:matches[m['date']].add(item)
        missing=[];duplicate=[];empty=[];good=0
        for date in sorted(expected):
            files=sorted(matches.get(date,[]))
            if not files: missing.append(date)
            if len(files)>1:duplicate.append(date)
            for path in files:
                size=path.stat().st_size
                if size==0:empty.append(date)
                rows.append(dict(series=role['id'],date=date,path=path.relative_to(root).as_posix(),size_bytes=size))
            good+=len(files)==1 and files[0].stat().st_size>0
        outside=sorted(set(matches)-expected)
        summaries.append(dict(id=role['id'],frequency=role['frequency'],expected=len(expected),unique_nonempty=int(good),missing=missing,duplicate=duplicate,empty=sorted(set(empty)),other_date_labels=outside,source=role.get('source','')))
    return dict(status='INVENTORY_ONLY',production_approved=False,source_root=str(root),
                complete=all(s['unique_nonempty']==s['expected'] for s in summaries),series=summaries),rows


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root',type=Path,required=True,help='root before relative paths in registry')
    p.add_argument('--registry',type=Path,default=Path(__file__).with_name('series_reference.json'))
    p.add_argument('--out',type=Path,required=True)
    a=p.parse_args()
    summary,rows=inventory(a.root,json.loads(a.registry.read_text(encoding='utf-8')))
    a.out.mkdir(parents=True,exist_ok=False)
    (a.out/'coverage.json').write_text(json.dumps(summary,indent=2)+'\n')
    with (a.out/'files.csv').open('w',newline='',encoding='utf-8') as f:
        writer=csv.DictWriter(f,fieldnames=['series','date','path','size_bytes'])
        writer.writeheader();writer.writerows(rows)
    print(summary['status'],len(summary['series']),summary['complete'])
    if not summary['complete']:raise SystemExit(2)

if __name__=='__main__':main()
