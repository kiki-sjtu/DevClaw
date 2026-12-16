"""Run one issue in a fresh container and always release it."""
from contextlib import asynccontextmanager
from agent.main import build_agent
from sandbox.docker_manager import create_one_sandbox, seed_project, destroy_sandbox
from subagents.reviewer import review


@asynccontextmanager
async def workspace():
    sandbox = await create_one_sandbox()
    try:
        await seed_project(sandbox)
        yield sandbox
    finally:
        await destroy_sandbox(sandbox)


async def run_issue(msg, thread_id, checkpointer, store, preference):
    async with workspace() as box:
        from tools.mcp import MCPManager
        tools = await MCPManager.from_settings().get_tools()
        agent = build_agent(checkpointer, store, msg.user_id, msg.channel,
                            sandbox=box, preference=preference, tools=tools)
        state = await agent.ainvoke(
            {"messages": [{"role": "user", "content": msg.text}]},
            config={"configurable": {"thread_id": thread_id}, "metadata": {"thread_id": thread_id}},
        )
        verdict = await review(box, msg.text)
        reply = state["messages"][-1].content
        return f"{reply}\n\n审查结果：{verdict.model_dump_json()}"
