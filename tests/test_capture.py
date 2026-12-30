"""Real stdio and detached worker; both native executables replaced with offline fixtures."""

import asyncio
import functools
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import AsyncExitStack
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from test_workers import FAKE

import capture

PROJECT = Path(__file__).resolve().parents[1]
IMAGE = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII="
CAMERA = r"""
import json,sys
from pathlib import Path
mode, limit = sys.argv[1:]
Path("started").write_text(mode)
if Path("denied").exists():
    print(json.dumps(dict(error="screen_recording_denied")), flush=True)
    sys.exit(0)
print(json.dumps(dict(ready=True)), flush=True)
if sys.stdin.buffer.read(1) == b"F":
    if Path("lost").exists():
        print(json.dumps(dict(error="window_changed")))
    else:
        n = min(3, int(limit))
        print(json.dumps(dict(samples=8, distinct=3, frame_ms=list(range(n)), png=[IMAGE]*n)))
"""
OPTIONS = {"target": "iphone_mirroring", "mode": "keyframes", "max_frames": 2}


def connected(test):
    @functools.wraps(test)
    async def wrapper(self):
        async with AsyncExitStack() as self.stack:
            self.client = await self.connect()
            await test(self)

    return wrapper


class CaptureProtocol(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        for file in ["server.py", "verification.py", "capture.py", "observation.py"]:
            shutil.copy(PROJECT / file, self.base)
        engine = (PROJECT / "engine.py").read_text().replace("Path.home()", "BASE")
        engine = engine.replace("POLL = 0.26", "POLL = 0.03")
        (self.base / "engine.py").write_text(engine)
        (self.base / "build").mkdir()
        for name, code in [
            ("SkydiveAX", FAKE),
            ("Capture", f"IMAGE={IMAGE!r}\n" + CAMERA),
        ]:
            path = self.base / "build" / name
            path.write_text("#!" + sys.executable + "\n" + code)
            path.chmod(0o700)
        self.root = self.base / "Library/Application Support/SkydiveLocalMCP"

    async def connect(self):
        params = StdioServerParameters(
            command=sys.executable, args=["-I", str(self.base / "server.py")]
        )
        read, write = await self.stack.enter_async_context(stdio_client(params))
        client = await self.stack.enter_async_context(ClientSession(read, write))
        await client.initialize()
        return client

    async def run_task(self, **options):
        return await self.client.call_tool(
            "skydive_run",
            dict(instruction="private-text", request_id="capture-test", **options),
        )

    def assert_images(self, result, n):
        self.assertFalse(result.isError, result.content)
        info = result.structuredContent
        self.assertFalse(info["verified"])
        self.assertEqual(info["capture"]["state"], "included")
        self.assertEqual(len(info["capture"]["frame_ms"]), n)
        self.assertEqual(len(result.content), n + 1)
        for image in result.content[1:]:
            self.assertEqual(
                (image.type, image.mimeType, image.data), ("image", "image/png", IMAGE)
            )
        self.assertNotIn(IMAGE, result.content[0].text)
        self.assertFalse(list((self.root / "captures").glob("*")))

    @connected
    async def test_keyframes_once_and_dedup(self):
        self.assert_images(await self.run_task(capture=OPTIONS), 2)
        retry = await self.run_task(capture=OPTIONS)
        self.assertEqual(len(retry.content), 1)
        self.assertEqual(retry.structuredContent["capture"]["state"], "unavailable")
        conflict = await self.run_task(capture={"mode": "final"})
        self.assertEqual(conflict.structuredContent["reason"], "request_id_conflict")
        self.assertEqual((self.base / "events").read_text().count("submit"), 1)
        for path in self.root.glob("*.json"):
            self.assertNotIn(IMAGE, path.read_text())
            self.assertNotIn("private-text", path.read_text())

    @connected
    async def test_final_cross_client_and_no_lock_while_unread(self):
        start = await self.run_task(capture={"mode": "final"}, wait_seconds=0)
        rid = start.structuredContent["run_id"]
        other = await self.connect()
        async with asyncio.timeout(6):
            while not list((self.root / "captures").glob("*.frames")):
                await asyncio.sleep(0.05)
        await asyncio.sleep(0.15)
        another = await other.call_tool(
            "skydive_run", {"instruction": "next", "request_id": "next"}
        )
        self.assertEqual(another.structuredContent["status"], "ended")
        result = await other.call_tool(
            "skydive_status", {"run_id": rid, "wait_seconds": 5}
        )
        self.assert_images(result, 1)

    @connected
    async def test_explicit_off(self):
        result = await self.run_task(capture={"mode": "off"})
        self.assertEqual(result.structuredContent["status"], "ended")
        self.assertNotIn("capture", result.structuredContent)
        self.assertFalse((self.base / "started").exists())

    @connected
    async def test_denied_blocks_before_submit(self):
        (self.base / "denied").touch()
        result = (await self.run_task(capture=OPTIONS)).structuredContent
        self.assertEqual(result["status"], "blocked")
        self.assertFalse(result["submitted"])
        self.assertEqual(result["capture"]["error"], "screen_recording_denied")
        self.assertNotIn("submit", (self.base / "events").read_text())

    @connected
    async def test_missing_after_submit(self):
        (self.base / "lost").touch()
        result = await self.run_task(capture=OPTIONS)
        self.assertEqual(result.structuredContent["status"], "ended")
        self.assertTrue(result.structuredContent["submitted"])
        self.assertEqual(result.structuredContent["capture"]["error"], "window_changed")
        self.assertEqual(len(result.content), 1)
        self.assertFalse(result.structuredContent["verified"])

    @connected
    async def test_cancel_discards_capture(self):
        (self.base / "long").touch()
        result = await self.run_task(mode="async", capture=OPTIONS)
        rid = result.structuredContent["run_id"]
        result = await self.client.call_tool("skydive_stop", {"run_id": rid})
        self.assertEqual(result.structuredContent["status"], "cancelled")
        self.assertEqual(result.structuredContent["capture"]["state"], "discarded")
        self.assertFalse(list((self.root / "captures").glob("*")))

    @connected
    async def test_validation(self):
        for spec in [
            {},
            {"mode": "fullscreen"},
            {**OPTIONS, "target": "other"},
            {**OPTIONS, "max_frames": 0},
            {**OPTIONS, "max_frames": 5},
            {**OPTIONS, "max_frames": True},
            {**OPTIONS, "path": "/tmp/unknown"},
        ]:
            self.assertTrue((await self.run_task(capture=spec)).isError)
        self.assertFalse((self.base / "events").exists())


class CacheTest(unittest.TestCase):
    def test_private_ttl_and_cleanup(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rid = "sky-" + "a" * 32
            path = capture._path(root, rid)
            self.assertEqual(path.parent.stat().st_mode & 0o777, 0o700)
            untouched = path.with_name("other.frames")
            for file in (path, untouched):
                file.write_text(json.dumps([IMAGE]))
                file.chmod(0o600)
                os.utime(file, (1, 1))
            result = {
                "status": "ended",
                "run_id": rid,
                "capture": {"state": "ready", "frame_ms": [1]},
            }
            self.assertEqual(capture.take(root, result), [])
            self.assertEqual(result["capture"]["state"], "expired")
            self.assertFalse(path.exists())
            path.touch()
            os.utime(path, (1, 1))
            capture.sweep(root)
            self.assertFalse(path.exists())
            self.assertTrue(untouched.exists())
            path.touch()
            os.utime(path, (1, 1))
            capture.expire(root, rid)
            self.assertFalse(path.exists())
            with self.assertRaises(ValueError):
                capture._path(root, "../secret")
