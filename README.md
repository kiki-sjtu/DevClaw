# DevClaw

**把开发需求交给一组能读代码、改文件、跑测试的 Agent。** 这个自托管项目以一个订单服务为例，展示一次 Issue 如何从聊天消息变成有执行记录、测试反馈和独立审查意见的后台任务。

[打开工作台源码](api/index.html) · [从请求读到审查](docs/walkthrough.md) · [查看回归用例](checks/test_pipeline.py)

![DevClaw 任务台，示例展示订单金额测试的执行过程](docs/preview.png)

## 从一条 Issue 开始

> 订单里有两件 10.50 元和三件 5.25 元的商品。请核对报价逻辑，补一条回归测试，确保金额计算没有浮点误差。

[示例服务](app/orders.py) 接受商品数组，测试用字符串构造金额，期望结果是 **36.75 元**。即使 Agent 回答“测试通过”，也要看实际断言和进程退出码。[订单测试](tests/test_orders.py) 可以独立运行。工作台左侧是可点击的流程说明，右侧的“连接服务”才会发起真实任务。

```mermaid
flowchart LR
  Web[网页] --> API[FastAPI]
  API --> Q[Redis / arq]
  Q --> W[Worker]
  W --> H[消息处理]
  F[飞书回调] --> H
  C[CLI / Webhook] --> H
  H <--> PG[(PostgreSQL)]
  H --> D[独立 Docker 工作区]
  D --> R[只读快照审查]
  R --> O[任务总结与审查意见]
```

## 关键设计

| 问题 | 实现 | 入口 |
| --- | --- | --- |
| 测试要跑几分钟，网页如何避免一直等待 | 提交后返回 HTTP 202 和任务编号。查询时再次验证租户，防止跨租户复用编号。飞书事件单独用 Redis 去重，先回执再处理 | [任务接口](api/routes/jobs.py) · [飞书回调](channels/webhook.py) |
| 切换 Issue 后哪些内容应该保留 | 租户、渠道、会话共同决定检查点。用户主动保存的偏好写入独立命名空间，可跨会话使用 | [会话](channels/session.py) · [偏好](channels/handler.py) |
| 为什么不让所有角色都用同一型号 | 调研用 cheap，测试用 standard，规划、编码与审查用 strong。Qwen Harness Profile 单独处理提示与工具描述，主模型失败时由中间件切换备选档位 | [路由](infra/llm_router.py) · [模型适配](profiles/qwen_profile.py) · [回退](infra/fallback.py) |
| 怎样防止审查时改动待测代码 | 每次执行创建禁网、限制 CPU 和内存的容器。结束后只把代码快照文本交给审查模型，不给它执行或写文件的工具 | [生命周期](agent/dispatcher.py) · [审查](subagents/reviewer.py) |
| 请求慢在哪里，升级后有没有退步 | Prometheus 分开记录排队与执行耗时。启用 LangSmith 后按 thread_id 看模型和工具调用。固定 13 题，每题 3 次，分别检查各类得分 | [Worker](tasks/worker.py) · [评测](eval/run_eval.py) |

## 在本地查看

直接用浏览器打开 `api/index.html` 即可查看六步流程示例。运行检查需要 Python 3.13 和 uv。

```bash
uv sync --locked
uv run python -m unittest discover -s checks -v
uv run python -m pytest -q tests
```

这两组测试覆盖编排、鉴权、记忆隔离、去重、容器参数、异常回收、隐藏测试判分以及订单接口。外部服务使用测试替身，不需要真实模型密钥。

### 运行实际任务

以下命令在 Linux 或 WSL2 下执行，需要可用的 Docker 引擎。复制配置后填入模型密钥，确认当前账户支持配置的模型名称。示例中的本地口令仅供开发，勿直接开放到公网。

```bash
cp .env.example .env
# 编辑 .env 中的 DEVCLAW_API_KEY 和 DEVCLAW_MODEL_TIERS
docker compose -f docker-compose.local.yml up -d --wait
docker build -t devclaw-sandbox:latest sandbox
uv run uvicorn api.app:app --host 127.0.0.1 --port 8000
```

另开一个终端，在仓库根目录启动单个 worker。

```bash
uv run arq tasks.worker.WorkerSettings
```

打开 [本地工作台](http://127.0.0.1:8000/)，选择“连接服务”，填入 `DEVCLAW_API_KEYS` 中的客户端密钥，示例值为 `local-demo`。模型供应商的密钥只放在服务端。完成任务后点击“查询进度”。

当前版本针对示例工作区，返回处理总结与结构化审查结论。每个任务结束后删除工作容器，检查点可恢复对话状态，文件不会自动写回宿主仓库。若要落地改动，应先导出差异并由人审阅。

## 回归评测

```bash
uv run python -m eval.run_eval
```

[12 道开放题](eval/dataset.py)覆盖订单业务、代码、通用能力与安全，按照逐题评分标准交给模型裁判。[1 道执行题](eval/code_cases.py)要求实现金额计算函数，待候选代码生成后再放入测试。每轮共 39 次采样，需要模型和 Docker。首次运行创建本地基线，再次运行输出分类对比。样本规模较小，适合发现需要回看的改动，不代表通用代码能力。

更多接口示例、故障排查和评测判定规则见[运行说明](docs/walkthrough.md)。
