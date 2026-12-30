"""Local run ledger, single-desktop admission and one detached monitor per request."""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path

BASE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path.insert(0, str(BASE))
import capture as screenshots
import observation as views

NATIVE = BASE / "build" / "SkydiveAX"
ROOT = Path.home() / "Library" / "Application Support" / "SkydiveLocalMCP"
POLL = 0.26
ID = re.compile(r"[A-Za-z0-9._:-]{1,96}", re.ASCII)
FINAL = {"ended", "blocked", "cancelled", "timed_out", "uncertain", "error"}


# An interrupted run is never silently resubmitted, even after the client reconnects.
def native(command: str, **fields) -> dict:
    try:
        proc = subprocess.run(
            [NATIVE],
            input=json.dumps(
                dict(command=command, **fields), ensure_ascii=False
            ).encode(),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=10,
            check=True,
        )
        out = json.loads(proc.stdout)
        if isinstance(out, dict):
            return out
    except (OSError, subprocess.SubprocessError, ValueError):
        pass
    return {"error": "adapter_unavailable"}


def execute(
    instruction: str,
    record: dict,
    save: Callable,
    cancelled: Callable,
    timeout_seconds: int,
    observation=None,
):
    """Mutate only this request. A timeout waiting for a reply is NOT a cancellation."""
    start = time.monotonic()
    deadline = start + timeout_seconds
    owned, instance, posted, seen = False, None, False, False
    takeover = False
    revealed = False
    idle = 0
    observer = None
    monitor = None
    captions = None

    def update(**values):
        record.update(values)
        save()

    def done(outcome, reason):
        record.update(status=outcome, reason=reason)

    def seconds():
        return round(time.monotonic() - start, 3)

    def check(s):
        return s.get("state", s.get("error", "unknown"))

    def recover():
        # Only a confirmed idle instance can release a caption for this task.
        if not instance:
            return
        record["application"] = (
            "preserved" if not owned or takeover else "exit_unconfirmed"
        )
        if takeover:
            return
        activity = native("inspect")
        state = check(activity)
        # Startup may still be settling when a new task is cancelled.
        if owned and not posted and activity.get("instance") == instance:
            if state == "hidden" and not revealed:
                native("show", instance=instance)
            for _ in range(18):
                if (
                    state not in ("unknown", "hidden", "transition")
                    or activity.get("draft")
                    or activity.get("instance") != instance
                ):
                    break
                time.sleep(POLL)
                activity = native("inspect")
                state = check(activity)
        if state == "closed":
            record["application"] = "exited"
            if posted and monitor:
                record["stop_confirmed"] = True
            return
        if (
            activity.get("instance") != instance
            or activity.get("draft")
            or state == "voice"
        ):
            record["cleanup_reason"] = "ownership_uncertain"
            return
        if posted and seen and idle and state == "working":
            record.update(application="preserved", cleanup_reason="possible_new_task")
            return
        if (
            posted
            and record["status"] in {"cancelled", "timed_out", "blocked", "error"}
            and state in {"working", "usage_paused"}
        ):
            stopped = native("stop", instance=instance)
            record["stop_requested"] = bool(stopped.get("stop_requested"))
            if not record["stop_requested"]:
                record["cleanup_reason"] = stopped.get("error", "stop_unconfirmed")
                return
            for _ in range(18):
                time.sleep(POLL)
                activity = native("inspect")
                state = check(activity)
                if (
                    activity.get("instance") != instance
                    or activity.get("draft")
                    or state in {"idle", "voice", "closed"}
                ):
                    break
            record["stop_confirmed"] = state == "closed" or (
                state == "idle"
                and activity.get("instance") == instance
                and activity.get("draft") is False
            )
        elif monitor and posted and state == "idle" and activity.get("draft") is False:
            record["stop_confirmed"] = True
        if not owned:
            return state == "idle" and activity.get("draft") is False
        if state == "closed":
            record["application"] = "exited"
        elif (
            state == "idle"
            and activity.get("instance") == instance
            and activity.get("draft") is False
        ):
            result = native("quit", instance=instance)
            if result.get("exited"):
                record["application"] = "exited"
                return True
            else:
                record["cleanup_reason"] = result.get("error", "exit_unconfirmed")
        else:
            record["cleanup_reason"] = "cannot_confirm_idle"

    record.update(
        status="preparing", application="unchanged", submitted=False, verified=False
    )
    try:
        if cancelled():
            return done("cancelled", "before_start")
        if observation is not None:
            monitor = views.Session(ROOT, record["run_id"], observation)
            err = monitor.prepare()
            if err:
                record["observation"].update(
                    state="failed", error=err, needs_user=err in views.DENIED
                )
                return done("blocked", err)
        snap = native("inspect")
        if check(snap) == "closed":
            result = native("launch")
            instance = result.get("instance")
            if not instance:
                record["application"] = "launch_unconfirmed"
                return done("blocked", result.get("error", "launch_failed"))
            owned = True
        else:
            instance = snap.get("instance")
            if not instance:
                return done("blocked", check(snap))
        update(
            instance=instance,
            launched_by_mcp=owned,
            application="managed" if owned else "preserved",
        )
        # Require stable empty text controls. Only reveal a hidden panel for a new instance.
        idle = 0
        revealed = False
        while True:
            if cancelled():
                return done("cancelled", "before_submit")
            if time.monotonic() >= min(start + 10, deadline):
                return done("blocked", "launcher_timeout")
            state = check(snap)
            if state == "closed" and owned and not snap.get("instance"):
                pass
            elif snap.get("instance") != instance:
                takeover = True
                return done(
                    "blocked", state if not snap.get("instance") else "instance_changed"
                )
            elif snap.get("draft") or state in {"working", "usage_paused", "voice"}:
                takeover = True
                return done("blocked", "draft_present" if snap.get("draft") else state)
            elif state == "hidden" and owned and not revealed:
                result = native("show", instance=instance)
                if not result.get("shown"):
                    return done("blocked", result.get("error", "cannot_show"))
                revealed = True
            elif state == "idle" and snap.get("text_mode") is False:
                return done("blocked", "select_text_mode_first")
            elif state == "idle" and snap.get("draft") is False:
                idle += 1
                if idle >= 2:
                    break
            elif not owned:
                return done("blocked", state)
            else:
                idle = 0
            time.sleep(POLL)
            snap = native("inspect")
        if "capture" in record:
            info = record["capture"]
            observer = screenshots.Session(ROOT, record["run_id"], info)
            started = time.monotonic()
            try:
                observer.start()
            except screenshots.ERRORS as exc:
                code = screenshots.error_code(exc)
                info.update(state="failed", error=code)
                return done("blocked", code)
            info.update(
                state="observing", ready_seconds=round(time.monotonic() - started, 3)
            )
            if time.monotonic() >= deadline:
                return done("timed_out", "before_submit")
        # Persist the intent before crossing the only boundary that can send Return.
        update(status="submitting", submitted=None, ready_seconds=seconds())
        if cancelled():
            record["submitted"] = False
            return done("cancelled", "before_submit")
        # Cancel before Return if the caller stopped the task while focus was settling.
        submit_fields = {"instance": instance, "instruction": instruction}
        submit_fields["expires"] = time.time() + max(0.0, deadline - time.monotonic())
        if record.get("fingerprint"):
            submit_fields["cancel_path"] = str(
                _path(record["run_id"]).with_suffix(".cancel")
            )
        if record.get("read_captions"):
            # Snapshot old drawings during focus checks, before a short task can
            # reply. No further sampling until the signed submit shows activity.
            captions = screenshots.CaptionReader(instance)
        result = native("submit", **submit_fields)
        if not result.get("posted"):
            reason = result.get("error", "submit_unknown")
            if reason == "expired_before_return":
                record["submitted"] = False
                return done("timed_out", reason)
            if reason == "cancel_before_return":
                record["submitted"] = False
                return done("cancelled", reason)
            if reason not in {
                "adapter_unavailable",
                "submit_unknown",
                "draft_mismatch",
                "cannot_post",
            }:
                record["submitted"] = False
                return done("blocked", reason)
            return done("uncertain", reason)
        posted = True
        update(status="awaiting_activity", posted_seconds=seconds())
        idle = 0
        unknown_since = None
        while True:
            snap = native("inspect")
            state = check(snap)
            now = time.monotonic()
            if state == "closed":
                return done("uncertain", "closed_during_run")
            if snap.get("instance") and snap["instance"] != instance:
                takeover = True
                return done("uncertain", "instance_changed")
            if (
                snap.get("draft")
                and not seen
                and seconds() - record["posted_seconds"] < 0.65
            ):
                time.sleep(POLL)
                continue
            if state == "voice" or snap.get("draft") or snap.get("text_mode") is False:
                takeover = True
                return done("uncertain", "voice_or_draft")
            if snap.get("slow_connection"):
                record["slow_connection"] = True
            if seen and idle and state == "working":
                takeover = True
                return done("uncertain", "possible_new_task")
            if state == "usage_paused":
                return done("blocked", "usage_paused")
            if cancelled():
                return done("cancelled", "requested")
            if monitor and monitor.failure:
                return done("blocked", monitor.failure)
            if now >= deadline:
                return done("timed_out", "runtime_limit")
            if state == "working":
                if not seen:
                    seen = True
                    if captions:
                        captions.start_sampling()
                    if monitor:
                        monitor.thread.start()
                        record["observation"].update(state="observing")
                    update(status="working", submitted=True, started_seconds=seconds())
                idle = 0
                unknown_since = None
            elif state == "idle":
                idle += 1
                unknown_since = None
                if seen and idle >= 3:
                    if captions:
                        captions.finish_sampling()
                    return done("ended", "activity_finished_verify_target")
                if not seen and seconds() - record["posted_seconds"] > 6:
                    return done("uncertain", "no_activity_confirmed")
            else:
                idle = 0
                unknown_since = unknown_since or now
                if now - unknown_since > 6:
                    return done("uncertain", state)
            time.sleep(POLL)
    except Exception:  # noqa: BLE001 - never log a private instruction on worker failure
        done("error", "monitor_exception")
    finally:
        record["activity_seconds"] = seconds()
        if monitor:
            monitor.halt.set()
        if observer is not None:
            try:
                if record["status"] == "ended":
                    info.update(observer.finish())
                elif info["state"] != "failed":
                    info.update(state="discarded")
            except screenshots.ERRORS as exc:
                code = screenshots.error_code(exc)
                info.update(state="failed", error=code)
            finally:
                with contextlib.suppress(OSError):
                    observer.close()
        elif "capture" in record:
            record["capture"].update(state="skipped")

        # On cancellation, request stop before waiting for an in-flight read-only sample.
        def finish_monitor():
            try:
                details = monitor.close(record["status"] == "ended")
                if record["observation"]["state"] != "failed":
                    record["observation"].update(details)
            except (OSError, ValueError, RuntimeError, KeyError, TypeError):
                record["observation"].update(state="failed", error="observer_failed")
                with contextlib.suppress(OSError):
                    views.discard(ROOT, record["run_id"])

        keep = record["status"] == "ended"
        if monitor and keep:
            finish_monitor()
            if monitor.failure in views.DENIED:
                done("blocked", monitor.failure)
        response = None
        if captions:
            if record["status"] == "ended" and not (monitor and monitor.failure):
                try:
                    response = captions.result()
                except Exception:  # noqa: BLE001 - a failed caption cannot prevent cleanup
                    response = None
            with contextlib.suppress(OSError):
                captions.close()
        safe_to_publish = False
        try:
            safe_to_publish = recover()
        except Exception:  # noqa: BLE001 - keep the recorded outcome even if recovery fails
            record["application"] = "exit_unconfirmed"
        if monitor and not keep:
            finish_monitor()
        if record.get("observation", {}).get("needs_user"):
            # A login prompt is not proof that the automation released the desktop.
            confirmed = record.get("stop_confirmed") is True
            record["handoff_ready"] = confirmed
            if posted and not confirmed:
                done("uncertain", "observation_stop_unconfirmed")
        if (
            record.get("status") == "cancelled"
            and posted
            and not record.get("stop_confirmed")
        ):
            done("uncertain", "cancellation_unconfirmed")
        if captions and record["status"] == "ended":
            record["reply"] = views.store_reply(
                ROOT, record["run_id"], response if safe_to_publish else None
            )
        record["elapsed_seconds"] = seconds()
        save()


