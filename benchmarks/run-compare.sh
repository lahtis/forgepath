#!/usr/bin/env bash
set -euo pipefail

view_graph=false
monitor=false
suite=smoke
usage() { printf 'Usage: %s [--monitor] [--view-graph] [--suite smoke|extended] [config.toml]\n' "$0"; }
while [[ "${1:-}" == -* ]]; do
    case "$1" in
        --view-graph) view_graph=true; shift ;;
        --monitor) monitor=true; shift ;;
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
if [[ "$monitor" == true ]]; then
    if [[ ! -t 0 || ! -t 2 || -z "${TERM:-}" || "$TERM" == dumb ]]; then
        printf 'The benchmark monitor requires an interactive terminal. Open a terminal to use --monitor, or omit --monitor for text output.\n' >&2
        exit 2
    fi
    if ! python3 -c 'import rich, textual' 2>/dev/null; then
        printf "Install benchmark dependencies and terminal support with python -m pip install -e '.[all]'.\n" >&2
        exit 2
    fi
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
trace="$PWD/$output/logs/benchmark-trace.jsonl"
benchmark_pid=""
monitor_output=""
viewer_pid=""
interrupted=false
cleanup() {
    if [[ -n "$benchmark_pid" ]]; then
        kill -TERM -- "-$benchmark_pid" 2>/dev/null || true
        wait "$benchmark_pid" 2>/dev/null || true
        interrupted=true
    fi
    if [[ "$interrupted" == true ]]; then
        publish_run_phase interrupted || true
    fi
    if [[ -n "$monitor_output" ]]; then
        cat -- "$monitor_output" || true
        rm -f -- "$monitor_output"
    fi
    if [[ -n "$viewer_pid" ]]; then
        kill "$viewer_pid" 2>/dev/null || true
        wait "$viewer_pid" 2>/dev/null || true
        rm -rf -- "$FORGEPATH_BENCHMARK_VIEW_DIR"
    fi
}
publish_run_phase() {
    mkdir -p -- "${trace%/*}" &&
        printf '{"event":"benchmark_run","phase":"%s"}\n' "$1" >> "$trace"
}
trap cleanup EXIT
trap 'interrupted=true; exit 130' INT
trap 'interrupted=true; exit 143' TERM

if [[ "$view_graph" == true ]]; then
    FORGEPATH_BENCHMARK_VIEW_DIR="$(mktemp -d "${TMPDIR:-/tmp}/forgepath-benchmark-view-XXXXXX")"
    export FORGEPATH_BENCHMARK_VIEW_DIR
    sh docs/view-graph.sh "$benchmarks_dir/demo-compare" &
    viewer_pid=$!
fi

printf 'Benchmark output: %s/%s\n' "$PWD" "$output"
printf 'Benchmark trace: %s\n' "$trace"
tasks="$tools_dir/task.txt"
if [[ "$suite" == extended ]]; then tasks="$tools_dir/task-extended.txt"; fi

heartbeat() {
    printf '%s %s\n' "$(date -Iseconds)" "$1" > "$PWD/$output/.heartbeat"
}
run_benchmark() {
    local result=0
    heartbeat "run:start"
    if FORGEPATH_BENCHMARK_SUITE="$suite" bash "$tools_dir/compare-run.sh" \
        "$benchmarks_dir/demo-compare" "$tasks" "$output" "$config"; then
        publish_run_phase analyzing
        heartbeat "run:analyzing"
        bash "$tools_dir/analyze.sh" "$output" || result=$?
    else
        result=$?
    fi
    if (( result == 0 )); then publish_run_phase finished; heartbeat "run:finished"; else publish_run_phase failed; heartbeat "run:failed"; fi
    return "$result"
}

if [[ "$monitor" == true ]]; then
    monitor_output="$(mktemp "${TMPDIR:-/tmp}/forgepath-benchmark-output-XXXXXX")"
    # Give the benchmark its own process group so launcher signals can stop all its children.
    set -m
    run_benchmark </dev/null > "$monitor_output" 2>&1 &
    benchmark_pid=$!
    set +m
    if ! forgepath monitor "$trace"; then
        printf 'Monitor closed with an error. Benchmark output will follow.\n' >&2
    fi
    if kill -0 "$benchmark_pid" 2>/dev/null; then
        printf 'Benchmark is still running. Waiting for completion.\n'
    fi
    result=0
    wait "$benchmark_pid" || result=$?
    benchmark_pid=""
    exit "$result"
fi

run_benchmark
