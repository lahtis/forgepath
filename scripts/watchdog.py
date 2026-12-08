#!/usr/bin/env python3
"""watchdog.py - valvoja yövuoron työlapuille. Ei riippuvuuksia (vain Pythonin vakiokirjasto).

Ajaa komennon ja tappaa sen, jos TYÖ EI ETENE (ei kellon perusteella).
Edistykseksi lasketaan:
  - työkansion muutos (git status + diff, tai tiedostojen aikaleimat jos ei gitiä)
  - sydämenlyöntitiedoston sisällön tai aikaleiman muutos (--heartbeat)
  - uusi tulostusrivi, vain jos annat --output-counts (oletuksena EI lasketa,
    koska kehässä pyörivä malli tulostaa koko ajan mutta ei etene)

Esimerkki:
  python3 watchdog.py --workdir ~/vault/projekti --stall 600 -- hermes run tyolappu.md

Paluukoodit:
  0 = työ valmistui   1 = työ päättyi virheeseen   2 = JUMI (tapettu)
  3 = kokonaisaikaraja täyttyi (vain jos annoit --max-total)
"""
import argparse
import hashlib
import json
import os
import signal
import subprocess
import sys
import threading
import time
import urllib.request
from datetime import datetime


def log(msg, logfile):
    line = f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')} {msg}"
    print(line, flush=True)
    if logfile:
        with open(logfile, "a", encoding="utf-8") as f:
            f.write(line + "\n")


def workdir_fingerprint(workdir):
    """Tiiviste työkansion tilasta. Muuttuu, kun tiedostot muuttuvat."""
    h = hashlib.sha256()
    if os.path.isdir(os.path.join(workdir, ".git")):
        for args in (["status", "--porcelain"], ["diff"]):
            try:
                out = subprocess.run(
                    ["git", "-C", workdir] + args,
                    capture_output=True, timeout=30,
                ).stdout
                h.update(out)
            except Exception:
                pass
        # uudet (untracked) tiedostot: ota mukaan koko ja aikaleima
        try:
            out = subprocess.run(
                ["git", "-C", workdir, "ls-files", "--others", "--exclude-standard"],
                capture_output=True, timeout=30, text=True,
            ).stdout.splitlines()
            for rel in out:
                try:
                    st = os.stat(os.path.join(workdir, rel))
                    h.update(f"{rel}:{st.st_size}:{st.st_mtime_ns}".encode())
                except OSError:
                    pass
        except Exception:
            pass
    else:
        for root, dirs, files in os.walk(workdir):
            dirs[:] = [d for d in dirs if d not in (".git", "__pycache__", "node_modules")]
            for name in files:
                p = os.path.join(root, name)
                try:
                    st = os.stat(p)
                    h.update(f"{p}:{st.st_size}:{st.st_mtime_ns}".encode())
                except OSError:
                    pass
    return h.hexdigest()


def heartbeat_fingerprint(path):
    if not path or not os.path.exists(path):
        return ""
    try:
        st = os.stat(path)
        with open(path, "rb") as f:
            data = f.read(4096)
        return f"{st.st_mtime_ns}:{hashlib.sha256(data).hexdigest()}"
    except OSError:
        return ""


def notify(url, text, logfile):
    if not url:
        return
    try:
        req = urllib.request.Request(url, data=text.encode("utf-8"), method="POST")
        urllib.request.urlopen(req, timeout=10)
    except Exception as e:
        log(f"ilmoitus epäonnistui: {e}", logfile)


def kill_group(proc, logfile):
    try:
        pgid = os.getpgid(proc.pid)
        os.killpg(pgid, signal.SIGTERM)
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            os.killpg(pgid, signal.SIGKILL)
            proc.wait(timeout=10)
    except ProcessLookupError:
        pass
    except Exception as e:
        log(f"tappo epäonnistui: {e}", logfile)