def _init():
    ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    if (
        ROOT.is_symlink()
        or ROOT.stat().st_uid != os.getuid()
        or ROOT.stat().st_mode & 0o077
    ):
        raise PermissionError("Private run directory required")
    screenshots.sweep(ROOT)
    views.sweep(ROOT)


def _read(path):
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        return None


def _write(path, data):
    with tempfile.NamedTemporaryFile(dir=ROOT, mode="w", delete=False) as f:
        json.dump(data, f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, path)


def _key(value):
    return hashlib.sha256(value.encode()).hexdigest()


def _path(run_id):
    return ROOT / (_key(run_id) + ".json")


def _public(record):
    result = {
        k: v
        for k, v in record.items()
        if k not in ("fingerprint", "instance", "read_captions")
    }
    if "observation" in record:
        result["observation"] = views.summary(ROOT, record)
    return result


def _with_reply(result):
    if result["status"] == "ended" and "reply" in result:
        result["reply"] = views.reply(ROOT, result)
    return result


def read_observation(tool, run_id, **kwargs):
    _init()
    record = _read(_path(run_id))
    if not record:
        return {"status": "not_found"}, []
    if record["status"] not in FINAL:
        record = _wait(run_id, 0)
    if record["status"] in FINAL - {"ended"}:
        info = record.get("observation", {})
        return {
            "run_id": run_id,
            "execution": record["status"],
            "verified": False,
            "error": info.get("error", "unavailable"),
            "needs_user": info.get("needs_user", False),
            "stop_confirmed": record.get("stop_confirmed"),
            "handoff_ready": record.get("handoff_ready", False),
        }, []
    report, images = views.read(ROOT, record, tool, **kwargs)
    if tool == "result" and record["status"] == "ended" and "reply" in record:
        report["reply"] = views.reply(ROOT, record)
        if "observation" not in record:
            report.pop("error", None)
    return report, images


