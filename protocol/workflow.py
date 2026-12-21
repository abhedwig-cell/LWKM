"""Plan and prepare the LWKM package graph without running hydrological producers."""
import argparse
import hashlib
import json
import shutil
import stat
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

from preflight import digest


def require(ok, message):
    if not ok:
        raise ValueError(str(message))


def ordered(registry, targets):
    stages = registry['stages']
    by = {s['id']: s for s in stages}
    require(len(by) == len(stages), 'duplicate stage')
    result, active, done = [], set(), set()

    def visit(key):
        require(key in by, 'unknown stage: ' + key)
        require(key not in active, 'dependency cycle: ' + key)
        if key in done:
            return
        active.add(key)
        for dep in by[key]['depends_on']:
            visit(dep)
        active.remove(key)
        done.add(key)
        result.append(by[key])

    for key in targets:
        visit(key)
    return result


def safe_member(info):
    n = info.filename
    path = PurePosixPath(n)
    require(not path.is_absolute() and '\\' not in n and ':' not in n
            and '..' not in path.parts and path.parts, 'unsafe member: ' + n)
    require(not stat.S_ISLNK(info.external_attr >> 16), 'symlink: ' + n)
    return path


def verify_packages(kit, stages):
    packages = {}
    for stage in stages:
        for record in stage['packages']:
            p = PurePosixPath(record['path'])
            require(not p.is_absolute() and '..' not in p.parts, str(p))
            a = kit / p
            require(a.is_file(), 'missing archive: ' + str(p))
            require(digest(a) == record['sha256'], 'archive changed: ' + str(p))
            if p.stem in packages:
                require(packages[p.stem] == a, 'ambiguous package: ' + p.stem)
            packages[p.stem] = a
        if stage['packages']:
            with zipfile.ZipFile(kit / stage['packages'][0]['path']) as z:
                for command in stage['commands']:
                    if command.endswith('.cmd'):
                        matches = [n for n in z.namelist()
                                   if PurePosixPath(n).name == command]
                        require(len(matches) == 1, 'ambiguous/missing starter: ' + command)
    return packages


def extract_checked(archive, target):
    target.mkdir()
    with zipfile.ZipFile(archive) as z:
        seen = set()
        for info in z.infolist():
            member = safe_member(info)
            # Windows paths are case-insensitive.
            key = member.as_posix().casefold()
            require(key not in seen, 'duplicate member: ' + key)
            seen.add(key)
            dst = target / member
            if info.is_dir():
                dst.mkdir(parents=True, exist_ok=True)
            else:
                dst.parent.mkdir(parents=True, exist_ok=True)
                with z.open(info) as source, dst.open('xb') as out:
                    shutil.copyfileobj(source, out)


def prepare(kit, registry, targets, output):
    stages = ordered(registry, targets)
    packages = verify_packages(kit, stages)
    require(not output.exists(), 'output already exists: ' + str(output))
    output.parent.mkdir(parents=True, exist_ok=True)
    # Work in a sibling temporary directory so a failed extraction is not
    # published as a prepared distribution.
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        work = Path(tmp) / 'distribution'
        work.mkdir()
        for key, archive in packages.items():
            extract_checked(archive, work / key)
        manifest = json.loads((kit / '04_Balans/packages.json').read_text('utf-8'))
        # Apply the recorded overlay only to its base package; preserve the
        # patch archive as a separate, inspectable extraction.
        for patch, record in manifest.items():
            if not record.get('overlay_on'):
                continue
            patch_key = Path(record['archive']).stem
            if patch_key not in packages:
                continue
            base = record['overlay_on']
            require(base in packages, 'missing patch base')
            require(digest(packages[patch_key]) == record['sha256'], patch)
            for item in record['files']:
                rel = PurePosixPath(item['path'])
                require(not rel.is_absolute() and '..' not in rel.parts, str(rel))
                src = work / patch_key / rel
                dst = work / base / base / rel
                require(src.is_file() and dst.is_file(), str(rel))
                require(digest(src) == item['sha256'], str(src))
                # Protect base member as recorded, before applying patch.
                old = next((x for x in manifest[base]['files'] if x['path'] == item['path']), None)
                require(old is not None and digest(dst) == old['sha256'], str(dst))
                shutil.copyfile(src, dst)
        instructions = make_plan(registry, targets)
        instructions['prepared_packages'] = list(packages)
        instructions['starter_locations'] = {}
        for stage in stages:
            locations = []
            if stage['packages']:
                pkg = Path(stage['packages'][0]['path']).stem
                for command in stage['commands']:
                    if command.endswith('.cmd'):
                        matches = list((work / pkg).rglob(command))
                        require(len(matches) == 1, command)
                        locations.append(matches[0].relative_to(work).as_posix())
            instructions['starter_locations'][stage['id']] = locations
        instructions['status'] = 'PACKAGES_PREPARED_ONLY'
        (work/'plan.json').write_text(json.dumps(instructions, indent=2, ensure_ascii=False)+'\n', encoding='utf-8')
        require(not output.exists(), 'output already exists')
        work.rename(output)


def make_plan(registry, targets):
    return {'baseline':registry['baseline'], 'targets': targets,
            'production_approved':False, 'status':'PLAN_ONLY',
            'stages':ordered(registry, targets)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['plan','verify','prepare'])
    parser.add_argument('--kit', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--target', action='append', required=True)
    parser.add_argument('--out', type=Path)
    args = parser.parse_args()
    registry = json.loads((Path(__file__).with_name('keten.json')).read_text('utf-8'))
    plan = make_plan(registry, args.target)
    if args.action == 'verify':
        plan['archives_verified'] = list(verify_packages(args.kit, plan['stages']))
    elif args.action == 'prepare':
        require(args.out is not None, '--out required')
        prepare(args.kit, registry, args.target, args.out)
        plan['prepared_at'] = str(args.out)
    print(json.dumps(plan, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
