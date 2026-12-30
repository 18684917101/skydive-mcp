"""Install/uninstall this one local entry, preserving the rest of config.toml verbatim."""

import argparse
import fcntl
import json
import os
import tempfile
from pathlib import Path

import tomllib

BASE = Path(__file__).resolve().parent
CONFIG = Path(os.environ.get("CODEX_HOME", str(Path.home() / ".codex"))) / "config.toml"
SPEC = {
    "command": str(BASE / ".venv/bin/python"),
    "args": ["-I", str(BASE / "server.py")],
    "enabled": True,
}
SECTION = (
    "\n[mcp_servers.skydive]\ncommand = "
    + json.dumps(SPEC["command"])
    + "\nargs = "
    + json.dumps(SPEC["args"])
    + "\nenabled = true\n"
).encode()


def register(config, remove=False):
    if config.is_symlink():
        raise ValueError("配置文件为符号链接，请使用 Codex 自带的 MCP 管理界面。")
    config.parent.mkdir(parents=True, exist_ok=True)
    with config.open("a+b") as fd:
        fcntl.flock(fd, fcntl.LOCK_EX)
        fd.seek(0)
        old = fd.read()
        parsed = tomllib.loads(old.decode())
        previous = parsed.get("mcp_servers", {}).get("skydive")
        if remove:
            if previous is None:
                return "already absent"
            if previous != SPEC or old.count(SECTION) != 1:
                raise ValueError("配置已在外部修改，请用 codex mcp remove skydive。")
            data = old.replace(SECTION, b"", 1)
            del parsed["mcp_servers"]["skydive"]
            if parsed.get("mcp_servers") == {} and "[mcp_servers]" not in old.decode():
                del parsed["mcp_servers"]
        else:
            if previous == SPEC:
                return "already registered"
            if previous is not None:
                raise ValueError("已有同名配置，未覆盖。")
            data = old + SECTION
            parsed.setdefault("mcp_servers", {})["skydive"] = SPEC
        if tomllib.loads(data.decode()) != parsed:
            raise ValueError("检测到无关改动，未写入。")
        with tempfile.NamedTemporaryFile(dir=config.parent, delete=False) as tmp:
            tmp.write(data)
            tmp.flush()
            os.fsync(tmp.fileno())
        try:
            if (
                not os.path.samestat(config.stat(), os.fstat(fd.fileno()))
                or config.read_bytes() != old
            ):
                raise RuntimeError("配置已变化，请重新检查。")
            os.replace(tmp.name, config)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
    return "removed" if remove else "registered"


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--remove", action="store_true")
    args = cli.parse_args()
    if not args.remove and not all(
        os.access(p, os.X_OK) for p in [SPEC["command"], BASE / "build/SkydiveAX"]
    ):
        raise SystemExit("请先运行构建和测试。")
    print(CONFIG, register(CONFIG, args.remove))
