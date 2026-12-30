"""Run only when requested. Build a disposable, independently named AppKit fixture and adapter copy."""

import json
import plistlib
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

BASE = Path(__file__).resolve().parents[1]


def check(root):
    name = "local.mcp.fixture.x" + uuid.uuid4().hex
    app = root / "LifecycleFixture.app"
    binary = app / "Contents" / "MacOS" / "Fixture"
    binary.parent.mkdir(parents=True)
    (app / "Contents" / "Info.plist").write_bytes(
        plistlib.dumps(
            {
                "CFBundleName": "Lifecycle Fixture",
                "CFBundleIdentifier": name,
                "CFBundleExecutable": "Fixture",
                "CFBundlePackageType": "APPL",
                "CFBundleVersion": "1",
                "NSPrincipalClass": "NSApplication",
            }
        )
    )
    subprocess.run(["swiftc", BASE / "tests/Fixture.swift", "-o", binary], check=True)
    subprocess.run(["codesign", "--sign", "-", "--identifier", name, app], check=True)
    # Bind the test build to this exact temporary bundle and to its ad hoc signature.
    source = (BASE / "SkydiveAX.swift").read_text()
    source = (
        source[: source.index("let bundleID =")]
        + f'let bundleID = "{name}"\nlet bundlePath = URL(fileURLWithPath:"{app}", isDirectory:true)\n'
        + source[source.index("let input =") :]
    )
    source = (
        source[: source.index("  let requirement =")]
        + f'  let requirement = #"identifier "{name}""#\n'
        + source[source.index("  guard SecStaticCode") :]
    )
    source = (
        source[: source.index("let textMode =")]
        + "let textMode = true\n"
        + source[source.index("let basic:") :]
    )
    source = source.replace('"Skydive Launcher"', '"Local lifecycle fixture"')
    assert "com.openai.sky.dive" not in source and ".codex/skydive" not in source
    (root / "test.swift").write_text(source)
    helper = root / "fixture-adapter"
    subprocess.run(["swiftc", root / "test.swift", "-o", helper], check=True)

    def call(cmd, **kwargs):
        out = json.loads(
            subprocess.check_output(
                [helper],
                input=json.dumps({"command": cmd, **kwargs}).encode(),
                timeout=12,
            )
        )
        print(cmd, out, flush=True)
        return out

    assert call("inspect")["state"] == "closed"
    start = time.monotonic()
    own = call("launch")["instance"]
    for _ in range(8):
        if call("inspect", diagnostic=True)["state"] == "idle":
            break
        time.sleep(0.25)
    print("ready", round(time.monotonic() - start, 3))
    assert call("quit", instance=own + "0")["error"] == "instance_changed"
    assert call("inspect")["instance"] == own
    assert call("quit", instance=own)["exited"]
    assert call("inspect")["state"] == "closed"


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as d:
        check(Path(d).resolve())
