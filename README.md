<p align="center"><img src="docs/banner.svg" width="100%" alt="Skydive MCP · Run, observe, replay"></p>

<p align="center"><a href="README.md">简体中文</a>　·　<a href="README.en.md">English</a>　·　<a href="https://github.com/18684917101/skydive-mcp/releases/tag/v0.5.0">v0.5.0</a>　·　<a href="LICENSE">MIT</a></p>

# Skydive MCP

让 Codex 把桌面任务交给 Mac 上的 Skydive，再按步骤回看窗口文字、截图和执行记录。**用 ChatGPT 账号登录，可直接复用已有的 Skydive 会话。Codex 走 API 或兼容中转站，也可以单独用账号授权 Skydive。**

[选择登录方式](#选择登录方式)　·　[安装](#安装)　·　[验证连接](#第一个任务)　·　[离线演示](#先试一次不需要桌面权限)　·　[完整使用手册](docs/guide.zh-CN.md)

## 选择登录方式

| 登录方式 | Codex | ChatGPT 桌面端（Mac） |
| --- | --- | --- |
| [**A · 账号登录，直接复用**](docs/guide.zh-CN.md#a-复用账号登录) | 沿用 ChatGPT 账号。首次登录 CLI 时运行 `codex login`，在浏览器完成登录。 | 用同一账号选择有权限的工作区。已启用的 Skydive 可以直接使用，若出现授权提示请按提示操作。 |
| [**B · API 或中转站，单独授权**](docs/guide.zh-CN.md#b-保留-api-或中转站) | 保留现有 API Key、模型和服务商配置。 | 用有资格的 ChatGPT 账号登录并启用 Skydive。API Key 或中转站余额无法开通 Skydive。 |

> 仅登录 Codex CLI 不能保证 Skydive 自动获得授权。若两个客户端共用配置，选择 B 前请先看[共用配置的限制](docs/guide.zh-CN.md#b-保留-api-或中转站)。无需向 MCP 提供密码、密钥或令牌。

**两条路径都先试原生应用。** 在 ChatGPT 桌面端侧栏底部打开 **Skydive**，按提示允许屏幕录制和辅助功能或设备控制。切到文字输入，发送「只用 Mac 计算器算 17 + 25，保留结果」。看到计算器显示 **42**，等任务结束并让空白文字输入框保持可见。找不到入口时，先核对[系统、套餐、地区和工作区资格](https://help.openai.com/en/articles/20001745-using-skydive-on-mac-and-windows)。

这是社区维护的非官方本地适配器。它通过标准输入输出连接 MCP 客户端和原生 Skydive，无需开放网络端口。项目不包含 Skydive 应用，未获 OpenAI 官方背书。

## 安装

需要 macOS 26 或更高版本、Xcode 命令行工具、[uv](https://docs.astral.sh/uv/)、Python 3.12–3.14 和 Codex CLI。适配器只识别 `~/.codex/skydive/Skydive.app`，操作前会校验签名。界面版本或语言变化可能影响识别。

```sh
git clone https://github.com/18684917101/skydive-mcp.git
cd skydive-mcp
make check
```

`make check` 会编译 Swift 程序、安装锁定的依赖、运行隔离测试并检查就绪状态。它不会提交真实桌面任务。除原生 Skydive 的权限外，调用适配器的进程也需要辅助功能权限，只有采集图片或使用 OCR 时才需要额外的录屏权限。

确认安装位置后，在使用 Codex 的同一环境运行 `make register`。它把服务路径写入 Codex 用户配置中的 `[mcp_servers.skydive]`，保留原有模型和服务商配置。移动或删除目录前运行 `make unregister` 移除注册。

## 第一个任务

在新的 Codex 会话中用 `/mcp` 找到 `skydive`，让 Codex 无参数调用 `skydive_status`。看到 [7 个工具](#七个工具)和 `state=idle`、`draft=false`，说明本地连接正常且输入框空闲。`closed` 表示应用已关闭，提交时可尝试启动。**状态检查无法验证账号或额度。** [查看其他状态与排查步骤](docs/guide.zh-CN.md#验证与排查)。

> 请调用 `skydive_run`，只操作 Mac 计算器，清零后计算 37 × 19 并保留结果。不要启用 `observation` 或 `capture`，我会自己看结果。

确认 Codex 实际调用了工具，计算器窗口显示 **703**。只有聊天里的答案或 `ended` 状态还不够。

<details>
<summary>可选进阶示例 · 观察计算器窗口并用 OCR 核对结果</summary>

```json
{
  "instruction": "用 Mac 计算器计算 37 × 19，保留结果。",
  "request_id": "ede63922-6373-4e0c-9d19-a086b665aaf2",
  "wait_seconds": 3,
  "observation": {
    "targets": [{"bundle_id": "com.apple.calculator"}],
    "frontmost": false,
    "image": true,
    "ocr": true,
    "checkpoints": [{"name": "计算结果", "match_all": ["703"]}]
  }
}
```

新任务换一个 UUID。等待超时后用返回的 `run_id` 查询。查看 `skydive_result` 时传 `include_excerpt=true` 可以取回匹配文字，再按 `seq` 查看对应窗口。若证据不足，请如实报告。

</details>

## 先试一次，不需要桌面权限

**任务结束了，七个结果都看到了吗？** [下载交互演示](https://github.com/18684917101/skydive-mcp/releases/download/v0.5.0/replay.html)，打开 `replay.html`，试着核对第 4 个航班的登机口。切换到「缺少一步」，执行状态仍为 `ended`，但现在只有 6 条记录可查。切回「完整记录」，第 4 条原文就会重新出现。

[![离线演示中的第 4 条航班记录，右侧给出匹配器所见文字](docs/replay.png)](https://github.com/18684917101/skydive-mcp/releases/download/v0.5.0/replay.html)

这个单文件演示支持中英文、方向键和自动播放。航班数据是模拟的，两份报告都由项目的[实际匹配器](observation.py)生成。在本地也可以运行 `make demo` 打印结果，只需 Python 3.12–3.14。详见[测试范围](docs/validation.md)。

## 七个工具

| 工具 | 最适合回答的问题 |
| --- | --- |
| `skydive_run` | 要执行什么？允许观察哪些窗口？ |
| `skydive_status` | 任务还在运行吗？需要用户协助吗？ |
| `skydive_read_ui` | 这个窗口当时有什么文字和控件？ |
| `skydive_observe` | 可以看最近一次或指定步骤的截图吗？ |
| `skydive_history` | 何时换过窗口，哪里漏采了？ |
| `skydive_result` | 哪些检查点有候选证据，哪些缺失？ |
| `skydive_stop` | 能否停止当前任务？已经发生的操作不能撤销。 |

## 信任边界

- **观察默认关闭。** 提交时设置 `observation` 才采样。浏览器必须指定允许的主机名。窗口和域名限制只约束观察器，原生 Skydive 的操作范围仍要写进任务指令。
- **数据短时留存。** 正常结束后，观察记录可回看约 10 分钟。客户端可能长期保存收到的文字与图片。原生应用仍可能使用在线服务。详见[隐私与权限](SECURITY.md)。
- **匹配只提供线索。** `ended` 表示检测到活动结束，`coverage=complete` 表示每个检查点有候选证据。两者都不能证明付款成功或消息送达，工具保留 `verified=false`。
- **避免重复提交。** 看到 `uncertain` 时先检查现场。登录前确认 Skydive 已停止且观察已结束。不要让两个工具同时操作桌面。

## 参与项目

从[贡献指引](CONTRIBUTING.md)了解怎样在不启动真实应用的情况下跑测试。发现问题时，请附系统版本、工具名、错误码及最小模拟示例，避免贴出私人截图。

[MIT 许可证](LICENSE)仅适用于本仓库代码。感谢 [Jumpmaster](https://github.com/bryanlin850/Jumpmaster) 和 [Skydive Bridge](https://github.com/1510207073/skydive-bridge) 提供的设计参考。
