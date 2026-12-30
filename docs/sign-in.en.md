# Sign in to Codex and Skydive on Mac

[ChatGPT account](#a-reuse-your-account) · [API key or gateway](#b-keep-your-api-key-or-gateway) · [Verification](#verify-and-troubleshoot) · [简体中文](guide.zh-CN.md#登录与授权)

**Codex calls the model. Skydive controls the desktop.** Choose one path on the Mac that will run both. This [local stdio server](../server.py) submits tasks through the [native text launcher](../SkydiveAX.swift). It has no sign-in page or OAuth flow. You don’t need `codex mcp login skydive`.

## A. Reuse your account

1. **Check Codex.** Keep your existing ChatGPT sign-in. If you’re new to the CLI, run `codex login` and complete the browser flow. Use `codex login status` locally to check the CLI sign-in method. On desktop, check the profile menu. See [Codex authentication](https://learn.chatgpt.com/docs/auth).
2. **Open the ChatGPT desktop app.** Select the same account and an eligible workspace. Click **Skydive** next to your profile at the bottom of the sidebar. If you already use Skydive, go straight to [verification](#verify-and-troubleshoot).
3. Complete any sign-in or approval prompts in the official app yourself. A CLI login alone does not guarantee access. The adapter reuses the session available to Skydive and never imports CLI tokens.

## B. Keep your API key or gateway

For example, you can start tasks from a Codex CLI configured for a compatible model gateway while using a ChatGPT account for Skydive in the desktop app.

> **Check before changing sign-in methods.** The CLI and Mac app read the same configuration by default. This path depends on your clients keeping both the provider connection and the desktop account usable. If signing in would replace your API login, stop before switching. The adapter cannot isolate sessions. See [OpenAI’s gateway setup and verification guide](https://learn.chatgpt.com/docs/enterprise/connect-to-a-gateway).

1. **Check your Codex connection.** If you’re starting from scratch, follow the [API key sign-in instructions](https://learn.chatgpt.com/docs/auth) or your gateway provider’s setup guide in Codex. Otherwise, keep your current configuration. Send a simple message and confirm a response. Use `/status` in the CLI to check the active provider and model, or check **Settings → Model Providers** on desktop. There is no need to run `codex logout`.
2. **Authorize Skydive in the official ChatGPT desktop app.** If signed out, select **Continue** and sign in through the browser with an eligible ChatGPT account. Return to the app, select the right workspace and open **Skydive** at the bottom of the sidebar. Complete the setup prompts. An API key, relay URL or gateway balance cannot grant this access.
3. **Return to the original Codex client.** Confirm the same provider and model are active and a new message still works. Your model and gateway must support tool calls. Skydive uses the account’s plan allowance and applicable credits. A third-party relay balance does not cover that usage.

## Verify and troubleshoot

1. **Verify Skydive directly.** Follow the [Mac setup prompts](https://help.openai.com/en/articles/20001745-using-skydive-on-mac-and-windows) for Screen Recording and either Accessibility or Device Control and Data Access. In voice mode, press ⌘D while Skydive is active to switch to typing. Microphone access is optional. In Skydive, type “Use only Mac Calculator to add 17 and 25. Leave the result visible.” Look for **42** in Calculator. Wait for the task to finish and leave the text launcher visible with an empty input.
2. **Check the connection.** Follow the [installation steps](../README.en.md#installation). Run `make register` in your usual Codex environment. The [registration script](../register.py) adds the server entry to the user configuration under `CODEX_HOME` (default `~/.codex`). It preserves your model provider. Changing `CODEX_HOME` does not change the path where the adapter looks for Skydive.
3. **Check the launcher.** In a fresh Codex session, use `/mcp` to find `skydive`. Ask Codex to call `skydive_status` once without arguments and submit no task. Expect `installed`, `trusted`, `unlocked` and `text_mode` to be `true`, with `reserved=false`. A visible, empty launcher should report `state=idle` and `draft=false`. This [local check](../engine.py) cannot confirm account access or remaining usage.
4. **Verify a desktop action.** Send the [first run prompt](../README.en.md#first-run) to Codex. Check that it called `skydive_run` and the Calculator display changed from **42** to **703**. Neither a chat answer nor `ended` alone confirms the result.

| Symptom | What to check |
| --- | --- |
| Skydive is missing or keeps asking you to sign in | If you also have ChatGPT Classic installed, open ChatGPT. Check macOS 26+, account, plan, region and workspace seat. Update and restart the app. Get the native test working first. |
| Codex replies but no tools appear | Open a fresh session in the environment where you registered the server. Restart it under [MCP settings](https://learn.chatgpt.com/docs/extend/mcp). Check client policy and model support for tools. |
| `not_installed` or `invalid_signature` | Finish setup or update through the official app. The adapter expects `~/.codex/skydive/Skydive.app`. Keep signature checks in place. |
| `accessibility_required` or `locked` | Unlock your Mac. Check Accessibility for the process calling the adapter. That process needs its own Screen Recording permission only for images or OCR. |
| `closed`, `hidden`, `unknown` or `text_mode=false` | A run can try to launch a closed app. Otherwise, show the launcher, switch to typing, save any draft elsewhere and check again with an empty field. None of these states diagnoses sign-in. |
| `reserved=true`, `working` or `usage_paused` | Check the original run. For a usage pause, review limits and costs in the native app. The adapter never approves continued spending or buys credits. |

Before entering credentials, confirm desktop activity and observation have stopped. Keep passwords, one-time codes, API keys, cookies, tokens and credential files out of tool arguments, chats and issue reports. Tool results, including text and images, may be sent to your model provider with the conversation. See [privacy](../SECURITY.md) and [validation limits](validation.md).