def _lock():
    f = (ROOT / "session.lock").open("a+b")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        f.close()
        return None
    return f


def _abandon(record, reason):
    """Only called while holding the desktop lock, after the writer disconnected."""
    rid = record["run_id"]
    record.update(status="uncertain", reason=reason, application="exit_unconfirmed")
    if "observation" in record:
        with contextlib.suppress(OSError):
            views.discard(ROOT, rid)
        record["observation"]["state"] = "discarded"
    _write(_path(rid), record)


def _wait(run_id, seconds):
    end = time.monotonic() + seconds
    while True:
        r = _read(_path(run_id))
        if not r:
            return {"status": "not_found"}
        if r["status"] in FINAL:
            return _public(r)
        f = _lock()
        if f:
            with f:
                r = _read(_path(run_id))
                if r["status"] not in FINAL:
                    _abandon(r, "worker_disconnected")
                return _public(r)
        if time.monotonic() >= end:
            return _public(r)
        time.sleep(min(0.14, max(0, end - time.monotonic())))


def status(run_id=None, wait_seconds=0):
    _init()
    if run_id is not None:
        return _with_reply(_wait(run_id, wait_seconds))
    f = _lock()
    if f:
        f.close()
    snap = native("inspect")
    previous = _read(ROOT / "current")
    if previous and f:
        prior = _read(_path(previous["id"]))
        if prior and prior["status"] not in FINAL:
            snap["interrupted_run"] = True
    snap.pop("instance", None)
    return dict(snap, reserved=f is None)


