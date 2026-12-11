#!/usr/bin/env bash
# compare-run.sh — Aja sama tehtäväpaketti diff- ja edit-polulla.
# Käyttö: ./compare-run.sh <repo> <tasks.txt> <output-dir> [config.toml]
# Esimerkki: ./compare-run.sh /tmp/demo tasks.txt /tmp/agent-compare
# Esimerkki configilla: ./compare-run.sh /tmp/demo tasks.txt /tmp/agent-compare ~/.config/forgepath/config.toml

set -euo pipefail

REPO_RAW="${1:?Käyttö: $0 <repo> <tasks.txt> <output-dir> [config.toml]}"
SOURCE_REPO="$(cd -P -- "$REPO_RAW" && pwd -P)" || exit 1
SCRIPT_DIR="$(cd -P -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)"
BUNDLED_DEMO="$(dirname -- "$SCRIPT_DIR")/demo-compare"
TASKS_FILE="${2:?Käyttö: $0 <repo> <tasks.txt> <output-dir> [config.toml]}"
OUT_DIR="${3:?Käyttö: $0 <repo> <tasks.txt> <output-dir> [config.toml]}"
CONFIG="${4:-${FORGEPATH_CONFIG:-}}"
suite="${FORGEPATH_BENCHMARK_SUITE:-smoke}"

# Tarkista työkalut
command -v git >/dev/null || { echo "git puuttuu"; exit 1; }
command -v forgepath >/dev/null || { echo "forgepath puuttuu"; exit 1; }
command -v jq >/dev/null || { echo "jq puuttuu (asenna: apt install jq)"; exit 1; }

# Benchmark a committed Git tree or the bundled fixture.
if [[ "$SOURCE_REPO" != "$BUNDLED_DEMO" ]]; then
    top_level="$(git -C "$SOURCE_REPO" rev-parse --show-toplevel 2>/dev/null || true)"
    if [[ "$top_level" != "$SOURCE_REPO" ]] || ! git -C "$SOURCE_REPO" rev-parse --verify HEAD >/dev/null 2>&1; then
        echo "VIRHE: $SOURCE_REPO ei ole Git-repon juuri, jossa on vähintään yksi commit." >&2
        exit 1
    fi
fi
if [[ -e "$OUT_DIR" ]]; then
    if [[ ! -d "$OUT_DIR" ]]; then
        echo "VIRHE: tuloshakemisto $OUT_DIR on jo käytössä. Valitse tyhjä tai uusi hakemisto." >&2
        exit 1
    fi
    # Allow an empty directory or a run-compare.sh reservation containing only .heartbeat.
    extra_entries="$(find "$OUT_DIR" -mindepth 1 -maxdepth 1 ! -name '.heartbeat' -print -quit)"
    heartbeat_only=false
    if [[ -z "$extra_entries" && -f "$OUT_DIR/.heartbeat" ]]; then
        heartbeat_only=true
    fi
    if [[ -n "$extra_entries" ]] || { [[ -n "$(find "$OUT_DIR" -mindepth 1 -maxdepth 1 -print -quit)" ]] && [[ "$heartbeat_only" != true ]]; }; then
        echo "VIRHE: tuloshakemisto $OUT_DIR on jo käytössä. Valitse tyhjä tai uusi hakemisto." >&2
        exit 1
    fi
fi

gpu_pid=""
benchmark_trace=""
active_trace=""
trace_offset=0

archive_trace() {
    [[ -n "$active_trace" ]] || return 0
    tail -c "+$((trace_offset + 1))" -- "$benchmark_trace" > "$active_trace" || return
    active_trace=""
}

stop_gpu_monitor() {
    if [[ -n $gpu_pid ]]; then
        kill "$gpu_pid" 2>/dev/null || true
        wait "$gpu_pid" 2>/dev/null || true
        gpu_pid=""
    fi
}

