"""Build Windows x64 distribution without copying any user runtime directory."""
import argparse
import importlib.metadata
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def collect_licenses():
    destination = ROOT / 'build' / 'desktop-licenses'
    destination.mkdir(parents=True, exist_ok=True)
    inventory = []
    for distribution in importlib.metadata.distributions():
        name = distribution.metadata['Name']
        inventory.append({'name': name, 'version': distribution.version, 'source': 'Python'})
        for file in distribution.files or []:
            if any(word in str(file).lower() for word in ('license', 'copying', 'notice')) and '..' not in file.parts:
                source = Path(distribution.locate_file(file))
                if source.is_file():
                    target = destination / 'python' / name / file
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(source, target)
    python_license = Path(sys.base_prefix) / 'LICENSE.txt'
    if python_license.exists():
        shutil.copyfile(python_license, destination / 'Python-LICENSE.txt')
    for package in (ROOT / 'web' / 'node_modules').rglob('package.json'):
        # Package roots only; ignore example and fixture manifests.
        if package.parent.parent.name != 'node_modules' and not package.parent.parent.name.startswith('@'):
            continue
        meta = json.loads(package.read_text(encoding='utf-8'))
        name = meta.get('name', package.parent.name)
        inventory.append({'name': name, 'version': meta.get('version'), 'license': meta.get('license'), 'source': 'npm'})
        for source in package.parent.iterdir():
            if source.is_file() and source.name.lower().startswith(('license', 'licence', 'copying', 'notice')):
                target = destination / 'web' / name.replace('/', '__') / source.name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(source, target)
    (destination / 'inventory.json').write_text(json.dumps(inventory, indent=2, ensure_ascii=False), encoding='utf-8')


def run(*args, cwd=ROOT, env=None):
    subprocess.run([str(arg) for arg in args], cwd=cwd, env=env, check=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--skip-install', action='store_true', help='Use the already prepared build environments')
    parser.add_argument('--backend-only', action='store_true')
    parser.add_argument('--licenses-only', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.licenses_only:
        collect_licenses()
        return
    if sys.platform != 'win32':
        raise SystemExit('Please build Windows packages on Windows x64.')
    npm = shutil.which('npm.cmd') or shutil.which('npm')
    if not npm:
        raise SystemExit('Node.js and npm are needed on the build machine.')
    temp = ROOT / 'web' / '.build-tmp'
    temp.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, 'TEMP': str(temp), 'TMP': str(temp), 'CSC_IDENTITY_AUTO_DISCOVERY': 'false',
           'ELECTRON_BUILDER_CACHE': str(ROOT / 'build' / 'electron-builder-cache'),
           'PYINSTALLER_CONFIG_DIR': str(ROOT / 'build' / 'pyinstaller-cache')}
    python = ROOT / 'build' / 'desktop-venv' / 'Scripts' / 'python.exe'
    if not python.exists():
        run(sys.executable, '-m', 'venv', python.parents[1])
    if not args.skip_install:
        run(python, '-m', 'pip', 'install', '--no-cache-dir', '--timeout', '30', '-r', ROOT / 'desktop' / 'requirements-build.txt', env=env)
        run(python, '-m', 'pip', 'install', '--no-cache-dir', '--no-build-isolation', '--no-deps', '-e', '.', env=env)
        run(npm, 'ci', cwd=ROOT / 'web', env=env)
        run(npm, 'ci', cwd=ROOT / 'desktop', env=env)
    run(npm, 'run', 'build', cwd=ROOT / 'web', env=env)
    # Reproducible resource copy; never traverse data/, .venv/ or the user's Skills.
    shutil.copytree(ROOT / 'prompts', ROOT / 'echotrace' / 'templates', dirs_exist_ok=True)
    run(python, __file__, '--licenses-only', env=env)
    run(python, '-m', 'PyInstaller', '--noconfirm', '--clean', '--distpath', ROOT / 'build' / 'desktop-backend',
        '--workpath', ROOT / 'build' / 'pyinstaller', ROOT / 'desktop' / 'backend.spec', env=env)
    if not args.backend_only:
        run(npm, 'run', 'dist', cwd=ROOT / 'desktop', env=env)
    print('Build complete: ' + str(ROOT / 'dist' / 'desktop'))


if __name__ == '__main__':
    main()
