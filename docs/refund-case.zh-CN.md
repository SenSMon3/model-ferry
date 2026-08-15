# 手册改了，排队里的回复怎么办？

[English](refund-case.md) · [示例脚本](../examples/refund_case.py)

先暂停工作进程，等工单入队，再改手册。草稿沿用旧的 10 个工作日时，脚本会要求重查条款。如果手册没有改动，脚本还会核对草稿是不是逐字引用了原文。

还没启动服务的话，先跑 [几条本地检查](../tests/test_refund_case.py)。

```sh
python -m pytest -q tests/test_refund_case.py
```

## 四个服务各做了什么

[工单台](https://github.com/SenSMon3/triage-desk)用本地规则建议分流。[Source Window](https://github.com/SenSMon3/source-window) 用 SQLite FTS5 找到手册原文。脚本用相同的幂等键向 [Redis 队列](https://github.com/SenSMon3/redis-inference-queue)提交两次任务，工作进程通过 [Model Ferry](../README.zh-CN.md) 请求模型起草。最后由脚本核对当前手册。工单留给人复核，全程不发邮件。

## 重新运行四个服务

在各自仓库安装好依赖，分别打开终端。使用临时的 Redis 数据库和示例手册。

1. 把 [Ollama 配置](../examples/ollama.toml)里的模型名改成本机已有的模型。运行 `python -m model_ferry --config examples/ollama.toml`，检查端口 8311 上的 `local-chat`。
2. 在 Redis 队列仓库运行 `npm ci`。API 和工作进程共用相同的 `REDIS_URL` 和新的 `QUEUE_NAMESPACE`。分别运行 `npm start` 和 `npm run worker`。API 监听 8312，默认通过 8311 调模型。
3. 在工单台运行 `mvn package`，再运行 `java -jar target/triage-desk.jar --spring.datasource.url=jdbc:h2:mem:refund`。这里保留本地分流规则。可在 [8313](http://127.0.0.1:8313/) 查看工单。
4. 在 Source Window 运行 `python -m pip install ".[server]"`、`source-window index examples/v1` 和 `python -m uvicorn source_window.api:factory --factory --host 127.0.0.1 --port 8314`。

只停掉队列工作进程，回到 Model Ferry 目录运行下面的命令。

```sh
python examples/refund_case.py --create-ticket
```

任务入队后，在 Source Window 目录对同一个库运行 `source-window index examples/v2`。90 秒内重新启动工作进程，观察 `refresh_source`。保持进程运行，再执行一次工单命令。若模型逐字引用新版手册，会得到 `ready_for_review`，仍需人工复核。每次执行都会新建工单，只有同一次执行内的重复提交共用一个任务。
