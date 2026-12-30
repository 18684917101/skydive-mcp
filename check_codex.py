"""Read-only smoke test through a fresh ephemeral Codex host (no model turn)."""

import json
import signal
import subprocess
import tomllib

from register import CONFIG


def test():
    servers = tomllib.loads(CONFIG.read_text())["mcp_servers"]
    assert "skydive" in servers
    command = ["codex", "app-server", "--stdio"]
    for name in servers:
        if name != "skydive":
            command.extend(["-c", f"mcp_servers.{name}.enabled=false"])
    proc = subprocess.Popen(
        command,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    )

    def rpc(method, params, id=None):
        body = {"method": method, "params": params}
        if id is not None:
            body["id"] = id
        print(json.dumps(body), file=proc.stdin, flush=True)
        if id is None:
            return
        while line := proc.stdout.readline():
            reply = json.loads(line)
            if reply.get("id") == id:
                if "error" in reply:
                    raise RuntimeError(reply["error"]["message"][:300])
                return reply["result"]
        raise RuntimeError("server disconnected")

    def timeout(*args):
        raise TimeoutError("app-server timeout")

    signal.signal(signal.SIGALRM, timeout)
    signal.alarm(40)
    try:
        rpc(
            "initialize",
            {
                "clientInfo": {"name": "local_skydive_check", "version": "1.0"},
                "capabilities": {"experimentalApi": True},
            },
            1,
        )
        rpc("initialized", {})
        thread = rpc("thread/start", {"ephemeral": True}, 2)["thread"]["id"]
        items = rpc(
            "mcpServerStatus/list",
            {"threadId": thread, "detail": "toolsAndAuthOnly", "limit": 100},
            3,
        )
        tools = next(s["tools"] for s in items["data"] if s["name"] == "skydive")
        print("Codex tools:", sorted(tools), flush=True)
        assert set(tools) == {
            "skydive_run",
            "skydive_status",
            "skydive_stop",
            "skydive_observe",
            "skydive_read_ui",
            "skydive_history",
            "skydive_result",
        }
        options = tools["skydive_run"]["inputSchema"]["properties"]
        assert "observation" in options and "capture" in options
        assert options["read_captions"]["default"] is True
        print("Codex capture and caption options available", flush=True)
        result = rpc(
            "mcpServer/tool/call",
            {
                "threadId": thread,
                "server": "skydive",
                "tool": "skydive_status",
                "arguments": {},
            },
            4,
        )
        print("Codex readiness:", str(result)[:600])
        assert not result.get("isError")
    finally:
        signal.alarm(0)
        proc.stdin.close()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.terminate()
            proc.wait(timeout=5)


if __name__ == "__main__":
    test()
