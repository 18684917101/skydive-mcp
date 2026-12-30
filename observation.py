"""Read-only, run-scoped samples. Only a detached worker can start an observer."""

import contextlib
import hashlib
import json
import os
import re
import subprocess
import tempfile
import threading
import time
from pathlib import Path

HELPER = Path(__file__).resolve().parent / "build" / "Observe"
TTL = 600
MAX_BYTES = 32 * 1024 * 1024
MAX_EVENTS = 96
MAX_FRAME = 7 * 1024 * 1024
NAME = re.compile(r"sky-[a-f0-9]{32}")
CACHE_FILE = re.compile(r"sky-[a-f0-9]{32}\.(?:index|reply|[0-9]+|tmp-[\w-]+)")
DENIED = {
    "sensitive_content",
    "locked",
    "screen_recording_denied",
    "accessibility_required",
}


def _folder(root):
    folder = root / "observations"
    folder.mkdir(mode=0o700, exist_ok=True)
    st = folder.lstat()
    if folder.is_symlink() or st.st_uid != os.getuid() or st.st_mode & 0o077:
        raise PermissionError("private directory required")
    return folder


def _store(path, data):
    with tempfile.NamedTemporaryFile(
        dir=path.parent, prefix=path.stem + ".tmp-", delete=False
    ) as f:
        try:
            f.write(data)
            f.close()
            os.replace(f.name, path)
        finally:
            Path(f.name).unlink(missing_ok=True)


def _load(path):
    with os.fdopen(
        os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb"
    ) as f:
        st = os.fstat(f.fileno())
        if st.st_size > MAX_FRAME or st.st_mode & 0o077 or st.st_uid != os.getuid():
            raise PermissionError("invalid cache")
        return json.load(f)


def discard(root, rid):
    if not NAME.fullmatch(rid):
        return
    folder = _folder(root)
    (folder / (rid + ".index")).unlink(missing_ok=True)
    for f in folder.glob(rid + ".*"):
        if CACHE_FILE.fullmatch(f.name):
            f.unlink(missing_ok=True)


def sweep(root):
    # Do not age individual frames while a long-running job still references them.
    if not (root / "observations").exists():
        return
    now = time.time()
    folder = _folder(root)
    for path in folder.iterdir():
        if not CACHE_FILE.fullmatch(path.name):
            continue
        with contextlib.suppress(OSError):
            index = folder / (path.stem + ".index")
            if now - path.lstat().st_mtime >= TTL and (
                not index.exists() or now - index.lstat().st_mtime >= TTL
            ):
                path.unlink()


def expire(root, rid):
    # The worker publishes the reply and index together after its final sample.
    # Either or both may exist. Exit early if another sweep removed them.
    paths = [_folder(root) / (rid + suffix) for suffix in (".index", ".reply")]
    while True:
        stamps = [path.stat().st_mtime for path in paths if path.exists()]
        if not stamps:
            return
        remaining = max(stamps) + TTL - time.time()
        if remaining <= 0:
            discard(root, rid)
            return
        time.sleep(min(remaining, 2))


def store_reply(root, rid, response):
    """Keep only metadata in the ledger. Never persist a native error message."""
    info = {"source": "skydive_overlay_ocr", "state": "unavailable"}
    if not NAME.fullmatch(rid) or not isinstance(response, dict):
        return info
    if "error" in response:
        if response["error"] in (
            "screen_recording_denied",
            "sensitive_content",
            "window_missing",
            "ambiguous_window",
            "window_changed",
            "locked",
            "ocr_failed",
            "screen_capture_failed",
            "capture_too_large",
            "scope_too_complex",
        ):
            info["error"] = response["error"]
        return info
    text = response.get("text")
    if not isinstance(text, str) or len(text) > 4000:
        return info
    if not text.strip():
        return dict(info, state="not_observed")
    try:
        _store(
            _folder(root) / (rid + ".reply"),
            _encode({"text": text.strip(), "updated_at": time.time()}),
        )
    except (OSError, ValueError):
        return info
    return dict(info, state="captured")


def reply(root, record):
    info = record["reply"]
    if info["state"] != "captured":
        return info
    rid = record["run_id"]
    if record["status"] == "ended" and NAME.fullmatch(rid):
        try:
            data = _load(_folder(root) / (rid + ".reply"))
            text = data["text"]
            if (
                isinstance(text, str)
                and 0 < len(text) <= 4000
                and time.time() < data["updated_at"] + TTL
            ):
                return dict(info, text=text)
        except (OSError, ValueError, KeyError, TypeError):
            pass
    return dict(info, state="unavailable_or_expired")


def _index(root, rid):
    if not NAME.fullmatch(rid):
        return None
    try:
        index = _load(_folder(root) / (rid + ".index"))
        if time.time() < index["updated_at"] + TTL:
            return index
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return None


def _progress(index):
    steps = index["checkpoints"]
    return {"total": len(steps), "observed": sum("seq" in step for step in steps)}


