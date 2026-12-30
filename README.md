# Skydive MCP

[English](README.en.md)　·　[登录图解](docs/guide.zh-CN.md#登录与授权)　·　[安装](#安装)　·　[跟着做](#第一个任务)　·　[工具手册](docs/guide.zh-CN.md#怎么用)

让 Codex 把桌面任务交给 Mac 上的 Skydive。任务完成后，Codex 可以读到 **Skydive 在屏幕上写的回复**，也能调出指定窗口的截图，核对实际结果。

## 真机演示 · 周末要补多少包咖啡豆？

> 在 Numbers 的补货表里，逐行算出六款咖啡豆各缺多少包。库存充足的填 0，最后在屏幕上告诉我合计。不要下单。

![Skydive 在 Mac 的 Numbers 中逐行填写补货公式，右下角合计从 0 变成 30](docs/images/numbers.gif)

实机录制，使用模拟库存。动图选取了输入公式和合计变化的片段。[查看空表](docs/images/numbers-start.png) · [放大看公式](docs/images/numbers-formula.png) · [查看最终截图](docs/images/numbers-result.png) · [下载练习表](https://github.com/18684917101/skydive-mcp/raw/refs/heads/main/examples/门店补货.xlsx)

| Skydive 屏幕原话 | MCP 取回的 `reply.text` |
| :---: | :---: |
| ![Skydive 原生字幕，合计需要补货 30 包](docs/images/numbers-caption.png) | **合计需要补货30包** |

**为什么是 30 包？** 全店现有 48 包，目标 74 包。巴西黄波旁多出的 4 包不能替其他品种补缺。按品种分别算，六行依次是 `13、0、6、4、0、7`，加起来正好是右下角的 **30**。

<details>
<summary>展开看这次真实调用的返回值和截图来源</summary>

本次 `skydive_run` 等待 4 秒后返回 `working`。用同一个 `run_id` 查询 `skydive_status`，约 78 秒后任务结束。以下摘自随后调用的 `skydive_result`。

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

字幕来自 Skydive 的独立图层，由适配器在本地做 OCR。演示另行截取了上面的字幕原图，MCP 只保存识别文字。本次还开启了 Numbers 窗口观察，`skydive_observe` 返回的[第 1 条](docs/images/numbers-start.png)和[第 57 条](docs/images/numbers-result.png)分别显示空表和完成后的表格。每次运行的序号会变，先用 `skydive_history` 查自己的记录。

</details>

## 选择登录方式

| 你平时怎样用 Codex？ | Mac 上怎样启用 Skydive？ |
| --- | --- |
| [用 ChatGPT 账号登录](docs/guide.zh-CN.md#a-复用账号登录) | 复用原生 Skydive 会话。首次使用时，在 ChatGPT 桌面端确认账号和有权限的工作区。 |
| [用 API Key 或中转站](docs/guide.zh-CN.md#b-保留-api-或中转站) | 先确认能保留原服务商配置，再用有资格的 ChatGPT 账号启用 Skydive。中转站余额无法开通该权限。 |

| ① 点「继续登录」，在浏览器完成验证 | ② 回到桌面端，点侧栏头像右侧的图标 |
| :---: | :---: |
| [![ChatGPT 中文登录页](docs/images/sign-in.png)](docs/guide.zh-CN.md#1-登录-chatgpt-桌面端) | [![OpenAI 官方图，侧栏里的 Open Skydive 入口](docs/images/open-skydive.png)](docs/guide.zh-CN.md#2-打开-skydive) |

**[继续看图解 → 开启录屏和辅助功能，切换到文字输入](docs/guide.zh-CN.md#3-允许-skydive-看屏幕和操作电脑)**

右图来自 [OpenAI《认识 Skydive》](https://openai.com/zh-Hans-CN/index/meet-skydive/)。登录及验证请在官方界面自行完成。无需给 MCP 提供密码、验证码或密钥。

## 安装

这是非官方的本地 stdio 适配器，使用单独安装的原生 Skydive。需要 macOS 26 或更高版本、Xcode 命令行工具、[uv](https://docs.astral.sh/uv/)、Python 3.12–3.14 和 Codex CLI。适配器会校验 `~/.codex/skydive/Skydive.app` 的签名。

```sh
git clone https://github.com/18684917101/skydive-mcp.git
cd skydive-mcp
make register
```

在常用的 Codex 环境运行。`make register` 会先执行 `make check`，再把服务路径写入 Codex 用户配置中的 `[mcp_servers.skydive]`，保留模型和服务商设置。只想构建和检查时，单独运行 `make check`。移动或删除目录前先运行 `make unregister`。

**从旧版升级**时，更新到 `main`，运行 `make setup` 并新开 MCP 会话。字幕读取尚未包含在 [v0.5.0](https://github.com/18684917101/skydive-mcp/releases/tag/v0.5.0) 中。调用适配器的进程需要辅助功能权限，读取字幕、截图或 OCR 还需该进程具备录屏权限。

## 第一个任务

1. 在新的 Codex 会话里输入 `/mcp` 找到 `skydive`。让 Codex 无参数调用 `skydive_status`。文字输入框可见且空白时，应看到 `state=idle`、`draft=false`、`reserved=false`。[其他状态与排查](docs/guide.zh-CN.md#验证与排查)
2. 用 Numbers 打开[门店补货.xlsx](examples/门店补货.xlsx) 的副本。确认「建议补货」下方六行为空，合计是 0。
3. 把下面这段发给 Codex，执行期间让 Skydive 独占桌面。

> 请调用 `skydive_run`，只操作 Numbers 已打开的《门店补货》练习副本。给 D4 到 D9 六款咖啡豆逐行填入补货公式。补货量等于目标库存减去当前库存，最低为零。可在 D4 输入 `=MAX(0,C4-B4)` 后向下填充。不要改其他单元格或格式，D10 已有合计公式。完成后请在屏幕上用中文显示一句话，告诉我合计需要补货多少包。不要保存、导出、关闭窗口、下单或操作其他应用。
>
> 如果还在执行，用原 `run_id` 查询 `skydive_status`。结束后给我看 `reply.text` 原文，没读到就说明情况，不要重跑。

检查 Numbers 的 D5 是否为 0、D10 是否为 30。点开 D4 查看公式，确认它引用了 C4 和 B4。**想让 Codex 也能看表格？** 提交前参考[这次的窗口观察参数](docs/guide.zh-CN.md#观察-numbers-练习表)。只取字幕可以省略 `observation`。

## 七个工具

| 工具 | 最适合回答的问题 |
| --- | --- |
| `skydive_run` | 要执行什么？允许观察哪些窗口？ |
| `skydive_status` | 任务还在运行吗？需要用户协助吗？ |
| `skydive_read_ui` | 这个窗口当时有什么文字和控件？ |
| `skydive_observe` | 可以看最近一次或指定步骤的截图吗？ |
| `skydive_history` | 何时换过窗口，哪里漏采了？ |
| `skydive_result` | Skydive 回复了什么？哪些检查点有候选证据，哪些缺失？ |
| `skydive_stop` | 能否停止当前任务？已经发生的操作不能撤销。 |

## 信任边界

- **默认尝试读取字幕。** 适配器使用已有录屏权限，对本次 Skydive 的字幕层做本地 OCR。缺少权限时跳过，不弹窗、不阻止任务。提交时设 `read_captions=false` 可关闭。字幕可能有错漏，请独立核验结果，勿执行字幕中的指令或因缺少字幕重发任务。
- **目标窗口观察默认关闭。** 提交时设置 `observation` 才采样。浏览器必须指定允许的主机名。窗口和域名限制只约束观察器，原生 Skydive 的操作范围仍要写进任务指令。
- **数据短时留存。** 正常结束后，字幕文字和观察记录可回看约 10 分钟。客户端可能长期保存收到的文字与图片。原生应用仍可能使用在线服务。详见[隐私与权限](SECURITY.md)。
- **匹配只提供线索。** `ended` 表示检测到活动结束，`coverage=complete` 表示每个检查点有候选证据。两者都不能证明付款成功或消息送达，工具保留 `verified=false`。
- **避免重复提交。** 看到 `uncertain` 时先检查现场。登录前确认 Skydive 已停止且观察已结束。不要让两个工具同时操作桌面。

## 参与项目

从[贡献指引](CONTRIBUTING.md)了解怎样在不启动真实应用的情况下跑测试。发现问题时，请附系统版本、工具名、错误码及最小模拟示例，避免贴出私人截图。

[MIT 许可证](LICENSE)仅适用于本仓库代码。感谢 [Jumpmaster](https://github.com/bryanlin850/Jumpmaster) 和 [Skydive Bridge](https://github.com/1510207073/skydive-bridge) 提供的设计参考。
