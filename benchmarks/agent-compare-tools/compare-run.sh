#!/usr/bin/env bash
# compare-run.sh — Aja sama tehtäväpaketti diff- ja edit-polulla.
# Käyttö: ./compare-run.sh <repo> <tasks.txt> <output-dir> [config.toml]
# Esimerkki: ./compare-run.sh /tmp/demo tasks.txt /tmp/agent-compare
# Esimerkki configilla: ./compare-run.sh /tmp/demo tasks.txt /tmp/agent-compare ~/.config/coding-agent/config.toml

set -euo pipefail

REPO_RAW="${1:?Käyttö: $0 <repo> <tasks.txt> <output-dir> [config.toml]}"
REPO="$(cd "$REPO_RAW" 2>/dev/null && pwd || echo "$REPO_RAW")"
TASKS_FILE="${2:?Käyttö: $0 <repo> <tasks.txt> <output-dir> [config.toml]}"
OUT_DIR="${3:?Käyttö: $0 <repo> <tasks.txt> <output-dir> [config.toml]}"
CONFIG="${4:-${CODING_AGENT_CONFIG:-}}"

# Tarkista työkalut
command -v git >/dev/null || { echo "git puuttuu"; exit 1; }
command -v coding-agent >/dev/null || { echo "coding-agent puuttuu"; exit 1; }
command -v jq >/dev/null || { echo "jq puuttuu (asenna: apt install jq)"; exit 1; }

# Tarkista repo
if [ ! -d "$REPO/.git" ]; then
    echo "VIRHE: $REPO ei ole git-repositorio"
    exit 1
fi

mkdir -p "$OUT_DIR"/{diff,edit}
mkdir -p "$OUT_DIR/logs" "$OUT_DIR/gpu"

CONFIG_ARGS=()
if [ -n "$CONFIG" ]; then
    CONFIG_ARGS=(--config "$CONFIG")
fi

# Tallennetaan metadata
{
    echo "date=$(date -Iseconds)"
    echo "repo=$REPO"
    echo "tasks_file=$TASKS_FILE"
    echo "config=${CONFIG:-default}"
    echo "coding_agent_version=$(coding-agent --version 2>/dev/null || echo unknown)"
    echo "git_commit=$(git -C "$REPO" rev-parse HEAD 2>/dev/null || echo unknown)"
} > "$OUT_DIR/metadata.txt"

reset_repo() {
    git -C "$REPO" checkout -- . 2>/dev/null || true
    git -C "$REPO" clean -fd 2>/dev/null || true
}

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

gpu_pid=""
stop_gpu_monitor() {
    if [[ -n $gpu_pid ]]; then
        kill "$gpu_pid" 2>/dev/null || true
        wait "$gpu_pid" 2>/dev/null || true
        gpu_pid=""
    fi
}
trap stop_gpu_monitor EXIT

run_agent() {
    local mode="$1" slug="$2" task="$3"
    shift 3
    local samples="$OUT_DIR/gpu/$mode-$slug.csv"
    local errors="$OUT_DIR/gpu/$mode-$slug.err"

    if command -v nvidia-smi >/dev/null; then
        nvidia-smi --query-gpu=timestamp,index,utilization.gpu --format=csv,noheader,nounits -l 1 \
            > "$samples" 2> "$errors" &
        gpu_pid=$!
    else
        : > "$samples"
        printf 'nvidia-smi not found\n' > "$errors"
    fi

    CODING_AGENT_TRACE_FILE="$OUT_DIR/$mode/trace-$slug.jsonl" \
    coding-agent --repo "$REPO" ${CONFIG_ARGS[@]+"${CONFIG_ARGS[@]}"} --orchestrate "$@" --dry-run \
        --audit-log "$OUT_DIR/$mode/audit-$slug.jsonl" \
        "$task" > "$OUT_DIR/logs/$mode-$slug.out" 2>&1 || true

    stop_gpu_monitor
}

TASK_NUM=0
while IFS= read -r task || [ -n "$task" ]; do
    task="$(echo "$task" | sed 's/^[[:space:]]*//;s/[[:space:]]*$//')"
    [ -z "$task" ] && continue
    [[ "$task" == \#* ]] && continue  # kommentit

    TASK_NUM=$((TASK_NUM + 1))
    slug=$(slugify "$task")
    prefix=$(printf "%02d" "$TASK_NUM")

    echo ""
    echo "=== [$prefix] $task"

    # --- Diff-polku ---
    reset_repo
    echo "  → diff..."
    run_agent diff "$prefix-$slug" "$task"

    # --- Edit-polku (ohita selvästi uudet tiedostot) ---
    if ! is_new_file_task "$task"; then
        reset_repo
        echo "  → edit..."
        run_agent edit "$prefix-$slug" "$task" --edit-mode
    else
        echo "  → edit (ohitettu: uusi tiedosto)"
    fi
done < "$TASKS_FILE"

# Yhteenveto ajoista
DIFF_COUNT=$(find "$OUT_DIR/diff" -name "audit-*.jsonl" | wc -l)
EDIT_COUNT=$(find "$OUT_DIR/edit" -name "audit-*.jsonl" | wc -l)

echo ""
echo "=== Valmis ==="
echo "Tehtäviä: $TASK_NUM"
echo "Diff-audit-tiedostoja: $DIFF_COUNT"
echo "Edit-audit-tiedostoja: $EDIT_COUNT"
echo "Data: $OUT_DIR"
echo ""
echo "Aja analyysi: ./analyze.sh $OUT_DIR"
