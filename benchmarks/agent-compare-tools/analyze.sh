#!/usr/bin/env bash
# analyze.sh — Analysoi compare-run.sh:n tuottama data (forgepath audit-skeema).
# Käyttö: ./analyze.sh <output-dir>
set -euo pipefail

OUT_DIR="${1:?Käyttö: $0 <output-dir>}"
command -v jq >/dev/null || { echo "jq puuttuu"; exit 1; }
[ -d "$OUT_DIR/diff" ] || [ -d "$OUT_DIR/edit" ] || { echo "VIRHE: diff/edit puuttuu"; exit 1; }

REPORT="$OUT_DIR/results.md"
LOG_DIR="$OUT_DIR/logs"
ruff_baseline=""
if grep -Fxq 'ruff_policy=baseline-delta-v1' "$OUT_DIR/metadata.txt" 2>/dev/null; then
  ruff_baseline="$OUT_DIR/ruff-baseline.json"
fi

all_audit() { find "$OUT_DIR/$1" -name "audit-*.jsonl" 2>/dev/null | sort || true; }

count_events() {
  local mode="$1" et="$2" oc="${3:-}"
  local files; files=$(all_audit "$mode"); [ -z "$files" ] && { echo 0; return; }
  if [ -n "$oc" ]; then
    cat $files | jq -r "select(.event_type==\"$et\" and .outcome==\"$oc\") | 1" 2>/dev/null | wc -l | tr -d ' '
  else
    cat $files | jq -r "select(.event_type==\"$et\") | 1" 2>/dev/null | wc -l | tr -d ' '
  fi
}

# Kerää kaikki tehtäväslugit lokeista (fallback: audit/trace)
collect_slugs() {
  {
    find "$LOG_DIR" -maxdepth 1 -type f -name 'diff-*.out' 2>/dev/null | sed 's#.*/diff-##; s#\.out$##'
    find "$LOG_DIR" -maxdepth 1 -type f -name 'edit-*.out' 2>/dev/null | sed 's#.*/edit-##; s#\.out$##'
    find "$OUT_DIR/diff" -maxdepth 1 -type f -name 'audit-*.jsonl' 2>/dev/null | sed 's#.*/audit-##; s#\.jsonl$##'
    find "$OUT_DIR/diff" -maxdepth 1 -type f -name 'trace-*.jsonl' 2>/dev/null | sed 's#.*/trace-##; s#\.jsonl$##'
  } | sed '/^$/d' | sort -u
}

terminal_status() {
  jq -s -r '[.[] | select(.event_type=="orchestrate") | .details.terminal_status // empty] | last // ""' "$1" 2>/dev/null
}

# diff-status: providers_unavailable | check_fail(err,fixes) | simulated_ok | simulated_ok(fallback_recovered,...) | no_run
diff_status() {
  local slug="$1"
  local af="$OUT_DIR/diff/audit-$slug.jsonl"
  local lf="$LOG_DIR/diff-$slug.out"
  local err fixes
  if [ -f "$af" ]; then
    local term
    term=$(terminal_status "$af" || true)
    case "$term" in
      providers_unavailable|required_checks_failed) echo "$term"; return ;;
    esac
    err=$(jq -r 'select(.event_type=="apply_check" and .outcome=="error") | 1' "$af" 2>/dev/null | wc -l | tr -d ' ')
    if [ "${err:-0}" -gt 0 ]; then
      fixes=$(jq -r 'select(.event_type=="apply_check" and .outcome=="error") | (.details.fix_attempt // "?")' "$af" 2>/dev/null | paste -sd, -)
      local fb_used fb_reason fb_succ
      fb_used=$(jq -s -r '[.[] | select(.event_type=="orchestrate") | .details.fallback_used // empty] | last // "false"' "$af" 2>/dev/null || echo "false")
      fb_reason=$(jq -s -r '[.[] | select(.event_type=="orchestrate") | .details.fallback_reason // empty] | last // ""' "$af" 2>/dev/null || echo "")
      fb_succ=$(jq -s -r '[.[] | select(.event_type=="orchestrate") | .details.fallback_succeeded // empty] | last // "false"' "$af" 2>/dev/null || echo "false")
      if [ "$fb_used" = "true" ] && [ "$fb_succ" = "true" ]; then
        echo "simulated_ok(fallback=${fb_reason:-?},err=$err,fix=${fixes:-?})"
        return
      fi
      case "$term" in
        dry_run|applied|planned)
          echo "simulated_ok(recovered,err=$err,fix=${fixes:-?})"
          return
          ;;
      esac
      echo "check_fail(err=$err,fix=${fixes:-?})"
      return
    fi
  fi
  if [ -f "$lf" ]; then
    if grep -q "Dry run complete" "$lf" 2>/dev/null; then
      echo "simulated_ok"
    elif grep -q "Patch does not apply" "$lf" 2>/dev/null; then
      echo "apply_check_failed(no-audit?)"
    else
      echo "ran(see-log)"
    fi
  else
    echo "no_run"
  fi
}

