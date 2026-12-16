"""Offline contract checks. No model, Docker daemon or database is contacted."""
import os
import unittest
from unittest.mock import AsyncMock, Mock, patch
from types import SimpleNamespace

os.environ["DEVCLAW_API_KEY"] = "offline-test"
os.environ["DEVCLAW_LANGSMITH_TRACING"] = "false"
from channels.base import InboundMessage
from channels.session import thread_id_for
from channels.handler import handle_message
from infra.idempotency import seen_before
from infra.llm_router import ROLE_TO_TIER
from agent.dispatcher import workspace
from api.routes.jobs import internal_id
from eval.dataset import EVAL_CASES
from eval.code_cases import CODE_EVAL_CASES
from eval.exec_scorer import score_by_execution
from tasks.queue import enqueue_issue
from sandbox.docker_manager import create_one_sandbox
from fastapi.testclient import TestClient
from api.app import app


class Pipeline(unittest.IsolatedAsyncioTestCase):
    def test_threads(self):
        msg = InboundMessage("web", "alex", "task", "case:1")
        self.assertEqual(thread_id_for(msg), thread_id_for(msg))
        self.assertNotEqual(thread_id_for(msg), thread_id_for(msg, "other"))
        self.assertNotEqual(thread_id_for(msg), thread_id_for(InboundMessage("web:case", "alex", "task", "1")))
        self.assertNotEqual(internal_id("one", "job"), internal_id("two", "job"))

    def test_api(self):
        client = TestClient(app)
        self.assertEqual(client.get("/healthz").status_code, 200)
        self.assertEqual(client.get("/jobs/private").status_code, 401)
        self.assertIn("DevClaw", client.get("/").text)

    def test_cases_and_tiers(self):
        cases = EVAL_CASES + CODE_EVAL_CASES
        self.assertEqual(len({c["id"] for c in cases}), 13)
        self.assertEqual([ROLE_TO_TIER[k] for k in ("researcher", "tester", "coder")],
                         ["cheap", "standard", "strong"])

    async def test_explicit_preference(self):
        store = AsyncMock()
        msg = InboundMessage("web", "alex", "/prefer Decimal", "first")
        await handle_message(msg, None, store, "team")
        scope = store.aput.await_args.args[0]
        store.aget.return_value = SimpleNamespace(value={"text": "Decimal"})
        with patch("channels.handler.run_issue", new_callable=AsyncMock) as run:
            await handle_message(InboundMessage("web", "alex", "check", "second"), None, store, "team")
            self.assertEqual(store.aget.await_args.args[0], scope)
            self.assertEqual(run.await_args.args[-1], "Decimal")
            await handle_message(msg, None, store, "another")
            self.assertNotEqual(store.aput.await_args.args[0], scope)

    async def test_duplicate_event(self):
        redis = AsyncMock()
        redis.set.side_effect = [True, None]
        self.assertFalse(await seen_before(redis, "event"))
        self.assertTrue(await seen_before(redis, "event"))
        redis.set.assert_awaited_with("idem:event", "1", nx=True, ex=3600)

    async def test_queue_retains_tenant(self):
        redis = AsyncMock()
        redis.enqueue_job.return_value = SimpleNamespace(job_id="abc")
        result = await enqueue_issue(redis, {"tenant_id": "team"}, "abc")
        self.assertEqual(result, "abc")
        payload = redis.enqueue_job.await_args.args[1]
        self.assertEqual(payload["tenant_id"], "team")
        self.assertIn("enqueued_at", payload)

    async def test_container_flags(self):
        with patch("sandbox.docker_manager._run", new_callable=AsyncMock, return_value=(0, "")) as run:
            await create_one_sandbox()
            args = run.await_args.args[0]
            self.assertEqual(args[args.index("--network")+1], "none")
            for flag in ("--read-only", "--cpus", "--memory", "--pids-limit", "--cap-drop"):
                self.assertIn(flag, args)
            self.assertNotIn("offline-test", str(args))

    async def test_cleanup_on_seed_failure(self):
        with patch("agent.dispatcher.create_one_sandbox", return_value="box"), \
             patch("agent.dispatcher.seed_project", side_effect=RuntimeError("seed")), \
             patch("agent.dispatcher.destroy_sandbox") as close:
            with self.assertRaises(RuntimeError):
                async with workspace():
                    self.fail("must not enter")
            close.assert_awaited_once_with("box")

    async def test_hidden_test_runs_in_same_box_and_uses_exit_code(self):
        box = Mock(workdir="/home/agent")
        box.upload_files.return_value = [SimpleNamespace(error=None)]
        box.execute.return_value = SimpleNamespace(exit_code=1, output="1 passed")
        box.download_files.return_value = [SimpleNamespace(content=b"x = 1")]
        with patch("agent.dispatcher.create_one_sandbox", return_value=box), \
             patch("agent.dispatcher.seed_project"), patch("agent.dispatcher.destroy_sandbox") as close, \
             patch("eval.exec_scorer.build_agent", return_value=AsyncMock()) as build:
            score = await score_by_execution(None, CODE_EVAL_CASES[0])
            self.assertIs(build.call_args.kwargs["sandbox"], box)
            self.assertEqual(score["score"], 0)
            self.assertIn("test_calc.py", box.execute.call_args.args[0])
            close.assert_awaited_once_with(box)
