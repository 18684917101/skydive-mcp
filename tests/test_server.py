"""Exercise a real stdio session, isolated from the real desktop engine."""

import asyncio
import functools
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

PROJECT = Path(__file__).resolve().parents[1]
STUB = """
import threading
from pathlib import Path
ROOT = Path(__file__).parent / "unused"

running, stopped = threading.Event(), threading.Event()

def run(instruction, request_id, mode, timeout_seconds, wait_seconds, capture=None, read_captions=True):
    if instruction == "private_error":
        raise RuntimeError(instruction)
    if instruction == "block":
        running.set()
        return {"stopped": stopped.wait(5)}
    return dict(run_id=request_id, mode=mode, timeout=timeout_seconds,
                wait=wait_seconds, instruction=instruction)

def status(run_id, wait_seconds):
    return {"running": running.is_set(), "id": run_id, "wait": wait_seconds}

def stop(run_id):
    stopped.set()
    return {"stop_id": run_id}
"""


def with_client(test):
    @functools.wraps(test)
    async def wrapper(self):
        # Use a copy of the protocol module so no test can import the desktop engine.
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name)
        shutil.copy(PROJECT / "server.py", folder)
        shutil.copy(PROJECT / "verification.py", folder)
        shutil.copy(PROJECT / "capture.py", folder)
        shutil.copy(PROJECT / "observation.py", folder)
        (folder / "engine.py").write_text(STUB, encoding="utf-8")
        params = StdioServerParameters(
            command=sys.executable, args=["-I", str(folder / "server.py")]
        )
        async with (
            stdio_client(params) as (read, write),
            ClientSession(read, write) as client,
        ):
            self.client = client
            self.initialized = await client.initialize()
            await test(self)

    return wrapper


class ProtocolTest(unittest.IsolatedAsyncioTestCase):
    async def call(self, name, **kwargs):
        result = await self.client.call_tool("skydive_" + name, kwargs)
        self.assertFalse(result.isError, result.content)
        self.assertEqual(result.structuredContent, json.loads(result.content[0].text))
        return result.structuredContent

    @with_client
    async def test_tools_and_modes(self):
        self.assertIn("Skydive", self.initialized.instructions)
        self.assertIn("微信", self.initialized.instructions)
        self.assertIn("reply.text", self.initialized.instructions)
        specs = {tool.name: tool for tool in (await self.client.list_tools()).tools}
        reports = {
            "skydive_observe",
            "skydive_read_ui",
            "skydive_history",
            "skydive_result",
        }
        self.assertEqual(
            set(specs), {"skydive_run", "skydive_stop", "skydive_status"} | reports
        )
        for tool in reports:
            self.assertTrue(specs[tool].annotations.readOnlyHint)
        self.assertTrue(specs["skydive_status"].annotations.readOnlyHint)
        self.assertFalse(specs["skydive_run"].annotations.readOnlyHint)
        self.assertFalse(specs["skydive_run"].inputSchema["additionalProperties"])
        self.assertEqual(
            await self.call("status"), {"id": None, "running": False, "wait": 0}
        )
        text = "多行中文\n🪂"
        self.assertEqual(
            await self.call("run", instruction=text, request_id="sync:1"),
            {
                "instruction": text,
                "run_id": "sync:1",
                "mode": "sync",
                "timeout": 120,
                "wait": 25,
            },
        )
        reply = await self.call(
            "run",
            instruction="🪂" * 4000,
            request_id="async:1",
            mode="async",
            timeout_seconds=600,
            wait_seconds=0,
        )
        self.assertEqual(reply["mode"], "async")
        self.assertEqual(reply["timeout"], 600)

    @with_client
    async def test_validation_and_private_errors(self):
        params = {"instruction": "private_error", "request_id": "id"}
        for override in [
            {},
            {"instruction": " "},
            {"instruction": "🪂" * 4001},
            {"instruction": "a\0b"},
            {"request_id": "id\n"},
            {"request_id": "x" * 97},
            {"timeout_seconds": 4},
            {"timeout_seconds": 601},
            {"wait_seconds": 45.1},
            {"wait_seconds": False},
            {"read_captions": "false"},
            {"mode": "other"},
            {"anything_else": True},
        ]:
            args = {**params, **override}
            with self.subTest(keys=override.keys()):
                result = await self.client.call_tool("skydive_run", args)
                self.assertTrue(result.isError)
                self.assertNotIn("private_error", result.content[0].text)
        self.assertTrue((await self.client.call_tool("skydive_stop", {})).isError)
        self.assertTrue(
            (await self.client.call_tool("skydive_status", {"run_id": "../"})).isError
        )

    @with_client
    async def test_wait_does_not_block_status_or_stop(self):
        pending = asyncio.create_task(
            self.call("run", instruction="block", request_id="job")
        )
        async with asyncio.timeout(3):
            while not (await self.call("status", run_id="job"))["running"]:
                await asyncio.sleep(0.02)
            self.assertEqual(await self.call("stop", run_id="job"), {"stop_id": "job"})
            self.assertEqual(await pending, {"stopped": True})


if __name__ == "__main__":
    unittest.main()
