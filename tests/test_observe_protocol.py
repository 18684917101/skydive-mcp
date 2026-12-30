"""Run a real MCP transport and monitor against disposable desktop and window fixtures."""

import asyncio
import functools
import json
import shutil
import sys
import tempfile
import unittest
from contextlib import AsyncExitStack
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from test_capture import IMAGE
from test_workers import FAKE

PROJECT = Path(__file__).resolve().parents[1]
FIRST = "org.example.Fixture"
SECOND = "org.example.Other"
PRIVATE = "private-instruction-xyz"
CAPTION = "蓝天测试 131"
REPLY = {"source": "skydive_overlay_ocr", "state": "captured", "text": CAPTION}
OBSERVER = r"""
import json, sys
from pathlib import Path

args = json.load(sys.stdin)
if args.get("preflight"):
    response = {"error": "screen_recording_denied"} if Path("deny").exists() else {"ready": True}
else:
    response = json.loads(Path("page").read_text())
    if args["image"] and "error" not in response:
        response["png"] = IMAGE
    with open("samples", "a") as f:
        print(response.get("text", response.get("error")), file=f)
print(json.dumps(response))
"""
CAPTION_READER = r"""
import sys
from pathlib import Path

with open("caption-starts", "a") as log:
    print(*sys.argv[1:], file=log)
if sys.stdin.buffer.read(2) == b"SF":
    print(Path("caption-response").read_text())
"""


def connected(test):
    @functools.wraps(test)
    async def wrapper(self):
        async with AsyncExitStack() as self.stack:
            self.client = await self.connect()
            try:
                await test(self)
            finally:
                # Let a long-running fixture finish even if an assertion failed.
                if (self.base / "long").exists() and self.run_id:
                    await self.client.call_tool("skydive_stop", {"run_id": self.run_id})

    return wrapper


