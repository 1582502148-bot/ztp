# PyInstaller hook for paramiko
# Forces PyInstaller to include ALL paramiko sub-modules and assets.
#
# Background: paramiko has many sub-modules that are only loaded via
# import-by-string (e.g. 'paramiko.buffered_pipe' and 'paramiko.pipe' imported
# via `from paramiko.buffered_pipe import BufferedPipe, PipeTimeout` and
# `from paramiko import pipe` in channel.py / transport.py / etc.).
# PyInstaller's static analysis sometimes misses these, causing the frozen
# exe to crash at import time with:
#     ModuleNotFoundError: No module named 'paramiko.buffered_pipe'
#
# Fix: use collect_all() to bundle every module, data file, and binary
# associated with the paramiko package, plus the cryptography/bcrypt/nacl
# native deps that paramiko transitively needs.

from PyInstaller.utils.hooks import collect_all, collect_submodules

# collect_all returns (datas, binaries, hiddenimports) for the package
# including all submodules, native .pyd/.so files, and package data.
_datas, _binaries, _hiddenimports = collect_all('paramiko')

# Make sure the dynamically-imported submodules are explicitly named too
# (collect_all already does this, but redundancy is safe).
_extra = collect_submodules('paramiko')

# Merge
hiddenimports = list(set(_hiddenimports) | set(_extra))

# Some paramiko native deps live in sibling packages
for _pkg in ('bcrypt', 'nacl', 'nacl.bindings', 'cryptography',
             'cryptography.hazmat.bindings._rust'):
    try:
        _extra2 = collect_submodules(_pkg)
        hiddenimports.extend(_extra2)
    except Exception:
        pass

# cffi backend (needed by cryptography)
hiddenimports.append('_cffi_backend')

# Hook-level datas/binaries (PyInstaller will merge with spec-level)
datas = _datas
binaries = _binaries
