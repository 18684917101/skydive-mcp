"""Read-only helpers for the Skydive caption layer and optional mirroring frames."""

import contextlib
import json
import os
import re
import select
import subprocess
import time
from pathlib import Path

HELPER = Path(__file__).resolve().parent / "build" / "Capture"
TTL = 600
RUN = re.compile(r"sky-[0-9a-f]{32}")
MAX_BYTES = 24 * 1024 * 1024


class CaptureError(Exception):
    pass


ERRORS = (
    CaptureError,
    OSError,
    subprocess.SubprocessError,
    ValueError,
    TypeError,
    KeyError,
    AttributeError,
)


def error_code(exc):
    return str(exc) if isinstance(exc, CaptureError) else "capture_unavailable"


def _folder(root):
    folder = root / "captures"
    folder.mkdir(mode=0o700, exist_ok=True)
    info = folder.lstat()
    if folder.is_symlink() or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise PermissionError("private capture directory required")
    return folder


def _path(root, run_id):
    if not RUN.fullmatch(run_id):
        raise ValueError("invalid capture id")
    return _folder(root) / (run_id + ".frames")


def sweep(root):
    """Crash recovery. Never recurse and never clean unrelated files."""
    if not (root / "captures").exists():
        return
    with contextlib.suppress(OSError):
        for entry in _folder(root).glob("*.frames"):
            if RUN.fullmatch(entry.stem):
                with contextlib.suppress(OSError):
                    if time.time() - entry.lstat().st_mtime >= TTL:
                        entry.unlink()


def expire(root, run_id):
    """Called only after releasing the desktop lock. Exit early on consumption."""
    with contextlib.suppress(OSError):
        path = _path(root, run_id)
        end = time.monotonic() + TTL
        while path.exists():
            remaining = min(
                end - time.monotonic(), path.stat().st_mtime + TTL - time.time()
            )
            if remaining <= 0:
                path.unlink(missing_ok=True)
                break
            time.sleep(min(1, remaining))


def take(root, result):
    """Atomically claim this run's one-shot payload without storing image data in the ledger."""
    info = result.get("capture", {})
    if result.get("status") != "ended" or info.get("state") != "ready":
        return []
    info["state"] = "unavailable"
    try:
        path = _path(root, result["run_id"])
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as f:
            # Two readers may open the same file but only one can unlink it.
            path.unlink()
            stat = os.fstat(f.fileno())
            if time.time() - stat.st_mtime >= TTL:
                info["state"] = "expired"
                return []
            if stat.st_size > MAX_BYTES or stat.st_mode & 0o077:
                return []
            frames = json.load(f)
        if not isinstance(frames, list) or len(frames) != len(info["frame_ms"]):
            return []
        if not all(isinstance(p, str) and p.startswith("iVBORw0KGgo") for p in frames):
            return []
        info["state"] = "included"
        return frames
    except (OSError, ValueError, KeyError, TypeError):
        return []


class _Reader:
    proc = None

    def close(self):
        if self.proc is not None:
            if self.proc.poll() is None:
                self.proc.kill()
            self.proc.wait()
            self.proc.stdin.close()
            self.proc.stdout.close()


class CaptionReader(_Reader):
    """Baseline before Return, sample only during confirmed activity."""

    def __init__(self, instance):
        with contextlib.suppress(OSError):
            self.proc = subprocess.Popen(
                [HELPER.with_name("Caption"), instance],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                bufsize=0,
            )

    def start_sampling(self):
        if self.proc:
            with contextlib.suppress(OSError):
                self.proc.stdin.write(b"S")

    def finish_sampling(self):
        if self.proc:
            with contextlib.suppress(OSError):
                self.proc.stdin.write(b"F")

    def result(self):
        if self.proc:
            with contextlib.suppress(OSError, subprocess.SubprocessError, ValueError):
                output, _ = self.proc.communicate(timeout=3)
                if self.proc.returncode == 0 and len(output) <= 65536:
                    return json.loads(output)
        return None


class Session(_Reader):
    def __init__(self, root, run_id, options):
        self.root = root
        self.run_id = run_id
        self.mode = options["mode"]
        self.limit = 1 if self.mode == "final" else options["max_frames"]
        self.proc = None

    def start(self):
        _folder(self.root)
        self.proc = subprocess.Popen(
            [HELPER, self.mode, str(self.limit)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            bufsize=0,
        )
        if not select.select([self.proc.stdout], [], [], 5)[0]:
            raise CaptureError("capture_start_timeout")
        line = json.loads(self.proc.stdout.readline(1024))
        if not line.get("ready"):
            raise CaptureError(line.get("error", "capture_not_ready"))

    def finish(self):
        output, _ = self.proc.communicate(b"F", timeout=5)
        if len(output) > MAX_BYTES:
            raise CaptureError("capture_too_large")
        data = json.loads(output)
        if "error" in data:
            raise CaptureError(data["error"])
        images = data["png"]
        if not 1 <= len(images) <= self.limit or len(images) != len(data["frame_ms"]):
            raise CaptureError("invalid_frame_count")
        metadata = {
            "state": "ready",
            "samples": data["samples"],
            "distinct": data["distinct"],
            "frame_ms": data["frame_ms"],
        }
        path = _path(self.root, self.run_id)
        # The ledger is published as ended only after the payload is completely closed.
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(fd, "w") as f:
                json.dump(images, f)
        except OSError:
            path.unlink(missing_ok=True)
            raise
        return metadata
