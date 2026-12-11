"""Build runtime-only source ZIPs and checksum manifests from explicit allowlists."""
import argparse
import hashlib
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from reminder_catalog import load_catalog


def exe_asset_files(root=ROOT):
    """Non-Python docs, config, icons, and audio placed beside the frozen EXE."""
    fixed = [
        'README.md', 'LICENSE', 'ASSETS.md', 'SECURITY.md', 'docs/reminder-controls.md',
        'skills.json',
        'yysls_export/frame_debuff.png', 'yysls_export/debuff_shihunluopo.png',
        'yysls_export/dizi.png',
    ]
    fixed += [f'assets/audio/{kind}_{preset}.wav'
              for kind in ('loss', 'dizi') for preset in ('baidu', 'electronic')]
    files = sorted(set(fixed + [s.icon for s in load_catalog(root)]))
    for name in files:
        path = (root/name).resolve()
        if root.resolve() not in path.parents or not path.is_file():
            raise ValueError('Missing or external release file: '+name)
    return files


def release_files(root=ROOT):
    code_and_launcher = [
        'requirements.txt', 'start-windows.bat',
        'buff_reminder_v2_dizi_hotkey.py', 'reminder_assets.py',
        'reminder_capture.py', 'reminder_presentation.py', 'reminder_timing.py',
        'reminder_catalog.py', 'reminder_catalog_ui.py',
        'reminder_tingting.py', 'reminder_tingting_vision.py',
    ]
    files = sorted(set(exe_asset_files(root) + code_and_launcher))
    for name in files:
        path = (root/name).resolve()
        if root.resolve() not in path.parents or not path.is_file():
            raise ValueError('Missing or external release file: '+name)
    return files


def build(root=ROOT, output=None):
    output = Path(output) if output is not None else root/'dist/yysls-overlay.zip'
    files = release_files(root)
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as archive:
        for name in files:
            archive.write(root/name, 'yysls-overlay/'+name)
    return output


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b''):
            digest.update(chunk)
    return digest.hexdigest()


def write_checksums(paths, output: Path) -> Path:
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    lines = [f'{sha256_file(Path(p))}  {Path(p).name}' for p in paths]
    output.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return output


def main():
    parser = argparse.ArgumentParser(description='Build yysls-overlay source release ZIP.')
    parser.add_argument('--output', type=Path, default=None, help='Output ZIP path')
    args = parser.parse_args()
    print(build(ROOT, args.output))


if __name__ == '__main__':
    main()
