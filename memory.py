"""Small Markdown vaults, with independent Git history and process-safe writes."""

import fcntl
import hashlib
import os
import re
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path


class Denied(ValueError):
    pass


class Memory:
    def __init__(self, base, vaults, actor):
        self.base, self.vaults, self.actor = Path(base), tuple(vaults), actor

    def git(self, root, *args, raw=False):
        env = {
            "PATH": "/usr/bin:/bin",
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_CEILING_DIRECTORIES": str(self.base),
        }
        result = subprocess.check_output(
            [
                "/usr/bin/git",
                "-c",
                "core.hooksPath=/dev/null",
                "-c",
                f"user.name=Cortex {self.actor}",
                "-c",
                f"user.email={self.actor}@cortex.invalid",
                *args,
            ],
            cwd=root,
            env=env,
            stderr=subprocess.PIPE,
            text=False,
        )
        return result if raw else result.decode().strip()

    @contextmanager
    def locked(self, vault, write=False):
        if vault not in self.vaults:
            raise Denied("Vault unavailable")
        root = self.base / vault
        if root.is_symlink() or not root.is_dir():
            raise Denied("Vault unavailable")
        with (self.base / (vault + ".lock")).open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX if write else fcntl.LOCK_SH)
            yield root

    def init(self):
        self.base.mkdir(mode=0o700, parents=True, exist_ok=True)
        for vault in self.vaults:
            (self.base / vault).mkdir(mode=0o700, exist_ok=True)
            with self.locked(vault, True) as root:
                if not (root / ".git").exists():
                    self.git(root, "init", "-q", "-b", "main")

    @staticmethod
    def target(root, path):
        if (
            not re.fullmatch(
                r"(?:[a-zA-Z0-9][a-zA-Z0-9_-]*/){0,5}[a-zA-Z0-9][a-zA-Z0-9_-]*\.md",
                path,
            )
            or len(path) > 180
        ):
            raise Denied("Use a relative Markdown path like home/server.md")
        file = root / path
        if file.resolve() != file or (file.exists() and not file.is_file()):
            raise Denied("Invalid path")
        return file

    @staticmethod
    def revision(data):
        return hashlib.sha256(data).hexdigest() if data is not None else "new"

    def read(self, vault, path, commit=None):
        with self.locked(vault) as root:
            file = self.target(root, path)
            if commit is not None:
                if not re.fullmatch("[a-f0-9]{40}", commit):
                    raise Denied("Use a full commit from memory_history")
                try:
                    data = self.git(root, "show", commit + ":" + path, raw=True)
                except subprocess.CalledProcessError:
                    raise Denied("Unknown revision")
            elif file.exists():
                data = file.read_bytes()
            else:
                raise Denied("No such note")
            return {
                "vault": vault,
                "path": path,
                "revision": self.revision(data),
                "markdown": data.decode(),
            }

    def history(self, vault, path):
        with self.locked(vault) as root:
            self.target(root, path)
            history = self.git(root, "log", "-20", "--format=%H %aI %an", "--", path)
            return history.splitlines()

    def search(self, query="", vault=None, limit=10):
        terms = set(re.findall(r"[\w]+", query.casefold()))
        hits = []
        for name in self.vaults if vault is None else [vault]:
            with self.locked(name) as root:
                for file in sorted(root.rglob("*.md")):
                    path = file.relative_to(root).as_posix()
                    try:
                        self.target(root, path)
                    except Denied:
                        continue
                    body = file.read_text()
                    text = body.casefold()
                    title = (
                        name + "/" + path + " " + body.partition("\n")[0]
                    ).casefold()
                    rank = sum(3 * (t in title) + (t in text) for t in terms)
                    if terms and not rank:
                        continue
                    start = max(
                        0,
                        min((text.find(t) for t in terms if t in text), default=0) - 50,
                    )
                    hits.append(
                        (
                            rank,
                            {
                                "vault": name,
                                "path": path,
                                "excerpt": body[start : start + 300],
                            },
                        )
                    )
        return [item for _, item in sorted(hits, key=lambda hit: -hit[0])[:limit]]

    @staticmethod
    def replace(file, data):
        fd, tmp = tempfile.mkstemp(dir=file.parent)
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, file)
        finally:
            Path(tmp).unlink(missing_ok=True)

    def write(self, vault, path, markdown, expected_revision):
        data = markdown.encode()
        if not markdown.strip() or len(data) > 32768 or b"\x00" in data:
            raise Denied("Provide 1 to 32768 bytes of Markdown")
        with self.locked(vault, True) as root:
            file = self.target(root, path)
            if self.git(root, "status", "--porcelain"):
                raise Denied(
                    "Vault has uncommitted changes. Inspect the repository before writing."
                )
            old = file.read_bytes() if file.exists() else None
            if self.revision(old) != expected_revision:
                raise Denied("Revision changed. Read the current note before editing.")
            if data != old:
                file.parent.mkdir(parents=True, exist_ok=True)
                self.replace(file, data)
                try:
                    self.git(root, "add", "--", path)
                    self.git(
                        root,
                        "commit",
                        "-qm",
                        ("Create " if old is None else "Update ") + path,
                        "--",
                        path,
                    )
                except subprocess.CalledProcessError:
                    if old is None:
                        file.unlink()
                    else:
                        self.replace(file, old)
                    self.git(root, "reset", "-q", "--", path)
                    raise
            return {
                "vault": vault,
                "path": path,
                "changed": data != old,
                "revision": self.revision(data),
                "commit": self.git(root, "rev-parse", "HEAD"),
            }
