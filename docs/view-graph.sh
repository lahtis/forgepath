#!/bin/sh
set -eu

case "${1:-}" in
    -h|--help)
        printf 'Usage: sh %s [REPO]\n' "$0"
        exit 0
        ;;
esac
if [ "$#" -gt 1 ]; then
    printf 'Usage: sh %s [REPO]\n' "$0" >&2
    exit 2
fi

docs_dir=$(CDPATH= cd "$(dirname "$0")" && pwd)
forgepath="$docs_dir/../.venv/bin/forgepath"
if [ ! -x "$forgepath" ]; then
    forgepath=$(command -v forgepath) || {
        printf 'error: forgepath command not found\n' >&2
        exit 127
    }
fi

exec python3 - "$docs_dir/graph-viewer.html" "$forgepath" "${1:-.}" <<'PY'
from contextlib import nullcontext
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
from shutil import copyfile
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import webbrowser


def stop(_signum, _frame):
    raise SystemExit(0)


signal.signal(signal.SIGTERM, stop)
viewer, forgepath, repo = sys.argv[1:]
live_directory = os.environ.get("FORGEPATH_BENCHMARK_VIEW_DIR")
workspace = nullcontext(live_directory) if live_directory else TemporaryDirectory(prefix="forgepath-graph-")

class ViewerHandler(SimpleHTTPRequestHandler):
    def log_request(self, code="-", size="-"):
        pass

try:
    with workspace as directory:
        output = Path(directory, "graph-export.json")
        subprocess.run([forgepath, "graph", "export", "--repo", repo, "-o", str(output)], check=True)
        copyfile(viewer, Path(directory, "graph-viewer.html"))
        handler = partial(ViewerHandler, directory=directory)
        with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
            url = f"http://127.0.0.1:{server.server_port}/graph-viewer.html"
            if live_directory:
                url += "?live=1"
            print(f"Open {url} (Ctrl+C to stop)", flush=True)
            Thread(target=webbrowser.open, args=(url,), daemon=True).start()
            server.serve_forever()
except subprocess.CalledProcessError as exc:
    sys.exit(exc.returncode)
except KeyboardInterrupt:
    pass
PY
