#!/usr/bin/env python3
"""Snapshot sibling Git worktrees and reuse a content-labelled simulation image."""
import argparse
import hashlib
import io
import tarfile
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys
import tempfile

MODULES = {'ecmc': '/opt/ECMC_makefile/ecmc',
           'ecmccomp': '/opt/ecmccomp', 'ecmccfg': '/opt/ecmccfg'}
LABEL = 'org.ecmc.local-sources'


def git(root, *args):
    return subprocess.check_output(['git', '-C', str(root), *args])


def snapshot(root, destination):
    if not (root / '.git').exists():
        raise ValueError(f'Submodule not initialized: {root}. Run git submodule update --init --recursive.')
    destination.mkdir(parents=True, exist_ok=True)
    entries = git(root, 'ls-files', '--stage', '-z').split(b'\0')
    submodules = set()
    files = set()
    for entry in filter(None, entries):
        info, name = entry.split(b'\t', 1)
        mode, _, stage = info.split()
        if stage != b'0':
            raise ValueError(f'Unresolved merge in {root}')
        name = os.fsdecode(name)
        if mode == b'160000':
            submodules.add(name)
        else:
            files.add(name)
    files.update(os.fsdecode(p) for p in git(root, 'ls-files', '--others', '--exclude-standard', '-z').split(b'\0') if p)
    for name in sorted(files):
        source, target = root / name, destination / name
        if not source.exists() and not source.is_symlink():
            continue  # Include tracked deletions in the snapshot.
        target.parent.mkdir(parents=True, exist_ok=True)
        if source.is_symlink():
            target.symlink_to(os.readlink(source))
        else:
            shutil.copyfile(source, target)
            target.chmod(0o755 if source.stat().st_mode & 0o111 else 0o644)
            os.utime(target, (0, 0))
    for name in sorted(submodules):
        snapshot(root / name, destination / name)


def archive_snapshot(root, archive, prefix=''):
    """Preserve Git paths even on case-insensitive host filesystems."""
    if not (root / '.git').exists():
        raise ValueError(f'Submodule not initialized: {root}')
    entries = {}
    for entry in filter(None, git(root, 'ls-files', '--stage', '-z').split(b'\0')):
        info, name = entry.split(b'\t', 1)
        mode, blob, stage = info.split()
        if stage != b'0':
            raise ValueError(f'Unresolved merge in {root}')
        entries[os.fsdecode(name)] = (mode, blob)
    for name in filter(None, git(root, 'ls-files', '--others', '--exclude-standard', '-z').split(b'\0')):
        entries[os.fsdecode(name)] = (None, None)
    for name, (mode, blob) in sorted(entries.items()):
        source = root / name
        if mode == b'160000':
            archive_snapshot(source, archive, prefix + name + '/')
            continue
        if not source.exists() and not source.is_symlink():
            continue
        # An existing case-folded alias is not the indexed file. Preserve the
        # actual worktree spelling/edits and recover the other path from Git.
        current = root
        exact = True
        for part in Path(name).parts:
            if part not in os.listdir(current):
                exact = False
                break
            current = current / part
        info = tarfile.TarInfo(prefix + name)
        if not exact and blob is not None:
            data = git(root, 'cat-file', 'blob', blob.decode())
            symlink = mode == b'120000'
            executable = mode == b'100755'
        else:
            symlink = source.is_symlink()
            data = os.fsencode(os.readlink(source)) if symlink else source.read_bytes()
            executable = bool(source.lstat().st_mode & 0o111)
        info.mode = 0o755 if executable else 0o644
        if symlink:
            info.type = tarfile.SYMTYPE
            info.linkname = os.fsdecode(data)
            archive.addfile(info)
        else:
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))


def digest_tree(root):
    digest = hashlib.sha256()
    for path in sorted(root.rglob('*')):
        if path.is_dir() and not path.is_symlink():
            continue
        data = os.fsencode(os.readlink(path)) if path.is_symlink() else path.read_bytes()
        for part in (os.fsencode(path.relative_to(root)), str(path.lstat().st_mode).encode(), data):
            digest.update(len(part).to_bytes(8, 'big'))
            digest.update(part)
    return digest.hexdigest()


def prepare(here, repository, context):
    shutil.copytree(here / 'container', context / 'container', ignore=shutil.ignore_patterns('__pycache__'))
    shutil.copyfile(here / 'prepare-startup.py', context / 'prepare-startup.py')
    recipe = (here / 'Containerfile').read_text()
    for module, target in MODULES.items():
        root = repository / module
        (context / 'sources').mkdir(exist_ok=True)
        source_archive = context / 'sources' / f'{module}.tar'
        with tarfile.open(source_archive, 'w') as archive:
            archive_snapshot(root, archive)
        revision = git(root, 'rev-parse', 'HEAD').decode().strip()
        fingerprint = hashlib.sha256(source_archive.read_bytes()).hexdigest()
        metadata = f'{target} local {revision} contents={fingerprint}\n'
        (context / 'sources' / f'{module}.txt').write_text(metadata)
        pattern = rf'RUN echo "{module.upper()} refresh: .*?\n    && checkout-source .*? {re.escape(target)}\n'
        replacement = (f'RUN rm -rf {target}\n'
                       f'ADD sources/{module}.tar {target}/\n'
                       f'COPY sources/{module}.txt /tmp/{module}-source.txt\n'
                       f'RUN cat /tmp/{module}-source.txt >> /opt/source-revisions.txt\n')
        recipe, count = re.subn(pattern, replacement, recipe)
        if count != 1:
            raise ValueError(f'Cannot locate {module} checkout in Containerfile')
    (context / 'Containerfile').write_text(recipe)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--image', required=True)
    parser.add_argument('--dry-run', action='store_true')
    for module in MODULES:
        parser.add_argument(f'--{module}-version')
    args = parser.parse_args()
    here = Path(__file__).resolve().parent
    with tempfile.TemporaryDirectory(prefix='ecmc-local-') as temp:
        context = Path(temp)
        prepare(here, here.parent, context)
        versions = [f'{m.upper()}_VERSION={getattr(args, m + "_version")}'
                    for m in MODULES if getattr(args, m + '_version')]
        if any(not re.fullmatch(r'[a-zA-Z0-9_.+\-]+', v.split('=', 1)[1]) for v in versions):
            raise ValueError('Invalid module version name')
        fingerprint = hashlib.sha256((digest_tree(context) + repr(versions)).encode()).hexdigest()
        cmd = ['podman', 'build', '--layers', '--format', 'docker', '-t', args.image,
               '--label', f'{LABEL}={fingerprint}']
        for version in versions:
            cmd += ['--build-arg', version]
        cmd += [str(context)]
        if args.dry_run:
            print(shlex.join(cmd))
            print('Local source snapshot; temporary context is created again on execution.', file=sys.stderr)
            return
        previous = subprocess.run(['podman', 'image', 'inspect', '--format',
                                   '{{ index .Config.Labels "' + LABEL + '" }}', args.image],
                                  text=True, capture_output=True)
        if previous.returncode == 0 and previous.stdout.strip() == fingerprint:
            print(f'Local sources unchanged; reusing {args.image}', flush=True)
            return
        print(f'Building {args.image} from local submodules (cached layers enabled)', flush=True)
        subprocess.run(cmd, check=True)


if __name__ == '__main__':
    try:
        main()
    except (ValueError, subprocess.CalledProcessError, OSError) as error:
        raise SystemExit(str(error))