WORK_DIR="$(mktemp -d "${TMPDIR:-/tmp}/forgepath-compare-XXXXXX")"
cleanup() {
    local result=$?
    stop_gpu_monitor
    archive_trace || printf 'Could not archive trace: %s\n' "$active_trace" >&2
    if [[ -n "$benchmark_trace" ]] && (( result == 130 || result == 143 )); then
        printf '%s\n' '{"event":"benchmark_run","phase":"interrupted"}' >> "$benchmark_trace" || true
    fi
    rm -rf -- "$WORK_DIR"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

mkdir -p "$OUT_DIR"/{diff,edit,logs,gpu}
OUT_DIR_ABS="$(cd -- "$OUT_DIR" && pwd -P)"
heartbeat_file="$OUT_DIR_ABS/.heartbeat"
heartbeat() {
    printf '%s %s\n' "$(date -Iseconds)" "$1" > "$heartbeat_file"
}
benchmark_trace="$(cd -- "$OUT_DIR/logs" && pwd -P)/benchmark-trace.jsonl"
printf '%s\n' '{"event":"benchmark_run","phase":"preparing"}' > "$benchmark_trace"
heartbeat "preparing"

BASE_REPO="$WORK_DIR/base"
if [[ "$SOURCE_REPO" == "$BUNDLED_DEMO" ]]; then
    mkdir -- "$BASE_REPO"
    cp "$SOURCE_REPO"/{.gitignore,app.py,test_app.py} "$BASE_REPO"/
    git -C "$BASE_REPO" init -q -b benchmark-base
    git -C "$BASE_REPO" add -- .gitignore app.py test_app.py
    if [[ "$suite" == extended ]]; then
        cp "$SOURCE_REPO"/{pricing.py,test_benchmark_contracts.py} "$BASE_REPO"/
        git -C "$BASE_REPO" add -- pricing.py test_benchmark_contracts.py
    fi
    GIT_AUTHOR_DATE=2000-01-01T00:00:00Z GIT_COMMITTER_DATE=2000-01-01T00:00:00Z \
        git -C "$BASE_REPO" -c user.name="Forgepath Benchmark" \
        -c user.email="benchmark@example.invalid" -c commit.gpgsign=false \
        commit -qm "Initial demo-compare snapshot"
else
    git clone --quiet --no-local -- "$SOURCE_REPO" "$BASE_REPO"
fi

if [[ "$SOURCE_REPO" == "$BUNDLED_DEMO" ]]; then
    git -C "$BASE_REPO" bundle create "$(cd -- "$OUT_DIR" && pwd -P)/baseline.bundle" benchmark-base
fi

ruff_baseline=""
if [[ "$SOURCE_REPO" == "$BUNDLED_DEMO" ]] &&
    grep -Fxq '# forgepath-benchmark-ruff: baseline-delta-v1' "$TASKS_FILE"; then
    ruff_baseline="$(cd -- "$OUT_DIR" && pwd -P)/ruff-baseline.json"
    python3 -m forgepath.core.benchmark_ruff baseline "$BASE_REPO" "$ruff_baseline"
fi

CONFIG_ARGS=()
if [ -n "$CONFIG" ]; then
    CONFIG_ARGS=(--config "$CONFIG")
fi

# Tallennetaan metadata
{
    echo "date=$(date -Iseconds)"
    echo "repo=$SOURCE_REPO"
    echo "tasks_file=$TASKS_FILE"
    echo "suite=$suite"
    echo "config=${CONFIG:-default}"
    if [[ -n "$ruff_baseline" ]]; then echo "ruff_policy=baseline-delta-v1"; fi
    echo "forgepath_version=$(forgepath --version 2>/dev/null || echo unknown)"
    echo "git_commit=$(git -C "$BASE_REPO" rev-parse HEAD)"
} > "$OUT_DIR/metadata.txt"
printf '%s\n' '{"event":"benchmark_run","phase":"running"}' >> "$benchmark_trace"

slugify() {
    echo "$1" | tr '[:upper:]' '[:lower:]' | tr -cs 'a-z0-9' '-' | cut -c1-50 | sed 's/-$//'
}

is_new_file_task() {
    local t="$1"
    [[ "$t" == *"Luo "* ]] && return 0
    [[ "$t" == *"uusi tiedosto"* ]] && return 0
    [[ "$t" == *"Create "* ]] && return 0
    [[ "$t" == *"create "* ]] && return 0
    [[ "$t" == *"new file"* ]] && return 0
    return 1
}

task_class_for() {
    local t="$1"
    local lower
    lower="$(echo "$t" | tr '[:upper:]' '[:lower:]')"
    if is_new_file_task "$t"; then echo "new_file"; return; fi
    if [[ "$lower" == *"rename"* ]]; then echo "rename"; return; fi
    if [[ "$lower" == *"refactor"* ]]; then echo "refactor"; return; fi
    if [[ "$lower" == *"docstring"* ]]; then echo "docstring"; return; fi
    if [[ "$lower" == *"import"* ]]; then echo "import"; return; fi
    if [[ "$lower" == *"typeerror"* || "$lower" == *"raise "* || "$lower" == *"validate"* ]]; then echo "guardrail"; return; fi
    echo "small_edit"
}

view_dir="${FORGEPATH_BENCHMARK_VIEW_DIR:-}"
publish_view() {
    [[ -n "$view_dir" ]] || return 0
    local state="$view_dir/state.json" next="$view_dir/state.next"
    local input="$state"
    [[ -f "$state" ]] || input=/dev/null
    if jq -s --arg id "$1" --arg number "${1%%-*}" --arg task "$2" \
        --arg mode "$3" --arg phase "$4" --slurpfile graph "${5:-/dev/null}" \
        --rawfile changed "${6:-/dev/null}" --rawfile patch "${7:-/dev/null}" '
        (.[0] // {runs: []}) | .active = $id |
        if $phase == "running" then
            .runs += [{id: $id, number: $number, task: $task, mode: $mode, phase: $phase}]
        else
            .runs |= map(if .id == $id then
                .phase = $phase |
                .graph = $graph[0] |
                .files = ($changed | split("\u0000") | map(select(length > 0))) |
                .patch = $patch
            else . end)
        end
    ' "$input" > "$next" && mv -f -- "$next" "$state"; then
        return 0
    fi
    printf 'Could not update the benchmark graph viewer.\n' >&2
    view_dir=""
}

run_agent() {
    local mode="$1" slug="$2" task="$3" task_class="$4"
    shift 4
    local samples="$OUT_DIR/gpu/$mode-$slug.csv"
    local errors="$OUT_DIR/gpu/$mode-$slug.err"
    local repo
    repo="$(mktemp -d "$WORK_DIR/run-XXXXXX")"
    git clone --quiet --shared -- "$BASE_REPO" "$repo"

    if command -v nvidia-smi >/dev/null; then
        nvidia-smi --query-gpu=timestamp,index,utilization.gpu --format=csv,noheader,nounits -l 1 \
            > "$samples" 2> "$errors" &
        gpu_pid=$!
    else
        : > "$samples"
        printf 'nvidia-smi not found\n' > "$errors"
    fi

    local result=0
    local audit="$OUT_DIR/$mode/audit-$slug.jsonl"
    local patch="$WORK_DIR/$mode-$slug.patch"
    local viewer_args=()
    if [[ -n "$view_dir" ]]; then
        publish_view "$slug-$mode" "$task" "$mode" running
        viewer_args=(--save-diff "$patch")
    fi
    printf '{"event":"benchmark_task","case":"%s","mode":"%s","phase":"running"}\n' \
        "${slug%%-*}" "$mode" >> "$benchmark_trace"
    trace_offset=$(wc -c < "$benchmark_trace")
    active_trace="$OUT_DIR/$mode/trace-$slug.jsonl"
    FORGEPATH_TRACE_FILE="$benchmark_trace" \
    FORGEPATH_TASK_CLASS="$task_class" \
    FORGEPATH_QUALITY_SOURCE=benchmark \
    FORGEPATH_BENCHMARK_CASE="$slug" \
    FORGEPATH_BENCHMARK_RUFF_BASELINE="$ruff_baseline" \
    FORGEPATH_BENCHMARK_RUFF_TASK="$slug" \
    forgepath --repo "$repo" ${CONFIG_ARGS[@]+"${CONFIG_ARGS[@]}"} --orchestrate "$@" --dry-run \
        --audit-log "$audit" "${viewer_args[@]}" \
        "$task" > "$OUT_DIR/logs/$mode-$slug.out" 2>&1 || result=$?

    archive_trace
    printf '{"event":"benchmark_task","case":"%s","mode":"%s","phase":"finished","exit_code":%d}\n' \
        "${slug%%-*}" "$mode" "$result" >> "$benchmark_trace"
    stop_gpu_monitor
    if [[ -n "$view_dir" ]]; then
        local phase=failed candidate="" changed="" preview=""
        if (( result == 0 )); then
            if [[ ! -s "$patch" ]]; then
                phase=no_patch
            elif ! git -C "$repo" apply --index --recount --whitespace=nowarn -- "$patch" >/dev/null 2>&1; then
                phase=apply_failed
            else
                if git -C "$repo" diff --cached --name-only -z > "$WORK_DIR/changed-files" &&
                    git -C "$repo" diff --cached --no-color --no-ext-diff --no-textconv > "$WORK_DIR/preview.patch"; then
                    changed="$WORK_DIR/changed-files"
                    preview="$WORK_DIR/preview.patch"
                fi
                if forgepath graph export --repo "$repo" -o "$WORK_DIR/candidate.json" >/dev/null; then
                    phase=preview
                    candidate="$WORK_DIR/candidate.json"
                else
                    phase=export_failed
                fi
            fi
        fi
        publish_view "$slug-$mode" "$task" "$mode" "$phase" "$candidate" "$changed" "$preview"
    fi
    rm -rf -- "$repo"
    if (( result != 0 )) && [[ -f "$audit" ]] &&
        jq -es '[.[] | select(.event_type == "orchestrate") | .details.terminal_status] | last == "providers_unavailable"' \
            "$audit" >/dev/null; then
        printf 'Benchmark stopped at task %s (%s): no coder providers available. Partial data: %s\n' \
            "${slug%%-*}" "$mode" "$OUT_DIR" >&2
        exit "$result"
    fi
}

mapfile -t tasks < "$TASKS_FILE"
declare -A task_classes=()
for i in "${!tasks[@]}"; do
    task="${tasks[i]}"
    task="${task#"${task%%[![:space:]]*}"}"
    task="${task%"${task##*[![:space:]]}"}"
    if [[ -z "$task" || "$task" == \#* ]]; then
        unset 'tasks[i]'
    else
        if [[ "$task" == *$'\t'* ]]; then
            task_classes[$i]="${task%%$'\t'*}"
            tasks[i]="${task#*$'\t'}"
        else
            tasks[i]="$task"
            task_classes[$i]="$(task_class_for "$task")"
        fi
    fi
done
if [[ -n "$view_dir" ]]; then
    if ! jq -n --args '{tasks: $ARGS.positional, runs: []}' "${tasks[@]}" > "$view_dir/state.next" ||
        ! mv -f -- "$view_dir/state.next" "$view_dir/state.json"; then
        printf 'Could not initialize the benchmark task list.\n' >&2
        view_dir=""
    fi
fi

TASK_NUM=0
for i in "${!tasks[@]}"; do
    task="${tasks[i]}"
    task_class="${task_classes[$i]}"
    TASK_NUM=$((TASK_NUM + 1))
    slug=$(slugify "$task")
    prefix=$(printf "%02d" "$TASK_NUM")

    echo ""
    echo "=== [$prefix] $task"
    heartbeat "task:$prefix:start"

    # --- Diff-polku ---
    echo "  → diff..."
    heartbeat "task:$prefix:diff:start"
    run_agent diff "$prefix-$slug" "$task" "$task_class"
    heartbeat "task:$prefix:diff:done"

    # --- Edit-polku (ohita selvästi uudet tiedostot) ---
    if ! is_new_file_task "$task"; then
        echo "  → edit..."
        heartbeat "task:$prefix:edit:start"
        run_agent edit "$prefix-$slug" "$task" "$task_class" --edit-mode
        heartbeat "task:$prefix:edit:done"
    else
        echo "  → edit (ohitettu: uusi tiedosto)"
        publish_view "$prefix-$slug-edit" "$task" edit running
        publish_view "$prefix-$slug-edit" "$task" edit skipped
        heartbeat "task:$prefix:edit:skipped"
    fi
    heartbeat "task:$prefix:done"
done

# Yhteenveto ajoista
DIFF_COUNT=$(find "$OUT_DIR/diff" -name "audit-*.jsonl" | wc -l)
EDIT_COUNT=$(find "$OUT_DIR/edit" -name "audit-*.jsonl" | wc -l)

heartbeat "tasks:done"
echo ""
echo "=== Valmis ==="
echo "Tehtäviä: $TASK_NUM"
echo "Diff-audit-tiedostoja: $DIFF_COUNT"
echo "Edit-audit-tiedostoja: $EDIT_COUNT"
echo "Data: $OUT_DIR"
echo ""
echo "Aja analyysi: ./analyze.sh $OUT_DIR"
printf '%s\n' '{"event":"benchmark_run","phase":"tasks_finished"}' >> "$benchmark_trace"
