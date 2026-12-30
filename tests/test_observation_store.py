"""Storage and evidence semantics, without starting native helpers."""

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import observation as obs

RID = "sky-" + "a" * 32


class EvidenceTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.record = {
            "run_id": RID,
            "status": "working",
            "observation": {"state": "observing"},
        }
        self.options = {
            "checkpoints": [{"name": "商品", "match_all": ["Coffee", "¥ 15"]}],
        }
        self.session = obs.Session(self.root, RID, self.options)

    def add(self, text, **fields):
        self.session.record(
            {"text": text, "window_id": 1, "bundle_id": "test.app", **fields}
        )

    def query(self, tool, **params):
        return obs.read(self.root, self.record, tool, **params)[0]

    def test_expiry_and_crash_sweep(self):
        self.add("sample")
        folder = self.session.folder
        self.assertEqual(folder.stat().st_mode & 0o777, 0o700)
        sentinel = folder / "unrelated.index"
        sentinel.write_text("unrelated")
        os.utime(sentinel, (0, 0))
        old = folder / f"{RID}.1"
        os.utime(old, (0, 0))
        obs.sweep(self.root)
        self.assertTrue(old.exists())
        with patch.object(obs.time, "time", return_value=time.time() + obs.TTL + 1):
            self.assertNotIn("text", self.query("read_ui"))
            obs.sweep(self.root)
        self.assertEqual(list(folder.iterdir()), [sentinel])

    def test_reply_lease_without_an_observation_index(self):
        saved = obs.store_reply(self.root, RID, {"text": "字幕原文"})
        self.assertNotIn("text", saved)
        record = {"run_id": RID, "status": "ended", "reply": saved}
        path = self.session.folder / (RID + ".reply")
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(obs.reply(self.root, record)["text"], "字幕原文")
        self.assertNotIn("text", obs.reply(self.root, dict(record, status="uncertain")))
        with patch.object(obs.time, "time", return_value=time.time() + obs.TTL + 1):
            self.assertNotIn("text", obs.reply(self.root, record))
            obs.expire(self.root, RID)
        self.assertFalse(path.exists())

    def test_reply_cache_and_helper_fail_closed(self):
        for bad in (
            None,
            {},
            {"error": "private", "text": "secret"},
            {"text": "a" * 4001},
        ):
            info = obs.store_reply(self.root, RID, bad)
            self.assertEqual(
                info, {"source": "skydive_overlay_ocr", "state": "unavailable"}
            )
        self.assertFalse(list(self.session.folder.iterdir()))
        saved = obs.store_reply(self.root, RID, {"text": "private"})
        path = self.session.folder / (RID + ".reply")
        path.chmod(0o644)
        record = {"run_id": RID, "status": "ended", "reply": saved}
        self.assertNotIn("text", obs.reply(self.root, record))
        os.utime(path, (0, 0))
        obs.sweep(self.root)
        self.assertFalse(path.exists())

    def test_reject_symlink_and_public_permissions(self):
        self.add("private")
        sample = self.session.folder / f"{RID}.1"
        sample.chmod(0o644)
        self.assertNotIn("text", self.query("read_ui"))
        other = self.root / "external"
        sample.rename(other)
        other.chmod(0o600)
        sample.symlink_to(other)
        self.assertNotIn("text", self.query("read_ui"))
        obs.discard(self.root, RID)
        self.assertTrue(other.is_file())
        self.session.folder.chmod(0o755)
        with self.assertRaises(PermissionError):
            obs.Session(self.root, RID, self.options)

    def test_reject_unscoped_identifier(self):
        with self.assertRaises(ValueError):
            obs.Session(self.root, "../escape", self.options)

    def test_two_stable_reads_and_separate_visual_history(self):
        self.add("coffee   ¥ 15", loading=True)
        self.add("coffee   ¥ 15", loading=True)
        self.add("coffee   ¥ 15", png="frame1")
        self.assertEqual(self.query("result")["progress"]["observed"], 0)
        self.add("coffee   ¥ 15", png="frame2")
        self.assertEqual(self.query("result")["progress"]["observed"], 1)
        self.assertEqual(self.query("result")["checkpoints"][0]["seq"], 3)
        self.assertFalse(self.query("result")["verified"])
        self.assertEqual(obs.read(self.root, self.record, "observe")[1], ["frame2"])
        self.assertEqual(
            obs.read(self.root, self.record, "observe", seq=2)[1], ["frame1"]
        )

    def test_window_switch_breaks_stability(self):
        self.add("COFFEE ¥ 15")
        self.add("COFFEE ¥ 15", window_id=2)
        self.session.record({"error": "domain_not_allowed"})
        self.add("COFFEE ¥ 15", window_id=2)
        self.assertEqual(self.query("result")["coverage"], "incomplete")
        self.assertEqual(self.query("result")["gaps"], 1)

    def test_eviction_prefers_evidence_and_reports_dropped(self):
        with patch.object(obs, "MAX_EVENTS", 3):
            self.add("coffee ¥ 15")
            self.add("coffee ¥ 15")
            for n in range(8):
                self.add("view" + str(n))
        self.assertEqual([e["seq"] for e in self.query("history")["events"]], [1, 8, 9])
        self.assertEqual(self.query("history")["dropped"], 6)
        self.assertEqual(self.query("read_ui", seq=2)["error"], "not_retained")
        with patch.object(obs, "MAX_BYTES", 100):
            self.add("later")
        self.assertEqual(self.query("result")["progress"]["observed"], 0)
        self.assertNotIn("seq", self.query("result")["checkpoints"][0])
        self.assertEqual(self.query("read_ui")["text"], "later")

    def test_errors_never_repeat_old_view(self):
        self.add("coffee ¥ 15")
        self.session.record({"error": "frontmost_not_allowed"})
        self.assertEqual(self.query("observe")["error"], "frontmost_not_allowed")
        self.assertNotIn("text", self.query("read_ui"))
        summary = obs.summary(self.root, self.record)
        self.assertNotIn("商品", str(summary))
        self.assertNotIn("coffee", str(summary))
        self.session.close(False)
        self.assertEqual(list(self.session.folder.iterdir()), [])

    def test_search_history_cannot_complete_multiple_steps(self):
        rules = [{"name": k, "match_all": [k, "results"]} for k in ("Tea", "Coffee")]
        self.session = obs.Session(self.root, RID, {"checkpoints": rules})
        for _ in range(2):
            self.add("Tea Coffee results")
        self.assertTrue(self.query("result")["last"]["ambiguous"])
        self.assertEqual(self.query("result")["progress"]["observed"], 0)
        for _ in range(2):
            self.add(
                "Tea results",
                elements=[
                    {"role": "AXSearchField", "text": "Tea"},
                    {"role": "AXStaticText", "text": "results"},
                ],
            )
        self.assertEqual(self.query("result")["progress"]["observed"], 0)

    def test_query_in_title_and_result_in_body(self):
        self.options["checkpoints"][0]["title_contains"] = "搜索页"
        for _ in range(2):
            self.add("Coffee ¥ 15", title="Recent")
        self.assertEqual(self.query("result")["progress"]["observed"], 0)
        for _ in range(2):
            self.add("Coffee ¥ 15", title="搜索页 - coffee")
        self.assertEqual(self.query("result")["progress"]["observed"], 1)

    def test_report_requires_an_available_evidence_file(self):
        for _ in range(2):
            self.add("hello " * 100 + "Coffee ¥ 15 " + "after " * 100)
        step = self.query("result", include_excerpt=True)["checkpoints"][0]
        self.assertIn("Coffee ¥ 15", step["excerpt"])
        self.assertLessEqual(len(step["excerpt"]), 240)
        (self.session.folder / f"{RID}.1").unlink()
        self.assertEqual(self.query("result")["coverage"], "incomplete")
        self.assertNotIn(
            "excerpt", self.query("result", include_excerpt=True)["checkpoints"][0]
        )
