#!/usr/bin/env bash
set -euo pipefail

view_graph=false
suite=smoke
usage() { printf 'Usage: %s [--view-graph] [--suite smoke|extended] [config.toml]\n' "$0"; }
while [[ "${1:-}" == -* ]]; do
    case "$1" in
        --view-graph) view_graph=true; shift ;;
        --suite)
            suite="${2:-}"
            if [[ "$suite" != smoke && "$suite" != extended ]]; then usage >&2; exit 2; fi
            shift 2 ;;
        -h|--help) usage; exit 0 ;;
        *) usage >&2; exit 2 ;;
    esac
done
if (( $# > 1 )); then
    usage >&2
    exit 2
fi

config="${1:-${FORGEPATH_CONFIG:-${XDG_CONFIG_HOME:-$HOME/.config}/forgepath/config.toml}}"
if [[ "$config" != /* ]]; then
    config="$PWD/$config"
fi
if [[ ! -f "$config" ]]; then
    printf 'Configuration file not found: %s\n' "$config" >&2
    exit 2
fi

benchmarks_dir="$(cd -P -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
cd -- "$benchmarks_dir/.."
if [[ -d .venv/bin ]]; then
    export PATH="$PWD/.venv/bin:$PATH"
fi

results_dir=docs/compare-runs
mkdir -p -- "$results_dir"
latest=0
for entry in "$results_dir"/1.*; do
    if [[ -d "$entry" && "${entry##*/}" =~ ^1\.([0-9]+)$ ]]; then
        number=$((10#${BASH_REMATCH[1]}))
        if (( number > latest )); then
            latest=$number
        fi
    fi
done

# Reserve the directory before starting either script.
next=$((latest + 1))
while :; do
    output="$results_dir/1.$next"
    if mkdir -- "$output" 2>/dev/null; then
        break
    fi
    if [[ ! -e "$output" && ! -L "$output" ]]; then
        printf 'Could not create output directory: %s\n' "$output" >&2
        exit 1
    fi
    ((next += 1))
done

tools_dir="$benchmarks_dir/agent-compare-tools"
if [[ "$view_graph" == true ]]; then
    FORGEPATH_BENCHMARK_VIEW_DIR="$(mktemp -d "${TMPDIR:-/tmp}/forgepath-benchmark-view-XXXXXX")"
    export FORGEPATH_BENCHMARK_VIEW_DIR
    sh docs/view-graph.sh "$benchmarks_dir/demo-compare" &
    viewer_pid=$!
    stop_viewer() {
        kill "$viewer_pid" 2>/dev/null || true
        wait "$viewer_pid" 2>/dev/null || true
        rm -rf -- "$FORGEPATH_BENCHMARK_VIEW_DIR"
    }
    trap stop_viewer EXIT
fi

printf 'Benchmark output: %s/%s\n' "$PWD" "$output"
tasks="$tools_dir/task.txt"
if [[ "$suite" == extended ]]; then tasks="$tools_dir/task-extended.txt"; fi
FORGEPATH_BENCHMARK_SUITE="$suite" bash "$tools_dir/compare-run.sh" \
    "$benchmarks_dir/demo-compare" "$tasks" "$output" "$config"
bash "$tools_dir/analyze.sh" "$output"
