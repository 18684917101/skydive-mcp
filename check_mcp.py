"""List tools and check readiness. A real desktop task requires explicit --instruction and --request-id."""

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main(args):
    params = StdioServerParameters(
        command=sys.executable,
        args=["-I", str(Path(__file__).with_name("server.py").resolve())],
    )
    async with (
        stdio_client(params) as (reader, writer),
        ClientSession(reader, writer) as session,
    ):
        await session.initialize()
        print([x.name for x in (await session.list_tools()).tools], flush=True)

        async def call(tool, **kw):
            start = time.monotonic()
            result = await session.call_tool("skydive_" + tool, kw)
            if result.isError:
                raise RuntimeError(result.content)
            r = result.structuredContent
            print(
                tool,
                round(time.monotonic() - start, 3),
                json.dumps(r, ensure_ascii=False),
                flush=True,
            )
            return r

        if args.instruction:
            if not args.request_id:
                raise SystemExit("--request-id required")
            await call(
                "run",
                instruction=args.instruction,
                request_id=args.request_id,
                mode=args.mode,
                wait_seconds=args.wait,
                timeout_seconds=args.timeout,
            )
        elif args.stop:
            await call("stop", run_id=args.stop)
        else:
            await call(
                "status",
                run_id=args.run_id,
                wait_seconds=args.wait if args.run_id else 0,
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--instruction")
    actions.add_argument("--run-id")
    actions.add_argument("--stop")
    parser.add_argument("--request-id")
    parser.add_argument("--mode", choices=["sync", "async"], default="sync")
    parser.add_argument("--timeout", type=int, default=120)
    parser.add_argument("--wait", type=int, default=25)
    asyncio.run(main(parser.parse_args()))
