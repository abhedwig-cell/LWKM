"""Reassemble the exact imported Windows packages from their registered inputs."""
import argparse
import hashlib
import json
from pathlib import Path
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parent


def digest(data):
    return hashlib.sha256(data).hexdigest()


def populate(stage, record, archives, build, *, overwrite=False):
    archive = archives / record['archive']
    if digest(archive.read_bytes()) != record['sha256']:
        raise ValueError(f'Unexpected package hash: {archive.name}')
    with zipfile.ZipFile(archive) as source:
        for item in record['files']:
            rel = item['path']
            member = rel if overwrite else f'{stage}/{rel}'
            recorded = source.read(member)
            data = (ROOT / stage / rel).read_bytes() if item.get('git') else recorded
            if digest(recorded) != item['sha256'] or data != recorded:
                raise ValueError(f'Byte mismatch: {stage}/{rel}')
            destination = build / rel
            destination.parent.mkdir(parents=True, exist_ok=True)
            with destination.open('wb' if overwrite else 'xb') as file:
                file.write(data)


def main():
    records = json.loads((ROOT / 'packages.json').read_text(encoding='utf-8'))
    stages = [name for name, record in records.items() if not record.get('overlay_on')]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archives', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('stages', nargs='*', choices=None, metavar='stage')
    args = parser.parse_args()
    chosen = args.stages or stages
    unknown = set(chosen) - set(stages)
    if unknown:
        parser.error(f'Unknown stages {sorted(unknown)}. Choose from {stages}.')
    args.out.mkdir(parents=True, exist_ok=True)
    for stage in dict.fromkeys(chosen):
        destination = args.out / stage
        if destination.exists():
            raise FileExistsError(destination)
        with tempfile.TemporaryDirectory(prefix='.prepare-', dir=args.out) as temp:
            build = Path(temp) / stage
            build.mkdir()
            populate(stage, records[stage], args.archives, build)
            for overlay, record in records.items():
                if record.get('overlay_on') == stage:
                    populate(overlay, record, args.archives, build, overwrite=True)
            build.rename(destination)
        print(destination)


if __name__ == '__main__':
    main()
