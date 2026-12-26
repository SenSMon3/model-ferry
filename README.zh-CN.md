# Model Ferry

[English](README.md)

Model Ferry 把 Chat Completions 请求转给兼容 OpenAI 接口的模型服务。首个 token 发给客户端之前，可以换到备用服务。已经开始输出，再断线就报错，避免把两个模型的回答拼到一起。

<p align="center">
  <a href="https://sensmon3.github.io/model-ferry/?lang=zh"><img src="docs/ferry.zh-CN.svg" width="504" alt="主节点在首字发出前超时，备用节点返回完整回答。"></a>
</p>

[回放四次请求](https://sensmon3.github.io/model-ferry/?lang=zh) · [网关配置](docs/operations.md)

## 不接模型，先跑一遍

在仓库根目录创建并激活 Python 3.11 或更高版本的虚拟环境，然后运行下面三条命令。

```sh
python -m pip install ".[dev]"
python -m lab.replay
python -m pytest -q
```

实验会在本机的临时端口启动一个网关和两个模拟服务，分别测试正常响应、首字超时、中途断流和 JSON 格式错误。回放上的时间来自本机 HTTP 请求，回答和 token 用量用的是预设数据。

要录制自己的时间线，运行 `python -m lab.replay --write docs/traces.js`，再打开 `docs/index.html`。拖动进度条能看到每一刻客户端收到了什么。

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

还有一条[退款工单的完整流程](docs/refund-case.md)，会串起四个本地服务。暂停工作进程，修改退款政策，再恢复执行，就能看到系统如何发现答案已经过时。
