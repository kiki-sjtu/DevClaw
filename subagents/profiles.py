"""The reviewer is invoked separately with a read-only code snapshot."""
from infra.llm_router import get_model_for_role

ROLES = {
    "planner": "拆解需求，列出要改的文件、验收标准和边界条件。",
    "researcher": "阅读现有代码与测试，给出相关路径和约束，避免猜测接口。",
    "coder": "按计划做最小改动，金额用 Decimal，保留现有接口和测试。",
    "tester": "补齐边界测试并运行 python -m pytest -q，报告失败用例与退出码。",
}


def build_subagents(workdir):
    return [
        dict(name=role, description=goal, model=get_model_for_role(role),
             system_prompt=f"{goal} 仅在 {workdir} 内工作。文件路径必须为绝对路径。",
             tools=[])
        for role, goal in ROLES.items()
    ]
