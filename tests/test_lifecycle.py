"""Exercise the worker used by both modes without starting a desktop application."""

import unittest
from unittest.mock import patch

import engine

TASK = "仅用于模拟测试的临时指令"


class Clock:
    def time(self):
        return 1800000000 + self.now

    now = 1000.0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class Desktop:
    """The panel stays idle until submitted and works for several observations."""

    def __init__(self, initial="closed", after="idle", quit_error=False):
        self.state = initial
        self.after = after
        self.quit_error = quit_error
        self.actions = []
        self.working_polls = 0
        self.instance = "41:100"

    def __call__(self, command, **kwargs):
        if command == "inspect":
            if self.state == "working":
                self.working_polls += 1
                if self.working_polls > 4:
                    self.state = self.after
                    if self.after == "replaced":
                        self.instance, self.state = "41:101", "idle"
            view = {
                "installed": True,
                "trusted": True,
                "unlocked": self.state != "locked",
                "state": self.state,
                "text_mode": True,
            }
            if self.state not in ("closed", "locked"):
                view.update(
                    instance=self.instance, focused=True, draft=self.state == "draft"
                )
                if self.state == "draft":
                    view["state"] = "idle"
            return view
        self.actions.append(command)
        if command == "launch":
            self.state = "idle"
            return {"instance": self.instance}
        if kwargs.get("instance") != self.instance:
            raise AssertionError("Command does not target the expected application")
        if command == "submit":
            if kwargs.get("instruction") != TASK:
                raise AssertionError("Unexpected instruction")
            self.state = "idle" if self.after == "never_started" else "working"
            return {"posted": True}
        if command == "stop":
            self.state = "idle"
            return {"stop_requested": True}
        if command == "quit":
            if self.quit_error:
                return {"error": "exit_unconfirmed"}
            self.state = "closed"
            return {"exited": True}
        raise AssertionError(command)


class LifecycleTest(unittest.TestCase):
    def simulate(self, desktop, *, cancel_after=None, timeout=15):
        record = {"run_id": "x"}
        snapshots = []

        def save():
            snapshots.append(repr(record))

        def cancelled():
            return cancel_after is not None and desktop.working_polls >= cancel_after

        with (
            patch.object(engine, "native", side_effect=desktop),
            patch.object(engine, "time", Clock()),
        ):
            engine.execute(TASK, record, save, cancelled, timeout)
        self.assertNotIn(TASK, repr(snapshots))
        self.assertFalse(record["verified"])
        return record

    def test_cold_start_and_cleanup_without_client_polling(self):
        desktop = Desktop()
        record = self.simulate(desktop)
        self.assertEqual(desktop.actions, ["launch", "submit", "quit"])
        self.assertEqual(record["status"], "ended")
        self.assertEqual(record["application"], "exited")

    def test_manual_app_is_borrowed_and_preserved(self):
        desktop = Desktop(initial="idle")
        record = self.simulate(desktop)
        self.assertEqual(desktop.actions, ["submit"])
        self.assertEqual(record["status"], "ended")
        self.assertEqual(record["application"], "preserved")

    def test_unavailable_or_occupied_does_not_change_desktop(self):
        for state in ("locked", "working", "voice", "draft", "usage_paused"):
            with self.subTest(state=state):
                desktop = Desktop(initial=state, after=state)
                self.assertEqual(self.simulate(desktop)["status"], "blocked")
                self.assertEqual(desktop.actions, [])

    def test_cancel_before_start_does_not_open_anything(self):
        desktop = Desktop()
        self.assertEqual(self.simulate(desktop, cancel_after=0)["status"], "cancelled")
        self.assertEqual(desktop.actions, [])

    def test_cancel_stops_own_task_but_only_quits_owned_app(self):
        for initial, expected in (
            ("closed", ["launch", "submit", "stop", "quit"]),
            ("idle", ["submit", "stop"]),
        ):
            with self.subTest(initial=initial):
                desktop = Desktop(initial=initial, after="working")
                self.assertEqual(
                    self.simulate(desktop, cancel_after=2)["status"], "cancelled"
                )
                self.assertEqual(desktop.actions, expected)

    def test_timeout_and_usage_pause_never_resubmit(self):
        for state, expected in (("working", "timed_out"), ("usage_paused", "blocked")):
            with self.subTest(state=state):
                desktop = Desktop(after=state)
                self.assertEqual(self.simulate(desktop, timeout=5)["status"], expected)
                self.assertEqual(desktop.actions, ["launch", "submit", "stop", "quit"])

    def test_posted_without_observed_activity_cannot_confirm_completion(self):
        desktop = Desktop(after="never_started")
        record = self.simulate(desktop)
        self.assertEqual(record["status"], "uncertain")
        self.assertEqual(desktop.actions, ["launch", "submit", "quit"])

    def test_takeover_or_pid_reuse_preserves_application(self):
        for state in ("draft", "replaced", "voice"):
            with self.subTest(state=state):
                desktop = Desktop(after=state)
                record = self.simulate(desktop)
                self.assertEqual(desktop.actions, ["launch", "submit"])
                self.assertEqual(record["application"], "preserved")
                self.assertEqual(record["status"], "uncertain")

    def test_quit_failure_is_visible(self):
        desktop = Desktop(quit_error=True)
        record = self.simulate(desktop)
        self.assertEqual(desktop.actions, ["launch", "submit", "quit"])
        self.assertEqual(record["application"], "exit_unconfirmed")


