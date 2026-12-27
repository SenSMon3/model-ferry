# 模型两次都答了，退款工单为什么还开着？

[English](refund-case.md) · [查看两次的输入和输出](../examples/refund-trace.json) · [运行脚本](../examples/refund_case.py)

同一个问题，我用两张示例工单各跑了一次。退款多久能退回原支付方式？本机的 `qwen2.5:0.5b` 两次都返回了答案，脚本却把两份草稿都留了下来。

| 工单 | 草稿写了多久 | 复核时的手册 | 脚本怎么处理 |
| --- | --- | --- | --- |
| 1 | 10 个工作日 | 3 个工作日 | `refresh_source`，重查原文 |
| 2 | 3 个工作日 | 3 个工作日 | `rewrite`，重新起草 |

第一张工单进队列后，我先停着工作进程，把手册里的 10 个工作日改成了 3 个。等进程再启动，草稿还在用排队前查到的那一句。文件名和行号都没变。

第二张的天数对了。把两句话放在一起，才看得出它为什么没通过。

> **手册**　Refunds reach the original payment method within three business days.
>
> **草稿**　Refunds for transactions with the original payment method reach within three business days.

我在这个例子里要求逐字引用。脚本先查版本，再比对原文，所以第一张优先重查手册，第二张才走到逐字比对这一步。允许改写的场景可以用别的规则。网关本身只知道两次调用都成功了。

## 不装模型也能复查

在 Model Ferry 仓库根目录，用 Python 3.11 或更新版本的虚拟环境运行。

```sh
python -m pip install ".[dev]"
python -m pytest -q tests/test_refund_trace.py
```

[这两条测试](../tests/test_refund_trace.py)把录下来的响应交给示例脚本，核对每张工单重复提交时是否复用任务 ID，以及最后的处理结果。测试不访问网络。重新运行模型，措辞可能会变。

## 四个服务各做了什么

[工单台](https://github.com/SenSMon3/triage-desk)用本地规则建议分流。[Source Window](https://github.com/SenSMon3/source-window) 用 SQLite FTS5 找到手册原文。脚本用相同的幂等键向 [Redis 队列](https://github.com/SenSMon3/redis-inference-queue)提交两次任务，工作进程通过 [Model Ferry](../README.zh-CN.md) 请求模型起草。最后由脚本核对当前手册。工单留给人复核，全程不发邮件。

记录里的两组时间从不同位置开始算。`events` 从示例启动时算起，`queue` 从首次提交任务时算起。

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