# edit-status: providers_unavailable | reviewer_rejected[+check_fail] | check_fail(err,reason,fixes) | simulated_ok | invalid_json | no_run | ran(see-log)
edit_status() {
  local slug="$1"
  local af="$OUT_DIR/edit/audit-$slug.jsonl"
  local lf="$LOG_DIR/edit-$slug.out"
  local err=0 reasons="" fixes=""
  if [ ! -f "$lf" ] && [ ! -f "$af" ]; then
    echo "no_run"; return
  fi
  if [ -f "$af" ]; then
    local term
    term=$(terminal_status "$af" || true)
    case "$term" in
      providers_unavailable|required_checks_failed) echo "$term"; return ;;
    esac
    err=$(jq -r 'select(.event_type=="edit_check" and .outcome=="error") | 1' "$af" 2>/dev/null | wc -l | tr -d ' ')
  fi
  if [ -f "$lf" ]; then
    if grep -q "Reviewer rejected the proposed diff" "$lf" 2>/dev/null; then
      if [ "${err:-0}" -gt 0 ]; then
        reasons=$(jq -r 'select(.event_type=="edit_check" and .outcome=="error") | (.details.reason // .error_type // "?")' "$af" 2>/dev/null | sort -u | paste -sd';' -)
        fixes=$(jq -r 'select(.event_type=="edit_check" and .outcome=="error") | (.details.fix_attempt // "?")' "$af" 2>/dev/null | paste -sd, -)
        echo "reviewer_rejected+check_fail(err=$err,${reasons:-?},fix=${fixes:-?})"
      else
        echo "reviewer_rejected"
      fi
      return
    fi
    if grep -q "The model response was not valid edit JSON" "$lf" 2>/dev/null && ! grep -q "Dry run complete" "$lf" 2>/dev/null; then
      echo "invalid_json"
      return
    fi
    if grep -q "Dry run complete" "$lf" 2>/dev/null; then
      echo "simulated_ok"
      return
    fi
  fi
  if [ "${err:-0}" -gt 0 ]; then
    reasons=$(jq -r 'select(.event_type=="edit_check" and .outcome=="error") | (.details.reason // .error_type // "?")' "$af" 2>/dev/null | sort -u | paste -sd';' -)
    fixes=$(jq -r 'select(.event_type=="edit_check" and .outcome=="error") | (.details.fix_attempt // "?")' "$af" 2>/dev/null | paste -sd, -)
    echo "check_fail(err=$err,${reasons:-?},fix=${fixes:-?})"
    return
  fi
  if [ -f "$lf" ]; then
    echo "ran(see-log)"
  else
    echo "no_run"
  fi
}

edit_metrics() {
  local slug="$1"
  local af="$OUT_DIR/edit/audit-$slug.jsonl"
  local lf="$LOG_DIR/edit-$slug.out"
  local cov fb term
  if [ -f "$af" ]; then
    cov=$(jq -s -r '[.[] | select(.event_type=="orchestrate") | .details.coverage_symbols_count // empty] | first // "-"' "$af" 2>/dev/null || echo "-")
    fb=$(jq -s -r '[.[] | select(.event_type=="orchestrate") | .details.reviewer_feedback_count // empty] | first // empty' "$af" 2>/dev/null || echo "")
    term=$(jq -s -r '[.[] | select(.event_type=="orchestrate") | .details.terminal_status // empty] | first // "-"' "$af" 2>/dev/null || echo "-")
  else
    cov="-"; fb=""; term="-"
  fi
  if [ -z "$fb" ]; then
    fb=$(grep -c "Reviewer rejected the proposed diff" "$lf" 2>/dev/null || echo 0)
  fi
  echo "terminal=$term coverage=$cov reviewer_fb=$fb"
}