def summary(root, record):
    """Safe for normal status polling. No text, selectors or checkpoint names."""
    info = record["observation"]
    if info["state"] not in {"observing", "ready"}:
        return info
    index = _index(root, record["run_id"])
    if not index:
        return dict(info, state="unavailable")
    last = index["events"][-1] if index["events"] else {}
    return dict(
        info,
        progress=_progress(index),
        latest_seq=last.get("seq"),
        last_seen_at=last.get("last_seen_at"),
        samples=index["samples"],
        last_error=last.get("error"),
        needs_user=last.get("error") in DENIED,
    )


def _report(root, rid, index, include_excerpt):
    steps = index["checkpoints"]
    events = {event["seq"]: event for event in index["events"]}
    for step in steps:
        start = step.pop("excerpt_start", 0)
        if "seq" not in step:
            continue
        try:
            view = _load(_folder(root) / f"{rid}.{step['seq']}")
            event = events[step["seq"]]
        except (KeyError, OSError, ValueError):
            step.pop("seq")
            step["state"] = "missing"
            continue
        for key in (
            "bundle_id",
            "window_id",
            "host",
            "source",
            "first_seen_at",
            "truncated",
        ):
            if key in event:
                step[key] = event[key]
        if include_excerpt:
            step["excerpt"] = _body(view)[start : start + 240]
    progress = _progress(index)
    coverage = "complete" if progress["observed"] == len(steps) else "incomplete"
    return {
        "progress": progress,
        "checkpoints": steps,
        "coverage": coverage if steps else "no_checks",
    }


def read(root, record, tool, seq=None, after_seq=0, limit=20, include_excerpt=False):
    """All tools read existing samples, never the current desktop of an unrelated task."""
    rid = record["run_id"]
    state = record.get("observation", {}).get("state", "disabled")
    base = {"run_id": rid, "execution": record["status"], "verified": False}
    if state not in {"observing", "ready"}:
        info = record.get("observation", {})
        return dict(
            base,
            error=info.get("error", state),
            needs_user=info.get("needs_user", False),
        ), []
    index = _index(root, rid)
    if not index:
        return dict(base, error="unavailable_or_expired"), []
    events = index["events"]
    if tool == "result":
        return dict(
            base,
            **_report(root, rid, index, include_excerpt),
            samples=index["samples"],
            dropped=index["dropped"],
            gaps=index["gaps"],
            last=events[-1] if events else None,
            needs_user=bool(events and events[-1].get("error") in DENIED),
        ), []
    if tool == "history":
        items = [e for e in events if e["seq"] > after_seq]
        return dict(
            base,
            events=items[:limit],
            has_more=len(items) > limit,
            dropped=index["dropped"],
        ), []
    if not events:
        return dict(base, error="no_sample"), []
    event = (
        events[-1]
        if seq is None
        else next((e for e in events if e["seq"] == seq), None)
    )
    if not event:
        return dict(base, error="not_retained"), []
    base.update(event)
    if "error" in event:
        return base, []
    try:
        view = _load(_folder(root) / f"{rid}.{event['seq']}")
    except (OSError, ValueError):
        return dict(base, error="not_retained"), []
    base["title"] = view.get("title", "")
    if tool == "read_ui":
        return dict(
            base, text=view.get("text", ""), elements=view.get("elements", [])
        ), []
    return base, [view["png"]] if view.get("png") else []


