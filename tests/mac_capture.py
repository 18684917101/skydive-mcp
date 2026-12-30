"""Optional, visible test. A disposable helper can see only its own AppKit fixture."""

import asyncio
import base64
import json
import plistlib
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

PROJECT = Path(__file__).resolve().parents[1]

APP = """
import AppKit
let app = NSApplication.shared
app.setActivationPolicy(.accessory)
let window = NSWindow(contentRect: NSRect(x: 40, y: 160, width: 320, height: 540),
                       styleMask: [.titled], backing: .buffered, defer: false)
window.title = "本地截图测试 · 模拟单聊"
let label = NSTextField(labelWithString:"测试联系人")
label.frame = NSRect(x:20, y:485, width:270, height:32)
window.contentView!.addSubview(label)
let old = NSTextField(labelWithString:"上条消息")
old.frame = NSRect(x:60, y:190, width:240, height:42)
window.contentView!.addSubview(old)
let message = NSTextField(labelWithString:"")
message.frame = NSRect(x:60, y:110, width:240, height:42)
message.drawsBackground = true
window.contentView!.addSubview(message)
let draft = NSTextField(frame:NSRect(x:15, y:20, width:290, height:34))
window.contentView!.addSubview(draft)
window.orderFrontRegardless()
Timer.scheduledTimer(withTimeInterval:0.06, repeats:true) { _ in
  let state = (try? String(contentsOfFile:"phase", encoding:.utf8)) ?? ""
  if state == "draft" { draft.stringValue = "模拟测试消息" }
  if state == "sent" {
    draft.stringValue = ""
    message.backgroundColor = NSColor.systemGreen
    message.stringValue = "模拟测试消息"
  }
}
Timer.scheduledTimer(withTimeInterval:25, repeats:false) { _ in exit(0) }
app.run()
"""


async def through_mcp(root, helper):
    # Same stdio server, worker and capture binary, with the Skydive side fully simulated.
    for name in ("server.py", "capture.py", "verification.py", "observation.py"):
        shutil.copy(PROJECT / name, root)
    code = (PROJECT / "engine.py").read_text().replace("Path.home()", "BASE")
    (root / "engine.py").write_text(code)
    (root / "build").mkdir()
    shutil.copy(helper, root / "build/Capture")
    fake = root / "build/SkydiveAX"
    fake.write_text(
        "#!"
        + sys.executable
        + "\n"
        + """
import json, time, sys
from pathlib import Path
cmd = json.load(sys.stdin)["command"]
started = Path("submitted")
if cmd == "submit":
    started.touch()
    print(json.dumps(dict(posted=True)))
else:
    age = time.time() - started.stat().st_mtime if started.exists() else -1
    if age > 1.3:
        Path("phase").write_text("sent" if age > 2.7 else "draft")
    print(json.dumps(dict(instance="1:1", draft=False, text_mode=True,
                          state="working" if 0 <= age < 4 else "idle")))
"""
    )
    fake.chmod(0o700)
    params = StdioServerParameters(
        command=sys.executable, args=["-I", str(root / "server.py")]
    )
    async with stdio_client(params) as (r, w), ClientSession(r, w) as client:
        await client.initialize()
        result = await client.call_tool(
            "skydive_run",
            {
                "instruction": "offline fixture",
                "request_id": "local-fixture",
                "capture": {"mode": "keyframes"},
            },
        )
        assert not result.isError, result.content[0].text
        info = result.structuredContent["capture"]
        print("MCP", info, flush=True)
        frames = result.content[1:]
        assert info["state"] == "included" and 3 <= len(frames) <= 4
        assert not list(root.rglob("*.frames"))
        assert not result.structuredContent["verified"]
        for i, frame in enumerate(frames):
            assert frame.mimeType == "image/png"
            (root / f"fixture-{i}.png").write_bytes(
                base64.b64decode(frame.data, validate=True)
            )


def check(root):
    name = "local.capture.fixture.x" + uuid.uuid4().hex
    app = root / "CaptureFixture.app"
    binary = app / "Contents/MacOS/Fixture"
    binary.parent.mkdir(parents=True)
    (app / "Contents/Info.plist").write_bytes(
        plistlib.dumps(
            {
                "CFBundleName": "Capture Fixture",
                "CFBundleIdentifier": name,
                "CFBundleExecutable": "Fixture",
                "CFBundlePackageType": "APPL",
                "CFBundleVersion": "1",
                "NSPrincipalClass": "NSApplication",
            }
        )
    )
    (root / "app.swift").write_text(APP)
    subprocess.run(["swiftc", root / "app.swift", "-o", binary], check=True)
    subprocess.run(["codesign", "--sign", "-", "--identifier", name, app], check=True)
    source = (
        (PROJECT / "Capture.swift")
        .read_text()
        .replace(
            'let bundleID = "com.apple.ScreenContinuity"', f'let bundleID = "{name}"'
        )
        .replace('"/System/Applications/iPhone Mirroring.app"', f'"{app}"')
    )
    assert (
        "com.apple.ScreenContinuity" not in source and "iPhone Mirroring" not in source
    )
    (root / "capture.swift").write_text(source)
    helper = root / "Capture"
    subprocess.run(
        ["swiftc", "-parse-as-library", root / "capture.swift", "-o", helper],
        check=True,
    )
    fixture = subprocess.Popen([binary], cwd=root)
    try:
        time.sleep(0.8)
        asyncio.run(through_mcp(root, helper))
        for mode in ("final", "window_loss"):
            start = time.monotonic()
            with subprocess.Popen(
                [helper, "keyframes" if mode == "window_loss" else mode, "4"],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
            ) as proc:
                ready = json.loads(proc.stdout.readline())
                print(
                    mode,
                    "ready seconds",
                    round(time.monotonic() - start, 3),
                    ready,
                    flush=True,
                )
                assert ready.get("ready")
                if mode == "window_loss":
                    fixture.terminate()
                    fixture.wait(timeout=3)
                result = json.loads(proc.communicate(b"F", timeout=5)[0])
                frames = result.pop("png", [])
                print(result, "images", len(frames), flush=True)
                if mode == "window_loss":
                    assert result.get("error") and not frames
                elif mode == "final":
                    assert len(frames) == result["samples"] == 1
    finally:
        if fixture.poll() is None:
            fixture.terminate()
            fixture.wait(timeout=3)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        check(Path(folder).resolve())
