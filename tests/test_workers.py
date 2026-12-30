"""Exercise a real detached worker and real flock with a private fake adapter."""

import importlib.util
import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

import engine

FAKE = r"""
import json,sys,time
from pathlib import Path
cmd=json.load(sys.stdin)["command"]
state=Path("state")
s=state.read_text() if state.exists() else "closed"
if cmd!="inspect":
    with open("events","a") as log: print(cmd,file=log)
reply={"instance":"710:001"}
if cmd=="inspect":
    if s=="working" and time.time()-state.stat().st_mtime>0.45 and not Path("long").exists():
        s="idle"
        state.write_text(s)
    reply.update(state=s, draft=False, text_mode=True, focused=True)
elif cmd=="launch": state.write_text("idle")
elif cmd=="submit":
    state.write_text("working")
    reply["posted"]=True
elif cmd=="stop":
    state.write_text("idle")
    reply["stop_requested"]=True
elif cmd=="quit":
    state.write_text("closed")
    reply["exited"]=True
print(json.dumps(reply))
"""


class Detached(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        path = self.base / "engine.py"
        # A test-only copy with isolated home and binary. Never execute the installed helper.
        source = Path(engine.__file__).read_text()
        source = source.replace("Path.home()", "BASE")
        source = source.replace("POLL = 0.26", "POLL = 0.03")
        path.write_text(source)
        (self.base / "observation.py").write_text(
            (Path(engine.__file__).parent / "observation.py").read_text()
        )
        (self.base / "capture.py").write_text(
            Path(engine.screenshots.__file__).read_text()
        )
        helper = self.base / "build" / "SkydiveAX"
        helper.parent.mkdir()
        helper.write_text("#!" + sys.executable + "\n" + FAKE)
        helper.chmod(0o700)
        spec = importlib.util.spec_from_file_location("private_engine", path)
        self.app = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.app)
        self.assertTrue(self.app.ROOT.is_relative_to(self.base))
        self.assertEqual(self.app.NATIVE, helper)

    def events(self):
        return (self.base / "events").read_text().splitlines()

    def test_no_client_then_dedup(self):
        result = subprocess.run(
            [
                sys.executable,
                "-c",
                'import engine,json;print(json.dumps(engine.run("secret-test","job-1",mode="async")))',
            ],
            cwd=self.base,
            check=True,
            capture_output=True,
            text=True,
        )
        rid = json.loads(result.stdout)["run_id"]
        self.assertEqual(self.app.run("other", "job-2")["status"], "busy")
        done = self.app.status(rid, wait_seconds=6)
        self.assertEqual(done["status"], "ended")
        self.assertEqual(done["application"], "exited")
        self.assertEqual(self.app.run("secret-test", "job-1"), done)
        self.assertEqual(
            self.app.run("other", "job-1")["reason"], "request_id_conflict"
        )
        self.assertEqual(self.events(), ["launch", "submit", "quit"])
        for f in self.app.ROOT.iterdir():
            self.assertNotIn(b"secret-test", f.read_bytes())

    def test_short_wait_is_not_cancellation(self):
        (self.base / "long").touch()
        rid = self.app.run("test", "job-1", wait_seconds=0.01)["run_id"]
        for _ in range(60):
            if self.app.status(rid)["status"] == "working":
                break
            time.sleep(0.05)
        self.assertEqual(self.app.status(rid)["status"], "working")
        self.assertEqual(self.app.stop("unknown")["status"], "not_found")
        self.assertEqual(self.app.stop(rid)["status"], "cancelled")
        self.assertEqual(self.events(), ["launch", "submit", "stop", "quit"])

    def test_missing_worker_cannot_resubmit(self):
        self.app._init()
        rid = "sky-" + self.app._key("job-1")[:32]
        self.app._write(
            self.app._path(rid),
            {
                "run_id": rid,
                "status": "submitting",
                "fingerprint": self.app._key("job-1\0text"),
            },
        )
        self.app._write(self.app.ROOT / "current", {"id": rid})
        self.assertEqual(self.app.run("text", "job-1")["status"], "uncertain")
        self.assertFalse((self.base / "events").exists())

    def test_orphan_cannot_return_cached_window(self):
        self.app._init()
        rid = "sky-" + self.app._key("lost")[:32]
        cache = self.app.views.Session(self.app.ROOT, rid, {"checkpoints": []})
        cache.record({"text": "private-text"})
        self.app._write(
            self.app._path(rid),
            {"run_id": rid, "status": "working", "observation": {"state": "observing"}},
        )
        result, images = self.app.read_observation("read_ui", rid)
        self.assertFalse(images)
        self.assertEqual(result["execution"], "uncertain")
        self.assertNotIn("text", result)
        self.assertFalse(list(cache.folder.iterdir()))
        self.assertEqual(self.app.status(rid)["observation"]["state"], "discarded")
