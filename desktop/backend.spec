# PyInstaller builds only application resources, never runtime data or secrets.
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules

root = Path(SPECPATH).parent
datas = [(str(root / 'echotrace' / 'templates'), 'echotrace/templates'),
         (str(root / 'echotrace' / 'db' / 'schema.sql'), 'echotrace/db'),
         (str(root / 'web' / 'dist'), 'echotrace/static'),
         (str(root / 'NOTICE.md'), '.')]
datas += collect_data_files('jieba') + collect_data_files('sqlite_vec')
binaries = collect_dynamic_libs('sqlite_vec')
hidden = collect_submodules('uvicorn') + collect_submodules('ijson.backends') + ['multipart', 'sqlite_vec']
a = Analysis([str(root / 'desktop' / 'backend_entry.py')], pathex=[str(root)], binaries=binaries,
             datas=datas, hiddenimports=hidden, hookspath=[], hooksconfig={}, runtime_hooks=[],
             excludes=['torch', 'transformers', 'sentence_transformers', 'pandas', 'scipy', 'matplotlib', 'tkinter', 'pytest'], noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name='echotrace-backend', debug=False,
          bootloader_ignore_signals=False, strip=False, upx=False, console=True, disable_windowed_traceback=False)
coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name='echotrace-backend')
