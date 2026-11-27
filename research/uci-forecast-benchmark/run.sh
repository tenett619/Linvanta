#!/bin/sh
set -eu
cd "$(dirname "$0")"
root="$PWD"
mkdir -p .tmp .cache/matplotlib .home results
export HOME="$root/.home" XDG_CACHE_HOME="$root/.cache" TMPDIR="$root/.tmp"
export MPLCONFIGDIR="$root/.cache/matplotlib" MPLBACKEND=Agg
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
if [ -f "$root/runtime/lib/libomp.dylib" ]; then
  export DYLD_LIBRARY_PATH="$root/runtime/lib"
fi
"$root/.venv/bin/python" -B preprocess.py "$@"
"$root/.venv/bin/python" -B benchmark.py
