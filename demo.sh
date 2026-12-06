python -m pip install -e '.[terminal]'

export FORGEPATH_TRACE_FILE="$(mktemp -d)/trace.jsonl"
printf '%s\n' '{"request_id":"demo-1","role":"coder","provider":"demo","model":"testimalli","outcome":"success","latency_ms":235,"input_tokens":120,"output_tokens":40}' \
  > "$FORGEPATH_TRACE_FILE"

forgepath status

(
  sleep 5
  printf '%s\n' \
    '{"request_id":"demo-2","role":"reviewer","provider":"demo","model":"testimalli","outcome":"error","http_status":429,"error_code":"rate_limit","latency_ms":410}' \
    '{"request_id":"demo-2","event":"circuit_open","provider":"demo","model":"testimalli","timestamp":'"$(date +%s)"',"cooldown_seconds":30,"error_code":"rate_limit"}' \
    '{"request_id":"demo-3","event":"provider_cooldown_skip","provider":"demo","model":"testimalli","role":"reviewer"}' \
    '{"request_id":"demo-3","role":"reviewer","provider":"demo-fallback","model":"varamalli","outcome":"success","latency_ms":390,"input_tokens":200,"output_tokens":70}' \
    >> "$FORGEPATH_TRACE_FILE"
) &

forgepath monitor
