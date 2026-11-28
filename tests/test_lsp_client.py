import subprocess
import sys
import time

import pytest

from coding_agent.core.lsp_client import LspServerConfig, SimpleLspClient


def test_silent_lsp_is_timed_out_and_reaped(tmp_path, monkeypatch):
    processes = []
    real_popen = subprocess.Popen

    def capture_process(*args, **kwargs):
        process = real_popen(*args, **kwargs)
        processes.append(process)
        return process

    monkeypatch.setattr(subprocess, "Popen", capture_process)
    command = [sys.executable, "-c", "import time; time.sleep(3)"]
    client = SimpleLspClient(LspServerConfig(command, tmp_path.as_uri()), timeout=0.1)
    started = time.monotonic()
    with pytest.raises(TimeoutError, match="initialize timed out"):
        client.start()
    assert time.monotonic() - started < 2
    assert client.proc is None
    assert processes[0].returncode is not None


def test_lsp_distinguishes_server_requests_and_reopens_documents(tmp_path):
    server = """
import json
import sys

stdin, stdout = sys.stdin.buffer, sys.stdout.buffer


def read_message():
    headers = {}
    while (line := stdin.readline()) != b'\\r\\n':
        if not line:
            return None
        name, value = line.split(b':', 1)
        headers[name.lower()] = value.strip()
    return json.loads(stdin.read(int(headers[b'content-length'])))


def write_message(message):
    body = json.dumps(message).encode('utf-8')
    stdout.write(f'Content-Length: {len(body)}\\r\\n\\r\\n'.encode('ascii') + body)
    stdout.flush()


opened = False
while (msg := read_message()) is not None:
    method = msg.get('method')
    if method == 'initialize':
        assert msg['params']['capabilities']['workspace']['applyEdit'] is False
        write_message({'jsonrpc': '2.0', 'id': msg['id'], 'method': 'workspace/applyEdit'})
        assert read_message()['error']['code'] == -32601
    if method == 'textDocument/didOpen':
        opened = True
    if method == 'exit':
        break
    if 'id' in msg:
        write_message({'jsonrpc': '2.0', 'id': msg['id'], 'result': opened})
"""
    path = tmp_path / "example.py"
    path.write_text("x = 1\n", encoding="utf-8")
    client = SimpleLspClient(LspServerConfig([sys.executable, "-c", server], tmp_path.as_uri()), timeout=2)
    for _ in range(2):
        client.start()
        process = client.proc
        try:
            assert client.definition(path, 1, 0) is True
        finally:
            client.stop()
        assert process.returncode == 0
