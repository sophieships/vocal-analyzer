#!/bin/sh
# Fill in the OpenMP / MKL / OpenBLAS / Numba thread knobs from the
# container's effective CPU count (nproc respects cgroup limits on
# coreutils 8.30+, which ships in bookworm) so whisper/torch/numpy/numba
# don't each spawn threads-per-host-core when the Docker VM is narrower.
# Only fills variables the user has not already set; override with
# VOCAL_ANALYZER_CPU_THREADS or any of the individual env vars below.
set -eu

thread_count="${VOCAL_ANALYZER_CPU_THREADS:-$(nproc 2>/dev/null || echo 1)}"
case "$thread_count" in
    ""|*[!0-9]*) thread_count=1 ;;
esac
if [ "$thread_count" -lt 1 ]; then
    thread_count=1
fi

if [ -z "${OMP_NUM_THREADS:-}" ]; then
    export OMP_NUM_THREADS="$thread_count"
fi
if [ -z "${MKL_NUM_THREADS:-}" ]; then
    export MKL_NUM_THREADS="$thread_count"
fi
if [ -z "${OPENBLAS_NUM_THREADS:-}" ]; then
    export OPENBLAS_NUM_THREADS="$thread_count"
fi
if [ -z "${NUMBA_NUM_THREADS:-}" ]; then
    export NUMBA_NUM_THREADS="$thread_count"
fi

exec "$@"
