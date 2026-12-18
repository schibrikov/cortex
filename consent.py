"""Ephemeral loopback helper. No provider credentials or OAuth URLs in stdout or access logs."""

import secrets
import select
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import httpx

providers = {
    "notion": "mcp.notion.com",
    "linear": "mcp.linear.app",
    "supabase": "api.supabase.com",
    "grafana": "mcp.grafana.com",
    "sentry": "mcp.sentry.dev",
}
host = "127.0.0.1:34732"
prefix = "/" + secrets.token_urlsafe(24) + "/"
client = httpx.Client(
    base_url="http://127.0.0.1:34731/api/servers/",
    headers={"Authorization": "Bearer " + Path("hub.key").read_text()},
    timeout=12,
    trust_env=False,
)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.headers.get("Host") != host or self.path != prefix:
            return self.send_error(404)
        status = {s["name"]: s["status"] for s in client.get("").json()["data"]}
        page = """<!doctype html><meta charset=utf-8><title>Cortex connections</title>
        <style>body{font:18px system-ui;max-width:560px;margin:9vh auto;padding:24px;color:#152924}form{display:flex;justify-content:space-between;align-items:center;padding:18px 0;border-bottom:1px solid #d5dedc}button{background:#155948;color:white;border:0;border-radius:8px;font:inherit;padding:8px 17px}p{line-height:1.55}</style>
        <h1>Connect your accounts</h1><p>Choose an account for each service you want to share with your coding agents. Review its permissions in the new tab. Return here and refresh to check progress.</p>"""
        for name in providers:
            action = (
                "Connected"
                if status.get(name) == "connected"
                else "<button>Sign in</button>"
            )
            page += f'<form method="post" target="_blank" action="{prefix}{name}">{name.title()} {action}</form>'
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(page.encode())

    def do_POST(self):
        name = self.path.removeprefix(prefix)
        if (
            self.headers.get("Host") != host
            or self.headers.get("Origin") != "http://" + host
            or self.path != prefix + name
            or name not in providers
        ):
            return self.send_error(404)
        data = client.post(name + "/oauth/authorize", json={}).json().get("data") or {}
        link = data.get("authorizationUrl", "")
        if urlsplit(link).netloc != providers[name] or not link.startswith("https://"):
            return self.send_error(
                409, "Refresh the connections page to check this account."
            )
        self.send_response(303)
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Location", link)
        self.end_headers()


with ThreadingHTTPServer(("127.0.0.1", 34732), Handler) as server:
    # Browser preconnects may sit idle. Keep the deadline and SSH EOF independent
    # of request handling, so closing the tunnel also frees the remote port.
    server.timeout = 0
    print("http://" + host + prefix, flush=True)
    end = time.monotonic() + 3600
    while (remaining := end - time.monotonic()) > 0:
        ready, _, _ = select.select([server, sys.stdin], [], [], remaining)
        if not ready or sys.stdin in ready:
            break
        server.handle_request()
