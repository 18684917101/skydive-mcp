# 验证范围 · Validation

## Numbers 实录 · Live Numbers demo

[中文版](../README.md) · [English](../README.en.md) · [练习表 / Workbook](../examples/门店补货.xlsx)

在 Mac 上用本地 stdio 客户端调用本仓库 MCP 服务提供的 `skydive_run`，限定观察 Numbers 练习窗口。输入是模拟库存，未下单或导出。首轮等待 4 秒后返回 `working`，随后按原编号查询。整次运行约 78 秒。原生字幕、`skydive_status` 及 `skydive_result` 都给出 30 包。复核[最终截图](images/numbers-result.png)，逐行结果为 13、0、6、4、0、7。

本次观察器记录了 68 次采样和 7 次读取缺口，未配置检查点。README 中的[空表](images/numbers-start.png)和[结果](images/numbers-result.png)是 `skydive_observe` 返回的 PNG。为制作演示，另对这次运行的练习窗口录屏，按先后顺序选取 17 帧，略去等待、重复填充及撤回过程。字幕原图也为文档单独截取。适配器本身不会存储字幕图片。

The live run used a copy of the sample workbook. Both status and result returned the same caption. The Numbers total independently matched the six row values. The observer reported 68 samples and seven gaps, with no checkpoints configured. The before and after images are actual MCP responses. The GIF uses 17 chronological frames from a separate recording of the same window, skipping pauses, retries and an undo. The overlay screenshot was also taken separately for the guide.

## 字幕读取 · Caption reading

本次提交在本机通过了 59 项 Python 测试。另有独立的 Swift 测试使用内存中的透明图层，检查深浅底文字、旧字幕移动和重叠、清空后复用位置及敏感提示过滤。用 `make test` 可以运行这两组测试，无需提交桌面任务。

真机测试中，Skydive 的文字标注没有出现在辅助功能树中。同步调用取回了含 1081 的字幕，异步调用在新客户端按原编号取回了含 899 的字幕。清除标注时出现过旧字幕移位后被误读的问题。增加文字比对后，用同批测试图层离线回放，移位的旧文字已被过滤。测试未涉及真实交易或外发。

This change adds a native, in-memory OCR fixture and seven Python tests. Live checks covered synchronous replies and asynchronous retrieval from a second client. A replay of the test overlays verified that moving an old caption did not produce a new reply. Captions remain unverified OCR output.

## 登录与授权 · Sign-in coverage

[两种登录方式](guide.zh-CN.md#登录与授权)都需要手动验证原生 Skydive。仓库的[注册测试](../tests/test_registration.py)在临时配置中检查添加、移除和同名冲突。[Codex 连接检查](../check_codex.py)枚举工具并调用无参数的 `skydive_status`，不向模型发送请求。即使检查通过，也无法证明 Skydive 已获授权、账号还有额度或特定中转站支持工具调用。

The [two sign-in paths](sign-in.en.md) describe how to use an existing native session. Registration tests use temporary configuration files. The Codex check lists tools and queries local readiness without a model turn. These checks do not test live sign-in, automatic session sharing, account limits or gateway compatibility. Use the [manual verification steps](sign-in.en.md#verify-and-troubleshoot) to check your setup.

## v0.5.0

以下记录对应 v0.5.0。开发机使用 macOS 26.5.1、Python 3.14.5 和 MCP Python SDK 1.30.0。自动测试以替身隔离真实桌面。

[旧版离线练习 / Offline replay](https://github.com/18684917101/skydive-mcp/releases/download/v0.5.0/replay.html) 使用模拟航班数据演示检查点匹配。可用 `make demo` 复现完整和缺失两种报告。

### 本地检查

| 本地检查 | 覆盖范围 |
| --- | --- |
| `make test` | 52 项测试，覆盖真实 stdio 传输、后台进程、文件锁、防重、取消、观察范围、缓存清理和异常接管。 |
| `make demo-check` | 将两组模拟航班数据送入实际匹配器，校对交互演示中的完整记录和缺失记录。 |
| `tests/mac_observe.py` | 本地临时 AppKit 窗口和内联 WKWebView。测试 AX 中文、区域截图、Vision OCR、网页域名、视口裁剪、登录拦截和 PNG 回放。 |
| `tests/mac_capture.py` | 临时聊天窗口，覆盖候选关键帧、末帧和窗口消失。 |
| 独立 Codex 会话 | 临时配置加载 7 个工具，并用模拟启动器检查连接。 |

新版本在本地临时窗口和模拟数据中验证。真实 Chrome、iPhone 镜像与原生 Skydive 同时跨应用切换仍需要单独验证。没有通过真实交易、真实登录或外发消息测试。

### What the checks establish

The 52 automated checks exercise the real stdio transport and detached workers with simulated desktop adapters. The optional native fixtures test Apple's Accessibility, ScreenCaptureKit, and Vision frameworks against disposable windows. A separate Codex host discovered all seven tools with the simulated launcher.

The continuous integration job builds the Swift helpers, runs the isolated tests, and checks the replay against the production matcher. It does not exercise a logged-in desktop. An end-to-end handoff between a live Skydive instance, Chrome, and iPhone Mirroring remains unverified. A UI language change or app update can affect detection.
