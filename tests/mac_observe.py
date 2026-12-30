"""Optional on-screen native test. All reads target a disposable AppKit fixture."""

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

APP = r'''
import AppKit
import WebKit

// A label that exists only as pixels. No AX node contains the words on the canvas.
final class Canvas: NSView {
  override func draw(_ dirtyRect: NSRect) {
    NSColor.white.setFill()
    bounds.fill()
    ("HARBOR SAMPLE" as NSString).draw(at: NSPoint(x: 24, y: 52), withAttributes: [
      .font: NSFont.boldSystemFont(ofSize: 28), .foregroundColor: NSColor.black
    ])
  }
}

let app = NSApplication.shared
app.setActivationPolicy(.accessory)
var windows: [NSWindow] = []
var ids: [String: Int] = [:]
for (i, name) in ["Alpha", "Canvas", "Field", "Member", "Site"].enumerated() {
  let frame = NSRect(x: 40 + 340 * (i % 2), y: 80 + 180 * (i / 2), width: 320, height: 140)
  let w = NSWindow(contentRect: frame, styleMask: [.titled], backing: .buffered, defer: false)
  w.title = name
  if name == "Canvas" {
    w.contentView = Canvas(frame: w.contentView!.bounds)
  } else if name == "Site" {
    let label = NSTextField(labelWithString: "OutsideWebArea")
    label.frame = NSRect(x: 12, y: 106, width: 260, height: 26)
    w.contentView!.addSubview(label)
    let config = WKWebViewConfiguration()
    config.websiteDataStore = .nonPersistent()
    let web = WKWebView(frame: NSRect(x: 0, y: 0, width: 320, height: 100), configuration: config)
    w.contentView!.addSubview(web)
    // Inline HTML only. The synthetic base URL provides an origin but is never loaded.
    let html = """
      <meta http-equiv="Content-Security-Policy" content="default-src 'none'">
      <title>Sample page</title><p>InsideWebArea · 本地测试商品</p>
      \(String(repeating: "<p>More rows</p>", count: 60))
      <p>BelowViewport</p>
      """
    web.loadHTMLString(html, baseURL: URL(string: "https://sample.invalid/store?q=testquery"))
  } else {
    let text = name == "Member" ? "请输入验证码以登录" : "本地测试 · 商品价格 39 元 · 无需验证码"
    let label = NSTextField(labelWithString: text)
    label.frame = NSRect(x: 12, y: 80, width: 296, height: 28)
    w.contentView!.addSubview(label)
    if name == "Field" {
      let field = NSSecureTextField(frame: NSRect(x: 12, y: 24, width: 180, height: 28))
      field.stringValue = "synthetic-only"
      w.contentView!.addSubview(field)
    }
  }
  w.orderFrontRegardless()
  ids[name] = w.windowNumber
  windows.append(w)
}
Timer.scheduledTimer(withTimeInterval: 0.1, repeats: false) { _ in
  let data = try! JSONSerialization.data(withJSONObject: ids)
  try! data.write(to: URL(fileURLWithPath: "windows.json"), options: .atomic)
}
Timer.scheduledTimer(withTimeInterval: 35, repeats: false) { _ in exit(0) }
app.run()
'''


