"""大模型服务层 —— OpenAI Responses API 封装，流式输出 + 仪表盘事件推送 + 重试"""

import asyncio
import time
from typing import AsyncGenerator

import httpx
from openai import (
    APIConnectionError,
    APITimeoutError,
    AsyncOpenAI,
    AuthenticationError,
    BadRequestError,
    NotFoundError,
    InternalServerError,
    RateLimitError,
)

from ..config import (
    OPENAI_API_KEY,
    OPENAI_BASE_URL,
    OPENAI_CONNECT_TIMEOUT,
    OPENAI_READ_TIMEOUT,
    OPENAI_TRUST_ENV,
    LLM_MODEL,
)
from ..job_manager import job_manager
from ..websocket.events import create_event
from ..websocket.manager import ws_manager
from .prompt_pipeline import build_messages
from .feedback_context import build_context_block, get_feedback


MAX_RETRIES = 3
RETRY_DELAY_BASE = 2  # seconds


OUTPUT_CONSTRAINT = """【强制输出约束】
1. 只输出最终科研文件的内容，禁止输出任何解释、开场白、结束语、自我身份声明（如"作为AI/科研人员"）、客套话（如"好的""没问题"）、评价或总结性语句。
2. 禁止输出任何非文件内容的字符，包括注释、括号说明、星号分隔线、表情符号。
3. 文件内部可根据学术规范使用标准标题（如"摘要"、"引言"、"方法"、"结论"）、段落空行、有序或无序列表。
4. 不要对文件本身进行标注，如"【输出】"、"以下是综述"等。
5. 若无法完成请求，只输出"无法生成"四个字，不附加任何解释。
6. 所有文本内容必须使用中文撰写（专业术语、英文缩写、数学公式、代码除外）。严禁输出英文段落或英文句子。"""

# Patterns to strip from LLM outputs (preamble/conversational filler)
_PREAMBLE_PATTERNS = [
    r'^好的[，,]?\s*我将[为您你].*?[。\n]',
    r'^好的[，,]?\s*下面是.*?[。\n]',
    r'^好的[，,]?\s*以下[是为].*?[。\n]',
    r'^让我[来为].*?[。\n]',
    r'^Here\s+is\s+the.*?[.\n]',
    r"^I'll\s+(write|generate|create|draft).*?[.\n]",
    r'^Sure[,!].*?[.\n]',
    r'^Certainly[,!].*?[.\n]',
    r'^(当然|没问题)[,，].*?[。\n]',
    r'^(收到|了解|明白)[,，].*?[。\n]',
    r'^以下[是为]根据.*?[。\n]',
    r'^根据[您你]?的?[要求问题需求].*?[。\n]',
    r'^以下[是为].*?(?:综述|方案|论文|代码|大纲|内容).*?[：:，,\n]',
    r'^\s*#{1,3}\s*(?:好的|让我|以下|根据).*?[。\n]',
    # Stronger patterns for common LLM output contamination
    r'^.*?作为.*?(?:AI|科研).*?(?:助手|人员|模型).*?[。\n]',
    r'^.*?我是.*?(?:AI|人工智能|语言模型|大模型).*?[。\n]',
    r'^【[^】]*输出[^】]*】\s*',
    r'^.*?我将严格.*?生成.*?[。\n]',
    r'^\*\*\*.*?\*\*\*\s*',
    r'^---+\s*\n',
    r'^===\s*\n',
    r'^【[^】]*】\s*',
]


def _strip_preamble(text: str) -> str:
    """Remove conversational preamble/filler from LLM outputs."""
    import re
    for pattern in _PREAMBLE_PATTERNS:
        text = re.sub(pattern, '', text, count=1, flags=re.IGNORECASE)
    return text.strip()