def main():
    ap = argparse.ArgumentParser(
        description="Tappaa komennon, jos työ ei etene.",
        epilog="Komento annetaan kahden viivan jälkeen: watchdog.py [valinnat] -- komento args",
    )
    ap.add_argument("--workdir", default=".", help="kansio, jonka muutoksia seurataan (oletus: .)")
    ap.add_argument("--stall", type=int, default=600, help="sekuntia ilman edistystä ennen tappoa (oletus 600)")
    ap.add_argument("--poll", type=int, default=15, help="tarkistusväli sekunteina (oletus 15)")
    ap.add_argument("--heartbeat", help="tiedosto, jota työntekijä päivittää edetessään")
    ap.add_argument("--output-counts", action="store_true", help="laske uusi tulostus edistykseksi")
    ap.add_argument("--max-total", type=int, default=0, help="kokonaisaikaraja sekunteina (0 = ei rajaa)")
    ap.add_argument("--log", default="watchdog.log", help="lokitiedosto (oletus watchdog.log)")
    ap.add_argument("--status-json", help="kirjoita lopputulos tähän JSON-tiedostoon (aamuraporttia varten)")
    ap.add_argument("--notify-url", help="esim. https://ntfy.sh/oma-topic - POST jumista")
    ap.add_argument("cmd", nargs=argparse.REMAINDER, help="-- komento")
    a = ap.parse_args()

    cmd = a.cmd[1:] if a.cmd and a.cmd[0] == "--" else a.cmd
    if not cmd:
        ap.error("anna ajettava komento kahden viivan (--) jälkeen")
    workdir = os.path.abspath(os.path.expanduser(a.workdir))
    if not os.path.isdir(workdir):
        ap.error(f"työkansiota ei löydy: {workdir}")

    log(f"käynnistetään: {' '.join(cmd)} (stall={a.stall}s, workdir={workdir})", a.log)
    t_start = time.time()
    proc = subprocess.Popen(
        cmd, cwd=workdir, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, bufsize=1, start_new_session=True,  # oma prosessiryhmä -> koko puu voidaan tappaa
    )

    state = {"last_output": time.time(), "lines": 0}

    def pump():
        for line in proc.stdout:
            sys.stdout.write(line)
            sys.stdout.flush()
            state["lines"] += 1
            state["last_output"] = time.time()

    threading.Thread(target=pump, daemon=True).start()

    last_fp = (workdir_fingerprint(workdir), heartbeat_fingerprint(a.heartbeat))
    last_progress = time.time()
    last_lines = 0
    result, reason = None, ""

    while True:
        try:
            code = proc.wait(timeout=a.poll)
            result = "ok" if code == 0 else "error"
            reason = f"exit {code}"
            break
        except subprocess.TimeoutExpired:
            pass

        now = time.time()
        fp = (workdir_fingerprint(workdir), heartbeat_fingerprint(a.heartbeat))
        progressed = fp != last_fp
        if a.output_counts and state["lines"] != last_lines:
            progressed = True
        last_lines = state["lines"]

        if progressed:
            last_fp, last_progress = fp, now
        idle = int(now - last_progress)

        if idle >= a.stall:
            reason = (f"JUMI: ei edistystä {idle}s (tulostusta viimeksi "
                      f"{int(now - state['last_output'])}s sitten, rivejä {state['lines']})")
            log(reason + " -> tapetaan", a.log)
            kill_group(proc, a.log)
            result = "stalled"
            break
        if a.max_total and now - t_start >= a.max_total:
            reason = f"kokonaisaikaraja {a.max_total}s täyttyi"
            log(reason + " -> tapetaan", a.log)
            kill_group(proc, a.log)
            result = "timeout"
            break

    elapsed = int(time.time() - t_start)
    log(f"valmis: {result} ({reason}), kesto {elapsed}s", a.log)

    if a.status_json:
        with open(a.status_json, "w", encoding="utf-8") as f:
            json.dump({"result": result, "reason": reason, "elapsed_s": elapsed,
                       "cmd": cmd, "finished": datetime.now().isoformat(timespec="seconds")},
                      f, ensure_ascii=False, indent=2)
    if result in ("stalled", "timeout"):
        notify(a.notify_url, f"Yövuoro: {result} - {' '.join(cmd)[:80]}", a.log)

    sys.exit({"ok": 0, "error": 1, "stalled": 2, "timeout": 3}[result])


if __name__ == "__main__":
    main()
