<p align="center"><img src="docs/banner.svg" width="100%" alt="Skydive MCP · Run, observe, replay"></p>

<p align="center"><a href="README.md">简体中文</a>　·　<a href="README.en.md">English</a>　·　<a href="https://github.com/18684917101/skydive-mcp/releases/tag/v0.5.0">v0.5.0</a>　·　<a href="LICENSE">MIT</a></p>

# Skydive MCP

让 Codex 把桌面任务交给 Mac 上的 Skydive，再按步骤回看窗口文字、截图和执行记录。

**任务结束了，七个结果都看到了吗？** 只看最后一张截图，很难回答这个问题。Skydive MCP 可以在执行时观察你选定的窗口，把每个检查点关联到当时的界面。遇到缺失的画面，它会明确标记缺口。

这是社区维护的非官方本地适配器。它通过标准输入输出连接 MCP 客户端和原生 Skydive，无需开放网络端口。项目不包含 Skydive 应用，未获 OpenAI 官方背书。

[**下载交互演示**](https://github.com/18684917101/skydive-mcp/releases/download/v0.5.0/replay.html)　·　[安装](#安装)　·　[完整使用手册](docs/guide.zh-CN.md)　·　[测试范围](docs/validation.md)

## 先试一次，不需要桌面权限

打开下载的 `replay.html`，试着核对第 4 个航班的登机口。切换到「缺少一步」，执行状态仍为 `ended`，但现在只有 6 条记录可查。切回「完整记录」，第 4 条原文就会重新出现。

[![离线演示中的第 4 条航班记录，右侧给出匹配器所见文字](docs/replay.png)](https://github.com/18684917101/skydive-mcp/releases/download/v0.5.0/replay.html)

这个单文件演示支持中英文、方向键和自动播放。航班数据是模拟的，两份报告都由项目的[实际匹配器](observation.py)生成。在本地也可以运行 `make demo` 打印结果，只需 Python 3.12–3.14。

## 安装

准备好 macOS、Xcode 命令行工具、[uv](https://docs.astral.sh/uv/)、Python 3.12–3.14 和 Codex CLI。先在 Mac 上完成原生 Skydive 的设置，使用一次文字输入。当前适配器会检查 `~/.codex/skydive/Skydive.app` 及其签名。界面版本或语言变化可能影响识别。

```sh
git clone https://github.com/18684917101/skydive-mcp.git
cd skydive-mcp
make check
```

`make check` 会编译 Swift 程序、安装锁定的依赖、运行隔离测试并检查就绪状态。它不会提交真实桌面任务。若就绪检查提示辅助功能权限不足，请先确认实际调用程序和权限范围。只有需要图片或 OCR 时才需录屏权限。

确认安装位置后运行 `make register`。这一步会把本地绝对路径写入 Codex 用户配置，保留其他配置。打开新会话，确认能看到下方 7 个工具。移动或删除目录前请运行 `make unregister`。

## 第一个任务

可以直接对 Codex 说：

> 用 Skydive 打开 Mac 计算器，计算 37 × 19 并保留结果。只观察计算器窗口，核对结果是不是 703。看不清就告诉我。

<details>
<summary>查看对应的 skydive_run 参数</summary>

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