class ObservationProtocol(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        for file in PROJECT.glob("*.py"):
            shutil.copy(file, self.base)
        engine = self.base / "engine.py"
        source = engine.read_text()
        self.assertIn("Path.home()", source)
        engine.write_text(
            source.replace("Path.home()", "BASE").replace("POLL = 0.26", "POLL = 0.03")
        )
        (self.base / "build").mkdir()
        for name, code in [
            ("SkydiveAX", FAKE),
            ("Observe", f"IMAGE={IMAGE!r}\n" + OBSERVER),
        ]:
            path = self.base / "build" / name
            path.write_text(f"#!{sys.executable}\n" + code)
            path.chmod(0o700)
        self.root = self.base / "Library/Application Support/SkydiveLocalMCP"
        self.run_id = None
        self.options = {
            "targets": [{"bundle_id": FIRST}, {"bundle_id": SECOND}],
            "frontmost": True,
            "image": True,
            "ocr": False,
            "interval_ms": 300,
            "checkpoints": [
                {"name": f"step-{n}", "match_all": [f"query-{n}", "results"]}
                for n in range(7)
            ],
        }

    async def connect(self):
        params = StdioServerParameters(
            command=sys.executable, args=["-I", str(self.base / "server.py")]
        )
        streams = await self.stack.enter_async_context(stdio_client(params))
        client = await self.stack.enter_async_context(ClientSession(*streams))
        await client.initialize()
        return client

    def install_caption_reader(self):
        helper = self.base / "build" / "Caption"
        helper.write_text(f"#!{sys.executable}\n" + CAPTION_READER)
        helper.chmod(0o700)
        (self.base / "caption-response").write_text(json.dumps({"text": CAPTION}))
        return self.base / "caption-starts"

    def page(self, n, *, loading=False, error=None, **fields):
        text = f"query-{n} results private-visible-{n}"
        page = {
            "bundle_id": SECOND if n % 2 else FIRST,
            "window_id": 5 + n % 2,
            "title": "Search",
            "source": "ax",
            "text": text,
            "elements": [{"role": "AXStaticText", "text": text}],
            "loading": loading,
            **fields,
        }
        path = self.base / "next"
        path.write_text(json.dumps({"error": error} if error else page))
        path.replace(self.base / "page")

    async def run_task(self, **overrides):
        response = await self.client.call_tool(
            "skydive_run",
            {
                "request_id": "observe-1",
                "instruction": PRIVATE,
                "mode": "async",
                "timeout_seconds": 45,
                "observation": {**self.options, **overrides},
            },
        )
        self.assertFalse(response.isError, response.content)
        result = response.structuredContent
        if self.run_id is None:
            self.run_id = result.get("run_id")
        return result

    async def call(self, tool, *, client=None, pictures=0, **options):
        if tool != "run" and self.run_id:
            options.setdefault("run_id", self.run_id)
        response = await (client or self.client).call_tool("skydive_" + tool, options)
        self.assertFalse(response.isError, response.content)
        data = response.structuredContent
        self.assertEqual(json.loads(response.content[0].text), data)
        self.assertNotIn(IMAGE, response.content[0].text)
        self.assertEqual(len(response.content) - 1, pictures, data)
        for image in response.content[1:]:
            self.assertEqual((image.mimeType, image.data), ("image/png", IMAGE))
        return data

    async def start(self, **options):
        (self.base / "long").touch()
        self.page(0)
        self.assertEqual((await self.run_task(**options))["status"], "working")

    async def wait_status(self, **expected):
        async with asyncio.timeout(8):
            while True:
                status = await self.call("status")
                self.assertEqual(status["status"], "working", status)
                info = status["observation"]
                if all(info.get(k) == value for k, value in expected.items()):
                    return info
                await asyncio.sleep(0.08)

    async def progress(self, count):
        await self.wait_status(progress={"total": 7, "observed": count})

    async def finish(self):
        (self.base / "long").unlink()
        status = await self.call("status", wait_seconds=6)
        self.assertEqual(status["status"], "ended", status)
        self.assertFalse(status["verified"])

    @connected
    async def test_caption_without_window_observation(self):
        starts = self.install_caption_reader()
        args = {"request_id": "plain", "instruction": PRIVATE}
        done = await self.call("run", **args)
        self.assertEqual(done["status"], "ended")
        self.assertFalse(done["verified"])
        self.assertEqual(done["reply"], REPLY)
        self.assertNotIn("reply", await self.call("status"))
        self.run_id = done["run_id"]
        self.assertEqual((await self.call("status"))["reply"], REPLY)
        report = await self.call("result")
        self.assertNotIn("error", report)
        self.assertFalse(report["verified"])
        self.assertEqual(report["reply"], REPLY)
        self.assertEqual((await self.call("run", **args))["reply"], REPLY)
        conflict = await self.call("run", **args, read_captions=False)
        self.assertEqual(conflict["reason"], "request_id_conflict")
        self.assertEqual(starts.read_text().splitlines(), ["710:001"])
        for path in self.root.glob("*.json"):
            self.assertNotIn(CAPTION, str(json.loads(path.read_text())))

        (self.base / "caption-response").write_text(json.dumps({"text": ""}))
        empty = await self.call("run", request_id="empty", instruction=PRIVATE)
        self.assertEqual(empty["reply"]["state"], "not_observed")
        self.assertNotIn("text", empty["reply"])
        self.assertEqual((await self.call("result"))["reply"], REPLY)

    @connected
    async def test_disabled_or_denied_captions_do_not_block_execution(self):
        starts = self.install_caption_reader()
        disabled = await self.call(
            "run", request_id="off", instruction=PRIVATE, read_captions=False
        )
        self.assertEqual(disabled["status"], "ended")
        self.assertNotIn(CAPTION, str(disabled))
        self.assertFalse(starts.exists())
        (self.base / "caption-response").write_text(
            json.dumps({"error": "screen_recording_denied"})
        )
        denied = await self.call("run", request_id="denied", instruction=PRIVATE)
        self.assertEqual(denied["status"], "ended")
        self.assertEqual(denied["reply"]["state"], "unavailable")
        self.assertEqual(denied["reply"]["error"], "screen_recording_denied")
        self.assertNotIn("text", denied["reply"])
        self.assertEqual(starts.read_text().splitlines(), ["710:001"])

    @connected
    async def test_async_caption_and_observation_across_clients(self):
        self.install_caption_reader()
        await self.start()
        await self.progress(1)
        other = await self.connect()
        for tool in ("status", "result"):
            self.assertNotIn(CAPTION, str(await self.call(tool, client=other)))
        await self.finish()
        status = await self.call("status", client=other)
        report = await self.call("result", client=other)
        self.assertEqual(status["reply"], REPLY)
        self.assertEqual(report["reply"], REPLY)
        self.assertEqual(report["progress"]["observed"], 1)

    @connected
    async def test_sensitive_final_sample_discards_caption(self):
        starts = self.install_caption_reader()
        await self.start(interval_ms=3000)
        await self.wait_status(latest_seq=1)
        self.page(1, error="sensitive_content")
        (self.base / "long").unlink()
        status = await self.call("status", wait_seconds=6)
        self.assertEqual(status["status"], "blocked")
        self.assertEqual(starts.read_text().splitlines(), ["710:001"])
        self.assertNotIn(CAPTION, str(status))
        self.assertNotIn(CAPTION, str(await self.call("result")))
        for path in self.root.rglob("*"):
            if path.is_file():
                data = path.read_bytes()
                self.assertNotIn(CAPTION.encode(), data)
                self.assertNotIn(json.dumps(CAPTION).encode(), data)

    @connected
    async def test_seven_switches_live_reads_and_history(self):
        await self.start()
        await self.progress(1)
        await self.call("observe", pictures=1)
        page = await self.call("read_ui")
        self.assertIn("query-0", page["text"])
        self.assertEqual(page["elements"][0]["role"], "AXStaticText")

        for n in range(1, 7):
            self.page(n)
            await self.progress(n + 1)
        await self.finish()
        report = await self.call("result")
        self.assertFalse(report["verified"])
        self.assertEqual(report["progress"]["total"], 7)
        self.assertEqual(report["progress"]["observed"], 7)
        self.assertNotIn("private-visible-", json.dumps(report))
        details = await self.call("result", include_excerpt=True)
        for n, step in enumerate(details["checkpoints"]):
            self.assertIn(f"private-visible-{n}", step["excerpt"])
            self.assertEqual(step["source"], "ax")
        other = await self.connect()
        self.assertEqual(report, await self.call("result", client=other))
        steps = report["checkpoints"]
        self.assertEqual(len(steps), 7)
        for n, step in enumerate(steps):
            self.assertEqual((step["name"], step["state"]), (f"step-{n}", "observed"))
            page = await self.call("read_ui", seq=step["seq"], client=other)
            self.assertIn(f"query-{n}", page["text"])
            self.assertEqual(page["bundle_id"], SECOND if n % 2 else FIRST)
        for client in (self.client, other):
            await self.call("observe", seq=steps[0]["seq"], client=client, pictures=1)

        seen = []
        for _ in range(30):
            page = await self.call(
                "history", after_seq=seen[-1] if seen else 0, limit=3
            )
            self.assertLessEqual(len(page["events"]), 3)
            if not page["events"]:
                break
            seen.extend(e["seq"] for e in page["events"])
        self.assertEqual(seen, sorted(set(seen)))
        self.assertTrue({s["seq"] for s in steps}.issubset(seen))
        # Only ephemeral evidence may contain the view or requested match text.
        for path in self.root.glob("*.json"):
            for token in (IMAGE, PRIVATE, "query-", "private-visible-"):
                self.assertNotIn(token, path.read_text())

    @connected
    async def test_incomplete_loading_and_lost_window(self):
        await self.start(image=False)
        await self.progress(1)
        self.page(1, loading=True)
        async with asyncio.timeout(6):
            while (self.base / "samples").read_text().count("query-1") < 3:
                await asyncio.sleep(0.1)
        self.page(1, error="window_changed")
        await self.wait_status(last_error="window_changed")
        latest = await self.call("read_ui")
        self.assertEqual(latest["error"], "window_changed")
        self.assertNotIn("text", latest)
        await self.finish()
        result = await self.call("result")
        self.assertFalse(result["verified"])
        self.assertEqual(result["progress"]["observed"], 1)
        self.assertEqual(
            [step["state"] for step in result["checkpoints"]],
            ["observed"] + ["missing"] * 6,
        )
        first = result["checkpoints"][0]["seq"]
        await self.call("observe", seq=first)
        self.assertIn("query-0", (await self.call("read_ui", seq=first))["text"])

    @connected
    async def test_scope_mismatch_never_returns_wrong_page(self):
        target = {"bundle_id": FIRST, "domains": ["example.org"], "window_id": 5}
        await self.start(targets=[target])
        await self.wait_status(last_error="scope_mismatch")
        for n, host, window in [(2, "wrong.example.org", 5), (4, "example.org", 6)]:
            self.page(n, host=host, window_id=window)
            async with asyncio.timeout(6):
                while (self.base / "samples").read_text().count(f"query-{n}") < 2:
                    await asyncio.sleep(0.1)
            self.assertEqual((await self.call("observe"))["error"], "scope_mismatch")
        self.page(6, host="example.org")
        await self.progress(1)
        await self.finish()
        self.assertIn("query-6", (await self.call("read_ui"))["text"])
        for path in (self.root / "observations").iterdir():
            self.assertFalse(path.stat().st_mode & 0o077)
            for n in (0, 2, 4):
                self.assertNotIn(f"private-visible-{n}".encode(), path.read_bytes())

    @connected
    async def test_sensitive_screen_blocks_and_stops(self):
        await self.start()
        await self.progress(1)
        self.page(1, error="sensitive_content")
        status = await self.call("status", wait_seconds=6)
        self.assertEqual(status["status"], "blocked")
        self.assertTrue(status["observation"]["needs_user"])
        self.assertTrue(status["stop_confirmed"])
        result = await self.call("result")
        self.assertEqual(result["error"], "sensitive_content")
        self.assertTrue(result["needs_user"])
        self.assertTrue(result["stop_confirmed"])
        self.assertTrue(result["handoff_ready"])
        self.assertEqual((self.base / "events").read_text().count("submit"), 1)
        self.assertNotIn("text", await self.call("read_ui", seq=1))
        await self.call("observe", seq=1)
        self.assertFalse(list((self.root / "observations").iterdir()))

    @connected
    async def test_unconfirmed_stop_is_not_a_handoff(self):
        program = self.base / "build" / "SkydiveAX"
        program.write_text(
            program.read_text().replace(
                'elif cmd=="stop":',
                'elif cmd=="stop":\n    print(json.dumps({"stop_requested":False})); sys.exit()',
            )
        )
        await self.start()
        await self.progress(1)
        self.page(1, error="sensitive_content")
        status = await self.call("status", wait_seconds=6)
        self.assertEqual(status["status"], "uncertain")
        self.assertFalse(status["handoff_ready"])
        report = await self.call("result")
        self.assertFalse(report["handoff_ready"])
        self.assertTrue(report["needs_user"])

    @connected
    async def test_final_sample_login_reports_blocker(self):
        await self.start(interval_ms=3000)
        await self.wait_status(latest_seq=1)
        self.page(1, error="sensitive_content")
        (self.base / "long").unlink()
        status = await self.call("status", wait_seconds=6)
        self.assertEqual(status["status"], "blocked")
        self.assertTrue(status["handoff_ready"])
        report = await self.call("result")
        self.assertEqual(report["error"], "sensitive_content")
        self.assertTrue(report["needs_user"])
        self.assertNotIn("text", await self.call("read_ui"))

    @connected
    async def test_retries_cannot_expand_scope_and_cancel_discards(self):
        await self.start()
        await self.progress(1)
        self.assertEqual((await self.run_task())["run_id"], self.run_id)
        conflict = await self.run_task(targets=[{"bundle_id": "org.example.New"}])
        self.assertEqual(conflict["reason"], "request_id_conflict")
        self.assertEqual((self.base / "events").read_text().count("submit"), 1)
        self.assertEqual((await self.call("stop"))["status"], "cancelled")
        for tool in ("observe", "read_ui", "history", "result"):
            data = await self.call(tool)
            self.assertNotIn("private-visible-", json.dumps(data))

    @connected
    async def test_permission_denied_before_submit(self):
        (self.base / "deny").touch()
        result = await self.run_task()
        self.assertEqual(result["status"], "blocked")
        self.assertFalse(result["submitted"])
        self.assertEqual(result["observation"]["error"], "screen_recording_denied")
        events = self.base / "events"
        self.assertFalse(events.exists() and "submit" in events.read_text())
        self.assertFalse((self.base / "samples").exists())

    @connected
    async def test_invalid_scope_never_runs(self):
        for options in (
            {"targets": []},
            {"targets": [{"bundle_id": "*"}]},
            {"targets": [{"bundle_id": FIRST, "unexpected": PRIVATE}]},
            {"targets": [{"bundle_id": FIRST, "domains": ["*.example.org"]}]},
            {"targets": [{"bundle_id": FIRST, "title_contains": "   "}]},
            {"targets": [{"bundle_id": FIRST}] * 2},
            {"frontmost": False},
            {"image": 1},
            {"interval_ms": 0},
            {"checkpoints": [{"name": "empty", "match_all": []}]},
            {"checkpoints": [{"name": "step", "match_all": ["   "]}]},
            {"checkpoints": [{"name": "step", "match_all": ["x"]}] * 2},
        ):
            response = await self.client.call_tool(
                "skydive_run",
                {
                    "request_id": "validate-1",
                    "instruction": PRIVATE,
                    "observation": {**self.options, **options},
                },
            )
            self.assertTrue(response.isError, response.content)
            self.assertNotIn(PRIVATE, response.content[0].text)
        self.assertFalse((self.base / "events").exists())
