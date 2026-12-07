"""Regression tests for LangChain prompts and the Responses API boundary."""

import unittest
import asyncio
import httpx
from openai import NotFoundError, InternalServerError
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from backend.services.llm_service import LLMService
from backend.services.prompt_pipeline import build_messages


class PromptPipelineTests(unittest.TestCase):
    def test_preserves_literal_json_and_history(self):
        history = [
            {"role": "user", "content": '{"query": "论文"}'},
            {"role": "assistant", "content": "已有结果"},
            {"role": "user", "content": "请补充"},
        ]
        messages = build_messages('返回 {"result": []}', history)
        self.assertEqual(messages[0]["content"], '返回 {"result": []}')
        self.assertEqual(messages[1:], history)

    def test_merges_system_instructions(self):
        messages = build_messages("基础指令", [
            {"role": "system", "content": "附加指令"},
            {"role": "user", "content": "任务"},
        ])
        self.assertEqual(messages[0]["content"], "基础指令\n\n附加指令")
        self.assertEqual(messages[1:], [{"role": "user", "content": "任务"}])

    def test_preserves_structured_text_content(self):
        content = [{"type": "text", "text": "原始内容"}]
        self.assertEqual(build_messages("", [{"role": "user", "content": content}])[1]["content"], content)

    def test_unsupported_role_is_not_silently_discarded(self):
        with self.assertRaises(ValueError):
            build_messages("", [{"role": "unknown", "content": "不能丢失"}])


class ResponsesBoundaryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        with patch("backend.services.llm_service.OPENAI_API_KEY", ""):
            self.service = LLMService()
        self.create = AsyncMock()
        self.service.client = SimpleNamespace(responses=SimpleNamespace(create=self.create))

    async def _stream(self):
        yield SimpleNamespace(type="response.created")
        yield SimpleNamespace(type="response.output_text.delta", delta="生成")
        yield SimpleNamespace(type="response.output_text.delta", delta="结果")

    def assert_request(self, prompt):
        request = self.create.call_args.kwargs
        self.assertEqual(request["model"], self.service.model)
        self.assertIs(request["store"], False)
        self.assertEqual(request["input"][-1], {"role": "user", "content": prompt})
        return request

    async def test_chat_stream_preserves_conversation(self):
        self.create.return_value = self._stream()
        history = [{"role": "user", "content": "问题"}, {"role": "assistant", "content": "回答"},
                   {"role": "user", "content": "后续问题"}]
        text = ''.join([part async for part in self.service.chat(history, system_prompt="对话指令")])
        self.assertEqual(text, "生成结果")
        request = self.assert_request("后续问题")
        self.assertEqual(request["instructions"], "对话指令")
        self.assertEqual(request["input"], history)
        self.assertTrue(request["stream"])

    async def test_generation_stream_uses_prepared_prompt(self):
        self.create.return_value = self._stream()
        text = ''.join([part async for part in self.service.generate('{"task": "实验"}', system_prompt="领域指令")])
        self.assertEqual(text, "生成结果")
        request = self.assert_request('{"task": "实验"}')
        self.assertIn("领域指令", request["instructions"])
        self.assertTrue(request["stream"])

    async def test_full_generation_includes_feedback_and_usage(self):
        self.create.return_value = SimpleNamespace(output_text="生成结果", usage=SimpleNamespace(
            input_tokens=4, output_tokens=2, total_tokens=6,
        ))
        result = await self.service.generate_full("原始任务", user_feedback="增加对照实验")
        self.assertEqual(result, "生成结果")
        request = self.create.call_args.kwargs
        self.assertIn("增加对照实验", request["input"][-1]["content"])
        self.assertIn("原始任务", request["input"][-1]["content"])
        self.assertIs(request["store"], False)

    async def test_metadata_budget_bypasses_long_document_constraints(self):
        self.create.return_value = SimpleNamespace(output_text='{"title":"A"}', usage=None)
        result = await self.service.generate_full(
            "片段", system_prompt="只输出JSON", max_output_tokens=900,
            request_timeout=45, max_attempts=1, use_output_constraints=False,
            raise_on_error=True,
        )
        self.assertEqual(result, '{"title":"A"}')
        request = self.assert_request("片段")
        self.assertEqual(request["instructions"], "只输出JSON")
        self.assertEqual(request["max_output_tokens"], 900)

    async def test_deadline_stops_request_without_retries(self):
        async def blocked(**kwargs):
            await asyncio.Event().wait()
        self.create.side_effect = blocked
        with self.assertRaisesRegex(RuntimeError, "超时"):
            await self.service.generate_full(
                "片段", request_timeout=0.01, max_attempts=1, raise_on_error=True,
            )
        self.assertEqual(self.create.await_count, 1)

    async def test_incomplete_response_is_not_treated_as_success(self):
        self.create.return_value = SimpleNamespace(status="incomplete", output_text='{"title":')
        with self.assertRaisesRegex(RuntimeError, "未完成输出"):
            await self.service.generate_full("片段", max_attempts=1, raise_on_error=True)

    async def test_missing_model_is_not_retried(self):
        response = httpx.Response(404, request=httpx.Request('POST', 'https://example.test/v1/responses'))
        self.create.side_effect = NotFoundError('unsupported model', response=response, body=None)
        with self.assertRaisesRegex(RuntimeError, '代理不支持'):
            await self.service.generate_full('test', raise_on_error=True)
        self.assertEqual(self.create.await_count, 1)

    async def test_empty_output_fails(self):
        self.create.return_value = SimpleNamespace(output_text='  ', usage=None)
        with self.assertRaisesRegex(RuntimeError, '空内容'):
            await self.service.generate_full('test', raise_on_error=True)

    def test_upstream_error_has_actionable_message(self):
        response = httpx.Response(502, request=httpx.Request('POST', 'https://example.test/v1/responses'))
        error = InternalServerError('bad gateway', response=response, body=None)
        self.assertIn('HTTP 502', self.service._error_message(error))


if __name__ == "__main__":
    unittest.main()
