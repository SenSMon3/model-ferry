# Model Ferry

兼容 OpenAI Chat Completions 的 Python 网关。几个模型服务可以共用同一个模型名，客户端只需配置一个地址。

[English](README.md) · [回放四次请求](https://sensmon3.github.io/model-ferry/?lang=zh) · [配置说明](docs/operations.md)

## 什么时候还能换模型？

本地有两个模拟服务，都用来回答“哪个码头开放？”这个问题。主服务说 04，备用服务说 07。四次请求，客户端拿到的状态码都是 200。

| 主服务的表现 | 客户端读到的内容 |
| --- | --- |
| 正常返回 | `Pier 04 is open.` |
| 先发了角色信息，250 毫秒内没发正文 | `Pier 07 is open.`，来自备用服务 |
| 发完 `Pier` 就断了 | `Pier`，随后报 `truncated_stream` |
| 输出前发来了损坏的 JSON | `Pier 07 is open.`，来自备用服务 |

[流处理代码](model_ferry/stream.py)会暂存只有角色信息的事件。读到正文、工具参数或结束标记后，网关就选定了上游。如果此时断线，客户端会收到错误，备用服务不会接着写。

<p align="center">
  <a href="https://sensmon3.github.io/model-ferry/?lang=zh"><img src="docs/ferry.zh-CN.svg" width="504" alt="主节点在首字发出前超时，备用节点返回完整回答。"></a>
</p>

## 在本机复现

用 Python 3.11 或更新版本，在仓库根目录的虚拟环境里运行。

```sh
python -m pip install ".[dev]"
python -m lab.replay
python -m pytest -q
```

[这段脚本](lab/replay.py)启动一个网关和两个模拟服务，只访问本机。回复和 token 数是预先写好的，耗时来自这次 HTTP 请求。用 `python -m lab.replay --write docs/traces.js` 更新[回放数据](docs/traces.js)，再打开 `docs/index.html`。

## 接上真实模型之后

工作进程暂停时，手册里的退款期限从 10 个工作日改成了 3 个。[用四个服务跑一张工单](docs/refund-case.zh-CN.md)，看看旧回复会在哪一步被拦住。

## 接入本地模型

把 [examples/ollama.toml](examples/ollama.toml) 里的模型标签改成本机已有的标签。启动 Ollama，再启动网关。

```sh
python -m model_ferry --config examples/ollama.toml
```

另开一个终端，分别试试普通请求和流式请求。

```sh
python examples/chat.py
python examples/chat.py --stream "Explain a circuit breaker in two sentences."
```

已有的 Chat Completions 客户端可以直接用 `http://127.0.0.1:8311/v1`，模型名填 `local-chat`。SDK 如果要求密钥，填占位值即可。网关默认只监听本机地址，未做客户端鉴权，请勿暴露到公网。

不传配置文件时，`python -m model_ferry` 会读取 `FERRY_BASE_URL` 和 `FERRY_MODEL`，默认分别为 `http://127.0.0.1:11434/v1` 和 `qwen3:8b`。需要故障切换时，给[两条路由](examples/routes.toml)设置同一个别名。两家服务都有可能收到提示词，请选可信端点。

## 查一次请求去了哪里

- `GET /health` 检查进程是否存活，`GET /v1/models` 列出模型别名。
- `GET /status` 查看当前进程的并发数和熔断状态。
- 按 `X-Request-ID` 搜索日志，可以看到每次上游尝试的耗时。上游报告用量时，日志才会有 token 数量。

网关会转发工具调用和结构化输出参数，可用格式取决于上游模型。可以用这个 [JSON 分类示例](examples/classify.py)试一下。

## 许可

原创代码采用 [PolyForm Noncommercial 1.0.0](LICENSE.md)。协议允许范围以外的商用需另行授权。适用范围和署名见 [NOTICE](NOTICE)。
