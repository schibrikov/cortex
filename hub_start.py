import json
import os
from pathlib import Path

os.umask(0o077)
root = Path(__file__).resolve().parent
os.chdir(root / "hub")
env = json.loads((root / "hub.env").read_text())
env["PATH"] = (
    str(Path.home() / ".local/bin") + ":/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"
)
os.execve(
    env.pop("NODE_BINARY"),
    ["node", "node_modules/@samanhappy/mcphub/dist/index.js"],
    {**os.environ, **env},
)
