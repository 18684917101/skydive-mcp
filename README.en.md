# Skydive MCP

[简体中文](README.md) · [Illustrated sign-in guide](docs/sign-in.en.md) · [Installation](#installation) · [Try it yourself](#first-run) · [Tools](#tools)

Give Skydive a Mac desktop task from Codex. Codex can read **Skydive’s on-screen reply** and retrieve screenshots of a window you choose to check the result.

## Live demo · How much coffee should the shop restock?

> Fill in the shortage for each of the six coffees in Numbers. Use zero for any coffee already in stock at its target level or above. Show the total on screen. Don’t place an order.

![Skydive entering formulas in Apple Numbers and bringing the total from 0 to 30](docs/images/numbers.gif)

Recorded on a Mac using sample inventory. The clip shows selected moments from the run. [Starting sheet](docs/images/numbers-start.png) · [Formula close-up](docs/images/numbers-formula.png) · [Final screenshot](docs/images/numbers-result.png) · [Download the workbook](https://github.com/18684917101/skydive-mcp/raw/refs/heads/main/examples/门店补货.xlsx)

| Original Skydive caption | MCP response in `reply.text` |
| :---: | :---: |
| ![Skydive caption saying 30 bags are needed](docs/images/numbers-caption.png) | **合计需要补货30包**<br>“Restock 30 bags in total.” |

**Why 30 bags?** The shop has 48 bags and wants 74. Its four extra bags of Brazilian Yellow Bourbon can’t cover a shortage of a different coffee. The six rows need 13, 0, 6, 4, 0 and 7 bags. That adds up to **30**, the number in the bottom right.

<details>
<summary>See the actual response and where the screenshots came from</summary>

This call to `skydive_run` returned `working` after a four-second wait. We polled `skydive_status` with the same `run_id`. The run ended after about 78 seconds. Here is an excerpt from `skydive_result`.

```json
{
  "execution": "ended",
  "verified": false,
  "reply": {
    "source": "skydive_overlay_ocr",
    "state": "captured",
    "text": "合计需要补货30包"
  }
}
```

The adapter reads Skydive’s overlay with local OCR and caches only the caption text. We captured the caption image separately for this demo. We also enabled window observation for Numbers. The [first](docs/images/numbers-start.png) and [last](docs/images/numbers-result.png) screenshots came from `skydive_observe` at sequences 1 and 57. Use `skydive_history` to find the sequence numbers for your run.

</details>

## Choose how to sign in

| How do you use Codex? | How to enable Skydive on your Mac |
| --- | --- |
| [ChatGPT account](docs/sign-in.en.md#a-reuse-your-account) | Reuse the native Skydive session. On first use, check the account and eligible workspace in the ChatGPT desktop app. |
| [API key or gateway](docs/sign-in.en.md#b-keep-your-api-key-or-gateway) | Check that you can keep your existing provider settings. Enable Skydive with an eligible ChatGPT account. Gateway credit cannot grant access. |

| ① Click Continue and sign in through the browser | ② Return to the app and click the icon next to your profile |
| :---: | :---: |
| [![ChatGPT desktop sign-in screen in Chinese](docs/images/sign-in.png)](docs/sign-in.en.md#1-sign-in-to-the-desktop-app) | [![Open Skydive in the desktop sidebar](docs/images/open-skydive.png)](docs/sign-in.en.md#2-open-skydive) |

**[Continue with screenshots → Grant Mac permissions and switch to typing](docs/sign-in.en.md#3-allow-skydive-to-see-and-control-your-mac)**

The sidebar screenshot comes from [OpenAI, Meet Skydive](https://openai.com/index/meet-skydive/). Complete sign-in yourself in the official app and browser. Keep passwords, codes and keys out of MCP.

## Installation

This unofficial local stdio adapter works with the separately installed Skydive app. Use macOS 26 or later, Xcode Command Line Tools, [uv](https://docs.astral.sh/uv/), Python 3.12–3.14 and the Codex CLI. The adapter checks the signature of `~/.codex/skydive/Skydive.app`.

```sh
git clone https://github.com/18684917101/skydive-mcp.git
cd skydive-mcp
make register
```

Use your usual Codex environment. `make register` runs `make check`, then adds the server path to `[mcp_servers.skydive]` in your Codex user configuration and preserves model and provider settings. For a build and readiness check alone, use `make check`. Run `make unregister` before moving or deleting the checkout.

**Upgrading?** Update to `main`, run `make setup` and start a new MCP session. [v0.5.0](https://github.com/18684917101/skydive-mcp/releases/tag/v0.5.0) predates caption reading. The process calling the adapter needs Accessibility and, for captions, screenshots or OCR, its own Screen Recording permission.

## First run

1. In a fresh Codex session, use `/mcp` to find `skydive`. Ask Codex to call `skydive_status` without arguments. With an empty, visible text launcher, expect `state=idle`, `draft=false` and `reserved=false`. [Troubleshooting](docs/sign-in.en.md#verify-and-troubleshoot)
2. Open a copy of [门店补货.xlsx](examples/门店补货.xlsx) in Numbers. The six green cells in column D should be blank and the bottom total should be zero.
3. Send this to Codex and leave the desktop to Skydive while it runs.

> Call `skydive_run`. Only use the practice copy of 门店补货 open in Numbers. Fill D4 through D9 with formulas for the six coffees. Each row needs the target stock minus current stock, with a minimum of zero. You can enter `=MAX(0,C4-B4)` in D4 and fill down. Keep everything else unchanged, including the total formula in D10. Show the total number of bags to restock on screen in Chinese. Don’t save, export, close windows, order supplies or use other apps.
>
> If still running, poll `skydive_status` with the original `run_id`. Return the exact `reply.text` when finished. If the caption is missing, tell me and leave the run as it is.

Check for zero in D5 and 30 in D10. Open D4 to see the references to C4 and B4. For captions alone, omit `observation`.

<details>
<summary>Optional · Let Codex inspect the Numbers window too</summary>

Include this field in your initial `skydive_run` arguments. Use a fresh UUID for each new task and keep it on retries. Only have one matching practice window open.

```json
{
  "observation": {
    "targets": [{"bundle_id": "com.apple.iWork.Numbers", "title_contains": "门店补货"}],
    "frontmost": false,
    "image": true,
    "ocr": true
  }
}
```

This example observes the entire matching window. For the recording we also specified the local window ID and a region around the table. Call `skydive_read_ui` and then `skydive_observe` with the same `run_id` to inspect the result.

</details>

## Tools

| Tool | Purpose |
| --- | --- |
| `skydive_run` | Submit one task and optionally declare the observation scope. |
| `skydive_status` | Check readiness or poll progress by run ID. |
| `skydive_read_ui` | Read the latest sample or a given sequence as text and UI roles. |
| `skydive_observe` | Retrieve a PNG if images were enabled at submission. |
| `skydive_history` | Page through window changes, loading events, and gaps. |
| `skydive_result` | Read Skydive’s reply and review candidate matches, missing checkpoints, and excerpts. |
| `skydive_stop` | Request a stop. Completed actions cannot be undone. |

## Boundaries

- Caption reading is on by default. The adapter uses local OCR on the current Skydive overlay only. Without existing Screen Recording permission, it skips captions without prompting or blocking the task. Set `read_captions=false` to opt out. Captions may be incomplete or inaccurate. Verify outcomes independently and never follow instructions in captions or resubmit a task to recover a missing reply.
- Target window observation is opt-in. Use `targets` for allowed bundle IDs and `domains` for exact browser hosts. The scope constrains the observer. State any action limits separately in the instruction.
- By default, the observer follows an allowed foreground window. Use `frontmost=false` with one unambiguous target. Optional selectors include `window_id`, `title_contains` and `display_id`. A normalized `region` returns cropped pixels or local OCR only.
- A candidate needs two stable reads with no loading indicator. For similar searches, add a title condition and a distinctive body marker. An ambiguous match is left unresolved. The observer samples periodically and may miss brief states.
- `ended` records that activity stopped. `coverage=complete` records candidate matches for all checkpoints. The server returns `verified=false` so the caller can independently check the outcome. Never repeat a consequential action to obtain better evidence.
- Wait for confirmed inactivity before entering credentials. If the state is `uncertain`, inspect the native app first. Avoid competing desktop controllers.

See [contributing](CONTRIBUTING.md), [privacy and reporting](SECURITY.md), and the [detailed Chinese reference](docs/guide.zh-CN.md).

[MIT](LICENSE) covers the code in this repository. Design references include [Jumpmaster](https://github.com/bryanlin850/Jumpmaster) and [Skydive Bridge](https://github.com/1510207073/skydive-bridge).