def _encode(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode()


def _sample(options, preflight=False):
    request = {k: options[k] for k in ("targets", "frontmost", "image", "ocr")}
    try:
        proc = subprocess.run(
            [HELPER],
            input=_encode(dict(request, preflight=preflight)) + b"\n",
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=4,
            check=True,
        )
        if len(proc.stdout) > MAX_FRAME:
            return {"error": "sample_too_large"}
        view = json.loads(proc.stdout)
        if "error" in view:
            code = view["error"]
            return {
                "error": code
                if re.fullmatch("[a-z_]{1,64}", code)
                else "observer_error"
            }
        if preflight:
            return (
                {"ready": True} if view.get("ready") is True else {"error": "not_ready"}
            )
        target = next(
            (w for w in options["targets"] if w["bundle_id"] == view["bundle_id"]), None
        )
        if (
            not target
            or type(view["window_id"]) is not int
            or target.get("window_id", view["window_id"]) != view["window_id"]
            or target.get("domains")
            and view.get("host") not in target["domains"]
        ):
            return {"error": "scope_mismatch"}
        if not options["image"]:
            view.pop("png", None)
        if "png" in view and not view["png"].startswith("iVBORw0KGgo"):
            return {"error": "invalid_image"}
        return {
            key: view[key]
            for key in (
                "bundle_id",
                "window_id",
                "title",
                "host",
                "text",
                "elements",
                "source",
                "png",
                "loading",
                "truncated",
            )
            if key in view
        }
    except subprocess.TimeoutExpired:
        return {"error": "observer_timeout"}
    except (
        OSError,
        subprocess.SubprocessError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
    ):
        return {"error": "observer_unavailable"}


def _normalize(value):
    return " ".join(value.casefold().split())


def _body(view):
    # A search box can contain the next query while the old results are still visible.
    elements = view.get("elements")
    body = view.get("text", "")
    if elements:
        body = " ".join(
            e["text"]
            for e in elements
            if e["role"]
            not in {
                "AXTextField",
                "AXTextArea",
                "AXComboBox",
                "AXSearchField",
            }
        )
    return " ".join(body.split())


def _matches(view, rules):
    text, title = _normalize(_body(view)), _normalize(view.get("title", ""))
    return [
        i
        for i, rule in enumerate(rules)
        if _normalize(rule.get("title_contains", "")) in title
        and all(_normalize(s) in text for s in rule["match_all"])
    ]


class Session:
    """One writer per run. Serve immutable frame files via an atomically replaced index."""

    def __init__(self, root, rid, options):
        if not NAME.fullmatch(rid):
            raise ValueError("invalid id")
        self.root, self.rid, self.options = root, rid, options
        self.folder = _folder(root)
        self.path = self.folder / (rid + ".index")
        self.halt = threading.Event()
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.failure = None
        self.last_key = None
        self.last_page = None
        self.seq = 0
        self.sizes = {}
        self.index = {
            "samples": 0,
            "events": [],
            "dropped": 0,
            "gaps": 0,
            "checkpoints": [
                {"name": c["name"], "state": "missing"} for c in options["checkpoints"]
            ],
        }

    def prepare(self):
        check = _sample(self.options, preflight=True)
        if check.get("ready"):
            self._publish()
        return check.get("error")

    def _publish(self):
        self.index["updated_at"] = time.time()
        _store(self.path, _encode(self.index))

    def _loop(self):
        try:
            while not self.halt.is_set():
                self.sample()
                if self.failure or self.halt.wait(self.options["interval_ms"] / 1000):
                    break
        except Exception:  # noqa: BLE001 - never leak frame data through worker tracebacks
            self.failure = "observer_failed"

    def sample(self):
        view = _sample(self.options)
        if not self.halt.is_set():
            self.record(view)

    def record(self, view):
        now = time.time()
        idx = self.index
        events = idx["events"]
        idx["samples"] += 1
        # Visual changes still get their own frame, even if the AX labels are static.
        raw = _encode(view)
        key = hashlib.sha256(raw).digest()
        page = {k: v for k, v in view.items() if k != "png"}
        stable = page == self.last_page
        self.last_page = page
        if key != self.last_key:
            self.last_key = key
            self.seq += 1
            event = {
                k: view[k]
                for k in (
                    "error",
                    "bundle_id",
                    "window_id",
                    "host",
                    "source",
                    "loading",
                    "truncated",
                )
                if k in view
            }
            event.update(
                seq=self.seq, first_seen_at=now, repeats=0, image="png" in view
            )
            events.append(event)
            if "error" in view:
                idx["gaps"] += 1
            else:
                _store(self.folder / f"{self.rid}.{self.seq}", raw)
                self.sizes[self.seq] = len(raw)
        last = events[-1]
        last["last_seen_at"] = now
        last["repeats"] += 1
        if stable and not view.get("loading") and "error" not in view:
            matches = _matches(view, self.options["checkpoints"])
            if len(matches) > 1:
                last["ambiguous"] = True
            elif matches:
                step = idx["checkpoints"][matches[0]]
                if "seq" not in step:
                    term = self.options["checkpoints"][matches[0]]["match_all"][0]
                    offset = _normalize(_body(view)).find(_normalize(term))
                    step.update(
                        state="observed",
                        seq=self.seq,
                        excerpt_start=max(0, offset - 48),
                    )
        # Evict unreferenced samples first. Never point to an evicted checkpoint.
        removed = []
        while len(events) > MAX_EVENTS or sum(self.sizes.values()) > MAX_BYTES:
            pinned = {s.get("seq") for s in idx["checkpoints"]}
            old = next((e for e in events[:-1] if e["seq"] not in pinned), events[0])
            events.remove(old)
            number = old["seq"]
            self.sizes.pop(number, None)
            for step in idx["checkpoints"]:
                if step.get("seq") == number:
                    step.pop("seq")
                    step.pop("excerpt_start", None)
                    step["state"] = "missing"
            idx["dropped"] += 1
            removed.append(self.folder / f"{self.rid}.{number}")
        self._publish()
        for path in removed:
            path.unlink(missing_ok=True)
        if view.get("error") in DENIED:
            self.failure = view["error"]

    def close(self, keep):
        self.halt.set()
        if self.thread.ident is not None:
            self.thread.join()
        if keep and not self.failure:
            self.halt.clear()
            self.sample()
        if not keep or self.failure:
            discard(self.root, self.rid)
            result = {"state": "discarded", "prior_progress": _progress(self.index)}
            if self.failure:
                result.update(error=self.failure, needs_user=self.failure in DENIED)
            return result
        return {"state": "ready", "progress": _progress(self.index)}
