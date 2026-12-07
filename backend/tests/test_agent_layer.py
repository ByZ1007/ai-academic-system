"""Agent 编排层回归测试：任务规划、工具注册、LCEL 链、审批关卡与只读 API。"""

import json
import unittest

from fastapi.testclient import TestClient
from langchain_core.runnables import RunnableSequence
from langchain_core.tools import BaseTool

from backend.agent import (
    AGENT_WORKFLOW,
    TOOL_REGISTRY,
    as_langchain_tools,
    build_task_plan,
    list_tools,
    run_agent_workflow,
)
from backend.main import app

GOAL = "群体智能与大模型协同优化"


class TaskPlanningTests(unittest.TestCase):
    def test_plan_covers_five_stages_with_valid_dependencies(self):
        plan = build_task_plan(GOAL)
        self.assertEqual(len(plan.steps), 11)
        self.assertEqual(sorted({s.stage for s in plan.steps}), [1, 2, 3, 4, 5])
        by_id = {s.id: s for s in plan.steps}
        for step in plan.steps:
            for dep in step.depends_on:
                self.assertIn(dep, by_id)
                self.assertLessEqual(by_id[dep].stage, step.stage)

    def test_plan_is_json_serializable(self):
        payload = build_task_plan(GOAL).to_dict()
        self.assertEqual(json.loads(json.dumps(payload, ensure_ascii=False)), payload)

    def test_first_step_ready_and_downstream_blocked(self):
        plan = build_task_plan(GOAL)
        self.assertEqual(plan.steps[0].status, "ready")
        self.assertEqual(plan.steps[-1].status, "blocked")
        self.assertEqual(len(plan.ready_steps()), 1)

    def test_approval_gates_match_existing_backend_keys(self):
        gates = build_task_plan(GOAL).approval_points()
        self.assertEqual(len(gates), 3)
        self.assertEqual(
            [g.approval_key for g in gates],
            ["selected_topic", "research_proposal_approved", "experiment_plan_approved"],
        )

    def test_unapproved_gate_blocks_downstream_until_user_approves(self):
        completed = {"collect_papers", "search_literature"}
        before = {s.id: s for s in build_task_plan(GOAL, completed=completed).steps}
        self.assertEqual(before["select_direction"].status, "awaiting_approval")

        after = {
            s.id: s for s in build_task_plan(
                GOAL, completed=completed, approved={"selected_topic"}
            ).steps
        }
        self.assertEqual(after["select_direction"].status, "ready")
        # 上游尚未执行完成，下游仍被依赖挡住
        self.assertEqual(after["analyze_literature"].status, "blocked")


class ToolRegistryTests(unittest.TestCase):
    def test_every_plan_step_has_a_registered_tool(self):
        registered = set(TOOL_REGISTRY)
        for step in build_task_plan(GOAL).steps:
            self.assertIn(step.tool, registered)

    def test_registry_binds_real_backend_functions(self):
        infos = list_tools()
        self.assertGreaterEqual(len(infos), 15)
        for info in infos:
            self.assertTrue(info["entrypoint"].startswith("backend."))
            self.assertTrue(callable(TOOL_REGISTRY[info["name"]].handler))
            self.assertTrue(info["parameters"])

    def test_langchain_tools_have_uniform_schema(self):
        tools = as_langchain_tools()
        self.assertEqual(len(tools), len(TOOL_REGISTRY))
        for tool in tools:
            self.assertIsInstance(tool, BaseTool)
            self.assertIn("payload", tool.args)
            self.assertIn("session_id", tool.args)

    def test_sync_tool_invokes_real_handler(self):
        tools = {t.name: t for t in as_langchain_tools()}
        out = tools["prepare_llm_messages"].invoke({
            "payload": json.dumps(
                {"system_prompt": "基础指令", "user_content": "你好"}, ensure_ascii=False
            )
        })
        self.assertIn("基础指令", out)
        self.assertIn("你好", out)
        self.assertIn('"role": "system"', out)

    def test_async_tool_requires_ainvoke(self):
        tools = {t.name: t for t in as_langchain_tools()}
        with self.assertRaises(RuntimeError):
            tools["search_arxiv_papers"].invoke({"payload": "{}"})


class WorkflowTests(unittest.TestCase):
    def test_workflow_is_a_langchain_runnable_sequence(self):
        self.assertIsInstance(AGENT_WORKFLOW, RunnableSequence)

    def test_default_run_has_no_side_effects(self):
        result = run_agent_workflow(GOAL, session_id="demo")
        self.assertEqual(result["executed_tools"], 0)
        self.assertFalse(result["side_effects"])
        self.assertEqual(len(result["dispatch"]), 11)
        self.assertTrue(all(b["available"] for b in result["dispatch"]))
        self.assertTrue(all(not b["executed"] for b in result["dispatch"]))
        json.dumps(result, ensure_ascii=False)

    def test_human_gates_are_reported_and_clear_after_approval(self):
        result = run_agent_workflow(GOAL)
        self.assertEqual(result["human_gates"]["total"], 3)
        self.assertEqual(len(result["human_gates"]["pending"]), 3)

        approved = run_agent_workflow(
            GOAL,
            approved={
                "selected_topic",
                "research_proposal_approved",
                "experiment_plan_approved",
            },
        )
        self.assertEqual(len(approved["human_gates"]["pending"]), 0)

    def test_event_trace_is_ordered(self):
        result = run_agent_workflow(GOAL)
        self.assertEqual(
            [e["type"] for e in result["events"]],
            ["task_planning", "tool_binding", "human_in_the_loop", "workflow_summary"],
        )


class AgentApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # 不进入 context manager，避免触发 lifespan 初始化数据库
        cls.client = TestClient(app)

    def test_tools_endpoint(self):
        response = self.client.get("/api/agent/tools")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["count"], len(TOOL_REGISTRY))
        self.assertTrue(all(t["entrypoint"].startswith("backend.") for t in data["tools"]))

    def test_plan_endpoint(self):
        response = self.client.post(
            "/api/agent/plan", json={"goal": GOAL, "session_id": "test-session"}
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(len(data["plan"]["steps"]), 11)
        self.assertEqual(len(data["approval_points"]), 3)
        self.assertFalse(data["side_effects"])

    def test_plan_endpoint_rejects_empty_goal(self):
        response = self.client.post("/api/agent/plan", json={"goal": ""})
        self.assertEqual(response.status_code, 200)
        self.assertIn("error", response.json())


if __name__ == "__main__":
    unittest.main()
