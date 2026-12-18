"""Integration test against a temporary installation with no network or credentials."""

import json
import shutil
import sys
import tempfile
import unittest
from contextlib import asynccontextmanager
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


@asynccontextmanager
async def connect(root, profile):
    command = StdioServerParameters(
        command=sys.executable, args=[str(root / "cortex.py"), profile]
    )
    async with stdio_client(command) as streams, ClientSession(*streams) as session:
        await session.initialize()
        yield session


class MCPTests(unittest.IsolatedAsyncioTestCase):
    async def test_handoff(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for name in ("cortex.py", "memory.py"):
                shutil.copyfile(Path(__file__).with_name(name), root / name)
            note = {"vault": "work", "path": "demo.md"}
            async with connect(root, "owner") as writer:
                self.assertEqual(len((await writer.list_tools()).tools), 5)
                saved = await writer.call_tool(
                    "memory_write",
                    {
                        **note,
                        "markdown": "Recheck the preview build.",
                        "expected_revision": "new",
                    },
                )
                self.assertFalse(saved.isError)
            async with connect(root, "owner") as reader:
                found = await reader.call_tool("memory_search", {"query": "preview"})
                self.assertEqual(
                    json.loads(found.content[0].text)[0]["path"], "demo.md"
                )
                memory = await reader.call_tool("memory_read", note)
                self.assertEqual(
                    json.loads(memory.content[0].text)["markdown"],
                    "Recheck the preview build.",
                )
                history = await reader.call_tool("memory_history", note)
                self.assertEqual(len(json.loads(history.content[0].text)), 1)
                result = await reader.call_tool(
                    "run_python", {"code": 'len(search("preview"))'}
                )
                self.assertEqual(json.loads(result.content[0].text), 1)
            async with connect(root, "personal") as restricted:
                self.assertTrue(
                    (await restricted.call_tool("memory_read", note)).isError
                )
                blocked = await restricted.call_tool(
                    "run_python", {"code": 'read("work", "demo.md")'}
                )
                self.assertTrue(blocked.isError)
