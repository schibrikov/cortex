"""One-time provisioning on macOS. Reads only the selected remote server definitions on stdin."""

import base64
import hashlib
import json
import os
import plistlib
import secrets
import shutil
import subprocess
import sys
from pathlib import Path

os.umask(0o077)
root = Path(__file__).resolve().parent
os.chdir(root)
cfg = root / "hub" / "mcp_settings.json"
plist = Path.home() / "Library/LaunchAgents/local.cortex.mcphub.plist"
if any(p.exists() for p in (cfg, plist, root / "hub.key", root / "hub.env")):
    raise SystemExit("Already configured")
node = shutil.which("node")
if (
    not node
    or not (root / "hub/node_modules/@samanhappy/mcphub/dist/index.js").is_file()
):
    raise SystemExit("Install Node.js and MCPHub first")
plist.parent.mkdir(parents=True, exist_ok=True)
servers = json.load(sys.stdin)
key = secrets.token_urlsafe(32)
env = {
    "MCPHUB_HOST": "127.0.0.1",
    "PORT": "34731",
    "NODE_BINARY": node,
    "INSTALL_BASE_URL": "http://localhost:34731",
    "MCPHUB_SETTING_PATH": str(cfg),
    "NODE_ENV": "production",
    "JWT_SECRET": secrets.token_hex(40),
    "ADMIN_PASSWORD": secrets.token_urlsafe(28),
    "MCPHUB_CREDENTIAL_ENCRYPTION_KEY": base64.b64encode(
        secrets.token_bytes(32)
    ).decode(),
}
for conf in servers.values():
    conf["type"] = "streamable-http"
    if "headers" in conf:
        script = """import {encryptServerSecretRecord} from './node_modules/@samanhappy/mcphub/dist/utils/serverSecretEncryption.js';
import fs from 'node:fs'; console.log(JSON.stringify(encryptServerSecretRecord('headers', JSON.parse(fs.readFileSync(0,'utf-8')))));"""
        conf["headers"] = json.loads(
            subprocess.check_output(
                ["node", "--input-type=module", "-e", script],
                cwd="hub",
                env={**os.environ, **env},
                input=json.dumps(conf["headers"]).encode(),
            )
        )
(root / "hub.key").write_text(key)
(root / "hub.env").write_text(json.dumps(env))
cfg.write_text(
    json.dumps(
        {
            "mcpServers": servers,
            "users": [],
            "bearerKeys": [
                {
                    "id": secrets.token_hex(16),
                    "name": "cortex",
                    "enabled": True,
                    "kind": "system",
                    "accessType": "all",
                    "allowedServers": [],
                    "allowedGroups": [],
                    "tokenHash": hashlib.sha256(key.encode()).hexdigest(),
                    "tokenPrefix": key[:12],
                }
            ],
            "systemConfig": {
                "routing": {"enableBearerAuth": True},
                "oauthServer": {"enabled": False},
                "smartRouting": {"enabled": False},
            },
        },
        indent=2,
    )
)

with plist.open("wb") as f:
    plistlib.dump(
        {
            "Label": "local.cortex.mcphub",
            "WorkingDirectory": str(root / "hub"),
            "ProgramArguments": [
                str(root / ".venv/bin/python"),
                str(root / "hub_start.py"),
            ],
            "RunAtLoad": True,
            "KeepAlive": True,
            "ThrottleInterval": 20,
            "StandardErrorPath": str(root / "hub.log"),
            "StandardOutPath": str(root / "hub.log"),
        },
        f,
    )
subprocess.run(
    ["launchctl", "bootstrap", "gui/" + str(os.getuid()), str(plist)], check=True
)
