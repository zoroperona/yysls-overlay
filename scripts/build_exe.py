"""Build a Windows --onedir PyInstaller executable bundle and ZIP archive."""
import argparse
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.build_release import exe_asset_files


def stage_exe_assets(root: Path, bundle_dir: Path) -> list[str]:
    """Copy allowlisted editable config, docs, icons, and audio beside the EXE."""
    root = Path(root)
    bundle_dir = Path(bundle_dir)
    if not bundle_dir.is_dir():
        raise ValueError(f'Missing bundle directory: {bundle_dir}')
    copied = []
    for rel in exe_asset_files(root):
        dest = bundle_dir / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(root / rel, dest)
        copied.append(rel)
    return copied


def package_exe_dir(bundle_dir: Path, output: Path, arc_prefix: str = 'yysls-overlay') -> Path:
    bundle_dir = Path(bundle_dir)
    output = Path(output)
    exe_path = bundle_dir / 'yysls-overlay.exe'
    if not exe_path.is_file():
        raise ValueError(f'Missing executable in bundle: {exe_path}')
    for required in ('LICENSE', 'skills.json', 'ASSETS.md', 'SECURITY.md'):
        if not (bundle_dir / required).is_file():
            raise ValueError(f'Missing required file in EXE bundle: {required}')
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as archive:
        for item in sorted(bundle_dir.rglob('*')):
            if item.is_file():
                rel = item.relative_to(bundle_dir).as_posix()
                archive.write(item, f'{arc_prefix}/{rel}')
    return output


def build_exe(root: Path = ROOT, output: Path | None = None) -> Path:
    root = Path(root)
    output = Path(output) if output is not None else root / 'dist/yysls-overlay-win64-exe.zip'
    with tempfile.TemporaryDirectory(prefix='yysls-pyinstaller-') as tmp:
        stage = Path(tmp)
        dist_dir = stage / 'dist'
        work_dir = stage / 'work'
        spec_dir = stage / 'spec'
        cmd = [
            sys.executable, '-m', 'PyInstaller',
            '--onedir',
            '--windowed',
            '--noconfirm',
            '--clean',
            '--name', 'yysls-overlay',
            '--distpath', str(dist_dir),
            '--workpath', str(work_dir),
            '--specpath', str(spec_dir),
            '--exclude-module', 'matplotlib',
            '--exclude-module', 'scipy',
            '--exclude-module', 'pytest',
            '--exclude-module', 'IPython',
            str(root / 'buff_reminder_v2_dizi_hotkey.py'),
        ]
        subprocess.run(cmd, cwd=root, check=True)
        bundle_dir = dist_dir / 'yysls-overlay'
        stage_exe_assets(root, bundle_dir)
        return package_exe_dir(bundle_dir, output)


def main():
    parser = argparse.ArgumentParser(description='Build Windows --onedir EXE ZIP via PyInstaller.')
    parser.add_argument('--output', type=Path, default=None, help='Output EXE ZIP path')
    args = parser.parse_args()
    print(build_exe(ROOT, args.output))


if __name__ == '__main__':
    main()