def stop(run_id):
    _init()
    r = _read(_path(run_id))
    if not r or r["status"] in FINAL:
        return _public(r) if r else {"status": "not_found"}
    _path(run_id).with_suffix(".cancel").touch(mode=0o600, exist_ok=True)
    return _wait(run_id, 4)


def run(
    instruction,
    request_id,
    mode="sync",
    timeout_seconds=120,
    wait_seconds=25,
    capture=None,
    observation=None,
    read_captions=True,
):
    if (
        not ID.fullmatch(request_id)
        or not instruction.strip()
        or "\x00" in instruction
        or len(instruction.encode("utf-16-le")) > 16000
    ):
        return {"status": "blocked", "reason": "invalid_request"}
    if (
        mode not in ("sync", "async")
        or type(read_captions) is not bool
        or not 5 <= timeout_seconds <= 600
        or not 0 <= wait_seconds <= 45
    ):
        return {"status": "blocked", "reason": "invalid_options"}
    _init()
    # Keep the run identifier opaque. Store no request/response or screenshot data in this ledger.
    rid = "sky-" + _key(request_id)[:32]
    path = _path(rid)
    fingerprint = _key(request_id + "\0" + instruction)
    if not read_captions:
        fingerprint = _key(fingerprint + "\0no_captions")
    if capture is not None and not isinstance(capture, dict):
        return {"status": "blocked", "reason": "invalid_capture_options"}
    if capture is not None and capture.get("mode") != "off":
        if (
            capture.get("target") != "iphone_mirroring"
            or capture.get("mode") not in ("keyframes", "final")
            or type(capture.get("max_frames")) is not int
            or not 1 <= capture["max_frames"] <= 4
        ):
            return {"status": "blocked", "reason": "invalid_capture_options"}
        capture = {k: capture[k] for k in ("mode", "target", "max_frames")}
        fingerprint = _key(fingerprint + json.dumps(capture, sort_keys=True))
    else:
        capture = None
    if observation is not None:
        if capture or not isinstance(observation, dict):
            return {"status": "blocked", "reason": "invalid_observation"}
        fingerprint = _key(
            fingerprint + "\0observation:" + json.dumps(observation, sort_keys=True)
        )
    lock = _lock()
    try:
        old = _read(path)
        if old:
            if old["fingerprint"] != fingerprint:
                return {"status": "blocked", "reason": "request_id_conflict"}
        elif lock is None:
            return {"status": "busy", "reason": "desktop_reserved"}
        else:
            prior = _read(ROOT / "current")
            if prior:
                last = _read(_path(prior["id"]))
                if last and last["status"] not in FINAL:
                    snap = native("inspect")
                    if snap.get("state") not in ("idle", "closed") or snap.get("draft"):
                        return {
                            "status": "blocked",
                            "reason": "previous_session_unresolved",
                        }
                    _abandon(last, "monitor_interrupted")
            record = {
                "run_id": rid,
                "status": "starting",
                "fingerprint": fingerprint,
                "created_at": time.time(),
                "verified": False,
                "read_captions": read_captions,
            }
            if capture:
                record["capture"] = dict(capture, state="pending")
            if observation is not None:
                record["observation"] = {
                    "state": "pending",
                    "progress": {
                        "total": len(observation["checkpoints"]),
                        "observed": 0,
                    },
                }
            _write(path, record)
            _write(ROOT / "current", {"id": rid})
            try:
                # The worker inherits the locked open file description. Client EOF cannot drop it.
                task = subprocess.Popen(
                    [
                        sys.executable,
                        "-I",
                        str(BASE / "engine.py"),
                        rid,
                        str(lock.fileno()),
                        str(timeout_seconds),
                    ],
                    pass_fds=(lock.fileno(),),
                    stdin=subprocess.PIPE,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    start_new_session=True,
                    cwd=BASE,
                )
                threading.Thread(target=task.wait, daemon=True).start()
                with task.stdin:
                    # A server from 0.2 can still submit a plain instruction to this worker.
                    data = (
                        instruction
                        if observation is None
                        else json.dumps([instruction, observation], ensure_ascii=False)
                    )
                    task.stdin.write(data.encode())
            except OSError:
                return {
                    "run_id": rid,
                    "status": "uncertain",
                    "reason": "worker_launch_unconfirmed",
                }
    finally:
        if lock:
            lock.close()
    # Async returns after the hand-off, not after an unverified spawn.
    if mode == "async":
        until = time.monotonic() + 12
        while time.monotonic() < until:
            now = _wait(rid, 0)
            if now["status"] not in {
                "starting",
                "preparing",
                "submitting",
                "awaiting_activity",
            }:
                return _with_reply(now)
            time.sleep(0.08)
        return _with_reply(_wait(rid, 0))
    return _with_reply(_wait(rid, wait_seconds))


def _worker(rid, fd, timeout):
    os.umask(0o077)
    with os.fdopen(fd, "ab") as guard:
        if not os.path.samestat(
            os.fstat(guard.fileno()), (ROOT / "session.lock").stat()
        ):
            raise PermissionError("Invalid monitor lock")
        fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
        path = _path(rid)
        record = _read(path)
        if (
            not record
            or record["status"] != "starting"
            or _read(ROOT / "current") != {"id": rid}
        ):
            return
        task = sys.stdin.buffer.read().decode()
        observation = None
        if "observation" in record:
            task, observation = json.loads(task)
        if not task.strip():
            return
        execute(
            task,
            record,
            lambda: _write(path, record),
            path.with_suffix(".cancel").exists,
            timeout,
            observation=observation,
        )

    # The capture lease must never keep the desktop reserved.
    if record.get("capture", {}).get("state") == "ready":
        screenshots.expire(ROOT, rid)
    if (
        record.get("observation", {}).get("state") == "ready"
        or record.get("reply", {}).get("state") == "captured"
    ):
        with contextlib.suppress(OSError):
            views.expire(ROOT, rid)


if __name__ == "__main__":
    _worker(sys.argv[1], int(sys.argv[2]), int(sys.argv[3]))
