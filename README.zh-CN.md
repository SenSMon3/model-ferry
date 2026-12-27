# Model Ferry

Model Ferry 是一个兼容 OpenAI Chat Completions 的 Python 网关。客户端用固定的模型名，比如 `local-chat`。换服务商或调整调用顺序时，改 [TOML 配置](examples/routes.toml)就行。

[English](README.md) · [路由演示](https://sensmon3.github.io/model-ferry/?lang=zh) · [配置和超时参数](docs/operations.md)

[趁客服还在写回复，把退款期限从 10 天改成 3 天。](https://sensmon3.github.io/demos/refund/?lang=zh) 草稿一字没抄错，为什么还要重查？在仓库根目录运行 `python -m lab.refund` 可以[复查这六张工单](docs/refund-lab.zh-CN.md)。

<p align="center">
  <a href="https://sensmon3.github.io/model-ferry/?lang=zh"><img src="docs/ferry.zh-CN.svg" width="504" alt="主服务迟迟没返回首个 token，网关改用备用服务。"></a>
</p>

## 接入 Ollama

启动 Ollama，把 [examples/ollama.toml](examples/ollama.toml) 里的 `model` 改成本机已有的模型标签。激活 Python 3.11 或更新版本的虚拟环境，在仓库根目录执行 `python -m pip install .`，再启动网关。

```sh
python -m model_ferry --config examples/ollama.toml
```

另开一个终端，分别试试普通请求和流式请求。

```sh
python examples/chat.py
python examples/chat.py --stream "Explain a circuit breaker in two sentences."
```

已有的客户端可以直接连 `http://127.0.0.1:8311/v1`，模型名填 `local-chat`。SDK 要求密钥时填个占位值即可。网关没有客户端鉴权，请只在本机监听。

不带配置文件运行 `python -m model_ferry` 时，网关会读 `FERRY_BASE_URL` 和 `FERRY_MODEL`，默认值分别是 `http://127.0.0.1:11434/v1` 和 `qwen3:8b`。

## 流式请求的故障切换

给两条路由设置相同的别名，网关就会按配置顺序尝试。主服务即使超时，也可能已经收到了完整的提示词。请确认所有备用服务都可以接收这些数据。

[网关](model_ferry/stream.py)会暂存只有角色信息的事件，这时仍可切换服务。收到正文、工具调用、其他非空输出或结束标记后，路由就固定了。中途断线时，客户端会收到一条错误消息，收不到 `[DONE]`。即使 HTTP 状态码是 200，也要检查结束标记。

[演示里的四次请求](https://sensmon3.github.io/model-ferry/?lang=zh)都返回了 200。两个模拟服务给“哪个码头开放？”准备了不同的答案，主服务答 04，备用服务答 07。

| 主服务 | 客户端收到的内容 |
| --- | --- |
| 正常返回 | `Pier 04 is open.` |
| 250 毫秒内只有角色信息和心跳 | `Pier 07 is open.` |
| 刚发完第一个词就断线 | `Pier`，随后报 `truncated_stream` |
| 输出前发来的 JSON 格式有误 | `Pier 07 is open.` |

在本机复现这四种情况不需要启动 Ollama。

```sh
python -m pip install ".[dev]"
python -m lab.replay
python -m pytest -q
```

[回放脚本](lab/replay.py)会在本机启动网关和两个模拟服务。回答和 token 数是预设的，耗时取自当次 HTTP 请求。要更新[回放数据](docs/traces.js)，运行 `python -m lab.replay --write docs/traces.js`，再打开 `docs/index.html`。

## 查请求日志

响应头里的 `X-Ferry-Route` 标明了最终选中的路由。按 `X-Request-ID` 搜日志可以查到每次尝试的耗时。上游返回了用量才会有 token 数。

- `GET /health` 检查进程是否存活。
- `GET /v1/models` 列出可用的模型别名。
- `GET /status` 查看当前进程的并发数和熔断状态。

网关会转发工具调用和结构化输出参数，具体支持哪些格式取决于上游模型。[分类示例](examples/classify.py)演示了怎么请求 JSON。[用 Qwen 处理退款工单](docs/refund-case.zh-CN.md)时，应用还会核对回答引用的手册版本和原文。

## 许可

原创代码采用 [PolyForm Noncommercial 1.0.0](LICENSE.md)。协议允许范围以外的商用需另行授权。适用范围和署名见 [NOTICE](NOTICE)。
