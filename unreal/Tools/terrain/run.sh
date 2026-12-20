#!/usr/bin/env sh
# Runs one of the terrain tools with its Python dependencies (numpy, numba, pillow, scipy) via uv.
# Caches stay inside the repository's .scratch directory.
set -e
cd "$(dirname "$0")"
ROOT="$(cd ../../.. && pwd)"
export UV_CACHE_DIR="${UV_CACHE_DIR:-$ROOT/.scratch/uv-cache}"
export NUMBA_CACHE_DIR="${NUMBA_CACHE_DIR:-$ROOT/.scratch/numba-cache}"
mkdir -p "$UV_CACHE_DIR" "$NUMBA_CACHE_DIR"
exec uv run --no-project --with numpy --with numba --with pillow --with scipy python -B "$@"
