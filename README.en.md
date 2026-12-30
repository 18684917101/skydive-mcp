<p align="center"><img src="docs/banner.svg" width="100%" alt="Skydive MCP · Run, observe, replay"></p>

<p align="center"><a href="README.md">简体中文</a>　·　<a href="README.en.md">English</a>　·　<a href="https://github.com/18684917101/skydive-mcp/releases/tag/v0.5.0">v0.5.0</a>　·　<a href="LICENSE">MIT</a></p>

# Skydive MCP

Give a desktop task to Skydive on macOS, then review what appeared on screen while it ran. This unofficial local MCP server connects Codex to the native app over stdio. It opens no listening port. OpenAI does not endorse this project. The native app is distributed separately.

**If a run ended, did it check all seven items?** A final screenshot can only show where the run stopped. With observation enabled, you can trace each checkpoint back to a window, inspect its text, and see where a sample went missing.

[**Download the interactive replay**](https://github.com/18684917101/skydive-mcp/releases/download/v0.5.0/replay.html) · [Installation](#installation) · [Validation](docs/validation.md) · [Privacy](SECURITY.md)

## Try it without desktop access

Open the downloaded HTML file and inspect flight SD422. Switch between **Full run** and **One gap**. Both runs ended. Only one recorded the gate for that flight. Select any flight, use the arrow keys, or play the sequence.

[![Seven-flight replay showing gate D08 and its source excerpt](docs/replay.en.png)](https://github.com/18684917101/skydive-mcp/releases/download/v0.5.0/replay.html)

The replay is self-contained. Its synthetic samples go through the [same checkpoint matcher](observation.py) as live runs. Run `make demo` with Python 3.12–3.14 to reproduce both reports without starting Skydive.

## Installation

Use a Mac with Xcode Command Line Tools, [uv](https://docs.astral.sh/uv/), Python 3.12–3.14, and the Codex CLI. Set up the native Skydive app and use text mode once. The adapter looks for the signed app at `~/.codex/skydive/Skydive.app`. Launcher UI or language changes may affect detection.

```sh
git clone https://github.com/18684917101/skydive-mcp.git
cd skydive-mcp
make check
```

This builds the Swift helpers, installs locked dependencies, runs isolated tests and checks readiness. It does not submit a desktop task. Review the readiness response before proceeding. The calling process needs Accessibility permission. Images and OCR also require Screen Recording.

Run `make register` from the final installation directory to add the absolute server path to your Codex configuration. Open a fresh session and check for seven tools. Run `make unregister` before moving or deleting the checkout.

## First run

> Use Skydive to calculate 37 × 19 in Calculator. Leave the result visible. Observe only Calculator, and tell me whether the display shows 703.

<details>
<summary>Example skydive_run arguments</summary>

```json
{
  "instruction": "Calculate 37 × 19 in Calculator and leave the result visible.",
  "request_id": "9f27c6b6-dfb5-43e6-92ac-e80641318969",
  "wait_seconds": 3,
  "observation": {
    "targets": [{"bundle_id": "com.apple.calculator"}],
    "frontmost": false,
    "image": true,
    "ocr": true,
    "checkpoints": [{"name": "Display", "match_all": ["703"]}]
  }
}
```

Choose a fresh UUID for each new task. Keep it unchanged on retries. If the wait expires, poll the original `run_id`. Request `include_excerpt=true` in `skydive_result` and inspect the returned `seq` with `skydive_read_ui` or `skydive_observe`.

</details>

| Tool | Purpose |
| --- | --- |
| `skydive_run` | Submit one task and optionally declare the observation scope. |
| `skydive_status` | Check readiness or poll progress by run ID. |
| `skydive_read_ui` | Read the latest sample or a given sequence as text and UI roles. |
| `skydive_observe` | Retrieve a PNG if images were enabled at submission. |
| `skydive_history` | Page through window changes, loading events, and gaps. |
| `skydive_result` | Review candidate matches, missing checkpoints, and excerpts. |
| `skydive_stop` | Request a stop. Completed actions cannot be undone. |

## Boundaries

- Observation is opt-in. Use `targets` for allowed bundle IDs and `domains` for exact browser hosts. The scope constrains the observer. State any action limits separately in the instruction.
- By default, the observer follows an allowed foreground window. Use `frontmost=false` with one unambiguous target. Optional selectors include `window_id`, `title_contains` and `display_id`. A normalized `region` returns cropped pixels or local OCR only.
- A candidate needs two stable reads with no loading indicator. For similar searches, add a title condition and a distinctive body marker. An ambiguous match is left unresolved. The observer samples periodically and may miss brief states.
- `ended` records that activity stopped. `coverage=complete` records candidate matches for all checkpoints. The server returns `verified=false` so the caller can independently check the outcome. Never repeat a consequential action to obtain better evidence.
- Wait for confirmed inactivity before entering credentials. If the state is `uncertain`, inspect the native app first. Avoid competing desktop controllers.

See [contributing](CONTRIBUTING.md), [privacy and reporting](SECURITY.md), and the [detailed Chinese reference](docs/guide.zh-CN.md).

[MIT](LICENSE) covers this repository. Design references include [Jumpmaster](https://github.com/bryanlin850/Jumpmaster) and [Skydive Bridge](https://github.com/1510207073/skydive-bridge).
