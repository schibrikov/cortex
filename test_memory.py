import concurrent.futures
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from memory import Denied, Memory


class VaultTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.m = Memory(self.root, ["private", "family"], "test")
        self.m.init()
        self.note = ("private", "notes/server.md")
        self.first = self.m.write(*self.note, "# Server\n\nOriginal text.  \n", "new")

    def test_round_trip(self):
        first = self.m.read(*self.note)
        noop = self.m.write(*self.note, first["markdown"], first["revision"])
        self.assertFalse(noop["changed"])
        self.assertEqual(noop["commit"], self.first["commit"])
        second = self.m.write(*self.note, "# New text", first["revision"])
        with self.assertRaises(Denied):
            self.m.write(*self.note, "# Stale edit", first["revision"])
        self.assertEqual(len(self.m.history(*self.note)), 2)
        old = self.m.read(*self.note, commit=self.first["commit"])
        self.assertEqual(first, old)
        self.m.write(*self.note, old["markdown"], second["revision"])
        self.assertEqual(first, self.m.read(*self.note))
        self.assertEqual(len(self.m.history(*self.note)), 3)
        self.assertEqual(self.m.git(self.root / "private", "remote"), "")
        self.assertEqual(self.m.git(self.root / "private", "status", "--porcelain"), "")

    def test_scope_and_paths(self):
        m = Memory(self.root, ["family"], "other")
        self.assertEqual(m.search("Original"), [])
        with self.assertRaises(Denied):
            m.read(*self.note)
        with self.assertRaises(Denied):
            m.write(*self.note, "test", "new")
        (self.root / "family/link").symlink_to(self.root / "private/notes")
        for path in (
            "../private/server.md",
            "/private/server.md",
            "link/server.md",
            ".git/config",
            "bad.txt",
        ):
            with self.assertRaises(Denied):
                m.write("family", path, "bad", "new")
        with self.assertRaises(Denied):
            m.read("family", "link/server.md")

    def test_same_revision_cannot_be_overwritten(self):
        def write(i):
            try:
                self.m.write(*self.note, str(i), self.first["revision"])
                return True
            except Denied:
                return False

        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            self.assertEqual(sum(pool.map(write, range(4))), 1)
        self.assertEqual(len(self.m.history(*self.note)), 2)

    def test_failed_commit_rolls_back(self):
        git = self.m.git

        def fail(root, *args):
            if args[0] == "commit":
                raise subprocess.CalledProcessError(1, "git")
            return git(root, *args)

        with (
            patch.object(self.m, "git", side_effect=fail),
            self.assertRaises(subprocess.CalledProcessError),
        ):
            self.m.write(*self.note, "lost", self.first["revision"])
        self.assertEqual(self.first["revision"], self.m.read(*self.note)["revision"])
        self.assertEqual(git(self.root / "private", "status", "--porcelain"), "")
