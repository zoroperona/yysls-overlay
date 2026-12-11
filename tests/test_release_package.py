from pathlib import Path
import shutil
import tempfile
import unittest
import zipfile

from reminder_catalog import load_catalog
from scripts.build_exe import package_exe_dir, stage_exe_assets
from scripts.build_release import build, exe_asset_files, release_files, sha256_file, write_checksums


ROOT = Path(__file__).resolve().parents[1]


class ReleasePackageTest(unittest.TestCase):
    def test_archive_is_complete_and_does_not_recurse_into_local_materials(self):
        with tempfile.TemporaryDirectory() as temp:
            # Only copy the allowlisted inputs, then add unrelated local files.
            root = Path(temp)/'project'
            root.mkdir()
            for name in release_files(ROOT):
                dest = root/name
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT/name, dest)
            for name in ('assets/icons/private-original.png', 'assets/audio/personal.wav',
                         'config.json', 'screenshots/account.png', '.env', 'private.key'):
                dest = root/name
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text('must not ship', encoding='utf-8')
            package = build(root)
            with zipfile.ZipFile(package) as archive:
                names = {n.removeprefix('yysls-overlay/') for n in archive.namelist()}
                self.assertEqual(names, set(release_files(root)))
                self.assertIn('LICENSE', names)
                self.assertIn('SECURITY.md', names)
                self.assertIn('reminder_tingting.py', names)
                self.assertIn('reminder_tingting_vision.py', names)
                self.assertTrue({s.icon for s in load_catalog(root)} <= names)
                self.assertFalse(any('private' in n or 'personal' in n or 'screenshots' in n for n in names))
                self.assertNotIn('config.json', names)
                self.assertNotIn('.env', names)

    def test_exe_staging_packaging_and_checksums(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            bundle = base / 'yysls-overlay'
            (bundle / '_internal').mkdir(parents=True)
            (bundle / 'yysls-overlay.exe').write_bytes(b'MZfake')
            (bundle / '_internal' / 'python312.dll').write_bytes(b'dll')

            copied = stage_exe_assets(ROOT, bundle)
            self.assertEqual(set(copied), set(exe_asset_files(ROOT)))
            self.assertFalse(any(name.endswith('.py') for name in copied))

            out_zip = base / 'dist' / 'yysls-overlay-win64-exe.zip'
            package_exe_dir(bundle, out_zip)
            with zipfile.ZipFile(out_zip) as archive:
                names = {n.removeprefix('yysls-overlay/') for n in archive.namelist()}
                self.assertIn('yysls-overlay.exe', names)
                self.assertIn('_internal/python312.dll', names)
                self.assertIn('LICENSE', names)
                self.assertIn('SECURITY.md', names)
                self.assertIn('skills.json', names)
                self.assertTrue({s.icon for s in load_catalog(ROOT)} <= names)

            sums_path = write_checksums([out_zip], base / 'dist' / 'SHA256SUMS.txt')
            content = sums_path.read_text(encoding='utf-8').strip()
            self.assertEqual(content, f'{sha256_file(out_zip)}  yysls-overlay-win64-exe.zip')


if __name__ == '__main__':
    unittest.main()
