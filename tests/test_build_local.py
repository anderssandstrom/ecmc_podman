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

        with patch.object(local, 'prepare', side_effect=prepare), patch('sys.argv', ['build-local.py', '--image', 'test']), patch.object(local.subprocess, 'run') as run:
            run.return_value = subprocess.CompletedProcess([], 1, '', '')
            local.main()
            build = run.call_args_list[-1].args[0]
            label = build[build.index('--label') + 1].split('=', 1)[1]
            run.reset_mock()
            run.return_value = subprocess.CompletedProcess([], 0, label + '\n', '')
            local.main()
            self.assertEqual(run.call_count, 1)
            run.reset_mock()
            run.side_effect = [subprocess.CompletedProcess([], 1, '', ''), subprocess.CalledProcessError(7, 'podman')]
            with self.assertRaises(subprocess.CalledProcessError):
                local.main()
