python -m pip install -e '.[terminal]'

export FORGEPATH_TRACE_FILE="$(mktemp -d)/trace.jsonl"
printf '%s\n' '{"request_id":"demo-1","role":"coder","provider":"demo","model":"testimalli","outcome":"success","latency_ms":235,"input_tokens":120,"output_tokens":40}' \
  > "$FORGEPATH_TRACE_FILE"

forgepath status

(
  sleep 5
  printf '%s\n' '{"request_id":"demo-2","role":"reviewer","provider":"demo","model":"testimalli","outcome":"success","latency_ms":410,"input_tokens":200,"output_tokens":70}' \
    >> "$FORGEPATH_TRACE_FILE"
) &

forgepath monitor