all_trace() { find "$OUT_DIR/$1" -name "trace-*.jsonl" 2>/dev/null | sort || true; }

trace_summary_sum() {
  local file="$1" field="$2"
  [ -f "$file" ] || { echo ""; return; }
  jq -r "select(.event==\"trace_summary\") | .${field} // 0" "$file" 2>/dev/null | awk '{s+=$1} END {if (NR>0) print s+0}'
}

trace_success_values() {
  jq -r --arg key "$1" '
    select(.outcome == "success" and has("latency_ms")) |
    .[$key] // empty
  ' | sort -u | paste -sd, -
}

trace_models() {
  local file="$1" v
  [ -f "$file" ] || { echo "-"; return; }
  v=$(trace_success_values model < "$file")
  echo "${v:--}"
}

trace_model_events() {
  jq -sr '
    def status:
      if .event == "provider_cooldown_skip" then "Ohitettu (cooldown)"
      elif .event == "provider_missing_api_key_skip" then "Ohitettu (API-avain puuttuu)"
      elif .event == "provider_excluded_skip" then "Ohitettu (poissuljettu)"
      elif has("latency_ms") and .outcome == "success" then "Onnistui"
      elif has("latency_ms") and (.outcome == "failover" or .outcome == "retry" or .outcome == "error") then
        .outcome + " (" +
        (if .http_status then "HTTP " + (.http_status | tostring)
         else (.error_code // .error_type // "syy puuttuu" | tostring) end) + ")"
      else empty end;
    [ .[] | select(.provider and .model) | [.provider, .model, status] ] |
    map(select(length == 3)) | group_by(.)[] |
    "| " + (.[0] | map(gsub("[|\r\n]"; " ")) | join(" | ")) + " | " + (length | tostring) + " |"
  ' "$1"
}

gpu_summary() {
  local mode="$1" slug="$2"
  local file="$OUT_DIR/gpu/$mode-$slug.csv"
  if [[ ! -s $file ]]; then
    echo "| $mode | $slug | - | Ei mittausta | - | - |"
    return
  fi
  awk -F, -v mode="$mode" -v task="$slug" '
    $2 ~ /^[[:space:]]*[0-9]+[[:space:]]*$/ && $3 ~ /^[[:space:]]*[0-9]+[[:space:]]*$/ {
      gpu = $2 + 0
      usage = $3 + 0
      if (usage > 100) next
      count[gpu]++
      sum[gpu] += usage
      if (usage >= max[gpu]) max[gpu] = usage
    }
    END {
      for (gpu in count) {
        printf "| %s | %s | %d | %d | %.1f %% | %d %% |\n", mode, task, gpu, count[gpu], sum[gpu] / count[gpu], max[gpu]
        any = 1
      }
      if (!any) printf "| %s | %s | - | Ei mittausta | - | - |\n", mode, task
    }
  ' "$file" | sort
}

trace_total_ms() {
  local file="$1"
  [ -f "$file" ] || { echo "-"; return; }
  local v
  v=$(trace_summary_sum "$file" "total_latency_ms")
  [ -n "$v" ] && echo "$v" || echo "-"
}

trace_calls() {
  local file="$1"
  [ -f "$file" ] || { echo "-"; return; }
  local v
  v=$(trace_summary_sum "$file" "total_calls")
  [ -n "$v" ] && echo "$v" || echo "-"
}

_semantic_repo() {
  local r
  r=$(grep '^repo=' "$OUT_DIR/metadata.txt" 2>/dev/null | head -1 | cut -d= -f2- || true)
  [ -n "$r" ] || return 1
  local candidate
  for candidate in "$r" "$OUT_DIR/$r" "$(dirname -- "$OUT_DIR")/$r"; do
    if [ -e "$candidate/.git" ]; then (cd "$candidate" && pwd -P); return; fi
  done
  return 1
}

_extract_diff_from_log() {
  local log="$1"
  [ -f "$log" ] || return 1
  python3 - "$log" <<'PY'
import sys
path = sys.argv[1]
text = open(path, encoding='utf-8', errors='replace').read()
marker = '📝 **Diff:**'
i = text.rfind(marker)
if i < 0:
    sys.exit(1)
chunk = text[i+len(marker):]
for stop in ['\n✅ Dry run complete', '\n❌ ', '\n=== Coding agent running ===']:
    j = chunk.find(stop)
    if j >= 0:
        chunk = chunk[:j]
chunk = chunk.lstrip('\n')
if not chunk.strip():
    sys.exit(1)
# preserve diff context lines that are a single space
print(chunk.rstrip('\n\r') + '\n')
PY
}

semantic_check_one() {
  local mode="$1" slug="$2" status="$3"
  case "$status" in simulated_ok*) ;; *) echo "skip"; return ;; esac
  local log="$LOG_DIR/${mode}-${slug}.out"
  local repo commit
  local -a clone_args=(--no-local)
  if [ -f "$OUT_DIR/baseline.bundle" ]; then
    repo="$OUT_DIR/baseline.bundle"
    clone_args=(--branch benchmark-base)
  else
    repo=$(_semantic_repo 2>/dev/null) || { echo "no_repo"; return; }
  fi
  commit=$(sed -n 's/^git_commit=//p' "$OUT_DIR/metadata.txt" 2>/dev/null | head -1)
  local diff
  diff=$(_extract_diff_from_log "$log" 2>/dev/null) || { echo "no_diff"; return; }
  diff=$(printf '%s\n' "$diff" | python3 -c '
import sys, re
text = sys.stdin.read()
# Add missing "diff --git" headers for difflib-style concatenated patches.
lines = text.splitlines(True)
out = []
i = 0
while i < len(lines):
    line = lines[i]
    s = line.rstrip("\n\r")
    if s.startswith("--- "):
        prev = [x.rstrip("\n\r") for x in out[-3:]]
        has_git_hdr = any(x.startswith("diff --git ") for x in prev)
        if not has_git_hdr:
            plus = lines[i+1].rstrip("\n\r") if i+1 < len(lines) else ""
            a = s[4:].strip()
            b = plus[4:].strip() if plus.startswith("+++ ") else ""
            def norm(p):
                if p.startswith("a/") or p.startswith("b/"): return p[2:]
                return p
            a_norm = norm(a)
            b_norm = norm(b)
            if a_norm == "/dev/null" or b_norm == "/dev/null" or not (a_norm and b_norm):
                pass  # keep simple; /dev/null patches already apply fine
            else:
                out.append(f"diff --git a/{a_norm} b/{b_norm}\n")
    out.append(line)
    i += 1
sys.stdout.write("".join(out))
')
  local tmp
  tmp=$(mktemp -d "${TMPDIR:-/tmp}/compare-sem-XXXXXX")
  if ! git clone -q "${clone_args[@]}" -- "$repo" "$tmp" 2>/dev/null; then
    rm -rf -- "$tmp"; echo "copy_fail"; return
  fi
  if [[ "$commit" =~ ^[[:xdigit:]]{40}([[:xdigit:]]{24})?$ ]] &&
      ! git -C "$tmp" checkout --detach -q "$commit" 2>/dev/null; then
    rm -rf -- "$tmp"; echo "baseline_unavailable"; return
  fi
  if ! printf '%s\n' "$diff" | git -C "$tmp" apply --recount --whitespace=nowarn --check >/dev/null 2>&1; then
    rm -rf "$tmp"; echo "apply_check_fail"; return
  fi
  if ! printf '%s\n' "$diff" | git -C "$tmp" apply --recount --whitespace=nowarn >/dev/null 2>&1; then
    rm -rf "$tmp"; echo "apply_fail"; return
  fi
  if [[ -f "$tmp/test_benchmark_contracts.py" ]] &&
      ! git -C "$tmp" diff --quiet HEAD -- test_benchmark_contracts.py; then
    rm -rf "$tmp"
    echo "pytest_fail(benchmark_contract_changed)"
    return
  fi
  local out rc
  out=$(cd "$tmp" && FORGEPATH_BENCHMARK_CASE="$slug" python3 -m pytest -q 2>&1 | tail -5)
  rc=$?
  if [ $rc -eq 0 ]; then
    # Task-specific semantic assertions (extra checks beyond repo pytest).
    case "$slug" in
      *rename-the-parameter-name-to-who-in-the-greet*)
        if ! (cd "$tmp" && python3 -c "from app import greet; assert greet(who='Ada') == 'Hello, Ada!'" >/dev/null 2>&1); then
          rm -rf "$tmp"
          echo "pytest_fail(extra:greet_keyword_who)"
          return
        fi
        ;;
    esac
    if [[ -n "$ruff_baseline" ]]; then
      local ruff_verdict
      if ! ruff_verdict=$(python3 -m forgepath.core.benchmark_ruff compare "$tmp" "$ruff_baseline" "$slug"); then
        rm -rf -- "$tmp"; echo "ruff_error"; return
      fi
      if [[ "$ruff_verdict" != ruff_ok ]]; then
        rm -rf -- "$tmp"; echo "$ruff_verdict"; return
      fi
    fi
    rm -rf "$tmp"
    echo "pytest_ok"
  elif [ $rc -eq 5 ]; then
    rm -rf "$tmp"
    echo "pytest_no_tests"
  else
    rm -rf "$tmp"
    echo "pytest_fail(rc=$rc)"
  fi
}

