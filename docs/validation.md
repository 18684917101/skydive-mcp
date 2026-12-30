# 验证范围 · Validation

以下记录对应 v0.5.0。开发机使用 macOS 26.5.1、Python 3.14.5 和 MCP Python SDK 1.30.0。自动测试以替身隔离真实桌面。

## 登录与授权 · Sign-in coverage

[两种登录方式](guide.zh-CN.md#登录与授权)都需要手动验证原生 Skydive。仓库的[注册测试](../tests/test_registration.py)在临时配置中检查添加、移除和同名冲突。[Codex 连接检查](../check_codex.py)枚举工具并调用无参数的 `skydive_status`，不向模型发送请求。即使检查通过，也无法证明 Skydive 已获授权、账号还有额度或特定中转站支持工具调用。

The [two sign-in paths](sign-in.en.md) describe how to use an existing native session. Registration tests use temporary configuration files. The Codex check lists tools and queries local readiness without a model turn. These checks do not test live sign-in, automatic session sharing, account limits or gateway compatibility. Use the [manual verification steps](sign-in.en.md#verify-and-troubleshoot) to check your setup.

## 本地检查

| 本地检查 | 覆盖范围 |
| --- | --- |
| `make test` | 52 项测试，覆盖真实 stdio 传输、后台进程、文件锁、防重、取消、观察范围、缓存清理和异常接管。 |
| `make demo-check` | 将两组模拟航班数据送入实际匹配器，校对交互演示中的完整记录和缺失记录。 |
| `tests/mac_observe.py` | 本地临时 AppKit 窗口和内联 WKWebView。测试 AX 中文、区域截图、Vision OCR、网页域名、视口裁剪、登录拦截和 PNG 回放。 |
| `tests/mac_capture.py` | 临时聊天窗口，覆盖候选关键帧、末帧和窗口消失。 |
| 独立 Codex 会话 | 临时配置加载 7 个工具，并用模拟启动器检查连接。 |

新版本在本地临时窗口和模拟数据中验证。真实 Chrome、iPhone 镜像与原生 Skydive 同时跨应用切换仍需要单独验证。没有通过真实交易、真实登录或外发消息测试。

## What the checks establish

The 52 automated checks exercise the real stdio transport and detached workers with simulated desktop adapters. The optional native fixtures test Apple's Accessibility, ScreenCaptureKit, and Vision frameworks against disposable windows. A separate Codex host discovered all seven tools with the simulated launcher.

The continuous integration job builds the Swift helpers, runs the isolated tests, and checks the replay against the production matcher. It does not exercise a logged-in desktop. An end-to-end handoff between a live Skydive instance, Chrome, and iPhone Mirroring remains unverified. A UI language change or app update can affect detection.
