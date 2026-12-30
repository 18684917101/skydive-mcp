# 参与项目 · Contributing

希望复现某个异常？优先把它缩小为一个模拟窗口或一组固定的界面文字。测试代码请放进 `tests/`。

```sh
make setup
make test
make demo-check
```

These checks do not register the MCP server or drive real user applications. The optional native fixtures in [validation](docs/validation.md) display disposable test windows on a Mac. They are excluded from CI.

| Change | Start here |
| --- | --- |
| MCP schema, tool descriptions | `server.py` |
| Desktop ownership, stop and deduplication | `engine.py`, `SkydiveAX.swift` |
| Native window selection and text extraction | `Observe.swift`, `ObserveAX.swift` |
| Skydive overlay selection and caption OCR | `Caption.swift`, `CaptionFrame.swift`, `tests/CaptionFixture.swift` |
| Evidence history, retention and checkpoints | `observation.py` |
| Legacy mirroring and message evidence | `Capture.swift`, `capture.py`, `verification.py` |

If the replay data intentionally changes, run `.venv/bin/python -B examples/replay.py --update` and review the HTML diff.

Please include a reproduction, the expected outcome, and the test command you ran. Preserve the single-controller lock, request deduplication and the distinction between activity and verification. Use synthetic data. Read [SECURITY.md](SECURITY.md) before sharing logs.
