#!/bin/sh
# Optional isolated runtime when the macOS XGBoost wheel cannot find libomp.
set -eu
cd "$(dirname "$0")"
root="$PWD"
mkdir -p .tmp .home .cache runtime/lib
export HOME="$root/.home" TMPDIR="$root/.tmp" XDG_CACHE_HOME="$root/.cache"
curl --proto '=https' --fail --show-error --silent --location --connect-timeout 20 --max-time 120 \
  https://conda.anaconda.org/conda-forge/osx-arm64/llvm-openmp-23.1.6-hdb3d66b_0.conda \
  -o runtime/llvm-openmp.conda
.venv/bin/python -B - <<'PY'
import hashlib
from pathlib import Path
import shutil
import tarfile
from zipfile import ZipFile

import zstandard

root = Path('runtime')
package = root / 'llvm-openmp.conda'
expected = 'b777843f1ced814ea99adf79ece75947ef70ed1570e7c3bf5b5633133a496b9b'
if hashlib.sha256(package.read_bytes()).hexdigest() != expected:
    raise ValueError('Unexpected OpenMP package SHA-256')
with ZipFile(package) as bundle:
    for name in bundle.namelist():
        if not name.startswith(('pkg-', 'info-')):
            continue
        with bundle.open(name) as source, zstandard.ZstdDecompressor().stream_reader(source) as decoded:
            with tarfile.open(fileobj=decoded, mode='r|') as archive:
                for entry in archive:
                    if entry.name == 'lib/libomp.dylib':
                        target = root / 'lib/libomp.dylib'
                    elif entry.isfile() and entry.name.startswith('info/licenses/'):
                        target = root / 'licenses' / Path(entry.name).name
                    else:
                        continue
                    target.parent.mkdir(exist_ok=True)
                    with archive.extractfile(entry) as contents, target.open('wb') as out:
                        shutil.copyfileobj(contents, out)
PY
DYLD_LIBRARY_PATH="$root/runtime/lib" .venv/bin/python -B -c 'import xgboost; print(xgboost.__version__)'