class InterruptedSession(unittest.TestCase):
    def test_caption_requires_final_ownership_and_cannot_break_cleanup(self):
        for takeover in (False, True):
            desktop = Desktop()
            idle = 0

            def observe(cmd, desktop=desktop, takeover=takeover, **kwargs):
                nonlocal idle
                view = desktop(cmd, **kwargs)
                if desktop.working_polls and view.get("state") == "idle":
                    idle += 1
                    if takeover and idle == 4:  # final ownership check
                        view["state"] = "working"
                return view

            record = {"read_captions": True, "run_id": "sky-" + "b" * 32}
            with (
                self.subTest(takeover=takeover),
                patch.object(engine, "native", side_effect=observe),
                patch.object(engine, "time", Clock()),
                patch.object(engine.screenshots, "CaptionReader") as reader,
                patch.object(engine.views, "_store") as store,
            ):
                if takeover:
                    reader.return_value.result.return_value = {"text": "new task"}
                else:
                    reader.return_value.result.side_effect = RuntimeError("reader")
                engine.execute(TASK, record, lambda: None, lambda: False, 15)
                reader.return_value.close.assert_called_once()
                store.assert_not_called()
                self.assertEqual(record["status"], "ended")
                self.assertEqual(record["reply"]["state"], "unavailable")
                self.assertEqual(
                    record["application"], "preserved" if takeover else "exited"
                )

    def test_stop_not_sent_to_followup(self):
        app = Desktop()
        original = app.__call__
        count = 0

        def observe(cmd, **kw):
            nonlocal count
            response = original(cmd, **kw)
            if (
                cmd == "inspect"
                and app.working_polls
                and response.get("state") == "idle"
            ):
                count += 1
                if count > 1:
                    response["state"] = "working"
            return response

        record = {}
        with (
            patch.object(engine, "native", side_effect=observe),
            patch.object(engine, "time", Clock()),
        ):
            engine.execute(TASK, record, lambda: None, lambda: False, 15)
        self.assertEqual(record["status"], "uncertain")
        self.assertEqual(record["application"], "preserved")
        self.assertEqual(app.actions, ["launch", "submit"])

    def test_cancel_during_focus(self):
        app = Desktop()

        def observe(cmd, **kw):
            if cmd == "submit":
                return {"error": "cancel_before_return"}
            return app(cmd, **kw)

        record = {}
        with (
            patch.object(engine, "native", side_effect=observe),
            patch.object(engine, "time", Clock()),
        ):
            engine.execute(TASK, record, lambda: None, lambda: False, 15)
        self.assertEqual(record["status"], "cancelled")
        self.assertFalse(record["submitted"])
        self.assertEqual(app.actions, ["launch", "quit"])
