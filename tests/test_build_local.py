import importlib.util
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location('build_local', Path(__file__).resolve().parents[1] / 'build-local.py')
local = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(local)


class LocalBuildTests(unittest.TestCase):
    def test_snapshot_detects_edits_deletions_untracked_and_modes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / 'repo'
            root.mkdir()
            subprocess.run(['git', 'init', '-q', str(root)], check=True)
            (root / '.gitignore').write_text('ignored\n')
            (root / 'tracked').write_text('original')
            subprocess.run(['git', '-C', str(root), 'add', '.'], check=True)

            def fingerprint(number):
                dest = Path(temp) / str(number)
                local.snapshot(root, dest)
                return local.digest_tree(dest)

            first = fingerprint(1)
            os.utime(root / 'tracked', None)
            (root / 'ignored').write_text('build output')
            self.assertEqual(first, fingerprint(2))
            (root / 'tracked').write_text('edited')
            edited = fingerprint(3)
            self.assertNotEqual(first, edited)
            (root / 'tracked').chmod(0o755)
            executable = fingerprint(4)
            self.assertNotEqual(edited, executable)
            (root / 'new').write_text('new file')
            added = fingerprint(5)
            self.assertNotEqual(executable, added)
            (root / 'tracked').unlink()
            self.assertNotEqual(added, fingerprint(6))

    def test_missing_submodule_fails(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(ValueError, 'not initialized'):
                local.snapshot(Path(temp), Path(temp) / 'snapshot')

    def test_matching_label_skips_build_and_failed_build_is_not_cached(self):
        def prepare(here, repository, context):
            (context / 'Containerfile').write_text('FROM scratch\n')
            return {'ecmc': 'v11.2.3_RC1', 'ecmccfg': 'v11.2.3_RC1'}

        with patch.object(local, 'prepare', side_effect=prepare), patch('sys.argv', ['build-local.py', '--image', 'test']), patch.object(local.subprocess, 'run') as run:
            run.return_value = subprocess.CompletedProcess([], 1, '', '')
            local.main()
            build = run.call_args_list[-1].args[0]
            self.assertIn('ECMC_VERSION=v11.2.3_RC1', build)
            self.assertIn('ECMCCFG_VERSION=v11.2.3_RC1', build)
            label = build[build.index('--label') + 1].split('=', 1)[1]
            run.reset_mock()
            run.return_value = subprocess.CompletedProcess([], 0, label + '\n', '')
            local.main()
            self.assertEqual(run.call_count, 1)
            run.reset_mock()
            run.side_effect = [subprocess.CompletedProcess([], 1, '', ''), subprocess.CalledProcessError(7, 'podman')]
            with self.assertRaises(subprocess.CalledProcessError):
                local.main()

    def test_source_version_branch_and_detached(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            subprocess.run(['git', 'init', '-q', str(root)], check=True)
            def run(*args):
                subprocess.run(['git', '-C', str(root), *args], check=True,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            run('-c', 'user.name=Test', '-c', 'user.email=test@example.org',
                'commit', '--allow-empty', '-m', 'initial')
            run('checkout', '-b', 'v11.2.3_RC1')
            self.assertEqual(local.source_version(root), 'v11.2.3_RC1')
            run('checkout', '--detach')
            self.assertEqual(local.source_version(root), 'v11.2.3_RC1')
            run('branch', '-D', 'v11.2.3_RC1')
            self.assertTrue(local.source_version(root).startswith('0.0.0_git'))
            run('tag', 'v11.2.3')
            self.assertEqual(local.source_version(root), 'v11.2.3')
