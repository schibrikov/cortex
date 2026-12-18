#!/bin/bash
set -eu
umask 077
cd "$(dirname "$0")"
exec /usr/bin/python3 - "$@" <<'PY'
import os
import signal
import subprocess
import sys
import urllib.request
import webbrowser
from pathlib import Path

base = Path.home() / '.local/share/cortex'
base.mkdir(mode=0o700, parents=True, exist_ok=True)
urlfile = base / 'connect.url'
prefix = 'http://127.0.0.1:34732/'
open_browser = '--no-open' not in sys.argv
destination = os.environ.get('CORTEX_SSH_HOST')
if not destination or destination.startswith('-'):
    raise SystemExit('Set CORTEX_SSH_HOST to your SSH host alias first.')
cmd = [
    '/usr/bin/ssh', '-T', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
    '-o', 'ExitOnForwardFailure=yes',
    '-o', 'ConnectTimeout=10', '-o', 'ServerAliveInterval=30',
    '-L', 'localhost:34731:127.0.0.1:34731', '-L', '127.0.0.1:34732:127.0.0.1:34732',
    destination,
    'cd ~/projects/cortex && exec .venv/bin/python consent.py',
]

if urlfile.is_file():
    existing = urlfile.read_text()
    if existing.startswith(prefix):
        try:
            with urllib.request.urlopen(existing, timeout=3) as resp:
                if resp.status == 200:
                    if open_browser:
                        webbrowser.open(existing)
                    sys.exit()
        except OSError:
            pass

def stop(*_):
    raise KeyboardInterrupt

url = None
with subprocess.Popen(cmd, stdout=subprocess.PIPE, stdin=subprocess.PIPE, text=True) as tunnel:
    try:
        signal.signal(signal.SIGHUP, stop)
        signal.signal(signal.SIGTERM, stop)
        url = tunnel.stdout.readline().strip()
        if not url.startswith(prefix):
            raise SystemExit('Could not establish the private tunnel.')
        urlfile.write_text(url)
        print('Keep this window open during sign-in. Press Ctrl-C to close. Expires in one hour.', flush=True)
        if open_browser:
            webbrowser.open(url)
        if tunnel.wait(timeout=3600) != 0:
            raise SystemExit('SSH disconnected. Run connect.command to reconnect.')
    except subprocess.TimeoutExpired:
        print('Sign-in tunnel expired. Run connect.command to reopen it.')
    except KeyboardInterrupt:
        print('Closing sign-in tunnel.')
    finally:
        if url and urlfile.exists() and urlfile.read_text() == url:
            urlfile.unlink(missing_ok=True)
        # EOF stops the remote helper. SSH can linger on an open forwarded socket.
        tunnel.stdin.close()
        try:
            tunnel.wait(timeout=2)
        except subprocess.TimeoutExpired:
            tunnel.terminate()
            try:
                tunnel.wait(timeout=2)
            except subprocess.TimeoutExpired:
                tunnel.kill()
PY