suite_name=$(sed -n 's/^suite=//p' "$OUT_DIR/metadata.txt" 2>/dev/null | head -1)
{
  echo "# Vertailuraportti: diff vs edit"
  echo
  echo "- **Data**: \`$OUT_DIR\`"
  echo "- **Ajettu**: $(date -Iseconds)"
  [ -n "${suite_name:-}" ] && echo "- **Suite**: ${suite_name}"
  echo "- **Metadata**: $(tr '\n' '; ' < "$OUT_DIR/metadata.txt" 2>/dev/null || echo '-')"
  echo
  echo "> Huom: \`apply_check\`/\`edit_check\` kirjataan vain epäonnistumisista. \`simulated_ok\` = dry-run tuotti muutoksen ilman check-virheitä (ei takaa sisällön oikeellisuutta). Editin \`invalid_json\` = malli ei tuottanut kelvollista edit-JSONia (voi näkyä ilman audit-tapahtumaa). \`details.attempt\` voi pysyä arvossa 1; varsinainen korjauskierros on \`details.fix_attempt\`."
  echo
  echo "## 1. Yleiskatsaus"
  echo
  echo "| | Diff | Edit |"
  echo "|---|---:|---:|"
  echo "| Audit-tiedostoja | $(all_audit diff | wc -l | tr -d '[:space:]') | $(all_audit edit | wc -l | tr -d '[:space:]') |"
  echo "| Loki-tiedostoja | $(find "$LOG_DIR" -name 'diff-*.out' 2>/dev/null | wc -l | tr -d ' ') | $(find "$LOG_DIR" -name 'edit-*.out' 2>/dev/null | wc -l | tr -d ' ') |"
  echo "| Tehtäviä (yksilölliset slugit) | $(collect_slugs | wc -l | tr -d ' ') | $(collect_slugs | wc -l | tr -d ' ') |"
  echo
  echo "### Audit-tapahtumatyypit"
  echo '```'
  for mode in diff edit; do
    echo "=== $mode ==="
    files=$(all_audit "$mode")
    if [ -n "$files" ]; then
      cat $files | jq -r '.event_type // "unknown"' 2>/dev/null | sort | uniq -c | sort -rn
    else
      echo "(ei audit-dataa)"
    fi
    echo
  done
  echo '```'
  echo
  echo "## 2. Check-virheet ja fix_attempt-jakauma"
  echo
  echo "| mode | event_type | virhetapahtumia | fix_attempt=1 | fix_attempt=2 | fix_attempt=3 | muu/puuttuu |"
  echo "|---|---|---:|---:|---:|---:|---:|"
  for mode in diff edit; do
    [ "$mode" = "diff" ] && et="apply_check" || et="edit_check"
    files=$(all_audit "$mode")
    if [ -z "$files" ]; then
      echo "| $mode | $et | 0 | 0 | 0 | 0 | 0 |"
      continue
    fi
    total=$(count_events "$mode" "$et" "error")
    f1=$(cat $files | jq -r "select(.event_type==\"$et\" and .outcome==\"error\" and .details.fix_attempt==1) | 1" 2>/dev/null | wc -l | tr -d ' ')
    f2=$(cat $files | jq -r "select(.event_type==\"$et\" and .outcome==\"error\" and .details.fix_attempt==2) | 1" 2>/dev/null | wc -l | tr -d ' ')
    f3=$(cat $files | jq -r "select(.event_type==\"$et\" and .outcome==\"error\" and .details.fix_attempt==3) | 1" 2>/dev/null | wc -l | tr -d ' ')
    fother=$(cat $files | jq -r "select(.event_type==\"$et\" and .outcome==\"error\" and ((.details.fix_attempt!=1 and .details.fix_attempt!=2 and .details.fix_attempt!=3) or .details.fix_attempt==null)) | 1" 2>/dev/null | wc -l | tr -d ' ')
    echo "| $mode | $et | $total | $f1 | $f2 | $f3 | $fother |"
  done
  echo
  echo "## 3. Virhesyiden jakauma (audit)"
  echo '```'
  for mode in diff edit; do
    echo "=== $mode ==="
    files=$(all_audit "$mode")
    if [ -n "$files" ]; then
      cat $files | jq -r 'select(.outcome=="error") | (.error_type // .details.reason // "unknown")' 2>/dev/null | sort | uniq -c | sort -rn
    else
      echo "(ei audit-dataa)"
    fi
    echo
  done
  echo '```'
  echo
  echo "## 4. Kohteet (top 10, check-virheistä)"
  echo '```'
  for mode in diff edit; do
    echo "=== $mode ==="
    files=$(all_audit "$mode")
    if [ -n "$files" ]; then
      cat $files | jq -r '
        select(.event_type=="apply_check" or .event_type=="edit_check") |
        if .event_type=="apply_check" then (.details.diff_paths // [])[] else (.details.path // empty) end
      ' 2>/dev/null | sort | uniq -c | sort -rn | head -10
    else
      echo "(ei audit-dataa)"
    fi
    echo
  done
  echo '```'
  echo
  echo "## 5. Tehtäväkohtainen vertailu"
  echo
  echo "| Tehtävä | Diff | Edit |"
  echo "|---|---|---|"
  while IFS= read -r slug; do
    [ -z "$slug" ] && continue
    ds=$(diff_status "$slug")
    es=$(edit_status "$slug")
    echo "| $slug | $ds | $es |"
  done < <(collect_slugs)
  echo
  echo "## 5b. Edit-metriikat (orchestrate-audit)"
  echo
  echo "| Tehtävä | terminal_status | coverage | reviewer_fb |"
  echo "|---|---|---:|---:|"
  while IFS= read -r slug; do
    [ -z "$slug" ] && continue
    af="$OUT_DIR/edit/audit-$slug.jsonl"
    lf="$LOG_DIR/edit-$slug.out"
    if [ -f "$af" ]; then
      term=$(jq -s -r '[.[] | select(.event_type=="orchestrate") | .details.terminal_status // empty] | first // "-"' "$af" 2>/dev/null || echo "-")
      cov=$(jq -s -r '[.[] | select(.event_type=="orchestrate") | .details.coverage_symbols_count // empty] | first // "-"' "$af" 2>/dev/null || echo "-")
      fb=$(jq -s -r '[.[] | select(.event_type=="orchestrate") | .details.reviewer_feedback_count // empty] | first // empty' "$af" 2>/dev/null || echo "")
    else
      term="-"; cov="-"; fb=""
    fi
    if [ -z "$fb" ]; then fb=$(grep -c "Reviewer rejected the proposed diff" "$lf" 2>/dev/null || echo 0); fi
    echo "| $slug | $term | $cov | $fb |"
  done < <(collect_slugs)
  echo
  echo "## 5c. Fallback-metriikat (2.4, orchestrate-audit)"
  echo
  echo "| Tehtävä | Diff fallback_used | Diff reason | Diff succeeded | Diff fb_events | Edit fallback_used | Edit reason | Edit succeeded | Edit fb_events |"
  echo "|---|---:|---|---:|---:|---:|---|---:|---:|"
  while IFS= read -r slug; do
    [ -z "$slug" ] && continue
    for mode in diff edit; do
      af="$OUT_DIR/$mode/audit-$slug.jsonl"
      if [ -f "$af" ]; then
        fb_used=$(jq -s -r '[.[] | select(.event_type=="orchestrate") | .details.fallback_used // empty] | first // "false"' "$af" 2>/dev/null || echo "false")
        fb_reason=$(jq -s -r '[.[] | select(.event_type=="orchestrate") | .details.fallback_reason // empty] | first // ""' "$af" 2>/dev/null || echo "")
        fb_succ=$(jq -s -r '[.[] | select(.event_type=="orchestrate") | .details.fallback_succeeded // empty] | first // "false"' "$af" 2>/dev/null || echo "false")
        fb_evs=$(jq -s -r '[.[] | select(.event_type=="orchestrate_fallback")] | length' "$af" 2>/dev/null || echo "0")
        [ -z "$fb_reason" ] && fb_reason="-"
      else
        fb_used="-"; fb_reason="-"; fb_succ="-"; fb_evs="-"
      fi
      eval "${mode}_fb_used='$fb_used'"
      eval "${mode}_fb_reason='$fb_reason'"
      eval "${mode}_fb_succ='$fb_succ'"
      eval "${mode}_fb_evs='$fb_evs'"
    done
    echo "| $slug | $diff_fb_used | $diff_fb_reason | $diff_fb_succ | $diff_fb_evs | $edit_fb_used | $edit_fb_reason | $edit_fb_succ | $edit_fb_evs |"
  done < <(collect_slugs)
  echo
  echo "## 6. Mallit, providerit ja aika (trace)"
  echo
  echo "| mode | traceja | kutsuja | LLM-aika yhteensä (ms) | Onnistuneet tarjoajat | Onnistuneet mallit |"
  echo "|---|---:|---:|---:|---|---|"
  for mode in diff edit; do
    files=$(all_trace "$mode")
    if [ -z "$files" ]; then
      echo "| $mode | 0 | 0 | 0 | - | - |"
      continue
    fi
    tcount=$(echo "$files" | grep -c . || echo 0)
    calls=$(cat $files | jq -r 'select(.event=="trace_summary") | .total_calls // 0' 2>/dev/null | awk '{s+=$1} END {print s+0}')
    ms=$(cat $files | jq -r 'select(.event=="trace_summary") | .total_latency_ms // 0' 2>/dev/null | awk '{s+=$1} END {print s+0}')
    providers=$(printf '%s\n' "$files" | while IFS= read -r file; do cat -- "$file"; done | trace_success_values provider)
    models=$(printf '%s\n' "$files" | while IFS= read -r file; do cat -- "$file"; done | trace_success_values model)
    [ -z "$providers" ] && providers="-"
    [ -z "$models" ] && models="-"
    echo "| $mode | $tcount | $calls | $ms | $providers | $models |"
  done
  echo
  echo "### Tehtäväkohtainen aika ja malli"
  echo
  echo "| Tehtävä | Diff kutsut | Diff ms | Diff onnistuneet mallit | Edit kutsut | Edit ms | Edit onnistuneet mallit |"
  echo "|---|---:|---:|---|---:|---:|---|"
  while IFS= read -r slug; do
    [ -z "$slug" ] && continue
    dtf="$OUT_DIR/diff/trace-$slug.jsonl"
    etf="$OUT_DIR/edit/trace-$slug.jsonl"
    echo "| $slug | $(trace_calls "$dtf") | $(trace_total_ms "$dtf") | $(trace_models "$dtf") | $(trace_calls "$etf") | $(trace_total_ms "$etf") | $(trace_models "$etf") |"
  done < <(collect_slugs)
  echo
  echo "## 7. Semanttinen tarkistus (simulated_ok, pytest eristetyssä kopiossa)"
  echo
  if [[ -n "$ruff_baseline" ]]; then
    echo "Tämän ajon hyväksyntä edellyttää myös Ruffin läpäisyä. Lähtöversion löydökset näkyvät osiossa 8."
    echo
  fi
  echo "| Tehtävä | Diff | Edit |"
  echo "|---|---|---|"
  while IFS= read -r slug; do
    [ -z "$slug" ] && continue
    ds=$(diff_status "$slug")
    es=$(edit_status "$slug")
    dsem=$(semantic_check_one diff "$slug" "$ds")
    esem=$(semantic_check_one edit "$slug" "$es")
    echo "| $slug | $dsem | $esem |"
  done < <(collect_slugs)
  echo
  if [[ -n "$ruff_baseline" ]]; then
    echo "## 8. Ruffin lähtöversion löydökset"
    echo
    if ! jq -er '.findings[] | "- \(.path):\(.line) — \(.code) \(.message)"' "$ruff_baseline" 2>/dev/null; then
      echo "Tallennetut Ruff-löydökset eivät ole luettavissa."
    fi
    echo
  fi
  echo "## 9. Provider-vaihdot, 429/rate_limit ja cooldown (trace)"
  echo
  echo "| Tehtävä | Diff sel_fb | Diff failover | Diff 429/rl | Diff cooldown-ohitukset | Edit sel_fb | Edit failover | Edit 429/rl | Edit cooldown-ohitukset |"
  echo "|---|---:|---:|---:|---:|---:|---:|---:|---:|"
  while IFS= read -r slug; do
    [ -z "$slug" ] && continue
    for mode in diff edit; do
      tf="$OUT_DIR/$mode/trace-$slug.jsonl"
      if [ -f "$tf" ]; then
        sel_fb=$(jq -s '[.[] | select(.event=="node_selection_fallback" or .event=="role_selection_fallback")] | length' "$tf" 2>/dev/null || echo 0)
        failover=$(jq -s '[.[] | select(.outcome=="failover")] | length' "$tf" 2>/dev/null || echo 0)
        rl429=$(jq -s '[.[] | select((.http_status==429) or ((.error_code|tostring|ascii_downcase|contains("rate_limit"))) or ((.error_type|tostring|ascii_downcase|contains("rate_limit"))))] | length' "$tf" 2>/dev/null || echo 0)
        cooldown=$(jq -s '[.[] | select(.event=="provider_cooldown_skip")] | length' "$tf" 2>/dev/null || echo 0)
      else
        sel_fb="-"; failover="-"; rl429="-"; cooldown="-"
      fi
      eval "${mode}_sel_fb='$sel_fb'"
      eval "${mode}_failover='$failover'"
      eval "${mode}_rl429='$rl429'"
      eval "${mode}_cooldown='$cooldown'"
    done
    echo "| $slug | $diff_sel_fb | $diff_failover | $diff_rl429 | $diff_cooldown | $edit_sel_fb | $edit_failover | $edit_rl429 | $edit_cooldown |"
  done < <(collect_slugs)
  echo
  echo "### Mallikohtaiset tapahtumat"
  echo
  for mode in diff edit; do
    while IFS= read -r tf; do
      [ -f "$tf" ] || continue
      entries=$(trace_model_events "$tf")
      [ -n "$entries" ] || continue
      name=${tf##*/trace-}
      echo "#### $mode · ${name%.jsonl}"
      echo
      echo "| Tarjoaja | Malli | Tapahtuma | Määrä |"
      echo "|---|---|---|---:|"
      printf '%s\n\n' "$entries"
    done < <(all_trace "$mode")
  done
  echo "## 10. GPU-käyttöaste"
  echo
  echo "Paikallisten NVIDIA-GPU:iden näytteet noin sekunnin välein. Luvut kuvaavat laitteen kokonaiskuormaa ajon aikana."
  echo "Raakanäytteet ja mittausvirheet löytyvät tämän ajon gpu-hakemistosta."
  echo
  echo "| Tila | Tehtävä | GPU-indeksi | Näytteitä | Keskiarvo | Huippu |"
  echo "|---|---|---:|---:|---:|---:|"
  while IFS= read -r slug; do
    [ -n "$slug" ] || continue
    for mode in diff edit; do
      if [[ -f "$OUT_DIR/logs/$mode-$slug.out" ]]; then
        gpu_summary "$mode" "$slug"
      fi
    done
  done < <(collect_slugs)
  echo
  echo "## 11. Johtopäätökset (täytä manuaalisesti)"
  echo
  echo "- [ ] Missä tehtävissä diff/edit tuotti simuloidun muutoksen ilman check-virheitä?"
  echo "- [ ] Oliko simuloitu muutos sisällöllisesti oikein (tarkista \`logs/*.out\`)?"
  echo "- [ ] Menivätkö simulated_ok-muutokset läpi pytest-semantiikkatarkistuksesta?"
  echo "- [ ] Käynnistyikö 2.4 diff→edit-fallback? Mikä syy (\`fallback_reason\`), onnistuiko (\`fallback_succeeded\`), ja paransiko se tulosta vs. pelkkä diff?"
  echo "- [ ] Näkyikö provider-vaihtoja/429/rate_limit/cooldown-ongelmia? Vaikuttivatko ne tulokseen tai latenssiin?"
  echo "- [ ] Toistuivatko samat syyt: \`patch_check_failed\`, \`invalid_json\`, \`old_string_not_found\`, \`old_string_not_unique\`?"
  echo "- [ ] Seuraava askel: promptti/konteksti, edit-moodin JSON/kohdistus, diff-konteksti, fallback-rajaus vai moodin valinta tehtävätyypin mukaan?"

} > "$REPORT"

echo "Raportti: $REPORT"