class LLMService:
    """OpenAI 兼容 API 封装，支持流式调用和仪表盘事件广播"""

    def __init__(self, session_id: str = "", model: str = ""):
        self.session_id = session_id
        self.model = model or LLM_MODEL
        self.client = None
        if OPENAI_API_KEY:
            timeout = httpx.Timeout(
                OPENAI_READ_TIMEOUT,
                connect=OPENAI_CONNECT_TIMEOUT,
            )
            http_client = httpx.AsyncClient(
                timeout=timeout,
                trust_env=OPENAI_TRUST_ENV,
            )
            self.client = AsyncOpenAI(
                api_key=OPENAI_API_KEY,
                base_url=OPENAI_BASE_URL,
                timeout=timeout,
                max_retries=0,
                http_client=http_client,
            )

    @staticmethod
    def _error_message(error: Exception) -> str:
        """Convert provider errors into actionable messages without exposing credentials."""
        if isinstance(error, (APITimeoutError, TimeoutError)):
            return "模型请求超时，请检查代理服务状态或稍后重试。"
        if isinstance(error, APIConnectionError):
            return (
                "无法连接模型服务。当前默认已绕过系统代理；请检查网络、"
                "OPENAI_BASE_URL 或代理服务是否可用。"
            )
        if isinstance(error, AuthenticationError):
            return "模型服务认证失败，请检查 OPENAI_API_KEY 是否有效。"
        if isinstance(error, RateLimitError):
            return "模型服务触发限流，请稍后重试。"
        if isinstance(error, NotFoundError):
            return "代理不支持当前模型或接口，请检查模型名称和当前账号组的可用模型。"
        if isinstance(error, InternalServerError):
            return f"模型代理返回 HTTP {error.status_code}，上游服务暂不可用，请稍后重试或更换可用模型。"
        if isinstance(error, BadRequestError):
            return f"模型请求参数不被服务支持：{error}"
        return f"模型服务调用失败：{error}"

    async def _emit(self, event_type: str, stage: int, module: str, message: str, details: dict = None):
        if self.session_id:
            event = create_event(event_type, stage, module, message, details)
            await ws_manager.broadcast(self.session_id, event)

    def _build_messages(self, system_prompt: str, user_content: str | list) -> list[dict]:
        return build_messages(system_prompt, user_content)

    def _prepare_responses_input(self, instructions: str, messages: list[dict]) -> tuple[str, list[dict]]:
        system_parts = [instructions] if instructions else []
        input_items = []
        for message in messages:
            if message.get("role") == "system":
                system_parts.append(str(message.get("content", "")))
            else:
                input_items.append(message)
        return "\n\n".join(system_parts), input_items

    async def chat(
        self,
        messages: list[dict],
        stage: int = 1,
        module: str = "chat",
        system_prompt: str = "",
    ) -> AsyncGenerator[str, None]:
        t0 = time.time()
        await self._emit("progress", stage, module, f"[LLM] 开始推理 | 模型: {self.model} | max_tokens: 4096",
                        {"model": self.model, "api": OPENAI_BASE_URL, "max_tokens": 4096})

        if not self.client:
            await self._emit("error", stage, module, "API 未配置（请设置 OPENAI_API_KEY）")
            yield "错误：API 密钥未配置。"
            return

        effective_system = system_prompt or "你是一个专业的 AI 科研助手。"
        extra_context = build_context_block(include_feedback=True, include_history=False)
        if extra_context:
            effective_system += "\n\n" + extra_context
        built = self._build_messages(effective_system, messages)
        instructions, input_items = self._prepare_responses_input("", built)
        await self._emit("decision", stage, module, f"[LLM] 上下文: {len(built)} 条消息, system_prompt: {len(effective_system)} 字符",
                        {"message_count": len(built), "system_prompt_length": len(effective_system)})

        try:
            stream = await self.client.responses.create(
                model=self.model,
                instructions=instructions,
                input=input_items,
                max_output_tokens=4096,
                stream=True,
                store=False,
            )

            full_text = ""
            async for chunk in stream:
                if chunk.type == "response.output_text.delta" and chunk.delta:
                    full_text += chunk.delta
                    yield chunk.delta

            elapsed = time.time() - t0
            await self._emit("text", stage, module, f"[LLM] 推理完成 | {len(full_text)} 字符 | 耗时 {elapsed:.1f}s",
                           {"length": len(full_text), "elapsed_seconds": round(elapsed, 1)})

        except Exception as e:
            message = self._error_message(e)
            await self._emit("error", stage, module, f"[LLM] 调用失败: {message}", {"error": message})
            yield f"\n\n错误：{message}"

    async def generate(
        self,
        prompt: str,
        stage: int = 1,
        module: str = "generate",
        system_prompt: str = "",
    ) -> AsyncGenerator[str, None]:
        t0 = time.time()
        final_system = OUTPUT_CONSTRAINT + "\n\n" + (system_prompt or "")
        extra_context = build_context_block()
        if extra_context:
            final_system += "\n\n" + extra_context

        await self._emit("progress", stage, module,
                        f"[LLM] 开始生成 | 模型: {self.model} | 模块: {module}",
                        {"model": self.model, "module": module})

        if not self.client:
            await self._emit("error", stage, module, "API 未配置")
            yield "错误：API 密钥未配置。"
            return

        built = self._build_messages(final_system or "你是一个专业的 AI 科研助手。", prompt)
        instructions, input_items = self._prepare_responses_input("", built)
        await self._emit("decision", stage, module,
                        f"[LLM] 上下文: system_prompt {len(final_system)} 字符 + prompt {len(prompt)} 字符",
                        {"system_prompt_length": len(final_system), "prompt_length": len(prompt)})

        try:
            stream = await self.client.responses.create(
                model=self.model,
                instructions=instructions,
                input=input_items,
                max_output_tokens=8192,
                stream=True,
                store=False,
            )

            full_text = ""
            last_report = 0
            async for chunk in stream:
                if chunk.type == "response.output_text.delta" and chunk.delta:
                    full_text += chunk.delta
                    # 每 500 字符报告一次进度
                    if len(full_text) - last_report >= 500:
                        last_report = len(full_text)
                        await self._emit("progress", stage, module,
                                        f"[LLM] 生成中... {len(full_text)} 字符已生成",
                                        {"generated_chars": len(full_text)})
                    yield chunk.delta

            elapsed = time.time() - t0
            await self._emit("text", stage, module,
                           f"[LLM] 生成完成 | {len(full_text)} 字符 | 耗时 {elapsed:.1f}s",
                           {"length": len(full_text), "elapsed_seconds": round(elapsed, 1)})

        except Exception as e:
            message = self._error_message(e)
            await self._emit("error", stage, module, f"[LLM] 生成失败: {message}", {"error": message})
            yield f"\n\n错误：{message}"

    async def generate_full(
        self,
        prompt: str,
        stage: int = 1,
        module: str = "generate",
        system_prompt: str = "",
        job_id: str = "",
        user_feedback: str = "",
        max_output_tokens: int = 8192,
        request_timeout: float | None = None,
        max_attempts: int = MAX_RETRIES,
        use_output_constraints: bool = True,
        raise_on_error: bool = False,
    ) -> str:
        t0 = time.time()
        final_system = (
            OUTPUT_CONSTRAINT + "\n\n" + (system_prompt or "")
            if use_output_constraints else (system_prompt or "")
        )
        # 本轮反馈：显式参数优先，否则取人机协同上下文（对话链路透传）
        user_feedback = user_feedback or get_feedback()
        history_context = build_context_block(include_feedback=False, include_history=True)
        if history_context:
            final_system += "\n\n" + history_context

        # Prepend user feedback when regenerating content
        if user_feedback:
            prompt = (
                f"【用户修改意见】\n{user_feedback}\n\n"
                f"请根据以上修改意见重新生成内容。必须根据用户反馈调整输出，"
                f"不要简单重复之前的内容。\n\n"
                f"【原始任务】\n{prompt}"
            )
            await self._emit("decision", stage, module,
                            f"[LLM] 根据用户反馈重新生成 | 反馈: {user_feedback[:200]}",
                            {"user_feedback": user_feedback[:200]})

        await self._emit("progress", stage, module,
                        f"[LLM] 推理开始 | 模型: {self.model} | max_tokens: {max_output_tokens}",
                        {"model": self.model, "api_endpoint": OPENAI_BASE_URL, "max_tokens": max_output_tokens})

        if not self.client:
            await self._emit("error", stage, module, "API 未配置")
            if raise_on_error:
                raise RuntimeError("API 密钥未配置")
            return "错误：API 密钥未配置。"

        built = self._build_messages(final_system or "你是一个专业的 AI 科研助手。", prompt)
        instructions, input_items = self._prepare_responses_input("", built)
        await self._emit("decision", stage, module,
                        f"[LLM] 上下文: {len(built)} 条消息, 总输入 {len(final_system) + len(prompt)} 字符",
                        {"messages": len(built), "system_len": len(final_system), "prompt_len": len(prompt)})

        try:
            response = None
            last_error = None
            for attempt in range(1, max_attempts + 1):
                try:
                    request = self.client.responses.create(
                        model=self.model,
                        instructions=instructions,
                        input=input_items,
                        max_output_tokens=max_output_tokens,
                        store=False,
                    )
                    response = await asyncio.wait_for(request, timeout=request_timeout)
                    break
                except Exception as e:
                    last_error = e
                    if attempt < max_attempts and not isinstance(e, (AuthenticationError, BadRequestError, NotFoundError)):
                        wait = RETRY_DELAY_BASE ** attempt
                        await self._emit("progress", stage, module,
                                       f"[LLM] 第 {attempt} 次调用失败：{self._error_message(e)} {wait}s 后重试...",
                                       {"attempt": attempt})
                        await asyncio.sleep(wait)
                    else:
                        raise last_error

            if response is None:
                raise last_error or Exception("未知错误")

            if getattr(response, "status", None) in {"incomplete", "failed"}:
                raise RuntimeError("模型未完成输出，可能达到输出上限，请重试或调整预算。")

            text = response.output_text or ""
            if not text.strip():
                raise RuntimeError("模型返回空内容，请重试或检查代理服务。")
            usage = response.usage
            elapsed = time.time() - t0

            details = {"length": len(text), "elapsed_seconds": round(elapsed, 1)}
            if stage == 2:
                details["status"] = "running"  # Parsing/persistence still has to succeed.
            if usage:
                details["prompt_tokens"] = usage.input_tokens
                details["completion_tokens"] = usage.output_tokens
                details["total_tokens"] = usage.total_tokens

            await self._emit("text", stage, module,
                           f"[LLM] 推理完成 | {len(text)} 字符 | 耗时 {elapsed:.1f}s"
                           + (f" | tokens: {usage.total_tokens}" if usage else ""),
                           details)

            if job_id:
                job_manager.update_progress(job_id, 100, "生成完成")

            output = _strip_preamble(text) if use_output_constraints else text.strip()
            if raise_on_error and (not output or output.startswith(("无法生成", "错误："))):
                raise RuntimeError("模型未返回有效内容，请检查输入并重试。")
            return output

        except Exception as e:
            message = self._error_message(e)
            if isinstance(e, (APITimeoutError, TimeoutError)) and request_timeout:
                message = f"模型请求超时：{self.model} 在 {request_timeout:g}s 内未完成响应，请稍后重试或检查代理状态。"
            await self._emit("error", stage, module, f"[LLM] 推理失败: {message}", {"error": message})
            if raise_on_error:
                raise RuntimeError(message) from e
            return f"错误：{message}"
