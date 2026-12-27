# 客服还没写完，退款期限改了

[打开互动演示](https://sensmon3.github.io/demos/refund/?lang=zh) · [English](refund-lab.md) · [六张工单的记录](../examples/refund-lab.json)

客服查手册时，退款要等 10 个工作日。草稿写到一半，手册改成了 3 个工作日。文件名还是 `returns.md`，原文也还在第 4 行。这封回复能交给客服审核吗？

| 查到原文时 → 复核时 | 逐字引用 | 换了说法 |
| --- | --- | --- |
| 10 天 → 3 天 | 重查原文 | 重查原文 |
| 10 天 → 10 天 | 交给客服审核 | 重写草稿 |
| 3 天 → 3 天 | 交给客服审核 | 重写草稿 |

[复核函数](../examples/refund_case.py)先核对手册版本。只要版本变了，就要重查。版本没变，再按这家客服台的要求逐字比对，忽略首尾空白。通过后仍需人工审核。整个实验不会给客户发消息。

## 先看本地回放

在 Model Ferry 仓库根目录运行 `python -m lab.refund`。只需 Python 3.11 或更新版本，无需安装依赖。有网页演示的 JSON 文件时，可以加上 `--trace 文件路径` 单独复核。

脚本会核对六张工单引用的手册版本，逐一调用复核函数，再检查录下的任务数和调用次数。网页回放用的是预设回复。想看本地模型实际写了什么，可以翻一下[另一次用 Qwen 做的实验](refund-case.zh-CN.md)。

## 让四个服务再跑一次

把四个项目放在同一个目录下，确认代码来源可信。准备 Python 3.11 及以上版本、Java 21、Maven、Node.js 24 和 Redis 7 及以上版本。在 Model Ferry 目录激活新的 Python 虚拟环境，首次运行前执行以下命令。

```sh
python -m pip install . "../source-window[server]"
npm --prefix ../redis-inference-queue ci
mvn -f ../triage-desk/pom.xml package
```

接着运行下面这条命令。四个服务都在本机启动。校验没通过或写入失败时，原来的 `run.json` 会保留。

```sh
python -m lab.refund --live .. --write run.json
```

- [工单台](https://github.com/SenSMon3/triage-desk)用内存里的 H2 库和本地规则分流。[Source Window](https://github.com/SenSMon3/source-window) 把两版手册写入临时 SQLite 库。
- 对同一张工单，脚本用相同的幂等键向 [Redis 队列](https://github.com/SenSMon3/redis-inference-queue)提交两次。它会核对任务 ID、计数和入队、启动、完成三个事件。不同工单不能共用任务。
- Model Ferry 把工作进程的请求交给[本地 HTTP 服务](../lab/refund_live.py)。在两张需要改期限的工单里，这个服务收到提示词后，先把 SQLite 中生效的手册从 10 天切换到 3 天，再返回预设草稿。
- 六张工单提交十二次，应产生六个任务，调用上游六次。写文件前，脚本会检查每个公开字段。任务 ID、请求头、耗时和本机地址不会写入文件。

服务只监听本机。默认由脚本启动临时的 `redis-server`，关闭持久化，结束时一并停掉。若本机已经有专供测试的 Redis，可以加 `--redis-port 6379`，有密码时设置 `REFUND_REDIS_PASSWORD`。这种情况下脚本不会停掉你的 Redis，实验数据会留在随机命名的键里。请避开共用数据库。
