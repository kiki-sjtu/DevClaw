"""Run the generated solution and its hidden tests in the same container."""
import ast
import asyncio
import shlex
from uuid import uuid4

from agent.dispatcher import workspace
from agent.main import build_agent


async def score_by_execution(_agent, case: dict) -> dict:
    async with workspace() as box:
        candidate = build_agent(sandbox=box, channel="eval")
        await candidate.ainvoke(
            {"messages": [{"role": "user", "content": case["issue"]}]},
            config={"configurable": {"thread_id": uuid4().hex}},
        )
        path = case["test_file"]
        uploaded = await asyncio.to_thread(box.upload_files, [(path, case["test_code"].encode())])
        if not uploaded or uploaded[0].error:
            raise RuntimeError("Failed to stage hidden tests")
        result = await asyncio.to_thread(
            box.execute, "python -m pytest -q " + shlex.quote(path), timeout=60)
        files = await asyncio.to_thread(box.download_files, [box.workdir + "/" + case["target_file"]])
        code = files[0].content if files else None
        return {"id": case["id"], "category": "exec", "score": float(result.exit_code == 0 and bool(code)),
                "static": _static_checks(code) if code else {"missing": True},
                "detail": result.output[-200:]}


def _static_checks(code: bytes) -> dict:
    """AST 静态检查：量化 AGENTS.md 铁律有没有被遵守。

    简化版：出现 float( 调用就算违规（真实项目要更精细判断是否用于金额，
    比如只在金额相关变量/函数里查；这里粗判，作为示意）。
    """
    out = {"no_float_money": True, "has_type_hints": True}
    try:
        tree = ast.parse(code.decode("utf-8", errors="replace"))
    except SyntaxError:
        return {"no_float_money": False, "has_type_hints": False, "parse_error": True}
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "float":
            out["no_float_money"] = False
        if isinstance(node, ast.FunctionDef):
            if node.returns is None or any(a.annotation is None for a in node.args.args):
                out["has_type_hints"] = False
    return out
