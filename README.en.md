<p align="center"><img src="docs/banner.svg" width="100%" alt="Skydive MCP · Run, observe, replay"></p>

<p align="center"><a href="README.md">简体中文</a>　·　<a href="README.en.md">English</a>　·　<a href="https://github.com/18684917101/skydive-mcp/releases/tag/v0.5.0">v0.5.0</a>　·　<a href="LICENSE">MIT</a></p>

# Skydive MCP

Give a Mac desktop task to Skydive from Codex, then review the window text, screenshots and steps. **Reuse an existing Skydive session with your ChatGPT account, or keep Codex on an API key or compatible model gateway and authorize Skydive separately.**

[Sign-in options](#choose-how-to-sign-in) · [Installation](#installation) · [Verify the connection](#first-run) · [Offline replay](#try-it-without-desktop-access) · [Sign-in guide](docs/sign-in.en.md)

## Choose how to sign in

| How do you use Codex? | In Codex | In the ChatGPT desktop app on your Mac |
| --- | --- | --- |
| [**A · ChatGPT account**](docs/sign-in.en.md#a-reuse-your-account) | Keep your ChatGPT sign-in. For a new CLI login, run `codex login` and finish in your browser. | Select the same account and an eligible workspace. If Skydive already works, reuse that session. Complete any prompts you see. |
| [**B · API key or relay**](docs/sign-in.en.md#b-keep-your-api-key-or-gateway) | Keep your API key, model and gateway settings. | Sign in with an eligible ChatGPT account, choose the workspace and set up Skydive separately. An API key or relay balance alone cannot grant access. |

> The adapter reuses the native Skydive session. A Codex CLI login alone does not guarantee access. If your clients share settings, read the [limits of option B](docs/sign-in.en.md#b-keep-your-api-key-or-gateway) before switching accounts. Never give this server passwords, keys or tokens.

**Test Skydive first.** Open **Skydive** at the bottom of the ChatGPT desktop sidebar. Grant Screen Recording and either Accessibility or Device Control and Data Access as prompted. Switch to typing and ask “Use only Mac Calculator to add 17 and 25. Leave the result visible.” Look for **42** in Calculator. Wait for the task to finish and leave the empty text field visible. If the entry is missing, check [system, plan, region and workspace eligibility](https://help.openai.com/en/articles/20001745-using-skydive-on-mac-and-windows).

This unofficial local MCP server connects Codex to the native app over stdio. It opens no listening port. OpenAI does not endorse this project. The native app is distributed separately.

## Installation

Use macOS 26 or later with Xcode Command Line Tools, [uv](https://docs.astral.sh/uv/), Python 3.12–3.14 and the Codex CLI. The adapter expects the signed app at `~/.codex/skydive/Skydive.app`. Launcher UI or language changes may affect detection.

```sh
git clone https://github.com/18684917101/skydive-mcp.git
cd skydive-mcp
make check
```

This builds the Swift helpers, installs locked dependencies, runs isolated tests and checks readiness without submitting a desktop task. In addition to Skydive’s own permissions, the process calling the adapter needs Accessibility. It also needs Screen Recording for images or OCR.

From the final installation directory, run `make register` in the same environment you use for Codex. It adds the server path under `[mcp_servers.skydive]` in your Codex user configuration and preserves your model and provider settings. Run `make unregister` before moving or deleting the checkout.

## First run

In a fresh Codex session, find `skydive` with `/mcp` and ask Codex to call `skydive_status` without arguments. [Seven tools](#tools) and a response with `state=idle` and `draft=false` indicate a connected server and an empty launcher. If the app is `closed`, the adapter can try to launch it on the next run. **Readiness cannot confirm sign-in or available usage.** See [troubleshooting](docs/sign-in.en.md#verify-and-troubleshoot).

> Call `skydive_run` to clear Mac Calculator, calculate 37 × 19 and leave the result visible. Use only Calculator. Omit `observation` and `capture`. I’ll check the display myself.

Confirm that Codex called the tool and Calculator now shows **703**. A chat answer or an `ended` status alone is insufficient.

<details>
<summary>Optional example with window observation and OCR</summary>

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

## Try it without desktop access

**If a run ended, did it check all seven items?** [Download the interactive replay](https://github.com/18684917101/skydive-mcp/releases/download/v0.5.0/replay.html), open the HTML file and inspect flight SD422. Switch between **Full run** and **One gap**. Both runs ended. Only one recorded the gate for that flight. Select any flight, use the arrow keys, or play the sequence.

[![Seven-flight replay showing gate D08 and its source excerpt](docs/replay.en.png)](https://github.com/18684917101/skydive-mcp/releases/download/v0.5.0/replay.html)

The replay is self-contained. Its synthetic samples go through the [same checkpoint matcher](observation.py) as live runs. Run `make demo` with Python 3.12–3.14 to reproduce both reports without starting Skydive. See [validation](docs/validation.md).

## Tools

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
