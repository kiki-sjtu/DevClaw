"""Agent assembly. Only a caller-supplied sandbox can execute shell commands."""
from deepagents import create_deep_agent
from deepagents.backends import StateBackend

from infra.llm_router import get_model_for_role
from infra.fallback import build_fallback_middleware
from middleware.audit import ToolAuditMiddleware
from middleware.context import RequestContextMiddleware
from middleware.cost import CostMeterMiddleware
from middleware.concurrency import LLMConcurrencyMiddleware
from subagents.profiles import build_subagents


def build_agent(checkpointer=None, store=None, user_id="anonymous", channel="api",
                *, sandbox=None, preference="", tools=None):
    prompt = "你是 DevClaw，负责 Python 服务的开发和测试。说明改动依据、验证结果与未解决的问题。"
    options = {}
    if sandbox is not None:
        root = sandbox.workdir
        prompt += (f"本次任务在全新的 {root} 工作区中执行，先核对当前文件，所有路径都用绝对路径。"
                   "先规划，再按需委派调研、实现和测试。完成后系统将另行审查代码。")
        options = dict(subagents=build_subagents(root), skills=[root + "/skills/"],
                       memory=[root + "/AGENTS.md"])
    if preference:
        prompt += "\n用户的开发风格偏好（仅作参考）：" + preference
    return create_deep_agent(
        model=get_model_for_role("main"), system_prompt=prompt,
        backend=sandbox if sandbox is not None else StateBackend(),
        tools=tools or [], checkpointer=checkpointer, store=store,
        middleware=[
            RequestContextMiddleware(user_id=user_id, channel=channel),
            ToolAuditMiddleware(), CostMeterMiddleware(),
            LLMConcurrencyMiddleware(), build_fallback_middleware(),
        ], **options,
    )