def build_fixture(root, name):
    app = root / "ObserveFixture.app"
    binary = app / "Contents/MacOS/Fixture"
    binary.parent.mkdir(parents=True)
    (app / "Contents/Info.plist").write_bytes(
        plistlib.dumps(
            {
                "CFBundleName": "Observe Fixture",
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
    return binary


async def through_mcp(root, helper, bundle, window):
    """Real stdio, detached monitor and Swift reader. No real Skydive process."""
    for file in ("server.py", "capture.py", "observation.py", "verification.py"):
        shutil.copy(PROJECT / file, root)
    source = (PROJECT / "engine.py").read_text()
    assert "ROOT = Path.home()" in source
    (root / "engine.py").write_text(source.replace("Path.home()", "BASE"))
    (root / "build").mkdir()
    shutil.copy(helper, root / "build/Observe")
    fake = root / "build/SkydiveAX"
    fake.write_text(
        f"#!{sys.executable}\n"
        """
import json, sys
from pathlib import Path
cmd = json.load(sys.stdin)["command"]
marker = Path("running")
if cmd == "submit":
    marker.touch()
    print(json.dumps(dict(posted=True)))
else:
    if cmd == "stop":
        marker.unlink(missing_ok=True)
    print(json.dumps(dict(instance="fixture", draft=False, text_mode=True,
                          stop_requested=cmd == "stop",
                          state="working" if marker.exists() else "idle")))
"""
    )
    fake.chmod(0o700)
    options = {
        "targets": [{"bundle_id": bundle, "window_id": window}],
        "frontmost": False,
        "image": True,
        "interval_ms": 300,
        "checkpoints": [{"name": "price", "match_all": ["商品价格", "39 元"]}],
    }
    params = StdioServerParameters(
        command=sys.executable, args=["-I", str(root / "server.py")]
    )
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()

        async def call(tool, **args):
            response = await client.call_tool("skydive_" + tool, args)
            assert not response.isError, tool
            return response.structuredContent, response.content[1:]

        start, _ = await call(
            "run",
            instruction="offline fixture",
            request_id="fixture-alpha",
            mode="async",
            observation=options,
            timeout_seconds=15,
        )
        assert start["status"] == "working", start
        rid = start["run_id"]
        try:
            async with asyncio.timeout(8):
                while True:
                    progress, _ = await call("status", run_id=rid)
                    assert progress["status"] == "working", progress
                    if progress["observation"]["progress"]["observed"] == 1:
                        break
                    await asyncio.sleep(0.1)
            ui, images = await call("read_ui", run_id=rid)
            assert "商品价格 39 元" in ui["text"] and not images
        finally:
            (root / "running").unlink(missing_ok=True)
            end, _ = await call("status", run_id=rid, wait_seconds=6)
        assert end["status"] == "ended", end
        result, _ = await call("result", run_id=rid)
        assert result["coverage"] == "complete" and not result["verified"]
        (step,) = result["checkpoints"]
        assert step["state"] == "observed" and step["name"] == "price"
        frame, images = await call("observe", run_id=rid, seq=step["seq"])
        assert frame["window_id"] == window and frame["bundle_id"] == bundle
        assert len(images) == 1 and images[0].mimeType == "image/png"
        assert base64.b64decode(images[0].data, validate=True).startswith(b"\x89PNG")
        history, _ = await call("history", run_id=rid)
        assert any(event["seq"] == step["seq"] for event in history["events"])
        print("PASS stdio live read, checkpoint, history and native PNG replay")


def check(root):
    helper = root / "Observe"
    sources = sorted(PROJECT.glob("Observe*.swift"))
    subprocess.run(
        ["swiftc", "-O", "-parse-as-library", *sources, "-o", helper], check=True
    )
    name = "local.observe.fixture.x" + uuid.uuid4().hex

    def observe(*, preflight=False, image=False, ocr=False, domains=(), **selector):
        request = {
            "targets": [{"bundle_id": name, "domains": domains, **selector}],
            "frontmost": False,
            "preflight": preflight,
            "image": image,
            "ocr": ocr,
        }
        raw = subprocess.check_output(
            [helper], input=(json.dumps(request) + "\n").encode(), timeout=10
        )
        return json.loads(raw)

    ready = observe(preflight=True, image=True, ocr=True)
    if ready.get("error") in {"accessibility_required", "screen_recording_denied"}:
        print("SKIP", ready["error"])
        return
    assert ready.get("ready"), ready.get("error")
    binary = build_fixture(root, name)
    app = subprocess.Popen([binary], cwd=root)
    try:
        deadline = time.monotonic() + 5
        while not (root / "windows.json").exists():
            assert app.poll() is None and time.monotonic() < deadline, "fixture timeout"
            time.sleep(0.05)
        ids = json.loads((root / "windows.json").read_text())
        assert len(set(ids.values())) == 5 and min(ids.values()) > 0

        def denied(code, **selector):
            # No text, image or metadata should survive a denied observation.
            result = observe(image=True, ocr=True, **selector)
            assert result == {"error": code}, (code, result.get("error"), result.keys())

        denied("ambiguous_window")
        denied("window_missing", title_contains="NotFound")
        denied("window_missing", window_id=ids["Canvas"], title_contains="Alpha")
        denied(
            "invalid_options",
            window_id=ids["Alpha"],
            region={"x": 0.9, "y": 0.0, "width": 0.5, "height": 0.5},
        )
        ax = observe(title_contains="alpha")
        assert ax.get("window_id") == ids["Alpha"], ax.get("error")
        assert ax["source"] == "ax" and "商品价格 39 元" in ax["text"]
        assert "png" not in ax and ax["bundle_id"] == name
        assert any("商品价格" in element["text"] for element in ax["elements"])

        visual = observe(window_id=ids["Alpha"], image=True)
        assert visual.get("title") == "Alpha", visual.get("error")
        png = base64.b64decode(visual["png"], validate=True)
        assert png.startswith(b"\x89PNG\r\n\x1a\n") and len(png) > 1000
        assert "无需验证码" in visual["text"] and "请输入" not in visual["text"]

        crop = observe(
            window_id=ids["Alpha"],
            image=True,
            region={"x": 0.0, "y": 0.0, "width": 0.5, "height": 0.5},
        )
        assert "png" in crop, crop.get("error")
        assert not any(crop.get(key) for key in ("title", "elements", "text"))
        # The PNG header stores the pixel width and height at offsets 16 and 20.
        part = base64.b64decode(crop["png"], validate=True)
        for offset in (16, 20):
            whole = int.from_bytes(png[offset : offset + 4], "big")
            half = int.from_bytes(part[offset : offset + 4], "big")
            assert abs(whole - 2 * half) <= 2, (whole, half)

        pixels = observe(window_id=ids["Canvas"], ocr=True)
        assert pixels.get("source") == "ocr", pixels.get("error") or pixels.get(
            "source"
        )
        assert "HARBOR" in pixels["text"].upper() and "png" not in pixels
        denied("sensitive_content", window_id=ids["Field"])
        denied("sensitive_content", window_id=ids["Member"])
        print(
            "PASS window selection, AX, PNG, crop, OCR, secure field and login blocking"
        )

        # WebKit may initialize its remote AX subtree only after the first AX query.
        deadline = time.monotonic() + 3
        while True:
            site = observe(
                window_id=ids["Site"], domains=["sample.invalid"], image=True
            )
            if (
                site.get("error") != "web_scope_unavailable"
                or time.monotonic() >= deadline
            ):
                break
            assert set(site) == {"error"}
            time.sleep(0.15)
        assert site.get("host") == "sample.invalid", site.get("error")
        assert "InsideWebArea" in site["text"]
        page_png = base64.b64decode(site.pop("png"), validate=True)
        assert int.from_bytes(page_png[20:24], "big") < int.from_bytes(
            png[20:24], "big"
        )
        for excluded in ("OutsideWebArea", "BelowViewport", "testquery"):
            assert excluded not in str(site), excluded
        denied("domain_not_allowed", window_id=ids["Site"], domains=["other.invalid"])
        denied("domain_not_allowed", window_id=ids["Site"], domains=["invalid"])
        denied("domain_required", window_id=ids["Site"])
        print(
            "PASS local WebKit domain, AX document boundary, query privacy and page crop"
        )
        asyncio.run(through_mcp(root, helper, name, ids["Alpha"]))
    finally:
        if app.poll() is None:
            app.terminate()
            app.wait(timeout=5)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        check(Path(folder).resolve())
