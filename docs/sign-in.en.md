# Sign in to Codex and Skydive on Mac

[ChatGPT account](#a-reuse-your-account) · [API key or gateway](#b-keep-your-api-key-or-gateway) · [Verification](#verify-and-troubleshoot) · [简体中文](guide.zh-CN.md#登录与授权)

**Already using Skydive?** Skip to [the text launcher](#4-switch-to-typing). Otherwise, choose A or B, then follow the four steps below. This [MCP server](../server.py) reuses the native session on your Mac. You can skip `codex mcp login skydive`.

## A. Reuse your account

Keep your existing ChatGPT sign-in. If you’re new to the CLI, run `codex login`, finish in the browser, then check with `codex login status`. Next, [check the same account on desktop](#1-sign-in-to-the-desktop-app). Even after CLI sign-in, your workspace needs Skydive access. See [OpenAI’s sign-in guide](https://learn.chatgpt.com/docs/auth).

## B. Keep your API key or gateway

Note your current model and provider using `/status` in the CLI or **Settings → Model Providers** on desktop. Keep that configuration. In step 1, use an eligible ChatGPT account for Skydive. An API key or gateway balance cannot unlock Skydive or pay for its usage.

> The CLI and Mac app share `~/.codex/config.toml` by default. If signing in would replace your connection, stop and check [your gateway settings](https://learn.chatgpt.com/docs/enterprise/connect-to-a-gateway). This adapter cannot isolate accounts. Third-party providers need their own credentials and must support tool calls.

## 1. Sign in to the desktop app

Open [ChatGPT for Mac](https://learn.chatgpt.com/docs/app). If you see this screen, click the black **Continue** button (继续登录), finish signing in through your browser, then return to the app. If you’re already signed in, open the profile menu to check your account and workspace.

<img src="images/sign-in.png" width="460" alt="ChatGPT for Mac in Chinese with the black Continue button above Sign in another way">

## 2. Open Skydive

At the bottom left of the sidebar, hover over the icon to the right of your profile. Click it when you see **Open Skydive**. If the icon is missing, check [availability and system requirements](https://help.openai.com/en/articles/20001745-using-skydive-on-mac-and-windows). You need macOS 26 or later.

<img src="images/open-skydive.png" width="560" alt="The Open Skydive tooltip above the icon to the right of the ChatGPT profile">

Screenshot from [OpenAI, Meet Skydive](https://openai.com/index/meet-skydive/). The project’s MIT license does not cover this image.

## 3. Allow Skydive to see and control your Mac

Follow the [setup prompts](https://help.openai.com/en/articles/20001745-using-skydive-on-mac-and-windows) to **System Settings → Privacy & Security**. Turn on **Skydive** in both panes. Each pair of screenshots shows the pane heading and the app’s switch in Chinese.

| Permission | Find Skydive and turn on the switch on the right |
| --- | --- |
| **Screen & System Audio Recording**<br>Read your screen | <img src="images/recording-title.png" width="420" alt="Screen and system audio recording heading"><br><img src="images/recording.png" width="420" alt="Screen recording enabled for Skydive"> |
| **Accessibility**<br>Click and type | <img src="images/accessibility-title.png" width="420" alt="Accessibility heading"><br><img src="images/accessibility.png" width="420" alt="Accessibility enabled for Skydive"> |

If prompted, use **Device Control and Data Access** instead of Accessibility. If Skydive is missing from the list, drag its icon from the setup window into the list, then enable it. You can skip microphone access for typing. Choose a keyboard shortcut that’s free.

## 4. Switch to typing

Activate Skydive. If it’s in voice mode, press **⌘D** to switch to typing. Save any draft elsewhere and leave the empty launcher visible with **Control computer** showing.

<img src="images/launcher.png" alt="Empty Skydive text launcher showing Control computer">

## Verify and troubleshoot

1. Follow the [installation steps](../README.en.md#installation) and run `make register` in your usual Codex environment. The [script](../register.py) uses the configuration under `CODEX_HOME` (default `~/.codex`) and preserves your provider. If you chose B, check that the original provider and model are still active.
2. In a new Codex session, use `/mcp` to find `skydive`. Ask Codex to call `skydive_status` once without arguments and submit no task. With an empty launcher, expect `state=idle`, `draft=false` and `reserved=false`. Check that `installed`, `trusted`, `unlocked` and `text_mode` are all `true`. This [local check](../engine.py) cannot confirm account access or remaining usage.
3. Follow the [first run](../README.en.md#first-run). Check that Codex called `skydive_run`, then confirm that **D10** in the Numbers restocking sheet shows **30**. The `ended` status only means activity stopped.

| Symptom | What to check |
| --- | --- |
| Skydive is missing or keeps asking you to sign in | If you also have ChatGPT Classic installed, open ChatGPT. Check macOS 26+, account, plan, region and workspace seat. Update and restart the app. Get the native test working first. |
| Codex replies but no tools appear | Open a fresh session in the environment where you registered the server. Restart it under [MCP settings](https://learn.chatgpt.com/docs/extend/mcp). Check client policy and model support for tools. |
| `not_installed` or `invalid_signature` | Finish setup or update through the official app. The adapter expects `~/.codex/skydive/Skydive.app`. Keep signature checks in place. |
| `accessibility_required` or `locked` | Unlock your Mac. Check Accessibility for the process calling the adapter. That process needs its own Screen Recording permission only for images or OCR. |
| `closed`, `hidden`, `unknown` or `text_mode=false` | A run can try to launch a closed app. Otherwise, show the launcher, switch to typing, save any draft elsewhere and check again with an empty field. None of these states diagnoses sign-in. |
| `reserved=true`, `working` or `usage_paused` | Check the original run. For a usage pause, review limits and costs in the native app. The adapter never approves continued spending or buys credits. |

Before entering credentials, confirm desktop activity and observation have stopped. Keep passwords, one-time codes, API keys, cookies, tokens and credential files out of tool arguments, chats and issue reports. Tool results, including text and images, may be sent to your model provider with the conversation. See [privacy](../SECURITY.md) and [validation limits](validation.md).
