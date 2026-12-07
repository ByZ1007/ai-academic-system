"""人机协同补强回归测试。

A 多轮对话：历史持久化、按会话隔离、刷新可恢复、LLM 输入携带历史。
B 反馈透传：本轮反馈与历史自动进入三个 LLM 生成入口，任务间互不串扰。
C 工具调用：计划读取真实会话状态、StructuredTool.ainvoke 真实执行、
   调用落日志并广播 tool_call 事件。
"""

import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from backend import database
from backend.agent.executor import executable_tools, execute_tool, validate_tool
from backend.agent.state import derive_progress
from backend.main import app
from backend.services.feedback_context import (
    clear_turn_context, get_feedback, set_turn_context,
)
from backend.services.llm_service import LLMService

GOAL = "群体智能与大模型协同优化"


class ChatHistoryTests(unittest.TestCase):
    """A：多轮对话持久化与上下文恢复。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.patcher = patch.object(
            database, "DB_PATH", str(Path(self.tmp.name) / "test.db")
        )
        self.patcher.start()
        asyncio.run(database.init_db())
        asyncio.run(database.create_session("s1", "测试会话"))
        self.client = TestClient(app)

    def tearDown(self):
        self.patcher.stop()
        self.tmp.cleanup()

    def test_history_is_persisted_in_order_and_scoped_to_session(self):
        asyncio.run(database.add_chat_message("s1", "user", "第一轮：综述太浅"))
        asyncio.run(database.add_chat_message("s1", "assistant", "已按意见重写"))
        asyncio.run(database.add_chat_message("s1", "user", "再补一点"))
        asyncio.run(database.add_chat_message("s2", "user", "别的会话"))

        history = asyncio.run(database.get_chat_history("s1"))
        self.assertEqual([m["content"] for m in history],
                         ["第一轮：综述太浅", "已按意见重写", "再补一点"])
        self.assertEqual([m["role"] for m in history], ["user", "assistant", "user"])
        self.assertTrue(all("timestamp" in m for m in history))
        self.assertEqual(len(asyncio.run(database.get_chat_history("s2"))), 1)

    def test_history_endpoint_and_clear(self):
        asyncio.run(database.add_chat_message("s1", "user", "第一轮"))
        asyncio.run(database.add_chat_message("s1", "assistant", "第一轮回复"))

        response = self.client.get("/api/chat/s1/history")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["count"], 2)
        self.assertEqual(response.json()["messages"][0]["content"], "第一轮")

        self.assertTrue(self.client.delete("/api/chat/s1/history").json()["success"])
        self.assertEqual(self.client.get("/api/chat/s1/history").json()["count"], 0)

    def test_chat_uses_persisted_history_and_stores_assistant_reply(self):
        asyncio.run(database.add_chat_message("s1", "user", "第一轮：综述太浅"))
        asyncio.run(database.add_chat_message("s1", "assistant", "已按意见重写"))

        captured = {}

        class FakeLLM:
            def __init__(self, *args, **kwargs):
                pass

            async def chat(self, messages, **kwargs):
                captured["messages"] = messages
                captured["system"] = kwargs.get("system_prompt", "")
                yield "这是第三轮的回复"

        async def immediate(coro_factory):
            captured["job_result"] = await coro_factory()
            return "job-test"

        with patch("backend.routers.chat.LLMService", FakeLLM), \
             patch("backend.routers.chat.job_manager.create_job", immediate):
            response = self.client.post("/api/chat/message", json={
                "session_id": "s1",
                "message": "这个表述还是不合适",
                "stage": 1,
                "module": "",
            })

        self.assertEqual(response.status_code, 200)
        messages = captured["messages"]
        self.assertGreaterEqual(len(messages), 3)
        self.assertEqual(messages[-1]["content"], "这个表述还是不合适")
        self.assertTrue(any(m["content"] == "已按意见重写" for m in messages))
        self.assertIn("多轮", captured["system"])

        history = asyncio.run(database.get_chat_history("s1"))
        self.assertEqual(history[-1]["role"], "assistant")
        self.assertIn("这是第三轮的回复", history[-1]["content"])


class FeedbackContextTests(unittest.IsolatedAsyncioTestCase):
    """B：反馈与历史透传到 LLM 的三个生成入口。"""

    def setUp(self):
        with patch("backend.services.llm_service.OPENAI_API_KEY", ""):
            self.service = LLMService()
        self.create = AsyncMock()
        self.service.client = SimpleNamespace(
            responses=SimpleNamespace(create=self.create)
        )
        clear_turn_context()

    def tearDown(self):
        clear_turn_context()

    async def _stream(self):
        yield SimpleNamespace(type="response.output_text.delta", delta="ok")

    async def test_feedback_and_history_reach_generate_full(self):
        set_turn_context("请增加对照实验", [
            {"role": "user", "content": "上一轮要求更严谨"},
            {"role": "assistant", "content": "已记录"},
        ])
        self.create.return_value = SimpleNamespace(output_text="结果", usage=None)
        result = await self.service.generate_full("原始任务")

        self.assertEqual(result, "结果")
        request = self.create.call_args.kwargs
        self.assertIn("请增加对照实验", request["input"][-1]["content"])
        self.assertIn("原始任务", request["input"][-1]["content"])
        self.assertIn("上一轮要求更严谨", request["instructions"])

    async def test_explicit_feedback_takes_precedence(self):
        set_turn_context("隐式反馈")
        self.create.return_value = SimpleNamespace(output_text="结果", usage=None)
        await self.service.generate_full("任务", user_feedback="显式反馈")
        content = self.create.call_args.kwargs["input"][-1]["content"]
        self.assertIn("显式反馈", content)
        self.assertNotIn("隐式反馈", content)

    async def test_chat_and_generate_inject_current_feedback(self):
        set_turn_context("请更简洁")
        self.create.return_value = self._stream()
        chunks = [c async for c in self.service.chat(
            [{"role": "user", "content": "继续"}], system_prompt="对话指令"
        )]
        self.assertEqual("".join(chunks), "ok")
        self.assertIn("请更简洁", self.create.call_args.kwargs["instructions"])

        self.create.reset_mock()
        self.create.return_value = self._stream()
        chunks = [c async for c in self.service.generate("任务", system_prompt="领域指令")]
        self.assertEqual("".join(chunks), "ok")
        self.assertIn("请更简洁", self.create.call_args.kwargs["instructions"])
        self.assertIn("领域指令", self.create.call_args.kwargs["instructions"])

    async def test_async_tasks_do_not_leak_feedback(self):
        seen = []

        async def worker(text):
            set_turn_context(text)
            await asyncio.sleep(0.01)
            seen.append(get_feedback())

        await asyncio.gather(worker("A"), worker("B"))
        self.assertCountEqual(seen, ["A", "B"])
        self.assertEqual(get_feedback(), "")


class AgentUpgradeTests(unittest.TestCase):
    """C：真实状态驱动的计划与真实工具调用。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.patcher = patch.object(
            database, "DB_PATH", str(Path(self.tmp.name) / "test.db")
        )
        self.patcher.start()
        asyncio.run(database.init_db())
        asyncio.run(database.create_session("s1", "测试会话"))
        self.client = TestClient(app)

    def tearDown(self):
        self.patcher.stop()
        self.tmp.cleanup()

    def _payload(self):
        return json.dumps(
            {"system_prompt": "基础指令", "user_content": "你好"},
            ensure_ascii=False,
        )

    def test_derive_progress_maps_real_state(self):
        completed, approved = derive_progress({
            "uploaded_papers": [{"title": "A"}],
            "selected_topic": {"name": "方向"},
            "knowledge_graph": {"nodes": []},
            "research_proposal_content": "方案",
            "research_proposal_approved": True,
            "experiment_plan_approved": False,
        })
        self.assertIn("collect_papers", completed)
        self.assertIn("analyze_literature", completed)
        self.assertIn("draft_proposal", completed)
        self.assertNotIn("run_experiment", completed)
        self.assertEqual(approved, {"selected_topic", "research_proposal_approved"})

    def test_experiment_code_tool_is_blocked(self):
        with self.assertRaises(ValueError):
            validate_tool("execute_experiment_code")
        self.assertNotIn("execute_experiment_code", executable_tools())
        self.assertIn("prepare_llm_messages", executable_tools())

    def test_plan_reads_real_session_state(self):
        asyncio.run(database.update_session("s1", state={
            "uploaded_papers": [{"title": "A"}],
            "selected_topic": {"name": "方向"},
            "research_proposal_content": "方案",
            "research_proposal_approved": True,
        }))
        response = self.client.post(
            "/api/agent/plan", json={"goal": GOAL, "session_id": "s1"}
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["state_source"], "session")
        self.assertIn("draft_proposal", data["derived_completed"])
        self.assertIn("research_proposal_approved", data["derived_approved"])
        steps = {s["id"]: s for s in data["plan"]["steps"]}
        self.assertEqual(steps["draft_proposal"]["status"], "done")

    def test_execute_requires_explicit_confirmation(self):
        response = self.client.post(
            "/api/agent/execute", json={"tool": "prepare_llm_messages"}
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            self.client.post("/api/agent/execute", json={
                "tool": "execute_experiment_code", "confirm": True,
            }).status_code, 400
        )

    def test_execute_runs_real_structured_tool_and_logs_it(self):
        response = self.client.post("/api/agent/execute", json={
            "tool": "prepare_llm_messages",
            "payload": self._payload(),
            "session_id": "s1",
            "confirm": True,
        })
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["executed"])
        self.assertTrue(data["success"])
        self.assertIn("基础指令", data["result"])

        log = self.client.get(
            "/api/agent/tool-calls", params={"session_id": "s1"}
        ).json()
        self.assertEqual(log["count"], 1)
        self.assertEqual(log["calls"][0]["tool"], "prepare_llm_messages")
        self.assertTrue(log["calls"][0]["success"])

        plan = self.client.post(
            "/api/agent/plan", json={"goal": GOAL, "session_id": "s1"}
        ).json()
        self.assertEqual(plan["tool_calls_observed"], 1)
        self.assertEqual(plan["tool_call_log"][0]["tool"], "prepare_llm_messages")

    def test_execute_broadcasts_tool_call_event(self):
        async def scenario():
            broadcast = AsyncMock()
            with patch("backend.agent.executor.ws_manager.broadcast", broadcast):
                record = await execute_tool(
                    "prepare_llm_messages",
                    payload=self._payload(),
                    session_id="s1",
                )
            return record, broadcast

        record, broadcast = asyncio.run(scenario())
        self.assertTrue(record["executed"])
        self.assertEqual(broadcast.call_args.args[0], "s1")
        event = broadcast.call_args.args[1]
        self.assertEqual(event["type"], "tool_call")
        self.assertEqual(event["details"]["tool"], "prepare_llm_messages")


if __name__ == "__main__":
    unittest.main()
