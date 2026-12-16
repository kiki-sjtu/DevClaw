# 沿一条任务读代码

## 1. 任务如何排队

把以下请求发到本机 API。示例使用 `.env.example` 的本地客户端密钥，真实环境请替换。第二条命令中的 JOB_ID 取自第一条的返回值。

```bash
curl -s http://127.0.0.1:8000/jobs -H 'X-API-Key: local-demo' \
  -H 'Content-Type: application/json' \
  -d '{"conversation_id":"quote-01","user_id":"demo","text":"为订单报价添加多商品测试，验证 Decimal 精度。"}'
curl -s http://127.0.0.1:8000/jobs/JOB_ID -H 'X-API-Key: local-demo'
```

API 生成公开编号，用租户与编号计算内部任务标识。[生产者](../tasks/queue.py)记录入队时间，[worker](../tasks/worker.py)开始时计算等待时间，结束时记录执行耗时，即使执行抛错也会上报。飞书回调与 CLI 使用独立入口。飞书校验事件令牌，通过 Redis SET NX EX 去重，目标是 3 秒内回执。回调使用进程内后台任务，进程重启可能丢失待处理事件。只有显式提交到 `/jobs` 的请求走 arq。

## 2. 新会话可以继承什么

```bash
export DEVCLAW_CLIENT_KEY=local-demo
uv run python -m channels.cli --session a "/prefer 金额使用 Decimal，测试覆盖空订单"
uv run python -m channels.cli --session b "检查订单服务的报价逻辑"
uv run python -m channels.cli --session b "/forget"
```

示例中 CLI 的用户标识保持不变。PostgreSQL 的 checkpointer 记录单个线程的状态，store 只把显式写入的偏好带到新线程。用户标识由受信客户端传入，多用户部署前应接入身份系统，避免直接信任请求体中的用户字段。

## 3. 代码在哪里执行

[主代理](../agent/main.py)通过 task 工具按需调用规划、调研、编码和测试角色。[沙箱](../sandbox/docker_manager.py)只装入 app、tests、skills 中的 Python / Markdown 文件和团队规范，根文件系统只读，工作目录使用 tmpfs。默认限制为 1 核、512 MiB 内存、256 个进程。模型在容器外调用，工作容器不挂载宿主目录或 Docker socket。

任务结束前，系统单独读取 app 与 tests 下的 Python 源码，生成只读文本快照。审查模型输出 approved、summary、issues 和 security_notes。审查不具有合并权限。Docker 引擎本身属于受信基础设施。对外开放前还需强化租户鉴权、执行预算与运行时隔离。只接入可信的 MCP 服务，外部工具与模型会接收调用所需的上下文。

## 4. 一次慢请求怎么查

| 观察 | 接下来检查 |
| --- | --- |
| agent_queue_wait_seconds 上升，agent_queue_length 持续增长 | 核对入队速率、worker 数量和并发限制，先确认是否积压 |
| 等待稳定，agent_task_duration_seconds 上升 | 先看 sandbox_create_duration_seconds，再按 thread_id 查看模型、工具和重试耗时 |
| 只有部分任务变慢 | 回看角色分派、工具调用次数与单次生成长度 |

API 在 8000 端口提供 `/metrics`，worker 指标在 8002 端口。[Prometheus 示例](../deploy/prometheus.yml)按同机运行配置。LangSmith 跟踪默认关闭，需要时设置 DEVCLAW_LANGSMITH_TRACING=true 和服务端密钥。开启前检查是否允许把会话内容传到外部服务。

## 5. 如何判定回归

每题先取 3 次得分的平均值，再按题型求平均。当前实现将基线中同类各题均分的总体标准差与 0.03 取较大值，作为允许的下降幅度。假设某类基线是 0.80，允许下降 0.05，当次得分 0.74 就会触发复查。这里的数字仅用于解释规则。

题目间的差异与同一题多次运行的波动含义不同。执行类目前只有一道题，建议检查全部三次运行记录。更换评测集、评分器或模型配置后应重新建立基线。
