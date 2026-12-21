"""Read-only LWKM archive and release checks. No process or model launch."""
import argparse
import datetime as dt
import hashlib
import json
import zipfile
from pathlib import Path


def require(ok, message):
    if not ok:
        raise ValueError(str(message))


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def archives(root, manifest):
    result = {}
    for key, record in manifest.items():
        name = record['archive']
        hits = [root / folder / name for folder in ('03_Frank', '04_Balans')
                if (root / folder / name).is_file()]
        require(len(hits) == 1, name)
        require(digest(hits[0]) == record['sha256'], name)
        with zipfile.ZipFile(hits[0]) as z:
            prefix = '' if record.get('overlay_on') else key + '/'
            for item in record['files']:
                member = prefix + item['path']
                require(hashlib.sha256(z.read(member)).hexdigest() == item['sha256'], member)
        result[key] = len(record['files'])
    return result


def inspect(root, cfg):
    start, end = [dt.date.fromisoformat(cfg[k]) for k in ('start', 'end')]
    require(start <= end, 'periode')
    for key in ('periods', 'static', 'daily'):
        require(cfg[key] and len(set(cfg[key])) == len(cfg[key]), key)
    report = dict(release=cfg['release'], production_approved=False,
                  static={}, daily={}, review_required=cfg['review_required'])
    ok = True
    for name in cfg['static']:
        hashes = {}
        for folder in cfg['periods']:
            source = root / folder / 'metaswap' / name
            hashes[folder] = digest(source) if source.is_file() and source.stat().st_size else None
        report['static'][name] = hashes
        ok &= None not in hashes.values() and len(set(hashes.values())) == 1
    for key, pattern in cfg['daily'].items():
        require('{date}' in pattern, key)
        missing = []
        days = (end - start).days + 1
        for offset in range(days):
            date = (start + dt.timedelta(days=offset)).strftime('%Y%m%d')
            source = root / pattern.format(date=date)
            if not source.is_file() or source.stat().st_size == 0:
                missing.append(date)
        report['daily'][key] = dict(expected=days, missing_or_empty=missing)
        ok &= not missing
    report['declared_checks_passed'] = ok
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--kit', type=Path)
    parser.add_argument('--root', type=Path)
    parser.add_argument('--config', type=Path, default=Path(__file__).with_name('run.json'))
    args = parser.parse_args()
    if not args.kit and not args.root:
        parser.error('specify --kit or --root')
    output = {}
    if args.kit:
        file = args.kit / '04_Balans/packages.json'
        output['verified_files'] = archives(args.kit, json.loads(file.read_text('utf-8')))
    if args.root:
        output.update(inspect(args.root, json.loads(args.config.read_text('utf-8'))))
    print(json.dumps(output, indent=2))
    if not output.get('declared_checks_passed', True):
        raise SystemExit(2)
