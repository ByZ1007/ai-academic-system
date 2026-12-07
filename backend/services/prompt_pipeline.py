"""LangChain-based message preparation for the provider-neutral LLM service."""

from collections.abc import Iterable

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langsmith import tracing_context


_MESSAGE_PROMPT = ChatPromptTemplate.from_messages([
    ("system", "{system_prompt}"),
    MessagesPlaceholder(variable_name="history"),
])


def _to_langchain_message(message: dict) -> BaseMessage:
    role = message.get("role")
    content = message.get("content", "")
    if role == "user":
        return HumanMessage(content=content)
    if role == "assistant":
        return AIMessage(content=content)
    if role == "system":
        return SystemMessage(content=content)
    raise ValueError(f"Unsupported message role: {role}")


def build_messages(system_prompt: str, user_content: str | list[dict]) -> list[dict]:
    """Normalize application messages through LangChain's prompt/message model."""
    system_parts = [system_prompt] if system_prompt else []
    history: list[BaseMessage] = []
    raw_messages: Iterable[dict] = (
        [{"role": "user", "content": user_content}]
        if isinstance(user_content, str)
        else user_content
    )

    for raw_message in raw_messages:
        message = _to_langchain_message(raw_message)
        if isinstance(message, SystemMessage):
            system_parts.append(str(message.content))
        else:
            history.append(message)

    # Prompt preparation stays local even if a host has LangSmith tracing enabled.
    with tracing_context(enabled=False):
        prompt_value = _MESSAGE_PROMPT.invoke({
            "system_prompt": "\n\n".join(part for part in system_parts if part),
            "history": history,
        })
    role_map = {"system": "system", "human": "user", "ai": "assistant"}
    return [
        {"role": role_map[message.type], "content": message.content}
        for message in prompt_value.messages
    ]
